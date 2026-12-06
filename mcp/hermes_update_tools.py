from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _command(executable: str, arguments: list[str]) -> list[str]:
    if os.name=="nt" and Path(executable).suffix.casefold() in {".cmd",".bat"}:
        return [os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",
                subprocess.list2cmdline([executable,*arguments])]
    return [executable,*arguments]


def _run(executable: str, arguments: list[str], timeout: int) -> dict[str,Any]:
    env=os.environ.copy()
    env["GIT_TERMINAL_PROMPT"]="0"
    env["CI"]="1"
    try:
        result=subprocess.run(_command(executable,arguments),stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,
                              shell=False,check=False,env=env)
    except subprocess.TimeoutExpired:
        return {"available":False,"timed_out":True,"reason":"Hermes command timed out"}
    except OSError as exc:
        return {"available":False,"reason":f"Hermes command could not start ({type(exc).__name__})"}
    output=result.stdout.decode("utf-8",errors="replace")
    output=re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]+)",r"\1=[REDACTED]",output)
    output=re.sub(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]{12,}","Bearer [REDACTED]",output)
    return {"available":True,"exit_code":result.returncode,
            "output":output[:20_000],"truncated":len(result.stdout)>20_000}


def hermes_update(args: dict[str,Any]) -> dict[str,Any]:
    """Check the installed Hermes version or run its confirmed updater."""
    action=str(args.get("action") or "status").strip().casefold()
    if action not in {"status","run"}:
        raise ValueError("action must be status or run")
    confirm=bool(args.get("confirm",False))
    executable=shutil.which(os.environ.get("HERMES_CLI_PATH","hermes"))
    if not executable:
        return {"available":False,"action":action,
                "reason":"Hermes CLI was not found; set HERMES_CLI_PATH if it is installed under another name"}
    if action=="run":
        if not confirm:
            return {"available":True,"action":"run","changed":False,
                    "command":[executable,"update"],"reason":"Set confirm=true to update Hermes and reinstall dependencies"}
        result=_run(executable,["update"],1800)
        result.update({"action":"run","changed":bool(result.get("available") and result.get("exit_code")==0)})
        if result.get("available") and result.get("exit_code")!=0:
            result["reason"]="Hermes update failed; see bounded command output"
        return result
    version=_run(executable,["--version"],20)
    if not version.get("available") or version.get("exit_code")!=0:
        return {"available":False,"action":"status","version":version,
                "reason":"Hermes version command failed"}
    update=_run(executable,["update","--check"],90)
    completed=bool(update.get("available") and update.get("exit_code")==0)
    return {"available":completed,"action":"status",
            "version_output":version.get("output",""),"update_check":update,
            "reason":None if completed else update.get("reason") or
                     "Hermes update check did not complete successfully"}
