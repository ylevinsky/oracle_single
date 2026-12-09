from __future__ import annotations

import os
import re
import shutil
import time
from typing import Any
from urllib.parse import quote

from aws_account_tools import _identity, _run
from env0_tools import _api_get, _api_write, _env0_auth, _env0_deployment_record


def _instance(aws: str, profile: str, name: str, region: str) -> tuple[dict[str,Any]|None,str|None]:
    data,error=_run(aws,["rds","describe-db-instances","--db-instance-identifier",name],profile,region,45)
    if error: return None,error
    rows=data.get("DBInstances") if isinstance(data.get("DBInstances"),list) else []
    value=next((row for row in rows if isinstance(row,dict) and row.get("DBInstanceIdentifier")==name),None)
    return (value,None) if value else (None,"RDS returned no exact instance match")


def _tags(aws: str, profile: str, resource_arn: str, region: str) -> tuple[dict[str,str]|None,str|None]:
    data,error=_run(aws,["rds","list-tags-for-resource","--resource-name",resource_arn],profile,region,30)
    if error: return None,error
    rows=data.get("TagList") if isinstance(data.get("TagList"),list) else []
    return ({str(item.get("Key") or "").casefold():str(item.get("Value") or "")
             for item in rows if isinstance(item,dict)},None)


def _contains_identifier(change: dict[str,Any], identifier: str) -> bool:
    needle=identifier.casefold()
    return any(needle in str(change.get(field) or "").casefold()
               for field in ("name","path","address","id","cloudId"))


