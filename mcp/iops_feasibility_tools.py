from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from aws_account_tools import _configured_region, _project_config
from gcp_support_tools import _access_token


def _command(executable: str, args: list[str]) -> list[str]:
    if os.name=="nt" and executable.casefold().endswith((".cmd",".bat")):
        return [os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",subprocess.list2cmdline([executable,*args])]
    return [executable,*args]


def _run_json(executable: str, args: list[str], timeout: int=60) -> tuple[dict[str,Any]|None,str|None]:
    try:
        result=subprocess.run(_command(executable,args),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,timeout=timeout,shell=False,check=False)
    except subprocess.TimeoutExpired:
        return None,"Cloud provider command timed out"
    except OSError as exc:
        return None,f"Cloud provider command failed ({type(exc).__name__})"
    if result.returncode:
        return None,"Cloud provider command failed; diagnostics suppressed"
    if len(result.stdout)>1_000_000:
        return None,"Cloud provider response exceeded the 1 MB limit"
    try:
        value=json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError,ValueError):
        return None,"Cloud provider returned invalid JSON"
    return (value,None) if isinstance(value,dict) else (None,"Cloud provider returned an unexpected response")


def _gcp_instance(project: str, instance: str) -> tuple[dict[str,Any]|None,str|None]:
    token,error=_access_token()
    if error:
        return None,error
    url=("https://sqladmin.googleapis.com/sql/v1beta4/projects/"+quote(project,safe="")+
         "/instances/"+quote(instance,safe=""))
    request=Request(url,headers={"Authorization":"Bearer "+str(token),"Accept":"application/json"})
    try:
        with urlopen(request,timeout=30) as response:
            raw=response.read(1_000_001)
    except HTTPError as exc:
        return None,f"Cloud SQL Admin API request failed (HTTP {exc.code})"
    except (URLError,TimeoutError,OSError) as exc:
        return None,f"Cloud SQL Admin API request failed ({type(exc).__name__})"
    if len(raw)>1_000_000:
        return None,"Cloud SQL Admin API response exceeded the 1 MB limit"
    try:
        value=json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):
        return None,"Cloud SQL Admin API returned invalid JSON"
    return (value,None) if isinstance(value,dict) else (None,"Cloud SQL Admin API returned an unexpected response")


