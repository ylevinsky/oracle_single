from __future__ import annotations

import json
import re
import shutil
from typing import Any

from aws_account_tools import _REGION_RE, _resolve_project, _run
from github_cli_tools import get_pull_request_diff


_DB_FILE_RE=re.compile(r"(?i)(?:^|/)(?:db|database|databases|migrations?|schema|terraform|infra)(?:/|$)|\.(?:tf|tfvars|sql|ya?ml|json|toml)$")
_ASSIGN_RE=re.compile(r"^[+-]\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*(?:#.*)?$")
_SCALAR_KEYS={"identifier","instance_class","db_instance_class","allocated_storage","storage_type",
              "multi_az","backup_retention_period","backup_window","maintenance_window",
              "parameter_group_name","db_parameter_group_name","engine_version","storage_encrypted",
              "iops","max_allocated_storage","port","publicly_accessible","performance_insights_enabled",
              "deletion_protection","copy_tags_to_snapshot","availability_zone","region"}
_AWS_FIELD_MAP={"instance_class":"DBInstanceClass","db_instance_class":"DBInstanceClass",
                "allocated_storage":"AllocatedStorage","storage_type":"StorageType","multi_az":"MultiAZ",
                "backup_retention_period":"BackupRetentionPeriod","engine_version":"EngineVersion",
                "storage_encrypted":"StorageEncrypted","iops":"Iops","max_allocated_storage":"MaxAllocatedStorage",
                "port":"Endpoint.Port","publicly_accessible":"PubliclyAccessible",
                "deletion_protection":"DeletionProtection","performance_insights_enabled":"PerformanceInsightsEnabled"}


def _value(raw: str) -> Any:
    text=raw.strip().rstrip(",")
    if text in {"true","false"}:
        return text=="true"
    if re.fullmatch(r"-?\d+",text):
        try: return int(text)
        except ValueError: pass
    if text.startswith('"') and text.endswith('"'):
        try: return json.loads(text)
        except ValueError: return text[1:-1]
    return text[:512]


def _diff_files(diff: str, files: list[str], infrastructure_path: str) -> dict[str,list[str]]:
    selected={item.replace("\\","/").strip("/") for item in files}
    prefix=infrastructure_path.replace("\\","/").strip("/")
    output={}
    current=None
    for line in diff.splitlines():
        if line.startswith("diff --git a/"):
            parts=line.split(" b/",1)
            current=parts[1] if len(parts)==2 else None
            if current:
                norm=current.replace("\\","/")
                allowed=(not selected or norm in selected or any(norm.endswith("/"+p) for p in selected))
                if prefix:
                    allowed=allowed and (norm==prefix or norm.startswith(prefix+"/"))
                if not _DB_FILE_RE.search(norm):
                    allowed=False
                if allowed:
                    output.setdefault(current,[])
            continue
        if current in output and (line.startswith("+") or line.startswith("-")) and not line.startswith(("+++","---")):
            output[current].append(line)
    return output


def _live_row(aws: str, profile: str, region: str, identifier: str) -> dict[str,Any]:
    payload,error=_run(aws,["rds","describe-db-instances","--db-instance-identifier",identifier],profile,region,40)
    if error:
        return {"identifier":identifier,"available":False,"reason":error}
    rows=payload.get("DBInstances")
    if not isinstance(rows,list) or not rows or not isinstance(rows[0],dict):
        return {"identifier":identifier,"available":False,"reason":"AWS returned no matching RDS instance"}
    instance=rows[0]
    fields=("DBInstanceIdentifier","DBInstanceClass","Engine","EngineVersion","AllocatedStorage","StorageType",
            "MultiAZ","BackupRetentionPeriod","PubliclyAccessible","StorageEncrypted","DeletionProtection",
            "PerformanceInsightsEnabled","Iops","MaxAllocatedStorage","Endpoint","DBParameterGroups","PendingModifiedValues")
    return {"identifier":identifier,"available":True,
            "values":{field:instance[field] for field in fields if field in instance}}


