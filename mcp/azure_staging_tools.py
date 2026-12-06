from __future__ import annotations

import re
from typing import Any

from azure_tools import _run


def _tag_state(value: Any, customer: str) -> tuple[bool,bool]:
    tags=value if isinstance(value,dict) else {}
    folded={str(key).casefold():str(item or "") for key,item in tags.items()}
    owner=next((text for key,text in folded.items() if key in {"customer","customer_name","customername"}),"")
    env=next((text for key,text in folded.items() if key in {"environment","env","stage"}),"")
    return owner.casefold()==customer.casefold(),bool(re.search(r"staging|e2e|preprod",env,re.I))


def cleanup_e2e_azure_staging_servers(args: dict[str,Any]) -> dict[str,Any]:
    """Find ownership, replication, and state blockers for an Azure staging-server cleanup."""
    subscription=str(args.get("subscription") or "").strip()
    resource_group=str(args.get("resource_group") or "").strip()
    name=str(args.get("name") or "").strip()
    customer=str(args.get("customer") or "").strip()
    replica_group=str(args.get("replica_resource_group") or "").strip()
    for key,value in (("subscription",subscription),("resource_group",resource_group),
                      ("name",name),("customer",customer)):
        if not value or len(value)>256 or value.startswith("-") or any(ord(ch)<32 for ch in value):
            raise ValueError(f"{key} must be a non-empty Azure selector")
    prefix=["--subscription",subscription,"--resource-group",resource_group,"--name",name,"--output","json"]
    code,account=_run(["account","show","--subscription",subscription,"--output","json"],timeout=30)
    if code or not isinstance(account,dict):
        return {"available":False,"subscription":subscription,"reason":"Azure CLI could not resolve the requested subscription"}
    code,primary=_run(["postgres","flexible-server","show",*prefix],timeout=90)
    if code or not isinstance(primary,dict):
        return {"available":False,"subscription":subscription,"resource_group":resource_group,
                "name":name,"reason":"Azure CLI could not read the requested PostgreSQL flexible server"}
    code,replicas=_run(["postgres","flexible-server","replica","list",*prefix],timeout=90)
    if code or not isinstance(replicas,list):
        return {"available":False,"subscription":subscription,"resource_group":resource_group,
                "name":name,"reason":"Azure CLI could not enumerate read replicas"}
    primary_id=str(primary.get("id") or "")
    owner_match,stage_match=_tag_state(primary.get("tags"),customer)
    blockers=[]
    if not owner_match: blockers.append({"code":"primary_customer_tag","reason":"Primary server customer tag does not match the requested customer"})
    if not stage_match: blockers.append({"code":"primary_environment_tag","reason":"Primary server is not explicitly tagged as staging, E2E, or preproduction"})
    primary_state=str(primary.get("state") or "UNKNOWN")
    if primary_state.casefold()!="ready": blockers.append({"code":"primary_state","state":primary_state})
    selected=[]
    for replica in replicas[:100]:
        if not isinstance(replica,dict): continue
        replica_rg=str(replica.get("resourceGroup") or "")
        if replica_group and replica_rg.casefold()!=replica_group.casefold(): continue
        selected.append(replica)
    if not selected:
        blockers.append({"code":"replica_not_found","reason":"No direct read replica matched the optional replica resource group"})
    primary_resource_id=primary_id.casefold().rstrip("/")
    safe_replicas=[]
    for replica in selected:
        replica_name=str(replica.get("name") or "")
        replica_id=str(replica.get("id") or "")
        replica_state=str(replica.get("state") or "UNKNOWN")
        rep_owner,rep_stage=_tag_state(replica.get("tags"),customer)
        replica_obj=replica.get("replica") if isinstance(replica.get("replica"),dict) else {}
        source=str(replica.get("sourceServerResourceId") or "").casefold().rstrip("/")
        is_replica=str(replica.get("replicationRole") or replica_obj.get("role") or "").casefold().endswith("replica")
        if not replica_name or not replica_id:
            blockers.append({"code":"replica_identity","reason":"Azure returned a replica without a resource ID and name"})
        if source!=primary_resource_id:
            blockers.append({"code":"replica_source","replica":replica_name,"reason":"Replica source resource ID does not exactly match the selected primary"})
        if not is_replica:
            blockers.append({"code":"replica_role","replica":replica_name,"reason":"Azure does not report this resource as an active read replica"})
        if replica_state.casefold()!="ready": blockers.append({"code":"replica_state","replica":replica_name,"state":replica_state})
        if not rep_owner: blockers.append({"code":"replica_customer_tag","replica":replica_name,"reason":"Replica customer tag does not match the requested customer"})
        if not rep_stage: blockers.append({"code":"replica_environment_tag","replica":replica_name,"reason":"Replica is not explicitly tagged as staging, E2E, or preproduction"})
        safe_replicas.append({"name":replica_name,"resource_group":replica_rg or None,
                              "resource_id":replica_id,"state":replica_state,
                              "replication_role":replica.get("replicationRole") or replica_obj.get("role"),
                              "replication_state":replica_obj.get("replicationState"),
                              "source_server_resource_id":replica.get("sourceServerResourceId") or None})
    return {"available":True,"can_delete":not blockers,"deletion_performed":False,
            "subscription":subscription,"resource_group":resource_group,"customer":customer,
            "primary":{"name":name,"resource_id":primary_id or None,"state":primary_state,
                       "location":primary.get("location"),"replication_role":primary.get("replicationRole"),
                       "replica_capacity":primary.get("replicaCapacity")},
            "replicas":safe_replicas,"replica_count":len(safe_replicas),
            "blockers":blockers,"note":"Read-only cleanup preflight. This handler never deletes the primary or its replicas."}