def cleanup_e2e_aws_staging_servers(args: dict[str,Any]) -> dict[str,Any]:
    """Validate an Env0-managed staging RDS pair and optionally request its gated destroy."""
    customer=str(args.get("customer_name") or "").strip()
    primary=str(args.get("primary") or "").strip()
    replica=str(args.get("replica") or "").strip()
    primary_region=str(args.get("primary_region") or "").strip()
    replica_region=str(args.get("replica_region") or "").strip()
    environment_id=str(args.get("environment_id") or "").strip()
    for key,value in (("customer_name",customer),("primary",primary),("replica",replica),
                      ("environment_id",environment_id)):
        if not value or len(value)>256 or any(ord(ch)<32 for ch in value):
            raise ValueError(f"{key} must be a non-empty identifier")
    for key,value in (("primary_region",primary_region),("replica_region",replica_region)):
        if not re.fullmatch(r"[A-Za-z0-9-]{3,64}",value):
            raise ValueError(f"{key} must be a valid AWS region")
    if primary==replica and primary_region==replica_region:
        raise ValueError("primary and replica must identify different RDS instances")
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    try:
        timeout_s=max(0.0,min(7200.0,float(args.get("plan_timeout_s",7200))))
        poll_s=max(0.1,min(60.0,float(args.get("poll_s",15))))
    except (TypeError,ValueError):
        raise ValueError("plan_timeout_s and poll_s must be numeric") from None
    aws=shutil.which("aws")
    if not aws:
        return {"available":False,"dry_run":dry_run,"reason":"AWS CLI was not found"}
    profile=os.environ.get("AWS_PROFILE","").strip() or "default"
    identity,identity_error,login_attempted=_identity(aws,profile,primary_region,False)
    if identity_error:
        return {"available":False,"dry_run":dry_run,"auto_login_attempted":login_attempted,"reason":identity_error}
    primary_data,error=_instance(aws,profile,primary,primary_region)
    if error:
        return {"available":False,"reason":f"Could not inspect primary: {error}"}
    replica_data,error=_instance(aws,profile,replica,replica_region)
    if error:
        return {"available":False,"reason":f"Could not inspect replica: {error}"}
    if primary_region!=replica_region:
        _,replica_identity_error,replica_login=_identity(aws,profile,replica_region,False)
        if replica_identity_error:
            return {"available":False,"reason":f"AWS identity is unavailable in the replica region: {replica_identity_error}",
                    "auto_login_attempted":login_attempted or replica_login}
    primary_state=str(primary_data.get("DBInstanceStatus") or "")
    replica_state=str(replica_data.get("DBInstanceStatus") or "")
    if primary_state!="available" or replica_state!="available":
        return {"available":True,"ready":False,"reason":"Both selected instances must be available before cleanup",
                "primary_status":primary_state,"replica_status":replica_state}
    if not str(primary_data.get("Engine") or "").startswith("postgres") or not str(replica_data.get("Engine") or "").startswith("postgres"):
        return {"available":True,"ready":False,"reason":"Both selected instances must use PostgreSQL"}
    linked=(replica in (primary_data.get("ReadReplicaDBInstanceIdentifiers") or []) or
            str(replica_data.get("ReadReplicaSourceDBInstanceIdentifier") or "")==primary)
    if not linked:
        return {"available":True,"ready":False,"reason":"The selected instances are not an exact RDS primary/read-replica pair"}
    primary_arn=str(primary_data.get("DBInstanceArn") or "")
    replica_arn=str(replica_data.get("DBInstanceArn") or "")
    if not primary_arn or not replica_arn:
        return {"available":False,"reason":"RDS did not return resource ARNs for both instances"}
    def arn_account(arn: str) -> str:
        parts=arn.split(":")
        return parts[4] if len(parts)>5 else ""
    account_match=arn_account(primary_arn)==str(identity) and arn_account(replica_arn)==str(identity)
    if not account_match:
        return {"available":True,"ready":False,"reason":"Both instances must belong to the authenticated AWS account"}
    primary_tags,tag_error=_tags(aws,profile,primary_arn,primary_region)
    if tag_error:
        return {"available":False,"reason":f"Could not read primary tags: {tag_error}"}
    replica_tags,tag_error=_tags(aws,profile,replica_arn,replica_region)
    if tag_error:
        return {"available":False,"reason":f"Could not read replica tags: {tag_error}"}
    def safe_staging_tag(tags: dict[str,str]) -> bool:
        owner=next((value for key,value in tags.items() if key in {"customer","customer_name","customername"}),"")
        environment=next((value for key,value in tags.items() if key in {"environment","env","stage"}),"")
        return owner.casefold()==customer.casefold() and bool(re.search(r"staging|e2e|preprod",environment,re.I))
    if not safe_staging_tag(primary_tags) or not safe_staging_tag(replica_tags):
        return {"available":True,"ready":False,
                "reason":"Both instances must have matching customer tags and staging/E2E environment tags",
                "primary_tags_present":True,"replica_tags_present":True}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"reason":"Set ENV0_API_KEY and ENV0_API_SECRET to validate the Env0 environment"}
    try:
        environment=_api_get(base,"/environments/"+quote(environment_id,safe=""),{},auth)
        if isinstance(environment,dict) and isinstance(environment.get("environment"),dict): environment=environment["environment"]
        if not isinstance(environment,dict) or str(environment.get("id") or environment.get("environmentId") or "")!=environment_id:
            return {"available":False,"reason":"Env0 returned no exact environment match"}
        latest_id=str(environment.get("latestDeploymentLogId") or "")
        if not latest_id:
            return {"available":True,"ready":False,"reason":"Env0 environment has no latest deployment log"}
        latest=_env0_deployment_record(base,auth,latest_id)
        expected_revision=str(args.get("protection_revision") or "").strip()
        actual_revision=str(latest.get("revision") or latest.get("revisionId") or "")
        plan=latest.get("plan") if isinstance(latest.get("plan"),dict) else {}
        changes=plan.get("resourceChanges") if isinstance(plan.get("resourceChanges"),list) else []
        primary_in_plan=any(_contains_identifier(change,primary) for change in changes if isinstance(change,dict))
        replica_in_plan=any(_contains_identifier(change,replica) for change in changes if isinstance(change,dict))
        gates=[{"name":"aws_account_match","passed":account_match,"account_id":identity},
               {"name":"environment_active","passed":str(environment.get("status") or "").upper() in {"ACTIVE","DRIFTED"},
                "status":environment.get("status")},
               {"name":"primary_in_env0_plan","passed":primary_in_plan},
               {"name":"replica_in_env0_plan","passed":replica_in_plan}]
        if expected_revision:
            gates.append({"name":"protection_revision_match","passed":actual_revision==expected_revision,
                          "revision":actual_revision or None})
        ready=all(item["passed"] for item in gates)
        result={"available":True,"ready":ready,"dry_run":dry_run,"applied":False,
                "customer_name":customer,"environment_id":environment_id,
                "primary":{"name":primary,"region":primary_region,"status":primary_state},
                "replica":{"name":replica,"region":replica_region,"status":replica_state},
                "env0_deployment_id":latest_id,"gates":gates,
                "cleanup_order":["replica","primary"],
                "note":"No AWS resource is deleted in dry-run mode; a confirmed request uses the Env0 destroy API."}
        if dry_run:
            return result
        if not confirm:
            result["reason"]="Set confirm=true as well as dry_run=false to request destruction"
            return result
        if not ready:
            result["reason"]="Mandatory cleanup gates failed; no destroy request was sent"
            return result
        initiated=_api_write(base,"POST","/environments/"+quote(environment_id,safe="")+"/destroy",auth)
        destroy_id=str(initiated.get("id") or initiated.get("deploymentId") or "") if isinstance(initiated,dict) else ""
        if not destroy_id:
            return {**result,"available":False,"reason":"Env0 destroy endpoint returned no deployment ID"}
        deadline=time.monotonic()+timeout_s
        terminal={"SUCCESS","FAILURE","TIMEOUT","CANCELLED","INTERNAL_FAILURE","ABORTED"}
        status="QUEUED"
        while time.monotonic()<deadline:
            deployment=_env0_deployment_record(base,auth,destroy_id)
            status=str(deployment.get("status") or "UNKNOWN").upper().replace(" ","_")
            if status in terminal: break
            time.sleep(min(poll_s,max(0.0,deadline-time.monotonic())))
        finished=status in terminal
        result.update({"applied":True,"destroy_deployment_id":destroy_id,"destroy_status":status,
                       "finished":finished,"timed_out":not finished})
        return result
    except RuntimeError as exc:
        return {"available":False,"environment_id":environment_id,"reason":str(exc)}


