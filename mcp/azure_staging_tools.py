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


def align_azure_e2e_source_params(args: dict[str, Any]) -> dict[str, Any]:
    subscription = str(args.get("subscription") or "").strip()
    resource_group = str(args.get("resource_group") or "").strip()
    name = str(args.get("name") or "").strip()
    customer = str(args.get("customer") or "").strip()
    replica_group = str(args.get("replica_resource_group") or "").strip()
    for key, value in (("subscription", subscription), ("resource_group", resource_group),
                       ("name", name), ("customer", customer)):
        if not value or len(value) > 256 or value.startswith("-") or any(ord(ch) < 32 for ch in value):
            raise ValueError(f"{key} must be a non-empty Azure selector")
    raw_params = args.get("params", [])
    if not isinstance(raw_params, list) or len(raw_params) > 200:
        raise ValueError("params must be a list of at most 200 Azure parameter names")
    params: list[str] = []
    for item in raw_params:
        if not isinstance(item, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,127}", item.strip()):
            raise ValueError("params may contain only Azure PostgreSQL parameter names")
        if item.strip() not in params:
            params.append(item.strip())
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    server_args = ["--subscription", subscription]
    code, primary = _run(["postgres", "flexible-server", "show", *server_args,
                          "--resource-group", resource_group, "--name", name, "--output", "json"], timeout=90)
    if code or not isinstance(primary, dict):
        return {"available": False, "changed": False,
                "reason": "Azure CLI could not read the requested primary server"}
    owner_match, _ = _tag_state(primary.get("tags"), customer)
    if not owner_match:
        return {"available": False, "changed": False,
                "reason": "Primary server customer tag does not match the requested customer"}
    code, replicas = _run(["postgres", "flexible-server", "replica", "list", *server_args,
                           "--resource-group", resource_group, "--name", name, "--output", "json"], timeout=90)
    if code or not isinstance(replicas, list):
        return {"available": False, "changed": False,
                "reason": "Azure CLI could not enumerate direct read replicas"}
    primary_id = str(primary.get("id") or "").casefold().rstrip("/")
    selected = []
    for replica in replicas[:100]:
        if not isinstance(replica, dict):
            continue
        replica_rg = str(replica.get("resourceGroup") or "")
        source_id = str(replica.get("sourceServerResourceId") or "").casefold().rstrip("/")
        if replica_group and replica_rg.casefold() != replica_group.casefold():
            continue
        role = str(replica.get("replicationRole") or
                   ((replica.get("replica") or {}).get("role") if isinstance(replica.get("replica"), dict) else ""))
        if source_id == primary_id and role.casefold().endswith("replica"):
            is_owner, _ = _tag_state(replica.get("tags"), customer)
            if is_owner:
                selected.append(replica)
    if not selected:
        return {"available": False, "changed": False,
                "reason": "No direct read replica with the requested customer tag matched the replica resource group"}

    def parameter_map(server_name: str, group: str) -> dict[str, Any] | None:
        code, values = _run(["postgres", "flexible-server", "parameter", "list", *server_args,
                             "--resource-group", group, "--server-name", server_name, "--output", "json"], timeout=120)
        if code or not isinstance(values, list):
            return None
        return {str(item.get("name")): item.get("value")
                for item in values if isinstance(item, dict) and item.get("name") is not None}

    primary_parameters = parameter_map(name, resource_group)
    if primary_parameters is None:
        return {"available": False, "changed": False,
                "reason": "Azure CLI could not list primary parameter values"}
    replica_parameters = []
    for replica in selected:
        replica_name = str(replica.get("name") or "")
        replica_rg = str(replica.get("resourceGroup") or replica_group)
        if not replica_name or not replica_rg:
            return {"available": False, "changed": False,
                    "reason": "Azure returned a replica without a usable name or resource group"}
        values = parameter_map(replica_name, replica_rg)
        if values is None:
            return {"available": False, "changed": False,
                    "reason": "Azure CLI could not list parameter values for every selected replica"}
        replica_parameters.append({"name": replica_name, "values": values})

    names = params or sorted(primary_parameters)
    changes: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for parameter in names:
        primary_value = primary_parameters.get(parameter)
        try:
            primary_number = float(primary_value)
            replica_values = [(item["name"], item["values"].get(parameter)) for item in replica_parameters]
            numeric_replicas = [(replica_name, float(value)) for replica_name, value in replica_values
                                if value is not None]
        except (TypeError, ValueError):
            skipped.append({"parameter": parameter, "reason": "Parameter values are not numeric"})
            continue
        if not numeric_replicas:
            skipped.append({"parameter": parameter, "reason": "No numeric value was returned by a replica"})
            continue
        required_value = max(value for _, value in numeric_replicas)
        if primary_number < required_value:
            changes.append({"parameter": parameter, "primary_current": primary_value,
                            "primary_target": str(int(required_value)) if required_value.is_integer() else str(required_value),
                            "replica_values": {replica_name: value for replica_name, value in replica_values
                                               if value is not None}})
    plan = {"available": True, "subscription": subscription, "resource_group": resource_group,
            "name": name, "customer": customer,
            "replicas": [str(item.get("name") or "") for item in selected],
            "changes": changes, "skipped": skipped, "changed": False}
    if dry_run:
        plan["dry_run"] = True
        return plan
    if not confirm:
        return {**plan, "confirm_required": bool(changes),
                "reason": "Set confirm=true and dry_run=false to apply the parameter changes" if changes else None}
    applied: list[str] = []
    failures: list[dict[str, str]] = []
    for item in changes:
        code, _ = _run(["postgres", "flexible-server", "parameter", "set", *server_args,
                        "--resource-group", resource_group, "--server-name", name,
                        "--name", item["parameter"], "--value", item["primary_target"], "--output", "json"], timeout=120)
        if code:
            failures.append({"parameter": item["parameter"], "reason": "Azure CLI could not apply this parameter"})
            break
        applied.append(item["parameter"])
    return {**plan, "dry_run": False, "applied": applied, "failures": failures,
            "changed": bool(applied), "complete": not failures and len(applied) == len(changes)}