def inspect_db_pull_request(args: dict[str,Any]) -> dict[str,Any]:
    keys=args.get("keys") or sorted(_SCALAR_KEYS-{"identifier","region"})
    if not isinstance(keys,list) or len(keys)>100 or any(
            not isinstance(key,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}",key)
            for key in keys):
        raise ValueError("keys must contain at most 100 simple field names")
    keys=list(dict.fromkeys(key.strip() for key in keys))
    file_filters=args.get("files") or []
    if not isinstance(file_filters,list) or len(file_filters)>200 or any(
            not isinstance(path,str) or not path.strip() or len(path)>512 or ".." in path.split("/")
            for path in file_filters):
        raise ValueError("files must contain at most 200 safe repository-relative paths")
    infrastructure_path=str(args.get("infrastructure_path") or "").strip()
    if infrastructure_path and (len(infrastructure_path)>512 or ".." in infrastructure_path.replace("\\","/").split("/")):
        raise ValueError("infrastructure_path must be a safe repository-relative directory")
    diff_result=get_pull_request_diff({"url":args.get("url"),"repo":args.get("repo"),
                                       "pull_number":args.get("pull_number"),"max_chars":200000})
    if not diff_result.get("available"):
        return {"available":False,"reason":diff_result.get("reason") or "Could not read pull request diff"}
    diff=str(diff_result.get("diff") or "")
    parsed_files=_diff_files(diff,file_filters,infrastructure_path)
    changes=[]
    identifiers=set()
    regions=set()
    allowed={key.casefold() for key in keys}
    for filename,lines in parsed_files.items():
        per_key:dict[str,dict[str,list[Any]]]={}
        for line in lines:
            match=_ASSIGN_RE.match(line)
            if not match:
                continue
            key=match.group(1).casefold(); value=_value(match.group(2))
            if key=="identifier" and isinstance(value,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}",value):
                identifiers.add(value)
            if key=="region" and isinstance(value,str) and _REGION_RE.fullmatch(value):
                regions.add(value)
            if key not in allowed:
                continue
            side="before" if line.startswith("-") else "after"
            per_key.setdefault(key,{"before":[],"after":[]})[side].append(value)
        for key,sides in sorted(per_key.items()):
            if sides["before"] or sides["after"]:
                changes.append({"file":filename,"key":key,"before":sides["before"],"after":sides["after"]})
    results={"available":True,"repo":diff_result.get("repo"),"pull_number":diff_result.get("pull_number"),
             "files_considered":len(parsed_files),"database_change_count":len(changes),
             "keys_compared":keys,"changes":changes,"diff_truncated":bool(diff_result.get("truncated"))}
    verify=bool(args.get("verify_aws",True))
    replica=str(args.get("compare_live_dr_replica") or "").strip()
    if not verify and not replica:
        results["aws_check"]={"requested":False,"reason":"verify_aws=false"}
        return results
    project=str(args.get("project_name") or "private-choice-1")
    profile,region,error=_resolve_project(project,str(args.get("profile") or ""))
    requested_region=next(iter(regions),None)
    if error or not profile:
        results["aws_check"]={"requested":True,"available":False,"reason":error or "AWS profile is unavailable"}
        return results
    region=requested_region or region
    if not region or not _REGION_RE.fullmatch(region):
        results["aws_check"]={"requested":True,"available":False,"reason":"No valid AWS Region could be resolved"}
        return results
    aws=shutil.which("aws")
    if not aws:
        results["aws_check"]={"requested":True,"available":False,"region":region,"reason":"AWS CLI was not found"}
        return results
    targets=sorted(identifiers)
    if replica and re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}",replica):
        targets.append(replica)
    targets=list(dict.fromkeys(targets))[:50]
    live=[_live_row(aws,profile,region,identifier) for identifier in targets]
    live_by_id={row["identifier"]:row for row in live if row.get("available")}
    replica_comparison=None
    if replica and replica in live_by_id:
        compared=[]
        for identifier in sorted(identifiers):
            primary=live_by_id.get(identifier)
            if not primary:
                continue
            primary_values=primary.get("values",{})
            replica_values=live_by_id[replica].get("values",{})
            for key in keys:
                aws_key=_AWS_FIELD_MAP.get(key.casefold())
                if aws_key and aws_key in primary_values and aws_key in replica_values:
                    left=primary_values[aws_key]; right=replica_values[aws_key]
                    if left!=right:
                        compared.append({"primary":identifier,"replica":replica,"key":key,
                                         "primary_value":left,"replica_value":right})
        replica_comparison=compared
    results["aws_check"]={"requested":True,"available":True,"project_name":project,
                           "profile":profile,"region":region,"instances":live,
                           "compare_live_dr_replica":replica or None,
                           "replica_differences":replica_comparison,
                           "note":"PR values are extracted from changed HCL-style assignments; live comparisons use only identifiers visible in the diff."}
    return results
