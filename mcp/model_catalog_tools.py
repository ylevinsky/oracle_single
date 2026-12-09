from __future__ import annotations

import json
import os
import shlex
import subprocess
from typing import Any


def sync_agent_model_catalogs(args: dict[str, Any]) -> dict[str, Any]:
    configured=os.environ.get("POSTGRES_COMMON_AGENT_MODEL_CATALOG_SYNC_COMMAND","").strip()
    if not configured:
        return {"available":False,"changed":False,
                "reason":"Set POSTGRES_COMMON_AGENT_MODEL_CATALOG_SYNC_COMMAND to the configured catalog synchronizer"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_AGENT_MODEL_CATALOG_SYNC_COMMAND must be a command string or JSON string array")
    dry_run=bool(args.get("dry_run",False))
    argv=[*command,"--dry-run" if dry_run else "--sync"]
    try:
        result=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,timeout=300,shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"changed":False,"dry_run":dry_run,"timed_out":True,
                "output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"changed":False,"dry_run":dry_run,
                "reason":f"Model catalog synchronizer could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"changed":result.returncode==0 and not dry_run,
            "completed":result.returncode==0,"dry_run":dry_run,
            "exit_code":result.returncode,"output":output,
            "output_truncated":len(result.stdout)>65536}