def plan_azure_e2e_destroy_sequence(args: dict[str,Any]) -> dict[str,Any]:
    """Build a read-only replica-first destroy order after ownership and topology checks."""
    assessment=cleanup_e2e_azure_staging_servers({
        "subscription":args.get("subscription"),
        "resource_group":args.get("resource_group"),
        "name":args.get("name"),
        "customer":args.get("customer"),
        "replica_resource_group":args.get("replica_resource_group"),
    })
    if not assessment.get("available"):
        return {"available":False,"destruction_performed":False,
                "reason":assessment.get("reason","Azure resource assessment failed")}
    replicas=assessment.get("replicas",[])
    blockers=assessment.get("blockers",[])
    sequence=[]
    if not blockers:
        for replica in replicas:
            sequence.append({"step":len(sequence)+1,"action":"delete_read_replica",
                             "name":replica.get("name"),"resource_group":replica.get("resource_group"),
                             "resource_id":replica.get("resource_id"),
                             "requires_replication_detach":True})
        sequence.append({"step":len(sequence)+1,"action":"delete_primary",
                         "name":assessment.get("primary",{}).get("name"),
                         "resource_group":args.get("resource_group"),
                         "resource_id":assessment.get("primary",{}).get("resource_id"),
                         "requires_replicas_absent":True})
    return {"available":True,"can_destroy":not blockers,"destruction_performed":False,
            "dry_run":bool(args.get("dry_run",True)),"subscription":args.get("subscription"),
            "customer":args.get("customer"),"primary":assessment.get("primary"),
            "replicas":replicas,"sequence":sequence,"blockers":blockers,
            "note":"Read-only plan only. Remove direct read replicas before the primary; this tool never deletes resources."}
