from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any


_SERVICE_RE=re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
_HOME_PATH_RE=re.compile(r"(?:(?:/Users|/home)/)[^/\s\"']+")
_TOKEN_RE=re.compile(r"(?i)(?:Bearer\s+[A-Za-z0-9._~+/=-]{12,}|AIza[0-9A-Za-z_-]{30,}|(?:password|token|api[_-]?key|secret)\s*[:=]\s*[^\s,;]+)")
_RELEVANT_RE=re.compile(r"(?i)(prompt|auth(?:ori[sz]ation)?|request|decision|deny|denied|grant|allowed|attribution|access)")


def _decode_log(raw: str) -> list[dict[str,Any]]:
    try:
        value=json.loads(raw)
        if isinstance(value,list):
            return [item for item in value if isinstance(item,dict)]
        if isinstance(value,dict):
            rows=value.get("events") or value.get("logEvents") or []
            if isinstance(rows,list):
                return [item for item in rows if isinstance(item,dict)]
            return [value]
    except ValueError:
        pass
    rows=[]
    for line in raw.splitlines():
        try:
            item=json.loads(line)
        except ValueError:
            continue
        if isinstance(item,dict):
            rows.append(item)
    return rows


def inspect_tcc_prompts(args: dict[str,Any]) -> dict[str,Any]:
    """Read bounded recent macOS Transparency, Consent, and Control log events."""
    if os.uname().sysname!="Darwin" if hasattr(os,"uname") else os.name!="posix":
        return {"available":False,"events":[],
                "reason":"TCC prompt inspection requires macOS Unified Logging"}
    minutes=int(args.get("window_minutes",180))
    if not 1<=minutes<=1440:
        raise ValueError("window_minutes must be between 1 and 1440")
    service=str(args.get("service") or "").strip()
    if service and not _SERVICE_RE.fullmatch(service):
        raise ValueError("service contains unsupported characters")
    log=shutil.which("log")
    if not log:
        return {"available":False,"events":[],"reason":"macOS log command was not found"}
    try:
        result=subprocess.run([log,"show","--style","json","--info","--last",f"{minutes}m",
                               "--predicate","subsystem == \"com.apple.TCC\""],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              timeout=45,shell=False,check=False)
    except subprocess.TimeoutExpired:
        return {"available":False,"events":[],"reason":"TCC log query timed out"}
    except OSError as exc:
        return {"available":False,"events":[],"reason":f"TCC log query could not start ({type(exc).__name__})"}
    if result.returncode!=0:
        return {"available":False,"events":[],"reason":"TCC log query failed; diagnostics suppressed"}
    if len(result.stdout)>8_000_000:
        return {"available":False,"events":[],"reason":"TCC log output exceeded the 8 MB limit"}
    raw=result.stdout.decode("utf-8",errors="replace")
    events=[]
    for row in _decode_log(raw):
        message=str(row.get("eventMessage") or row.get("message") or "")
        category=str(row.get("category") or "")
        process=str(row.get("process") or row.get("processImagePath") or "")
        sender=str(row.get("sender") or row.get("senderImagePath") or "")
        searchable=" ".join((message,category,process,sender))
        if not _RELEVANT_RE.search(searchable):
            continue
        service_match=re.search(r"kTCCService[A-Za-z0-9_]+",searchable)
        observed_service=service_match.group(0) if service_match else None
        if service and service.casefold() not in searchable.casefold():
            continue
        redacted=_HOME_PATH_RE.sub("[USER_HOME]",message)
        redacted=_TOKEN_RE.sub("[REDACTED]",redacted)[:2000]
        events.append({key:value for key,value in {
            "timestamp":row.get("timestamp") or row.get("date"),
            "event_type":row.get("eventType"),
            "service":observed_service,
            "process":process.rsplit("/",1)[-1] if process else None,
            "sender":sender.rsplit("/",1)[-1] if sender else None,
            "category":category or None,"message":redacted or None}.items()
            if value is not None})
        if len(events)>=300:
            break
    return {"available":True,"window_minutes":minutes,"service_filter":service or None,
            "event_count":len(events),"events":events,
            "truncated":len(events)>=300}
