from __future__ import annotations

import base64
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


_ACTIVE_DEPLOYMENT_STATUSES={"QUEUED","PENDING","IN_PROGRESS","RUNNING","WAITING_FOR_APPROVAL",
                             "WAITING_FOR_USER","CANCELING","CANCELLING","INITIALIZING"}
_TERMINAL_ENV_STATUSES={"INACTIVE","FAILED","TIMEOUT","ABORTED","NEVER_DEPLOYED"}


def _api_get(base: str, path: str, query: dict[str, str], auth: str) -> Any:
    url=base.rstrip("/")+path
    if query:
        url+="?"+urlencode(query)
    request=Request(url,headers={"Authorization":"Basic "+auth,"Accept":"application/json",
                                 "User-Agent":"postgres-common-mcp/1.0"})
    try:
        with urlopen(request,timeout=15) as response:
            raw=response.read(2_000_001)
    except HTTPError as exc:
        if exc.code==401 or exc.code==403:
            raise RuntimeError(f"Env0 API authorization failed (HTTP {exc.code})") from None
        raise RuntimeError(f"Env0 API request failed (HTTP {exc.code})") from None
    except (URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Env0 API request failed ({type(exc).__name__})") from None
    if len(raw)>2_000_000:
        raise RuntimeError("Env0 API response exceeded the 2 MB limit")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):
        raise RuntimeError("Env0 API returned invalid JSON") from None


def _rows(value: Any, key: str) -> list[dict[str,Any]]:
    if isinstance(value,list):
        rows=value
    elif isinstance(value,dict) and isinstance(value.get(key),list):
        rows=value[key]
    else:
        raise RuntimeError(f"Env0 API returned an unexpected {key} collection")
    return [row for row in rows if isinstance(row,dict)]


def _api_write(base: str, method: str, path: str, auth: str) -> Any:
    request=Request(base.rstrip("/")+path,data=b"{}",method=method,
                    headers={"Authorization":"Basic "+auth,"Accept":"application/json",
                             "Content-Type":"application/json","User-Agent":"postgres-common-mcp/1.0"})
    try:
        with urlopen(request,timeout=20) as response:
            raw=response.read(2_000_001)
    except HTTPError as exc:
        if exc.code in {401,403}:
            raise RuntimeError(f"Env0 API authorization failed (HTTP {exc.code})") from None
        raise RuntimeError(f"Env0 API request failed (HTTP {exc.code})") from None
    except (URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Env0 API request failed ({type(exc).__name__})") from None
    if len(raw)>2_000_000:
        raise RuntimeError("Env0 API response exceeded the 2 MB limit")
    try:
        return json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeError,ValueError):
        raise RuntimeError("Env0 API returned invalid JSON") from None


