from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


_TERMINAL = {"succeeded", "success", "completed", "failed", "failure", "cancelled", "canceled", "aborted"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _base() -> tuple[str | None, str | None, str | None]:
    base=os.environ.get("POSTGRES_COMMON_INFRASTRUCTURE_JOBS_URL", "").strip().rstrip("/")
    if not base:
        return None,None,"Set POSTGRES_COMMON_INFRASTRUCTURE_JOBS_URL to the infrastructure jobs API base URL"
    parsed=urllib.parse.urlsplit(base)
    if parsed.scheme not in {"https","http"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None,None,"Infrastructure jobs API URL is invalid"
    if parsed.scheme=="http" and parsed.hostname.casefold() not in {"localhost","127.0.0.1","::1"}:
        return None,None,"Infrastructure jobs API must use HTTPS outside loopback"
    token=os.environ.get("POSTGRES_COMMON_INFRASTRUCTURE_JOBS_TOKEN","").strip()
    return base,token,None


def _selectors(args: dict[str,Any]) -> tuple[str,str,dict[str,str]]:
    name=str(args.get("name") or "").strip()
    if not name or len(name)>256 or any(ord(char)<32 for char in name):
        raise ValueError("name must be a non-empty job name of at most 256 characters")
    resource=str(args.get("resource") or "db").strip().casefold()
    if resource not in {"bucket","node","db"}:
        raise ValueError("resource must be bucket, node, or db")
    query={}
    for key in ("organization_region","repo"):
        value=str(args.get(key) or "").strip()
        if value:
            if len(value)>512 or any(ord(ch)<32 for ch in value):
                raise ValueError(f"{key} must be at most 512 characters without control characters")
            query[key]=value
    return resource,name,query


def _call(method: str, path: str, query: dict[str,str] | None=None, body: dict[str,Any] | None=None) -> dict[str,Any]:
    base,token,error=_base()
    if error or not base:
        raise RuntimeError(error or "Infrastructure jobs API is unavailable")
    url=base+path+("?"+urllib.parse.urlencode(query or {}) if query else "")
    headers={"Accept":"application/json","User-Agent":"postgres-common-mcp/1.0"}
    if token:
        headers["Authorization"]="Bearer "+token
    data=json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None: headers["Content-Type"]="application/json"
    request=urllib.request.Request(url,data=data,headers=headers,method=method)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request,timeout=20) as response:
            raw=response.read(1024*1024+1)
            if len(raw)>1024*1024: raise RuntimeError("Infrastructure jobs API response exceeded 1 MiB")
            value=json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Infrastructure jobs API returned HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Infrastructure jobs API request failed ({type(exc).__name__})") from None
    except (UnicodeError,json.JSONDecodeError):
        raise RuntimeError("Infrastructure jobs API returned invalid JSON") from None
    if not isinstance(value,dict): raise RuntimeError("Infrastructure jobs API response must be a JSON object")
    return value.get("job") if isinstance(value.get("job"),dict) else value


def _safe(value: dict[str,Any]) -> dict[str,Any]:
    from database_registry_tools import _redact
    output={}
    for key in ("id","job_id","name","resource","status","state","created_at","updated_at","started_at","finished_at","result","message"):
        item=value.get(key)
        if isinstance(item,str): output[key]=_redact(item[:4000])
        elif isinstance(item,(int,float,bool)) or item is None:
            if key in value: output[key]=item
    return output


def follow_infrastructure_job(args: dict[str,Any]) -> dict[str,Any]:
    resource,name,query=_selectors(args)
    interval=args.get("interval_seconds",30); timeout=args.get("timeout_seconds",10800)
    if isinstance(interval,bool) or not isinstance(interval,int) or not 1<=interval<=300:
        raise ValueError("interval_seconds must be an integer from 1 to 300")
    if isinstance(timeout,bool) or not isinstance(timeout,int) or not 1<=timeout<=86400:
        raise ValueError("timeout_seconds must be an integer from 1 to 86400")
    path="/jobs/"+urllib.parse.quote(resource,safe="/")+"/"+urllib.parse.quote(name,safe="")
    deadline=time.monotonic()+timeout
    while True:
        try:
            job=_call("GET",path,query)
        except RuntimeError as exc:
            return {"available":False,"finished":False,"resource":resource,"name":name,"reason":str(exc)}
        status=str(job.get("status") or job.get("state") or "unknown").casefold()
        if status in _TERMINAL:
            return {"available":True,"finished":True,"timed_out":False,"resource":resource,
                    "name":name,"job":_safe(job)}
        remaining=deadline-time.monotonic()
        if remaining<=0:
            return {"available":True,"finished":False,"timed_out":True,"resource":resource,
                    "name":name,"job":_safe(job)}
        time.sleep(min(interval,remaining))


def fail_infrastructure_job(args: dict[str,Any]) -> dict[str,Any]:
    resource,name,query=_selectors(args)
    reason=str(args.get("reason") or "").strip()
    if not reason or len(reason)>4000 or any(ord(char)==0 for char in reason):
        raise ValueError("reason must contain 1 to 4000 characters")
    if not bool(args.get("confirm",False)):
        return {"available":True,"updated":False,"confirm_required":True,
                "resource":resource,"name":name,"reason_preview":reason[:500]}
    path="/jobs/"+urllib.parse.quote(resource,safe="/")+"/"+urllib.parse.quote(name,safe="")+"/fail"
    try:
        result=_call("POST",path,query,{"reason":reason})
    except RuntimeError as exc:
        return {"available":False,"updated":False,"resource":resource,"name":name,"reason":str(exc)}
    return {"available":True,"updated":True,"resource":resource,"name":name,"job":_safe(result)}


def resume_infrastructure_job(args: dict[str,Any]) -> dict[str,Any]:
    resource,name,query=_selectors(args)
    decision=str(args.get("decision") or "").casefold()
    if decision not in {"retry","adopt"}:
        raise ValueError("decision must be retry or adopt")
    reason=str(args.get("reason") or "").strip()
    external_id=str(args.get("adopt_external_id") or "").strip()
    if not reason or len(reason)>4000:
        raise ValueError("reason must contain 1 to 4000 characters")
    if decision=="adopt" and (not external_id or len(external_id)>256 or any(ord(ch)<32 for ch in external_id)):
        raise ValueError("adopt_external_id is required for adopt and must be at most 256 characters")
    if not bool(args.get("confirm",False)):
        return {"available":True,"resumed":False,"confirm_required":True,
                "resource":resource,"name":name,"decision":decision}
    body={"decision":decision,"reason":reason}
    if decision=="adopt": body["external_id"]=external_id
    path="/jobs/"+urllib.parse.quote(resource,safe="/")+"/"+urllib.parse.quote(name,safe="")+"/resume"
    try:
        result=_call("POST",path,query,body)
    except RuntimeError as exc:
        return {"available":False,"resumed":False,"resource":resource,"name":name,"reason":str(exc)}
    return {"available":True,"resumed":True,"resource":resource,"name":name,
            "decision":decision,"job":_safe(result)}
