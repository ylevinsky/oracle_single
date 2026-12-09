from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


def _profiles(value: Any) -> list[str]:
    if value is None: return []
    if not isinstance(value,list) or len(value)>100:
        raise ValueError("profiles must be a list of at most 100 profile names")
    result=[]
    for item in value:
        if not isinstance(item,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",item.strip()):
            raise ValueError("profiles must contain simple profile names")
        if item.strip() not in result: result.append(item.strip())
    return result


def _run(kind: str, args: dict[str,Any], *, mutation: bool=True) -> dict[str,Any]:
    variable={"scope_bot_config":"POSTGRES_COMMON_SCOPE_BOT_CONFIG_COMMAND",
              "scope_bot_delegation":"POSTGRES_COMMON_SCOPE_BOT_DELEGATION_COMMAND",
              "sync_bot_config":"POSTGRES_COMMON_SYNC_BOT_CONFIG_COMMAND"}[kind]
    configured=os.environ.get(variable,"").strip()
    if not configured:
        return {"available":False,"changed":False,
                "reason":f"Set {variable} to the configured bot configuration command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    if mutation and not dry_run and not confirm:
        return {"available":True,"changed":False,"dry_run":False,"confirm_required":True,
                "reason":"Set confirm=true to apply bot configuration changes"}
    payload={**args,"dry_run":dry_run}
    try:
        result=subprocess.run([*command,"--json-stdin"],input=json.dumps(payload).encode("utf-8"),
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              timeout=300,shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"changed":False,"dry_run":dry_run,"timed_out":True,
                "output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"changed":False,"dry_run":dry_run,
                "reason":f"Configured bot command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"completed":result.returncode==0,
            "changed":result.returncode==0 and mutation and not dry_run,
            "dry_run":dry_run,"exit_code":result.returncode,
            "output":output,"output_truncated":len(result.stdout)>65536}


def scope_bot_config(args: dict[str,Any]) -> dict[str,Any]:
    _profiles(args.get("profiles"))
    return _run("scope_bot_config",args)


def scope_bot_delegation(args: dict[str,Any]) -> dict[str,Any]:
    _profiles(args.get("profiles"))
    return _run("scope_bot_delegation",args)


def sync_bot_config(args: dict[str,Any]) -> dict[str,Any]:
    _profiles(args.get("profiles"))
    try: score=float(args.get("min_score",6.0))
    except (TypeError,ValueError): raise ValueError("min_score must be numeric") from None
    if not 0<=score<=100: raise ValueError("min_score must be between 0 and 100")
    if bool(args.get("approve_hooks",False)) and not bool(args.get("confirm",False)):
        return {"available":True,"changed":False,"dry_run":bool(args.get("dry_run",True)),
                "confirm_required":True,"reason":"approve_hooks requires confirm=true"}
    return _run("sync_bot_config",args)
