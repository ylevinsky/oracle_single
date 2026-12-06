from __future__ import annotations

import base64
import json
import os
import re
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
