from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_MAX_STATUS_BYTES=2*1024*1024
_PR_TEXT=re.compile(r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#\d+|https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/\d+)")
_STAGE_TEXT=re.compile(r"[A-Za-z0-9_.:/ -]{1,100}")


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        try: return datetime.fromtimestamp(float(value),tz=timezone.utc)
        except (OverflowError,OSError,ValueError): return None
    if not isinstance(value,str) or len(value)>100: return None
    try:
        parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def pr_apply_status(args: dict[str,Any])->dict[str,Any]:
    requested=args.get("status_path") or os.environ.get("POSTGRES_COMMON_PR_APPLY_STATUS")
    if not requested:
        return {"available":False,"stale":None,
                "reason":"Pass status_path or set POSTGRES_COMMON_PR_APPLY_STATUS to the PR-apply status JSON file."}
    path=Path(str(requested)).expanduser()
    if not path.is_absolute(): path=Path.cwd()/path
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)():
        raise ValueError("status_path must not be a symbolic link or junction")
    if not path.is_file():
        return {"available":False,"status_path":str(path.absolute()),"stale":None,"reason":"status file does not exist"}
    stat=path.stat()
    if stat.st_size>_MAX_STATUS_BYTES: raise ValueError("status file exceeds the 2 MiB limit")
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,json.JSONDecodeError) as exc:
        return {"available":False,"status_path":str(path.resolve()),"stale":None,"error_type":type(exc).__name__}
    if not isinstance(data,dict): raise ValueError("status file must contain a JSON object")
    payload=data
    for key in ("current","active_run","status"):
        candidate=data.get(key)
        if isinstance(candidate,dict): payload=candidate; break
    pr_value=next((payload[key] for key in ("current_pr","pull_request","pr") if payload.get(key) is not None),None)
    current_pr=None
    if isinstance(pr_value,int) and not isinstance(pr_value,bool) and pr_value>0:
        current_pr=pr_value
    elif isinstance(pr_value,str) and _PR_TEXT.fullmatch(pr_value):
        current_pr=pr_value
    elif isinstance(pr_value,dict):
        repo=pr_value.get("repo"); number=pr_value.get("number",pr_value.get("pull_number"))
        if isinstance(repo,str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) and isinstance(number,int) and number>0:
            current_pr=f"{repo}#{number}"
    stage_value=next((payload[key] for key in ("stage","phase","step","status") if payload.get(key) is not None),None)
    stage=stage_value.strip()[:100] if isinstance(stage_value,str) and _STAGE_TEXT.fullmatch(stage_value.strip()[:100]) else None
    time_value=next((payload[key] for key in ("last_activity","last_signal_at","updated_at","timestamp") if payload.get(key) is not None),None)
    activity=_timestamp(time_value) or datetime.fromtimestamp(stat.st_mtime,tz=timezone.utc)
    age=max(0,int((datetime.now(timezone.utc)-activity).total_seconds()))
    stale_after=max(0,min(int(args.get("stale_after_s",1800)),604800))
    return {"available":True,"status_path":str(path.resolve()),"current_pr":current_pr,"stage":stage,
            "last_activity":activity.isoformat().replace("+00:00","Z"),"activity_age_s":age,
            "stale_after_s":stale_after,"stale":age>stale_after}
