from __future__ import annotations

import json
import re
import shutil
from typing import Any

from aws_account_tools import _identity, _resolve_project, _run


def _key_token(value: Any) -> str:
    text=str(value or "").strip()
    return text.rsplit("/",1)[-1].rsplit(":",1)[-1].casefold()


def _policy_principals(policy_text: Any) -> list[str]:
    try:
        policy=json.loads(policy_text) if isinstance(policy_text,str) else policy_text
    except (ValueError,TypeError):
        return []
    statements=policy.get("Statement",[]) if isinstance(policy,dict) else []
    if isinstance(statements,dict): statements=[statements]
    principals=[]
    for statement in statements if isinstance(statements,list) else []:
        principal=statement.get("Principal") if isinstance(statement,dict) else None
        values=principal.get("AWS") if isinstance(principal,dict) else None
        values=values if isinstance(values,list) else [values]
        principals.extend(str(value) for value in values if isinstance(value,str))
    return sorted(set(principals))


def check_kms_key_usage(args: dict[str,Any]) -> dict[str,Any]:
    """Read an AWS KMS key's policies, grants, and bounded resource references."""
    project=str(args.get("project_name") or "").strip()
    region=str(args.get("region") or "").strip()
    key=str(args.get("key") or "").strip()
    role_names=args.get("role_names") or []
    if project not in {f"private-choice-{index}" for index in range(1,5)}:
        raise ValueError("project_name must be one of the configured project aliases")
    if not region or len(region)>64 or not re.fullmatch(r"[A-Za-z0-9-]+",region):
        raise ValueError("region must be a valid AWS region name")
    if not key or len(key)>2048 or any(ord(ch)<32 for ch in key):
        raise ValueError("key must be a non-empty KMS key ID, ARN, or alias")
    if not isinstance(role_names,list) or len(role_names)>10:
        raise ValueError("role_names must contain at most 10 role names")
    normalized_roles=[]
    for value in role_names:
        name=str(value).strip()
        if not name or len(name)>128 or not re.fullmatch(r"[A-Za-z0-9+=,.@_-]+",name):
            raise ValueError("role_names contains an invalid IAM role name")
        normalized_roles.append(name)
    aws=shutil.which("aws")
    if not aws:
        return {"available":False,"region":region,"reason":"AWS CLI was not found"}
    profile,resolved_region,reason=_resolve_project(project,region)
    if reason or not profile or not resolved_region:
        return {"available":False,"region":region,"reason":reason or "AWS project profile is unavailable"}
    _,identity_error,login_attempted=_identity(aws,profile,resolved_region,bool(args.get("auto_login",True)))
    if identity_error:
        return {"available":False,"region":resolved_region,"auto_login_attempted":login_attempted,
                "reason":identity_error}

    def run(arguments: list[str]) -> tuple[dict[str,Any]|None,str|None]:
        return _run(aws,arguments,profile,resolved_region,60)

    described,error=run(["kms","describe-key","--key-id",key])
    if error:
        return {"available":False,"region":resolved_region,"auto_login_attempted":login_attempted,"reason":error}
    metadata=described.get("KeyMetadata") if isinstance(described,dict) else None
    if not isinstance(metadata,dict):
        return {"available":False,"region":resolved_region,"reason":"KMS returned no key metadata"}
    key_arn=str(metadata.get("Arn") or "")
    key_id=str(metadata.get("KeyId") or key)
    aliases_data,_=run(["kms","list-aliases","--key-id",key_id,"--max-items","100"])
    aliases=[]
    if isinstance(aliases_data,dict):
        aliases=sorted({str(item.get("AliasName")) for item in aliases_data.get("Aliases",[])
                        if isinstance(item,dict) and item.get("AliasName")})
    policy_data,policy_error=run(["kms","get-key-policy","--key-id",key_id,"--policy-name","default"])
    grants_data,grants_error=run(["kms","list-grants","--key-id",key_id,"--max-items","1000"])
    policy_roles=_policy_principals(policy_data.get("Policy")) if isinstance(policy_data,dict) else []
    grants=grants_data.get("Grants",[]) if isinstance(grants_data,dict) else []
    grant_records=[]
    grant_principals=[]
    for grant in grants if isinstance(grants,list) else []:
        if not isinstance(grant,dict): continue
        principal=str(grant.get("GranteePrincipal") or grant.get("GranteeServicePrincipal") or "")
        if principal: grant_principals.append(principal)
        grant_records.append({"grantee":principal or None,
                              "operations":grant.get("Operations") if isinstance(grant.get("Operations"),list) else [],
                              "retiring_principal":grant.get("RetiringPrincipal")})
    all_principals=sorted(set(policy_roles+grant_principals))
    role_principals=[principal for principal in all_principals if ":role/" in principal]
    if normalized_roles:
        wanted=set(normalized_roles)
        role_principals=[principal for principal in role_principals
                         if principal.rsplit("/",1)[-1] in wanted]

    target_token=_key_token(key_id)
    resources=[]
    resource_errors=[]
    for operation,result_key,kind in ((["rds","describe-db-instances","--max-items","1000"],"DBInstances","rds_instance"),
                                      (["rds","describe-db-clusters","--max-items","1000"],"DBClusters","rds_cluster")):
        data,error=run(operation)
        if error:
            resource_errors.append({"kind":kind,"reason":error})
            continue
        for item in data.get(result_key,[]) if isinstance(data,dict) and isinstance(data.get(result_key),list) else []:
            if not isinstance(item,dict) or _key_token(item.get("KmsKeyId"))!=target_token: continue
            resources.append({"kind":kind,"name":item.get("DBInstanceIdentifier") or item.get("DBClusterIdentifier"),
                              "status":item.get("DBInstanceStatus") or item.get("Status"),
                              "encrypted":item.get("StorageEncrypted",True)})
    if bool(args.get("include_ebs",False)):
        data,error=run(["ec2","describe-volumes","--max-items","1000"])
        if error:
            resource_errors.append({"kind":"ebs_volume","reason":error})
        else:
            for volume in data.get("Volumes",[]) if isinstance(data,dict) and isinstance(data.get("Volumes"),list) else []:
                if isinstance(volume,dict) and _key_token(volume.get("KmsKeyId"))==target_token:
                    resources.append({"kind":"ebs_volume","id":volume.get("VolumeId"),
                                      "state":volume.get("State"),"encrypted":volume.get("Encrypted")})
    result={"available":True,"project_name":project,"region":resolved_region,
            "key":{"id":key_id,"arn":key_arn or None,"aliases":aliases,
                   "state":metadata.get("KeyState"),"enabled":metadata.get("Enabled"),
                   "key_usage":metadata.get("KeyUsage"),"key_manager":metadata.get("KeyManager")},
            "resources":resources[:2000],"resource_count":len(resources),
            "roles":role_principals[:200],"role_count":len(role_principals),
            "grants":grant_records[:500],"grant_count":len(grant_records),
            "policy_available":not bool(policy_error),"grants_available":not bool(grants_error),
            "resource_errors":resource_errors[:20],"auto_login_attempted":login_attempted,
            "note":"Policy principals and grants show authorization paths; RDS and optional EBS lookups show regional resource references. Service principals can represent multiple underlying resources."}
    return result