def env0_my_running_deployments(args: dict[str,Any]) -> dict[str,Any]:
    """List bounded unfinished deployments associated with the configured Env0 user."""
    api_key=os.environ.get("ENV0_API_KEY","").strip()
    api_secret=os.environ.get("ENV0_API_SECRET","").strip()
    if not api_key or not api_secret:
        return {"available":False,"deployments":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    base=os.environ.get("ENV0_API_ENDPOINT","https://api.env0.com").strip().rstrip("/")
    parsed=urlsplit(base)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("ENV0_API_ENDPOINT must be an HTTPS origin or base path without credentials or query")
    if len(base)>512:
        raise ValueError("ENV0_API_ENDPOINT is too long")
    organization=str(args.get("organization_id") or os.environ.get("ENV0_ORGANIZATION_ID","")).strip()
    user_id=str(args.get("user_id") or "").strip()
    email=str(args.get("email") or "").strip().casefold()
    pr_author=str(args.get("pr_author") or "").strip().casefold()
    if any(len(value)>256 or any(ord(ch)<32 for ch in value) for value in (organization,user_id,email,pr_author)):
        raise ValueError("identity and organization filters must be at most 256 printable characters")
    project_ids=args.get("project_ids") or []
    environment_ids=args.get("environment_ids") or []
    for name,values in (("project_ids",project_ids),("environment_ids",environment_ids)):
        if not isinstance(values,list) or len(values)>200 or any(
                not isinstance(value,str) or not value.strip() or len(value)>256
                or any(ord(ch)<32 for ch in value) for value in values):
            raise ValueError(f"{name} must contain at most 200 non-empty IDs")
    statuses=args.get("statuses") or []
    if not isinstance(statuses,list) or len(statuses)>20 or any(
            not isinstance(status,str) or not re.fullmatch(r"[A-Za-z_ -]{1,64}",status)
            for status in statuses):
        raise ValueError("statuses must contain at most 20 status names")
    max_envs=max(1,min(int(args.get("max_envs",200)),200))
    max_per_env=max(1,min(int(args.get("max_per_env",10)),100))
    include_pr_plans=bool(args.get("include_pr_plans",True))
    if not organization and not environment_ids:
        return {"available":False,"deployments":[],
                "reason":"Set organization_id or provide environment_ids"}

    auth=base64.b64encode(f"{api_key}:{api_secret}".encode("utf-8")).decode("ascii")
    envs=[]
    try:
        if environment_ids:
            for env_id in environment_ids[:max_envs]:
                envs.append({"id":env_id})
        else:
            offset=0
            while len(envs)<max_envs:
                query={"limit":str(min(100,max_envs-len(envs))),"offset":str(offset),"onlyMy":"true"}
                if organization:
                    query["organizationId"]=organization
                page=_rows(_api_get(base,"/environments",query,auth),"environments")
                envs.extend(page)
                if len(page)<min(100,max_envs-(len(envs)-len(page))):
                    break
                offset+=len(page)
                if not page:
                    break
        if project_ids:
            allowed=set(project_ids)
            envs=[env for env in envs if env.get("projectId") in allowed]
        if organization:
            envs=[env for env in envs if not env.get("organizationId") or env.get("organizationId")==organization]
        deployments=[]
        active_statuses={status.upper().replace(" ","_") for status in statuses} if statuses else _ACTIVE_DEPLOYMENT_STATUSES
        for env in envs[:max_envs]:
            env_id=str(env.get("id") or "").strip()
            if not env_id or len(env_id)>256 or any(ord(ch)<33 for ch in env_id):
                continue
            query={"limit":str(max_per_env),"offset":"0"}
            if user_id:
                query["deployerUserIds"]=user_id
            if statuses:
                query["statuses"]=",".join(statuses)
            if not include_pr_plans:
                query["deploymentTypes"]="deploy"
            rows=_rows(_api_get(base,"/environments/"+quote(env_id,safe="")+"/deployments",query,auth),"deployments")
            env_status=str(env.get("status") or "").upper()
            if env_status in _TERMINAL_ENV_STATUSES:
                continue
            for row in rows:
                status=str(row.get("status") or row.get("deploymentStatus") or "").upper().replace(" ","_")
                if status not in active_statuses:
                    continue
                kind=str(row.get("type") or row.get("deploymentType") or "").casefold()
                if kind in {"prplan","pr_plan"} and not include_pr_plans:
                    continue
                starter=str(row.get("startedBy") or row.get("deployerUserId") or "")
                starter_email=str(row.get("deployerEmail") or row.get("startedByEmail") or "").casefold()
                if user_id and starter and starter!=user_id:
                    continue
                if email and starter_email and starter_email!=email:
                    continue
                if pr_author:
                    candidate=str(row.get("prAuthor") or row.get("pullRequestAuthor") or "").casefold()
                    if kind not in {"prplan","pr_plan"} or candidate!=pr_author:
                        continue
                deployments.append({key:value for key,value in {
                    "deployment_id":row.get("id") or row.get("deploymentLogId"),
                    "environment_id":env_id,
                    "environment_name":row.get("environmentName") or env.get("name"),
                    "project_id":row.get("projectId") or env.get("projectId"),
                    "status":row.get("status") or row.get("deploymentStatus"),
                    "type":row.get("type") or row.get("deploymentType"),
                    "started_by":row.get("startedBy") or row.get("deployerUserId"),
                    "deployer_email":row.get("deployerEmail") or row.get("startedByEmail"),
                    "pr_author":row.get("prAuthor") or row.get("pullRequestAuthor"),
                    "started_at":row.get("startedAt") or row.get("createdAt"),
                    "url":row.get("url")}.items() if value is not None})
                if len(deployments)>=max_envs*max_per_env:
                    break
            if len(deployments)>=max_envs*max_per_env:
                break
    except RuntimeError as exc:
        return {"available":False,"deployments":[],"reason":str(exc)}
    deployments.sort(key=lambda row:str(row.get("started_at") or ""),reverse=True)
    return {"available":True,"organization_id":organization or None,"environment_count":len(envs),
            "deployment_count":len(deployments),"deployments":deployments,
            "truncated":len(envs)>=max_envs or len(deployments)>=max_envs*max_per_env}


def get_env0_deployment_actor(args: dict[str,Any]) -> dict[str,Any]:
    """Return the initiator on an Env0 deployment, consulting audit events if requested."""
    deployment_id=str(args.get("deployment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (
                parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not deployment_id:
            match=re.search(r"(?:^|/)deployments/([A-Za-z0-9_-]{8,128})(?:/|$)",parsed.path)
            if not match:
                match=re.search(r"/([A-Za-z0-9_-]{8,128})/?$",parsed.path)
            if match:
                deployment_id=match.group(1)
    if not deployment_id or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}",deployment_id):
        raise ValueError("provide deployment_id or a URL containing a deployment ID")
    organization=str(args.get("organization_id") or os.environ.get("ENV0_ORGANIZATION_ID","")).strip()
    if len(organization)>256 or any(ord(ch)<32 for ch in organization):
        raise ValueError("organization_id must be at most 256 printable characters")
    api_key=os.environ.get("ENV0_API_KEY","").strip()
    api_secret=os.environ.get("ENV0_API_SECRET","").strip()
    if not api_key or not api_secret:
        return {"available":False,"deployment_id":deployment_id,
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    base=os.environ.get("ENV0_API_ENDPOINT","https://api.env0.com").strip().rstrip("/")
    parsed_base=urlsplit(base)
    if parsed_base.scheme!="https" or not parsed_base.hostname or parsed_base.username or parsed_base.password or parsed_base.query or parsed_base.fragment:
        raise ValueError("ENV0_API_ENDPOINT must be an HTTPS origin or base path without credentials or query")
    auth=base64.b64encode(f"{api_key}:{api_secret}".encode("utf-8")).decode("ascii")
    try:
        deployment=_api_get(base,"/environments/deployments/"+quote(deployment_id,safe=""),{},auth)
    except RuntimeError as exc:
        return {"available":False,"deployment_id":deployment_id,"reason":str(exc)}
    if isinstance(deployment,dict) and isinstance(deployment.get("deployment"),dict):
        deployment=deployment["deployment"]
    if not isinstance(deployment,dict):
        return {"available":False,"deployment_id":deployment_id,"reason":"Env0 returned an unexpected deployment record"}
    actor_obj=deployment.get("startedByUser")
    if not isinstance(actor_obj,dict):
        actor_obj={}
    actor={key:value for key,value in {
        "user_id":actor_obj.get("user_id") or deployment.get("deployerUserId") or deployment.get("startedBy"),
        "email":actor_obj.get("email") or deployment.get("deployerEmail"),
        "name":actor_obj.get("name") or deployment.get("deployerName")}.items()
        if isinstance(value,str) and value.strip()}
    result={"available":True,"deployment_id":deployment_id,
            "actor":actor or None,"actor_source":"deployment" if actor else None,
            "status":deployment.get("status"),"type":deployment.get("type"),
            "environment_id":deployment.get("environmentId"),
            "environment_name":deployment.get("environmentName"),
            "project_id":deployment.get("projectId"),"organization_id":deployment.get("organizationId")}
    if not args.get("include_audit",False) or actor:
        return result
    organization=organization or str(deployment.get("organizationId") or "")
    if not organization:
        result["audit_reason"]="Set organization_id to search Env0 audit events"
        return result
    query={"organizationId":organization,"limit":"1000"}
    created=str(deployment.get("createdAt") or deployment.get("queuedAt") or "")
    finished=str(deployment.get("updatedAt") or deployment.get("finishedAt") or "")
    if created and finished:
        query.update({"from":created,"to":finished})
    try:
        audit=_api_get(base,"/audit/events",query,auth)
        events=_rows(audit,"events")
        for event in events:
            payload=event.get("payload")
            if deployment_id not in json.dumps(payload,ensure_ascii=False,default=str):
                continue
            action=str(event.get("actionName") or "").casefold()
            if "deploy" not in action:
                continue
            event_actor=event.get("actor")
            if isinstance(event_actor,dict):
                found={key:value for key,value in {
                    "user_id":event_actor.get("user_id") or event.get("actorId"),
                    "email":event_actor.get("email"),"name":event_actor.get("name")}.items()
                    if isinstance(value,str) and value.strip()}
                if found:
                    result.update({"actor":found,"actor_source":"audit_event",
                                   "audit_action":event.get("actionName"),"audit_timestamp":event.get("timestamp")})
                    break
        result["audit_checked"]=True
        if not result.get("actor"):
            result["audit_reason"]="No matching deployment actor was found in the returned audit events"
    except RuntimeError as exc:
        result["audit_checked"]=False
        result["audit_reason"]=str(exc)
    return result


def list_env0_environment_deployments(args: dict[str,Any]) -> dict[str,Any]:
    """List bounded Env0 deployments filtered by environment, project, status, actor, or date."""
    environment_id=str(args.get("environment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    project_id=str(args.get("project_id") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (
                parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{8,128})(?:/|$)",parsed.path)
            if not match:
                match=re.search(r"/([A-Za-z0-9_-]{8,128})/?$",parsed.path)
            if match:
                environment_id=match.group(1)
    for name,value in (("environment_id",environment_id),("project_id",project_id)):
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",value):
            raise ValueError(f"{name} contains unsupported characters")
    limit=max(1,min(int(args.get("limit",20)),100))
    statuses=args.get("statuses") or []
    if not isinstance(statuses,list) or len(statuses)>30 or any(
            not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_ -]{1,64}",value)
            for value in statuses):
        raise ValueError("statuses must contain at most 30 simple status names")
    deployer=str(args.get("deployer") or "").strip().casefold()
    if len(deployer)>256 or any(ord(ch)<32 for ch in deployer):
        raise ValueError("deployer must be at most 256 printable characters")

    def parse_date(name: str) -> datetime | None:
        raw=str(args.get(name) or "").strip()
        if not raw:
            return None
        try:
            parsed=datetime.fromisoformat(raw.replace("Z","+00:00"))
        except ValueError:
            raise ValueError(f"{name} must be an ISO 8601 timestamp") from None
        if parsed.tzinfo is None:
            parsed=parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    created_after=parse_date("created_after")
    created_before=parse_date("created_before")
    if created_after and created_before and created_after>created_before:
        raise ValueError("created_after must not be later than created_before")
    api_key=os.environ.get("ENV0_API_KEY","").strip()
    api_secret=os.environ.get("ENV0_API_SECRET","").strip()
    if not api_key or not api_secret:
        return {"available":False,"deployments":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    base=os.environ.get("ENV0_API_ENDPOINT","https://api.env0.com").strip().rstrip("/")
    parsed_base=urlsplit(base)
    if parsed_base.scheme!="https" or not parsed_base.hostname or parsed_base.username or parsed_base.password or parsed_base.query or parsed_base.fragment:
        raise ValueError("ENV0_API_ENDPOINT must be an HTTPS origin or base path without credentials or query")
    auth=base64.b64encode(f"{api_key}:{api_secret}".encode("utf-8")).decode("ascii")
    organization=os.environ.get("ENV0_ORGANIZATION_ID","").strip()
    environments: list[dict[str,Any]]=[]
    try:
        if environment_id:
            environments=[{"id":environment_id,"projectId":project_id or None}]
        else:
            offset=0
            while len(environments)<200:
                query={"limit":str(min(100,200-len(environments))),"offset":str(offset)}
                if organization:
                    query["organizationId"]=organization
                page=_rows(_api_get(base,"/environments",query,auth),"environments")
                environments.extend(page)
                if not page:
                    break
                offset+=len(page)
                if len(page)<min(100,200-(len(environments)-len(page))):
                    break
            if project_id:
                environments=[row for row in environments if str(row.get("projectId") or "")==project_id]
        deployments=[]
        scanned=0
        allowed_statuses={value.upper().replace(" ","_") for value in statuses}
        for env in environments:
            env_id=str(env.get("id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",env_id):
                continue
            query={"limit":"100","offset":"0"}
            rows=_rows(_api_get(base,"/environments/"+quote(env_id,safe="")+"/deployments",query,auth),"deployments")
            scanned+=len(rows)
            for row in rows:
                status=str(row.get("status") or row.get("deploymentStatus") or "").upper().replace(" ","_")
                if allowed_statuses and status not in allowed_statuses:
                    continue
                actor_values=[str(row.get(key) or "").casefold() for key in
                              ("startedBy","deployerUserId","deployerEmail","startedByEmail","deployerName")]
                if deployer and not any(deployer in value for value in actor_values):
                    continue
                created=row.get("createdAt") or row.get("startedAt") or row.get("queuedAt")
                try:
                    created_dt=datetime.fromisoformat(str(created).replace("Z","+00:00")).astimezone(timezone.utc) if created else None
                except ValueError:
                    created_dt=None
                if created_after and (created_dt is None or created_dt<created_after):
                    continue
                if created_before and (created_dt is None or created_dt>created_before):
                    continue
                selected={key:value for key,value in {
                    "deployment_id":row.get("id") or row.get("deploymentLogId"),
                    "environment_id":env_id,
                    "environment_name":row.get("environmentName") or env.get("name"),
                    "project_id":row.get("projectId") or env.get("projectId"),
                    "status":row.get("status") or row.get("deploymentStatus"),
                    "type":row.get("type") or row.get("deploymentType"),
                    "deployer":row.get("deployerEmail") or row.get("startedByEmail") or row.get("deployerName") or row.get("startedBy"),
                    "created_at":created,
                    "url":row.get("url")}.items() if value is not None}
                deployments.append(selected)
                if len(deployments)>=limit:
                    break
            if len(deployments)>=limit:
                break
    except RuntimeError as exc:
        return {"available":False,"deployments":[],"reason":str(exc)}
    deployments.sort(key=lambda row:str(row.get("created_at") or ""),reverse=True)
    return {"available":True,"environment_count":len(environments),
            "deployment_count":len(deployments),"deployments":deployments,
            "filters":{"environment_id":environment_id or None,"project_id":project_id or None,
                       "statuses":statuses,"deployer":deployer or None,
                       "created_after":args.get("created_after"),"created_before":args.get("created_before")},
            "truncated":scanned>=limit or len(environments)>=200 or len(deployments)>=limit}


_ENV0_SECRET_KEY=re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|private[_-]?key|credential|authorization)")
_ENV0_SECRET_VALUE=re.compile(r"(?i)(Bearer\s+[A-Za-z0-9._~+/=-]{12,}|(?:password|token|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+|://[^:/\s]+:)[^\s,;]+")


def _env0_auth() -> tuple[str,str] | tuple[None,None]:
    api_key=os.environ.get("ENV0_API_KEY","").strip()
    api_secret=os.environ.get("ENV0_API_SECRET","").strip()
    if not api_key or not api_secret:
        return None,None
    base=os.environ.get("ENV0_API_ENDPOINT","https://api.env0.com").strip().rstrip("/")
    parsed=urlsplit(base)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or len(base)>512:
        raise ValueError("ENV0_API_ENDPOINT must be an HTTPS origin or base path without credentials or query")
    return base,base64.b64encode(f"{api_key}:{api_secret}".encode("utf-8")).decode("ascii")


def _safe_env0_value(value: Any, key: str="") -> Any:
    if _ENV0_SECRET_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value,dict):
        return {str(k):_safe_env0_value(v,str(k)) for k,v in list(value.items())[:100]}
    if isinstance(value,list):
        return [_safe_env0_value(item,key) for item in value[:100]}
    if isinstance(value,str):
        text=re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",value)
        text=re.sub(r"(?i)\b(?:Bearer\s+)[A-Za-z0-9._~+/=-]{12,}","Bearer [REDACTED]",text)
        text=re.sub(r"(?i)\b(password|token|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+",r"\1=[REDACTED]",text)
        return text[:2500]
    return value


def _env0_deployment_record(base: str, auth: str, deployment_id: str) -> dict[str,Any]:
    value=_api_get(base,"/environments/deployments/"+quote(deployment_id,safe=""),{},auth)
    if isinstance(value,dict) and isinstance(value.get("deployment"),dict):
        value=value["deployment"]
    if not isinstance(value,dict):
        raise RuntimeError("Env0 returned an unexpected deployment record")
    return value


def _env0_steps(base: str, auth: str, deployment_id: str) -> list[dict[str,Any]]:
    return _rows(_api_get(base,"/deployments/"+quote(deployment_id,safe="")+"/steps",{},auth),"steps")


def _env0_step_log(base: str, auth: str, deployment_id: str, step_name: str) -> tuple[list[dict[str,Any]],bool]:
    value=_api_get(base,"/deployments/"+quote(deployment_id,safe="")+"/steps/"+
                   quote(step_name,safe="")+"/log",{},auth)
    if not isinstance(value,dict):
        return [],False
    events=value.get("events")
    if not isinstance(events,list):
        return [],False
    return [row for row in events if isinstance(row,dict)][:300],bool(value.get("hasMoreLogs"))


def _resource_changes(plan: Any, only_changed: bool) -> list[dict[str,Any]] | None:
    if not isinstance(plan,dict):
        return None
    changes=plan.get("resourceChanges") or plan.get("resource_changes")
    if not isinstance(changes,list):
        return None
    result=[]
    for resource in changes[:500]:
        if not isinstance(resource,dict):
            continue
        attrs=resource.get("attributes") or resource.get("attributeChanges") or []
        if isinstance(attrs,dict):
            attrs=[{"name":name,**(value if isinstance(value,dict) else {"after":value})}
                   for name,value in attrs.items()]
        if not isinstance(attrs,list):
            attrs=[]
        selected_attrs=[]
        for attr in attrs[:500]:
            if not isinstance(attr,dict):
                continue
            name=str(attr.get("name") or attr.get("key") or "")[:256]
            before=attr.get("before")
            after=attr.get("after")
            if only_changed and before==after:
                continue
            selected_attrs.append({"name":name,"before":_safe_env0_value(before,name),
                                   "after":_safe_env0_value(after,name)})
        if only_changed and not selected_attrs:
            continue
        result.append({key:_safe_env0_value(resource.get(source),key) for key,source in
                       (("name","name"),("type","type"),("provider","providerName"),
                        ("path","path"),("action","action")) if resource.get(source) is not None} |
                      {"attributes":selected_attrs})
    return result


def _plan_from_events(events: list[dict[str,Any]], only_changed: bool) -> list[dict[str,Any]] | None:
    decoder=json.JSONDecoder()
    for event in events:
        message=str(event.get("message") or "")
        for index,char in enumerate(message):
            if char!="{":
                continue
            try:
                payload,end=decoder.raw_decode(message[index:])
            except ValueError:
                continue
            if isinstance(payload,dict):
                result=_resource_changes(payload,only_changed)
                if result is not None:
                    return result
    return None


def describe_env0_db_drift(args: dict[str,Any]) -> dict[str,Any]:
    """Read the most recent successful Env0 drift-detection deployment and its OpenTofu plan."""
    ids=args.get("environment_ids") or []
    if args.get("environment_id"):
        ids=[args["environment_id"],*ids]
    if not isinstance(ids,list) or not ids or len(ids)>50 or any(
            not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",value)
            for value in ids):
        return {"available":False,"environments":[],"reason":"Provide 1 to 50 valid environment IDs"}
    ids=list(dict.fromkeys(ids))
    only_changed=bool(args.get("only_changed",True))
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"environments":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    results=[]
    for env_id in ids:
        try:
            deployments=_rows(_api_get(base,"/environments/"+quote(env_id,safe="")+"/deployments",
                                       {"limit":"100","offset":"0","deploymentTypes":"driftDetection",
                                        "statuses":"SUCCESS"},auth),"deployments")
            deployments.sort(key=lambda row:str(row.get("createdAt") or row.get("startedAt") or ""),reverse=True)
            if not deployments:
                results.append({"environment_id":env_id,"available":True,"deployment_id":None,
                                "changes":[],"reason":"No successful driftDetection deployment was found"})
                continue
            deployment_id=str(deployments[0].get("id") or deployments[0].get("deploymentLogId") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",deployment_id):
                results.append({"environment_id":env_id,"available":False,"reason":"Drift deployment had no valid ID"})
                continue
            deployment=_env0_deployment_record(base,auth,deployment_id)
            plan=deployment.get("plan")
            changes=_resource_changes(plan,only_changed)
            source="deployment_plan" if changes is not None else None
            logs_truncated=False
            if changes is None:
                steps=_env0_steps(base,auth,deployment_id)
                for step in steps[:40]:
                    step_name=str(step.get("name") or "")
                    if not step_name or not re.search(r"(?i)plan|drift",step_name):
                        continue
                    events,truncated=_env0_step_log(base,auth,deployment_id,step_name)
                    logs_truncated=logs_truncated or truncated
                    changes=_plan_from_events(events,only_changed)
                    if changes is not None:
                        source="step_log"
                        break
            row={"environment_id":env_id,"available":True,"deployment_id":deployment_id,
                 "deployment_status":deployments[0].get("status"),"drift_detected":deployment.get("driftDetected"),
                 "change_count":len(changes or []),"changes":changes or [],"plan_source":source,
                 "logs_truncated":logs_truncated}
            if changes is None:
                row["reason"]="The deployment record and bounded step logs contained no structured resource change plan"
            results.append(row)
        except RuntimeError as exc:
            results.append({"environment_id":env_id,"available":False,"reason":str(exc)})
    return {"available":True,"environment_count":len(results),"environments":results,
            "only_changed":only_changed,"note":"Read-only inspection of successful driftDetection deployments."}


def describe_env0_deployment_failure(args: dict[str,Any]) -> dict[str,Any]:
    """Summarize failed Env0 deployment steps and bounded redacted log excerpts."""
    deployment_id=str(args.get("deployment_id") or "").strip()
    environment_id=str(args.get("environment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not deployment_id:
            match=re.search(r"(?:^|/)deployments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match:
                deployment_id=match.group(1)
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match:
                environment_id=match.group(1)
    if deployment_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",deployment_id):
        raise ValueError("deployment_id contains unsupported characters")
    if environment_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",environment_id):
        raise ValueError("environment_id contains unsupported characters")
    if not deployment_id and not environment_id:
        return {"available":False,"reason":"Provide a deployment ID or environment ID/URL"}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        if not deployment_id:
            rows=_rows(_api_get(base,"/environments/"+quote(environment_id,safe="")+"/deployments",
                                {"limit":"100","offset":"0"},auth),"deployments")
            failures=[row for row in rows if str(row.get("status") or "").upper() in
                      {"FAILURE","FAILED","TIMEOUT","INTERNAL_FAILURE"}]
            failures.sort(key=lambda row:str(row.get("createdAt") or row.get("startedAt") or ""),reverse=True)
            if not failures:
                return {"available":True,"failed":False,"environment_id":environment_id,
                        "reason":"No failed deployment was found in the latest 100 records"}
            deployment_id=str(failures[0].get("id") or failures[0].get("deploymentLogId") or "")
        deployment=_env0_deployment_record(base,auth,deployment_id)
        status=str(deployment.get("status") or deployment.get("deploymentStatus") or "")
        steps=_env0_steps(base,auth,deployment_id)
        failed_steps=[step for step in steps if str(step.get("status") or "").upper() in
                      {"FAIL","FAILED","FAILURE","TIMEOUT","INTERNAL_FAILURE"}]
        if not failed_steps and steps and status.upper() in {"FAIL","FAILED","FAILURE","TIMEOUT","INTERNAL_FAILURE"}:
            failed_steps=[steps[-1]]
        log_rows=[]
        truncated=False
        for step in failed_steps[:5]:
            name=str(step.get("name") or "")
            if not name:
                continue
            events,has_more=_env0_step_log(base,auth,deployment_id,name)
            truncated=truncated or has_more
            log_rows.append({"step":name[:160],"status":step.get("status"),
                             "started_at":step.get("startedAt"),"completed_at":step.get("completedAt"),
                             "logs":[{"timestamp":event.get("timestamp"),"level":event.get("level"),
                                      "message":_safe_env0_value(str(event.get("message") or ""))}
                                     for event in events[-100:]]})
        return {"available":True,"failed":status.upper() in {"FAIL","FAILED","FAILURE","TIMEOUT","INTERNAL_FAILURE"},
                "deployment_id":deployment_id,"environment_id":deployment.get("environmentId") or environment_id or None,
                "environment_name":deployment.get("environmentName"),"status":status,
                "failed_command":_safe_env0_value(deployment.get("failedCommand")),
                "error":_safe_env0_value(deployment.get("error")),"failed_steps":log_rows,
                "logs_truncated":truncated}
    except RuntimeError as exc:
        return {"available":False,"deployment_id":deployment_id or None,"reason":str(exc)}


def read_env0_deployment_output(args: dict[str,Any]) -> dict[str,Any]:
    """Read bounded, redacted outputs and step logs from an Env0 deployment."""
    deployment_id=str(args.get("deployment_id") or "").strip()
    environment_id=str(args.get("environment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not deployment_id:
            match=re.search(r"(?:^|/)deployments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match: deployment_id=match.group(1)
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match: environment_id=match.group(1)
    for label,value in (("deployment_id",deployment_id),("environment_id",environment_id)):
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",value):
            raise ValueError(f"{label} contains unsupported characters")
    if not deployment_id and not environment_id:
        return {"available":False,"reason":"Provide a deployment ID or environment ID/URL"}

    sources=args.get("sources") or ["outputs","log"]
    if not isinstance(sources,list) or any(value not in {"outputs","log"} for value in sources):
        raise ValueError("sources may contain only outputs and log")
    sources=list(dict.fromkeys(sources))
    selected_steps=args.get("steps") or []
    if not isinstance(selected_steps,list) or len(selected_steps)>200 or any(
            not isinstance(value,str) or not value.strip() or len(value)>256 for value in selected_steps):
        raise ValueError("steps must contain at most 200 non-empty step names")
    key_filter=str(args.get("key_filter") or "").strip().casefold()
    if len(key_filter)>256:
        raise ValueError("key_filter is limited to 256 characters")
    max_lines=max(1,min(int(args.get("max_lines",200)),2000))
    max_value_chars=max(100,min(int(args.get("max_value_chars",4000)),20000))
    context_lines=max(0,min(int(args.get("context_lines",0)),5))
    max_log_pages=max(1,min(int(args.get("max_log_pages",40)),40))
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        if not deployment_id:
            deployments=_rows(_api_get(base,"/environments/"+quote(environment_id,safe="")+"/deployments",
                                       {"limit":"100","offset":"0"},auth),"deployments")
            deployments.sort(key=lambda item:str(item.get("createdAt") or item.get("startedAt") or ""),reverse=True)
            if not deployments:
                return {"available":True,"deployment_found":False,"environment_id":environment_id,
                        "outputs":[],"logs":[],"reason":"No deployment was found in the latest 100 records"}
            deployment_id=str(deployments[0].get("id") or deployments[0].get("deploymentLogId") or "")
            if not deployment_id:
                return {"available":False,"environment_id":environment_id,
                        "reason":"Env0 returned a deployment without an ID"}
        deployment=_env0_deployment_record(base,auth,deployment_id)
        output_rows=[]
        if "outputs" in sources:
            raw_outputs=deployment.get("outputs") or deployment.get("outputVariables") or {}
            if isinstance(raw_outputs,dict):
                pairs=list(raw_outputs.items())
            elif isinstance(raw_outputs,list):
                pairs=[(str(item.get("name") or item.get("key") or ""),item)
                       for item in raw_outputs if isinstance(item,dict)]
            else:
                pairs=[]
            for key,value in pairs:
                name=str(key)[:256]
                if key_filter and key_filter not in name.casefold():
                    continue
                safe_value=_safe_env0_value(value,name)
                rendered=json.dumps(safe_value,ensure_ascii=False,default=str)
                output_rows.append({"key":name,"value":rendered[:max_value_chars],
                                    "truncated":len(rendered)>max_value_chars})

        log_rows=[]
        logs_truncated=False
        if "log" in sources:
            steps=_env0_steps(base,auth,deployment_id)
            if selected_steps:
                wanted={value.casefold() for value in selected_steps}
                steps=[step for step in steps if str(step.get("name") or "").casefold() in wanted]
            if len(steps)>max_log_pages:
                logs_truncated=True
            events=[]
            for step in steps[:max_log_pages]:
                step_name=str(step.get("name") or "")
                if not step_name:
                    continue
                rows,has_more=_env0_step_log(base,auth,deployment_id,step_name)
                logs_truncated=logs_truncated or has_more
                for event in rows:
                    message=str(event.get("message") or "")
                    row={"step":step_name[:256],"timestamp":event.get("timestamp"),
                         "level":event.get("level"),"message":_safe_env0_value(message)[:max_value_chars]}
                    haystack=(step_name+" "+message).casefold()
                    events.append((row,not key_filter or key_filter in haystack))
            selected_indices={i for i,(_,matched) in enumerate(events) if matched}
            if key_filter and context_lines:
                selected_indices.update(j for i in list(selected_indices)
                                        for j in range(max(0,i-context_lines),min(len(events),i+context_lines+1)))
            for index,(row,matched) in enumerate(events):
                if not key_filter or index in selected_indices:
                    if key_filter and not matched:
                        row["context_only"]=True
                    log_rows.append(row)
                    if len(log_rows)>=max_lines:
                        logs_truncated=True
                        break
        return {"available":True,"deployment_found":True,"deployment_id":deployment_id,
                "environment_id":deployment.get("environmentId") or environment_id or None,
                "status":deployment.get("status") or deployment.get("deploymentStatus"),
                "outputs":output_rows[:max_lines],"logs":log_rows,
                "outputs_truncated":len(output_rows)>max_lines,"logs_truncated":logs_truncated,
                "sources":sources}
    except RuntimeError as exc:
        return {"available":False,"deployment_id":deployment_id or None,"reason":str(exc)}


def describe_env0_environment_variables(args: dict[str,Any]) -> dict[str,Any]:
    """Read selected Env0 configuration variables while redacting sensitive values."""
    environment_id=str(args.get("environment_id") or "").strip()
    organization_id=str(args.get("organization_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match:
                environment_id=match.group(1)
    if environment_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",environment_id):
        raise ValueError("environment_id contains unsupported characters")
    if organization_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",organization_id):
        raise ValueError("organization_id contains unsupported characters")
    name_contains=str(args.get("name_contains") or "").strip().casefold()
    if len(name_contains)>256 or any(ord(ch)<32 for ch in name_contains):
        raise ValueError("name_contains must be at most 256 printable characters")
    if not environment_id and not organization_id:
        return {"available":False,"variables":[],
                "reason":"Provide an environment URL/ID or organization_id"}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"variables":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    environment=None
    try:
        if environment_id:
            environment=_api_get(base,"/environments/"+quote(environment_id,safe=""),{},auth)
            if isinstance(environment,dict) and isinstance(environment.get("environment"),dict):
                environment=environment["environment"]
            if not isinstance(environment,dict):
                return {"available":False,"environment_id":environment_id,"variables":[],
                        "reason":"Env0 returned an unexpected environment record"}
            organization_id=organization_id or str(environment.get("organizationId") or "")
            if not organization_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",organization_id):
                return {"available":False,"environment_id":environment_id,"variables":[],
                        "reason":"Env0 did not provide a valid organization ID for the environment"}
        query={"organizationId":organization_id}
        if environment_id:
            query["environmentId"]=environment_id
            project_id=str(environment.get("projectId") or "")
            blueprint_id=str(environment.get("blueprintId") or environment.get("templateId") or "")
            if project_id and re.fullmatch(r"[A-Za-z0-9_-]{1,256}",project_id):
                query["projectId"]=project_id
            if blueprint_id and re.fullmatch(r"[A-Za-z0-9_-]{1,256}",blueprint_id):
                query["blueprintId"]=blueprint_id
        raw=_api_get(base,"/configuration",query,auth)
        if not isinstance(raw,list):
            return {"available":False,"variables":[],"reason":"Env0 returned an unexpected configuration collection"}
        variables=[]
        for row in raw[:2000]:
            if not isinstance(row,dict):
                continue
            name=str(row.get("name") or "")
            if name_contains and name_contains not in name.casefold():
                continue
            sensitive=bool(row.get("isSensitive")) or bool(_ENV0_SECRET_KEY.search(name))
            value="[REDACTED]" if sensitive else _safe_env0_value(row.get("value"),name)
            raw_type=row.get("type")
            type_name="environment" if raw_type==0 else "terraform" if raw_type==1 else "unknown"
            variables.append({key:item for key,item in {
                "id":row.get("id"),"name":name,"value":value,
                "scope":row.get("scope"),"scope_id":row.get("scopeId"),
                "type":raw_type,"type_name":type_name,"sensitive":sensitive,
                "is_readonly":row.get("isReadonly"),"is_required":row.get("isRequired"),
                "description":row.get("description"),"updated_at":row.get("updatedAt")}.items()
                if item is not None})
            if len(variables)>=1000:
                break
        return {"available":True,"environment_id":environment_id or None,
                "organization_id":organization_id,"variable_count":len(variables),
                "variables":variables,"name_contains":name_contains or None,
                "truncated":len(raw)>2000 or len(variables)>=1000,
                "note":"Values marked sensitive or with credential-like names are redacted."}
    except RuntimeError as exc:
        return {"available":False,"environment_id":environment_id or None,"variables":[],"reason":str(exc)}


_DB_ENV_RE=re.compile(r"(?i)(?:^|[^a-z0-9])(?:database|databases|db|postgres(?:ql)?|mysql|mariadb|aurora|rds|dynamodb|sqlserver|mssql|redis|elasticache|mongodb|cockroach|cloudsql|spanner)(?:$|[^a-z0-9])")


def list_env0_db_drifted(args: dict[str,Any]) -> dict[str,Any]:
    """List Env0 database-like environments with drift status and explicit inclusion controls."""
    organization=str(args.get("organization_id") or os.environ.get("ENV0_ORGANIZATION_ID","")).strip()
    if not organization or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",organization):
        return {"available":False,"environments":[],
                "reason":"Provide a valid organization_id or set ENV0_ORGANIZATION_ID"}
    include_disabled=bool(args.get("include_disabled",False))
    include_ok=bool(args.get("include_ok",False))
    only_last_success=bool(args.get("only_last_deploy_success",False))
    include_excluded=bool(args.get("include_excluded",False))
    excluded=args.get("exclude_environments") or []
    always=args.get("always_include_environments") or []
    for name,values in (("exclude_environments",excluded),("always_include_environments",always)):
        if not isinstance(values,list) or len(values)>500 or any(
                not isinstance(item,str) or not item.strip() or len(item)>256 or any(ord(ch)<32 for ch in item)
                for item in values):
            raise ValueError(f"{name} must contain at most 500 non-empty names or IDs")
    excluded_keys={value.casefold() for value in excluded}
    always_keys={value.casefold() for value in always}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"environments":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    scanned=[]
    try:
        offset=0
        while len(scanned)<500:
            page_size=min(100,500-len(scanned))
            page=_rows(_api_get(base,"/environments",{"organizationId":organization,
                                                       "limit":str(page_size),"offset":str(offset)},auth),"environments")
            if not page:
                break
            scanned.extend(page)
            offset+=len(page)
            if len(page)<page_size:
                break
        selected=[]
        for env in scanned:
            env_id=str(env.get("id") or "")
            env_name=str(env.get("name") or "")
            latest=env.get("latestDeploymentLog") if isinstance(env.get("latestDeploymentLog"),dict) else {}
            custom=env.get("customEnv0EnvironmentVariables") if isinstance(env.get("customEnv0EnvironmentVariables"),dict) else {}
            project_name=str(env.get("projectName") or custom.get("projectName") or "")
            blueprint_name=str(env.get("blueprintName") or custom.get("templateName") or "")
            identifiers={env_id.casefold(),env_name.casefold()}
            forced=bool(identifiers & always_keys)
            excluded_match=bool(identifiers & excluded_keys)
            if excluded_match and not include_excluded and not forced:
                continue
            signals=[]
            for label,value in (("environment_name",env_name),("project_name",project_name),
                                ("blueprint_name",blueprint_name),
                                ("workspace_name",str(env.get("workspaceName") or ""))):
                if value and _DB_ENV_RE.search(value):
                    signals.append(label)
            variables=env.get("variables")
            if isinstance(variables,list):
                for variable in variables[:300]:
                    if isinstance(variable,dict) and _DB_ENV_RE.search(str(variable.get("name") or "")):
                        signals.append("database_variable_name")
                        break
            if not signals and not forced:
                continue
            drift_status=str(env.get("driftStatus") or "UNKNOWN").upper()
            env_status=str(env.get("status") or "UNKNOWN").upper()
            if env_status in {"INACTIVE","ABORTED"} and not include_disabled and not forced:
                continue
            if drift_status=="DISABLED" and not include_disabled and not forced:
                continue
            drifted=drift_status=="DRIFTED" or env_status=="DRIFTED" or latest.get("driftDetected") is True
            if not drifted and not include_ok and not forced:
                continue
            latest_status=str(latest.get("status") or "").upper()
            if only_last_success and latest_status!="SUCCESS":
                continue
            selected.append({key:value for key,value in {
                "environment_id":env_id or None,"name":env_name or None,
                "project_id":env.get("projectId"),"project_name":project_name or None,
                "blueprint_id":env.get("blueprintId") or env.get("templateId"),
                "blueprint_name":blueprint_name or None,"status":env.get("status"),
                "drift_status":drift_status,"drift_detected":bool(drifted),
                "latest_deployment_id":latest.get("id") or env.get("latestDeploymentLogId"),
                "latest_deployment_type":latest.get("type"),"latest_deployment_status":latest_status or None,
                "latest_deployment_at":latest.get("finishedAt") or latest.get("updatedAt") or latest.get("createdAt"),
                "match_signals":sorted(set(signals)),"forced_include":forced,
                "excluded_match":excluded_match,"requires_approval":env.get("requiresApproval"),
                "is_locked":env.get("isLocked")}.items() if value is not None})
        selected.sort(key=lambda row:(not row.get("drift_detected",False),str(row.get("name") or "").casefold()))
        return {"available":True,"organization_id":organization,"environments_scanned":len(scanned),
                "environment_count":len(selected),"environments":selected,
                "filters":{"include_disabled":include_disabled,"include_ok":include_ok,
                           "only_last_deploy_success":only_last_success,
                           "exclude_environments":excluded,"include_excluded":include_excluded,
                           "always_include_environments":always},
                "truncated":len(scanned)>=500,
                "note":"Database-like classification uses environment, project, blueprint, workspace, and variable names; match_signals show the source."}
    except RuntimeError as exc:
        return {"available":False,"environments":[],"reason":str(exc)}


def list_env0_db_not_approved(args: dict[str,Any]) -> dict[str,Any]:
    """List database-like Env0 environments with a deployment waiting for approval."""
    organization=str(args.get("organization_id") or os.environ.get("ENV0_ORGANIZATION_ID","")).strip()
    if not organization or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",organization):
        return {"available":False,"deployments":[],
                "reason":"Provide a valid organization_id or set ENV0_ORGANIZATION_ID"}
    deployers=args.get("deployers") or []
    if not isinstance(deployers,list) or len(deployers)>200 or any(
            not isinstance(item,str) or not item.strip() or len(item)>256 or any(ord(ch)<32 for ch in item)
            for item in deployers):
        raise ValueError("deployers must contain at most 200 non-empty user IDs, emails, or names")
    deployer_filters=[value.casefold() for value in deployers]
    excluded=args.get("exclude_environments") or []
    if not isinstance(excluded,list) or len(excluded)>500 or any(
            not isinstance(item,str) or not item.strip() or len(item)>256 or any(ord(ch)<32 for ch in item)
            for item in excluded):
        raise ValueError("exclude_environments must contain at most 500 names or IDs")
    excluded_keys={value.casefold() for value in excluded}
    include_excluded=bool(args.get("include_excluded",False))
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"deployments":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    environments=[]
    try:
        offset=0
        while len(environments)<500:
            page_size=min(100,500-len(environments))
            page=_rows(_api_get(base,"/environments",{"organizationId":organization,
                                                       "limit":str(page_size),"offset":str(offset)},auth),"environments")
            if not page:
                break
            environments.extend(page)
            offset+=len(page)
            if len(page)<page_size:
                break
        pending=[]
        for env in environments:
            env_id=str(env.get("id") or "")
            name=str(env.get("name") or "")
            latest=env.get("latestDeploymentLog") if isinstance(env.get("latestDeploymentLog"),dict) else {}
            custom=latest.get("customEnv0EnvironmentVariables") if isinstance(latest.get("customEnv0EnvironmentVariables"),dict) else {}
            project_name=str(env.get("projectName") or custom.get("projectName") or "")
            blueprint_name=str(env.get("blueprintName") or latest.get("blueprintName") or custom.get("templateName") or "")
            if not any(_DB_ENV_RE.search(value) for value in (name,project_name,blueprint_name,str(env.get("workspaceName") or ""))):
                variables=env.get("variables")
                if not isinstance(variables,list) or not any(
                        isinstance(variable,dict) and _DB_ENV_RE.search(str(variable.get("name") or ""))
                        for variable in variables[:300]):
                    continue
            id_and_name={env_id.casefold(),name.casefold()}
            excluded_match=bool(id_and_name & excluded_keys)
            if excluded_match and not include_excluded:
                continue
            status=str(latest.get("status") or env.get("status") or "").upper().replace(" ","_")
            if status not in {"WAITING_FOR_USER","WAITING_FOR_APPROVAL"}:
                continue
            reviewers=latest.get("reviewers") if isinstance(latest.get("reviewers"),list) else []
            reviewers_users=latest.get("reviewersUsers") if isinstance(latest.get("reviewersUsers"),list) else []
            has_pending_review=any(
                not isinstance(item,dict) or str(item.get("action") or "").casefold() not in {"approved","cancelled"}
                for item in reviewers
            ) or any(
                not isinstance(item,dict) or str(item.get("action") or "").casefold() not in {"approved","cancelled"}
                for item in reviewers_users
            )
            if not (bool(env.get("requiresApproval")) or has_pending_review):
                continue
            actor_fields=[str(latest.get(key) or "") for key in
                          ("startedBy","deployerUserId","deployerEmail","startedByEmail","deployerName")]
            actor_fields.extend(str(custom.get(key) or "") for key in ("deployerName","deployerUserId","deployerEmail"))
            if deployer_filters and not any(
                    needle in candidate.casefold() for needle in deployer_filters for candidate in actor_fields if candidate):
                continue
            pending.append({key:value for key,value in {
                "deployment_id":latest.get("id") or env.get("latestDeploymentLogId"),
                "environment_id":env_id or None,"environment_name":name or None,
                "project_id":env.get("projectId"),"project_name":project_name or None,
                "blueprint_id":env.get("blueprintId") or env.get("templateId"),
                "blueprint_name":blueprint_name or None,"status":status,
                "deployer":next((candidate for candidate in actor_fields if candidate),None),
                "started_at":latest.get("startedAt") or latest.get("createdAt"),
                "requires_approval":bool(env.get("requiresApproval")),
                "pending_reviewers":[{key:value for key,value in {
                    "user_id":item.get("userId") or (item.get("user") or {}).get("user_id") if isinstance(item.get("user") or {},dict) else item.get("userId"),
                    "email":((item.get("user") or {}).get("email") if isinstance(item.get("user") or {},dict) else None),
                    "action":item.get("action")}.items() if value is not None}
                    for item in reviewers+reviewers_users if isinstance(item,dict)
                    and str(item.get("action") or "").casefold() not in {"approved","cancelled"}][:100],
                "excluded_match":excluded_match}.items() if value is not None})
        pending.sort(key=lambda row:str(row.get("started_at") or ""),reverse=True)
        return {"available":True,"organization_id":organization,"environment_count":len(environments),
                "deployment_count":len(pending),"deployments":pending,
                "filters":{"deployers":deployers,"exclude_environments":excluded,
                           "include_excluded":include_excluded},"truncated":len(environments)>=500,
                "note":"Database-like classification uses environment/project/blueprint/workspace or variable names; approval status comes from the latest deployment log."}
    except RuntimeError as exc:
        return {"available":False,"deployments":[],"reason":str(exc)}


def check_env0_deployment_gates(args: dict[str,Any]) -> dict[str,Any]:
    """Evaluate read-only plan readiness gates for one Env0 deployment."""
    deployment_id=str(args.get("deployment_id") or "").strip()
    environment_id=str(args.get("environment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not deployment_id:
            match=re.search(r"(?:^|/)deployments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match:
                deployment_id=match.group(1)
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match:
                environment_id=match.group(1)
    for name,value in (("deployment_id",deployment_id),("environment_id",environment_id),
                       ("project_id",str(args.get("project_id") or "").strip())):
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",value):
            raise ValueError(f"{name} contains unsupported characters")
    if not deployment_id and not environment_id:
        return {"available":False,"ready":False,"gates":[],
                "reason":"Provide a deployment ID or environment ID/URL"}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"ready":False,"gates":[],
                "reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        environment=None
        if not deployment_id:
            environment=_api_get(base,"/environments/"+quote(environment_id,safe=""),{},auth)
            if isinstance(environment,dict) and isinstance(environment.get("environment"),dict):
                environment=environment["environment"]
            if not isinstance(environment,dict):
                return {"available":False,"ready":False,"gates":[],
                        "reason":"Env0 returned an unexpected environment record"}
            deployment_id=str(environment.get("latestDeploymentLogId") or "")
            if not deployment_id:
                return {"available":True,"ready":False,"environment_id":environment_id,
                        "gates":[{"name":"latest_deployment","passed":False,
                                  "reason":"Environment has no latest deployment log"}]}
        deployment=_env0_deployment_record(base,auth,deployment_id)
        environment_id=environment_id or str(deployment.get("environmentId") or "")
        actual_project=str(deployment.get("projectId") or "")
        requested_project=str(args.get("project_id") or "").strip()
        status=str(deployment.get("status") or "").upper().replace(" ","_")
        ready_statuses={"SUCCESS","WAITING_FOR_USER"}
        gates=[{"name":"deployment_status","passed":status in ready_statuses,
                "observed":status or None,"reason":None if status in ready_statuses else
                "Deployment plan is not in a completed or approval-ready state"}]
        if requested_project:
            gates.append({"name":"project_match","passed":actual_project==requested_project,
                          "expected":requested_project,"observed":actual_project or None,
                          "reason":None if actual_project==requested_project else "Deployment project does not match the requested project"})
        plan=deployment.get("plan") if isinstance(deployment.get("plan"),dict) else None
        resource_changes=(plan.get("resourceChanges") or plan.get("resource_changes")) if plan else None
        if isinstance(resource_changes,list):
            destructive=[]
            for resource in resource_changes[:1000]:
                if not isinstance(resource,dict):
                    continue
                action=resource.get("action")
                action_values=[action] if isinstance(action,str) else action if isinstance(action,list) else []
                normalized={str(value).casefold() for value in action_values}
                if normalized & {"delete","destroy","recreate","replace"}:
                    destructive.append({key:_safe_env0_value(resource.get(source),key) for key,source in
                                        (("address","path"),("name","name"),("type","type"),("action","action"))
                                        if resource.get(source) is not None})
            gates.append({"name":"plan_available","passed":True,"resource_change_count":len(resource_changes)})
            gates.append({"name":"no_unreviewed_destroy","passed":not destructive,
                          "destructive_resources":destructive[:100],
                          "reason":None if not destructive else "Plan contains destructive resource actions; review them before approval"})
        else:
            gates.append({"name":"plan_available","passed":False,
                          "reason":"Deployment record contains no structured resource change plan"})
        reviewers=deployment.get("reviewers") if isinstance(deployment.get("reviewers"),list) else []
        reviewers_users=deployment.get("reviewersUsers") if isinstance(deployment.get("reviewersUsers"),list) else []
        pending_review=[]
        for item in [*reviewers,*reviewers_users]:
            if not isinstance(item,dict) or str(item.get("action") or "").casefold() in {"approved","cancelled"}:
                continue
            user=item.get("user") if isinstance(item.get("user"),dict) else {}
            pending_review.append({key:value for key,value in {
                "user_id":item.get("userId") or user.get("user_id"),
                "email":user.get("email"),"action":item.get("action")}.items() if value is not None})
        gates.append({"name":"approval_complete","passed":not pending_review,
                      "pending_reviewers":pending_review[:100],
                      "reason":None if not pending_review else "One or more configured reviewers have not approved"})
        compare_live=bool(args.get("compare_live",True))
        if compare_live:
            if not environment_id:
                gates.append({"name":"live_environment_match","passed":False,
                              "reason":"Deployment record has no environment ID to compare"})
            else:
                environment=_api_get(base,"/environments/"+quote(environment_id,safe=""),{},auth)
                if isinstance(environment,dict) and isinstance(environment.get("environment"),dict):
                    environment=environment["environment"]
                if not isinstance(environment,dict):
                    gates.append({"name":"live_environment_match","passed":False,
                                  "reason":"Env0 returned an unexpected live environment record"})
                else:
                    live_project=str(environment.get("projectId") or "")
                    same_project=not actual_project or live_project==actual_project
                    gates.append({"name":"live_environment_match","passed":same_project,
                                  "environment_status":environment.get("status"),
                                  "drift_status":environment.get("driftStatus"),
                                  "project_id":live_project or None,
                                  "reason":None if same_project else "Deployment project differs from the current live environment project"})
        return {"available":True,"ready":all(gate.get("passed",False) for gate in gates),
                "deployment_id":deployment_id,"environment_id":environment_id or None,
                "project_id":actual_project or None,"deployment_type":deployment.get("type"),
                "deployment_status":status,"compare_live":compare_live,"gates":gates,
                "note":"Read-only gate assessment; it does not approve or apply a deployment."}
    except RuntimeError as exc:
        return {"available":False,"ready":False,"deployment_id":deployment_id or None,
                "gates":[],"reason":str(exc)}


def check_env0_environment_gates_and_apply(args: dict[str,Any]) -> dict[str,Any]:
    """Inspect a deployment and optionally resume its approval-ready plan."""
    dry_run=bool(args.get("dry_run",True))
    confirmed=bool(args.get("confirm",False))
    acknowledge=bool(args.get("acknowledge_gate_failures",False))
    timeout_s=max(0.0,min(7200.0,float(args.get("plan_timeout_s",7200))))
    poll_s=max(0.01,min(60.0,float(args.get("poll_s",5))))
    deployment_id=str(args.get("deployment_id") or "").strip()
    environment_id=str(args.get("environment_id") or "").strip()
    supplied_url=str(args.get("url") or "").strip()
    if supplied_url:
        parsed=urlsplit(supplied_url)
        if parsed.scheme!="https" or not parsed.hostname or not (parsed.hostname=="env0.com" or parsed.hostname.endswith(".env0.com")):
            raise ValueError("url must be an Env0 HTTPS URL")
        if not deployment_id:
            match=re.search(r"(?:^|/)deployments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match: deployment_id=match.group(1)
        if not environment_id:
            match=re.search(r"(?:^|/)environments/([A-Za-z0-9_-]{1,256})(?:/|$)",parsed.path)
            if match: environment_id=match.group(1)
    for name,value in (("deployment_id",deployment_id),("environment_id",environment_id),
                       ("project_id",str(args.get("project_id") or "").strip())):
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",value):
            raise ValueError(f"{name} contains unsupported characters")
    if not deployment_id and not environment_id:
        return {"available":False,"applied":False,"reason":"Provide a deployment ID or environment ID"}
    if not dry_run and not confirmed:
        return {"available":True,"applied":False,"dry_run":False,
                "reason":"Set confirm=true to resume the specified Env0 deployment"}
    gates=check_env0_deployment_gates({"url":supplied_url,"deployment_id":deployment_id,
                                      "environment_id":environment_id,"project_id":args.get("project_id"),
                                      "compare_live":True})
    if dry_run:
        return {"available":gates.get("available",False),"applied":False,"dry_run":True,
                "deployment_id":gates.get("deployment_id"),"environment_id":gates.get("environment_id"),
                "ready":gates.get("ready",False),"gates":gates.get("gates",[]),
                "reason":gates.get("reason"),"note":"Dry run only; no Env0 deployment was resumed."}
    if not gates.get("available"):
        return {"available":False,"applied":False,"dry_run":False,"gates":gates.get("gates",[]),
                "reason":gates.get("reason","Unable to evaluate deployment gates")}
    if not gates.get("ready") and not acknowledge:
        return {"available":True,"applied":False,"dry_run":False,"gates":gates.get("gates",[]),
                "reason":"Gate failures block apply; set acknowledge_gate_failures=true to explicitly override them"}
    if str(gates.get("deployment_status") or "").upper().replace(" ","_")!="WAITING_FOR_USER":
        return {"available":True,"applied":False,"dry_run":False,"deployment_id":gates.get("deployment_id"),
                "gates":gates.get("gates",[]),"reason":"Only an existing WAITING_FOR_USER plan can be resumed; create a plan in Env0 first"}
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"applied":False,"reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        deployment_id=str(gates.get("deployment_id") or deployment_id)
        response=_api_write(base,"PUT","/environments/deployments/"+quote(deployment_id,safe=""),auth)
        if isinstance(response,dict) and isinstance(response.get("deployment"),dict):
            response=response["deployment"]
        deadline=time.monotonic()+timeout_s
        deployment=response if isinstance(response,dict) else {}
        terminal={"SUCCESS","FAILURE","TIMEOUT","CANCELLED","INTERNAL_FAILURE","ABORTED"}
        while time.monotonic()<deadline:
            deployment=_env0_deployment_record(base,auth,deployment_id)
            status=str(deployment.get("status") or "").upper().replace(" ","_")
            if status in terminal:
                break
            time.sleep(min(poll_s,max(0.0,deadline-time.monotonic())))
        status=str(deployment.get("status") or "UNKNOWN").upper().replace(" ","_")
        finished=status in terminal
        return {"available":True,"applied":True,"deployment_id":deployment_id,
                "deployment_status":status,"finished":finished,"timed_out":not finished,
                "gates":gates.get("gates",[]),"note":"Existing deployment was explicitly resumed; no new plan was created."}
    except RuntimeError as exc:
        return {"available":False,"applied":False,"deployment_id":deployment_id or None,
                "gates":gates.get("gates",[]),"reason":str(exc)}


def approve_env0_named_destroys(args: dict[str, Any]) -> dict[str, Any]:
    """Approve an Env0 plan only when its exact destructive addresses are named."""
    deployment_id = str(args.get("deployment_id") or "").strip()
    environment_id = str(args.get("environment_id") or "").strip()
    revision = str(args.get("revision") or "").strip()
    for name, value in (("deployment_id", deployment_id), ("environment_id", environment_id),
                        ("revision", revision)):
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,256}", value):
            raise ValueError(f"{name} contains unsupported characters")
    expected = args.get("expected_destroy_addresses")
    if not isinstance(expected, list) or not expected or len(expected) > 500:
        raise ValueError("expected_destroy_addresses must contain between 1 and 500 addresses")
    addresses: list[str] = []
    for address in expected:
        if not isinstance(address, str) or not address.strip() or len(address) > 512 or any(ord(ch) < 32 for ch in address):
            raise ValueError("expected_destroy_addresses contains an invalid address")
        addresses.append(address.strip())
    if len(set(addresses)) != len(addresses):
        raise ValueError("expected_destroy_addresses must not contain duplicates")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    base, auth = _env0_auth()
    if not base or not auth:
        return {"available": False, "approved": False,
                "reason": "Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        deployment = _env0_deployment_record(base, auth, deployment_id)
        actual_environment = str(deployment.get("environmentId") or "")
        actual_revision = str(deployment.get("revision") or deployment.get("revisionId") or "")
        status = str(deployment.get("status") or "").upper().replace(" ", "_")
        plan = deployment.get("plan") if isinstance(deployment.get("plan"), dict) else None
        changes = (plan.get("resourceChanges") or plan.get("resource_changes")) if plan else None
        if not isinstance(changes, list) or len(changes) > 5000:
            return {"available": True, "approved": False, "dry_run": dry_run,
                    "deployment_id": deployment_id, "reason": "Deployment has no bounded structured resource change plan"}
        destructive: set[str] = set()
        malformed: list[str] = []
        for change in changes:
            if not isinstance(change, dict):
                malformed.append("<invalid-change-record>")
                continue
            raw_actions = change.get("action", change.get("actions"))
            actions = [raw_actions] if isinstance(raw_actions, str) else raw_actions if isinstance(raw_actions, list) else []
            if not {str(action).casefold() for action in actions} & {"delete", "destroy", "replace", "recreate"}:
                continue
            address = next((change.get(key) for key in ("address", "path", "name", "id")
                            if isinstance(change.get(key), str) and change.get(key).strip()), None)
            if not address or any(ord(ch) < 32 for ch in address) or len(address) > 512:
                malformed.append("<destructive-change-without-address>")
            else:
                destructive.add(address.strip())
        expected_set = set(addresses)
        gates = {
            "environment_match": actual_environment == environment_id,
            "revision_match": bool(actual_revision) and actual_revision == revision,
            "waiting_for_user": status == "WAITING_FOR_USER",
            "plan_available": isinstance(changes, list),
            "destroy_addresses_match": destructive == expected_set and not malformed,
        }
        result: dict[str, Any] = {
            "available": True, "approved": False, "dry_run": dry_run, "confirmed": confirm,
            "deployment_id": deployment_id, "environment_id": actual_environment or None,
            "revision": actual_revision or None, "status": status or None,
            "expected_destroy_addresses": sorted(expected_set),
            "observed_destroy_addresses": sorted(destructive),
            "malformed_destructive_changes": malformed[:100], "gates": gates,
            "ready": all(gates.values()),
        }
        if not result["ready"]:
            result["reason"] = "The live deployment does not match the requested environment, revision, status, and destroy addresses."
            return result
        if dry_run or not confirm:
            result["confirmation_required"] = "Set dry_run=false and confirm=true to approve this exact Env0 deployment."
            return result
        _api_write(base, "PUT", "/environments/deployments/" + quote(deployment_id, safe=""), auth)
        result.update(approved=True, dry_run=False, status="approval_submitted")
        return result
    except RuntimeError as exc:
        return {"available": False, "approved": False, "deployment_id": deployment_id,
                "reason": str(exc)}


def deploy_env0_environment_revision(args: dict[str, Any]) -> dict[str, Any]:
    """Deploy a named revision only after an exact Env0 plan and destroy-address match."""
    environment_id=str(args.get("environment_id") or "").strip()
    revision=str(args.get("revision") or "").strip()
    deployment_id=str(args.get("plan_deployment_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",environment_id):
        raise ValueError("environment_id contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z0-9_.:/@+-]{1,256}",revision):
        raise ValueError("revision contains unsupported characters")
    if deployment_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",deployment_id):
        raise ValueError("plan_deployment_id contains unsupported characters")
    expected=args.get("expected_destroy_addresses")
    if not isinstance(expected,list) or len(expected)>500:
        raise ValueError("expected_destroy_addresses must be a list of at most 500 addresses")
    if any(not isinstance(item,str) or not item.strip() or len(item)>512 or any(ord(ch)<32 for ch in item) for item in expected):
        raise ValueError("expected_destroy_addresses contains an invalid address")
    expected_set={item.strip() for item in expected}
    if len(expected_set)!=len(expected):
        raise ValueError("expected_destroy_addresses must not contain duplicates")
    try:
        timeout_s=float(args.get("plan_timeout_s",7200)); poll_s=float(args.get("poll_s",15))
    except (TypeError,ValueError):
        raise ValueError("plan_timeout_s and poll_s must be numeric") from None
    if not 60<=timeout_s<=7200 or not 0.01<=poll_s<=60:
        raise ValueError("plan_timeout_s must be 60-7200 and poll_s must be 0.01-60")
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    base,auth=_env0_auth()
    if not base or not auth:
        return {"available":False,"deployed":False,"reason":"Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        environment=_api_get(base,"/environments/"+quote(environment_id,safe=""),{},auth)
        if isinstance(environment,dict) and isinstance(environment.get("environment"),dict):
            environment=environment["environment"]
        if not isinstance(environment,dict):
            return {"available":False,"deployed":False,"reason":"Env0 returned an unexpected environment record"}
        live_status=str(environment.get("status") or "").upper()
        if bool(args.get("compare_live",True)) and live_status in {"INACTIVE","DELETED","DISABLED"}:
            return {"available":True,"deployed":False,"reason":"Selected Env0 environment is inactive"}
        created=False
        if not deployment_id:
            if not bool(args.get("allow_first_plan",False)):
                return {"available":True,"deployed":False,"dry_run":dry_run,
                        "environment_id":environment_id,"revision":revision,
                        "reason":"Provide plan_deployment_id or set allow_first_plan=true to create the first plan"}
            if dry_run or not confirm:
                return {"available":True,"deployed":False,"dry_run":dry_run,
                        "environment_id":environment_id,"revision":revision,
                        "confirm_required":not confirm,
                        "reason":"Set dry_run=false and confirm=true to create a plan for this revision"}
            request=Request(base.rstrip("/")+"/environments/"+quote(environment_id,safe="")+"/deployments",
                            data=json.dumps({"revision":revision}).encode("utf-8"),method="POST",
                            headers={"Authorization":"Basic "+auth,"Accept":"application/json",
                                     "Content-Type":"application/json","User-Agent":"postgres-common-mcp/1.0"})
            try:
                with urlopen(request,timeout=30) as response: raw=response.read(2_000_001)
            except HTTPError as exc:
                return {"available":False,"deployed":False,"reason":f"Env0 plan creation failed (HTTP {exc.code})"}
            except (URLError,TimeoutError,OSError) as exc:
                return {"available":False,"deployed":False,"reason":f"Env0 plan creation failed ({type(exc).__name__})"}
            if len(raw)>2_000_000:
                return {"available":False,"deployed":False,"reason":"Env0 plan creation response exceeded the 2 MB limit"}
            try: value=json.loads(raw.decode("utf-8"))
            except (UnicodeError,ValueError):
                return {"available":False,"deployed":False,"reason":"Env0 returned invalid plan JSON"}
            deployment=value.get("deployment",value) if isinstance(value,dict) else {}
            deployment_id=str(deployment.get("id") or deployment.get("deploymentId") or "") if isinstance(deployment,dict) else ""
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}",deployment_id):
                return {"available":False,"deployed":False,"reason":"Env0 plan response had no valid deployment ID"}
            created=True
        deadline=time.monotonic()+timeout_s
        terminal={"SUCCESS","FAILURE","TIMEOUT","CANCELLED","INTERNAL_FAILURE","ABORTED"}
        while True:
            deployment=_env0_deployment_record(base,auth,deployment_id)
            status=str(deployment.get("status") or "").upper().replace(" ","_")
            plan=deployment.get("plan") if isinstance(deployment.get("plan"),dict) else {}
            changes=plan.get("resourceChanges") or plan.get("resource_changes")
            if isinstance(changes,list) or status in terminal: break
            remaining=deadline-time.monotonic()
            if remaining<=0:
                return {"available":True,"deployed":False,"created":created,"deployment_id":deployment_id,
                        "timed_out":True,"reason":"Env0 plan did not produce structured changes before timeout"}
            time.sleep(min(poll_s,remaining))
        actual_environment=str(deployment.get("environmentId") or "")
        actual_revision=str(deployment.get("revision") or deployment.get("revisionId") or "")
        if actual_environment!=environment_id or actual_revision!=revision:
            return {"available":True,"deployed":False,"created":created,"deployment_id":deployment_id,
                    "reason":"Env0 plan does not match the requested environment and revision"}
        if not isinstance(changes,list) or len(changes)>5000:
            return {"available":True,"deployed":False,"created":created,"deployment_id":deployment_id,
                    "reason":"Env0 deployment has no bounded structured resource change plan"}
        destructive=set(); malformed=[]
        for change in changes:
            if not isinstance(change,dict): malformed.append("<invalid-change-record>"); continue
            raw=change.get("action",change.get("actions")); actions=[raw] if isinstance(raw,str) else raw if isinstance(raw,list) else []
            if not {str(action).casefold() for action in actions}&{"delete","destroy","replace","recreate"}: continue
            address=next((change.get(key) for key in ("address","path","name","id") if isinstance(change.get(key),str) and change.get(key).strip()),None)
            if not address or len(address)>512 or any(ord(ch)<32 for ch in address): malformed.append("<unidentified-destructive-change>")
            else: destructive.add(address.strip())
        gates={"environment_match":actual_environment==environment_id,
               "revision_match":actual_revision==revision,
               "destroy_addresses_match":destructive==expected_set and not malformed,
               "environment_active":live_status not in {"INACTIVE","DELETED","DISABLED"}}
        result={"available":True,"deployed":False,"dry_run":dry_run,"confirmed":confirm,
                "created":created,"deployment_id":deployment_id,"environment_id":actual_environment,
                "revision":actual_revision,"status":status,
                "expected_destroy_addresses":sorted(expected_set),"observed_destroy_addresses":sorted(destructive),
                "malformed_changes":malformed[:100],"gates":gates,"ready":all(gates.values())}
        if not result["ready"]:
            result["reason"]="Env0 plan failed the environment, revision, or exact destroy-address gate"; return result
        if dry_run or not confirm:
            result["confirmation_required"]="Set dry_run=false and confirm=true to approve this exact Env0 revision"; return result
        if status!="WAITING_FOR_USER":
            result["reason"]="Only an Env0 plan waiting for user approval can be deployed"; return result
        _api_write(base,"PUT","/environments/deployments/"+quote(deployment_id,safe=""),auth)
        deadline=time.monotonic()+timeout_s
        while time.monotonic()<deadline:
            deployment=_env0_deployment_record(base,auth,deployment_id)
            status=str(deployment.get("status") or "UNKNOWN").upper().replace(" ","_")
            if status in terminal: break
            time.sleep(min(poll_s,max(0.0,deadline-time.monotonic())))
        finished=status in terminal
        result.update(deployed=status in {"SUCCESS","SUCCESS_WITH_WARNINGS"},status=status,
                      finished=finished,timed_out=not finished)
        return result
    except RuntimeError as exc:
        return {"available":False,"deployed":False,"deployment_id":deployment_id or None,"reason":str(exc)}