def check_iops_feasibility(args: dict[str,Any]) -> dict[str,Any]:
    """Read provider configuration and report IOPS scaling support and cost limits."""
    instance=str(args.get("instance_name") or "").strip()
    cloud=str(args.get("cloud") or "").casefold()
    if not instance or len(instance)>256 or any(ord(ch)<32 for ch in instance):
        raise ValueError("instance_name must be a non-empty resource name")
    if cloud not in {"aws","azure","gcp"}:
        raise ValueError("cloud must be aws, azure, or gcp")
    region=str(args.get("region") or "").strip()
    project=str(args.get("project") or "").strip()
    result:dict[str,Any]={"available":False,"cloud":cloud,"instance_name":instance,
                          "feasibility":"unknown","current_iops":None,"cost_estimate":None}
    try:
        if cloud=="aws":
            aws=shutil.which("aws")
            if not aws:
                result["reason"]="AWS CLI was not found"
                return result
            profile="default"
            if project:
                if project not in {f"private-choice-{i}" for i in range(1,5)}:
                    raise ValueError("For AWS, project must be one of the configured private-choice aliases")
                profile=_project_config(project).get("profile","")
                region=region or _project_config(project).get("region","")
                if not profile:
                    result["reason"]="Map the AWS project alias to a profile in POSTGRES_COMMON_AWS_PROJECTS_JSON"
                    return result
            region=region or _configured_region(profile) or ""
            if not region:
                result["reason"]="Provide region or configure it in the selected AWS CLI profile"
                return result
            command=[aws,"rds","describe-db-instances","--db-instance-identifier",instance,
                     "--region",region,"--output","json","--no-cli-pager"]
            if profile!="default": command.extend(["--profile",profile])
            data,error=_run_json(command[0],command[1:])
            if error:
                result["reason"]=error
                return result
            rows=data.get("DBInstances") if isinstance(data.get("DBInstances"),list) else []
            db=next((row for row in rows if isinstance(row,dict) and row.get("DBInstanceIdentifier")==instance),None)
            if not db:
                result["reason"]="AWS RDS returned no matching DB instance"
                return result
            storage_type=str(db.get("StorageType") or "unknown")
            iops=db.get("Iops")
            pending=db.get("PendingModifiedValues") if isinstance(db.get("PendingModifiedValues"),dict) else {}
            engine=str(db.get("Engine") or "")
            operational=db.get("DBInstanceStatus")=="available" and not db.get("StorageOptimization")
            supported=engine.startswith("postgres") and storage_type in {"gp3","io1","io2"}
            result.update({"available":True,"region":region,"engine":engine,"status":db.get("DBInstanceStatus"),
                           "storage_type":storage_type,"allocated_storage_gib":db.get("AllocatedStorage"),
                           "current_iops":iops,"storage_throughput_mib_s":db.get("StorageThroughput"),
                           "pending_modifications":sorted(str(k) for k in pending),
                           "feasibility":"supported_online_storage_operation" if supported and operational else
                                         "wait_for_instance_or_storage_operation" if supported else "unsupported_storage_type_or_engine",
                           "change_requires_downtime":False if supported else None})
        elif cloud=="azure":
            executable=shutil.which("az")
            if not executable:
                result["reason"]="Azure CLI was not found"
                return result
            subscription=str(args.get("subscription") or "").strip()
            resource_group=str(args.get("resource_group") or "").strip()
            if not subscription or not resource_group:
                result["reason"]="Azure flexible server lookup requires subscription and resource_group"
                return result
            if any(value.startswith("-") or any(ord(ch)<32 for ch in value) for value in (subscription,resource_group,instance)):
                raise ValueError("Azure selectors cannot start with '-' or contain control characters")
            data,error=_run_json(executable,["postgres","flexible-server","show","--name",instance,
                "--resource-group",resource_group,"--subscription",subscription,"--output","json"])
            if error:
                result["reason"]=error
                return result
            storage=data.get("storage") if isinstance(data.get("storage"),dict) else {}
            sku=data.get("sku") if isinstance(data.get("sku"),dict) else {}
            iops=storage.get("iops")
            storage_type=storage.get("type") or storage.get("storageType")
            result.update({"available":True,"region":data.get("location"),"status":data.get("state"),
                           "sku":sku.get("name"),"storage_type":storage_type,
                           "storage_size_gib":storage.get("storageSizeGb"),"current_iops":iops,
                           "performance_tier":storage.get("tier") or storage.get("performanceTier"),
                           "feasibility":"supported_with_storage_tier_or_iops_change" if iops or storage.get("tier") else "insufficient_storage_metadata",
                           "change_requires_downtime":"provider operation dependent"})
        else:
            if not project:
                result["reason"]="Provide project for Cloud SQL Admin API lookup"
                return result
            if not re.fullmatch(r"[A-Za-z0-9:._-]{1,128}",project):
                raise ValueError("project contains unsupported characters")
            data,error=_gcp_instance(project,instance)
            if error:
                result["reason"]=error
                return result
            settings=data.get("settings") if isinstance(data.get("settings"),dict) else {}
            disk_type=str(settings.get("dataDiskType") or "PD_SSD")
            iops=settings.get("dataDiskProvisionedIops")
            hyperdisk=disk_type=="HYPERDISK_BALANCED"
            result.update({"available":True,"project":project,"region":data.get("region"),
                           "status":data.get("state"),"database_version":data.get("databaseVersion"),
                           "storage_type":disk_type,"storage_size_gib":settings.get("dataDiskSizeGb"),
                           "current_iops":int(iops) if str(iops or "").isdigit() else None,
                           "feasibility":"provisioned_iops_supported_for_hyperdisk_balanced" if hyperdisk else
                                         "iops_not_independently_configurable_for_current_disk_type",
                           "change_requires_downtime":None if hyperdisk else "disk-type or size changes may require separate planning"})
        result["cost_estimate"]={"monthly_delta":None,"currency":None,
                                  "reason":"The contract provides no target IOPS value; an incremental cost cannot be calculated without a requested change."}
        result["note"]="Read-only feasibility assessment. No provider configuration was changed. Provider pricing and maintenance windows should be checked for a specific target change."
        return result
    except RuntimeError as exc:
        result["reason"]=str(exc)
        return result