def run_aws_staging_e2e_cleanup(args: dict[str,Any]) -> dict[str,Any]:
    """Resolve a customer cleanup target from an explicit map, then use the gated cleanup implementation."""
    import json

    customer=str(args.get("customer_name") or "").strip()
    if not customer or len(customer)>256 or any(ord(ch)<32 for ch in customer):
        raise ValueError("customer_name must be a non-empty identifier")
    try:
        targets=json.loads(os.environ.get("POSTGRES_COMMON_AWS_STAGING_E2E_TARGETS","{}"))
    except ValueError:
        raise ValueError("POSTGRES_COMMON_AWS_STAGING_E2E_TARGETS must be valid JSON") from None
    if not isinstance(targets,dict) or len(targets)>100:
        raise ValueError("POSTGRES_COMMON_AWS_STAGING_E2E_TARGETS must be an object with at most 100 customers")
    target=next((value for name,value in targets.items() if str(name).casefold()==customer.casefold()),None)
    if not isinstance(target,dict):
        return {"available":False,"ready":False,
                "reason":"Map customer_name to primary, replica, regions, and environment_id in POSTGRES_COMMON_AWS_STAGING_E2E_TARGETS"}
    for field in ("primary","replica","primary_region","replica_region","environment_id"):
        value=target.get(field)
        if not isinstance(value,str) or not value.strip():
            raise ValueError(f"Configured customer target is missing {field}")
    return cleanup_e2e_aws_staging_servers({"customer_name":customer,
        "primary":target["primary"],"replica":target["replica"],
        "primary_region":target["primary_region"],"replica_region":target["replica_region"],
        "environment_id":target["environment_id"],
        "protection_revision":args.get("protection_revision"),
        "dry_run":bool(args.get("dry_run",True)),"confirm":bool(args.get("confirm",False))})
