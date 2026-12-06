from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _cli(executable: str, arguments: list[str]) -> list[str]:
    if os.name=="nt" and Path(executable).suffix.casefold() in {".cmd",".bat"}:
        return [os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",
                subprocess.list2cmdline([executable,*arguments])]
    return [executable,*arguments]


def _run(executable: str, arguments: list[str], timeout: int) -> dict[str,Any]:
    env=os.environ.copy()
    env["GIT_TERMINAL_PROMPT"]="0"
    try:
        result=subprocess.run(_cli(executable,arguments),stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,
                              shell=False,check=False,env=env)
    except subprocess.TimeoutExpired:
        return {"available":False,"timed_out":True,"reason":"Hermes desktop command timed out"}
    except OSError as exc:
        return {"available":False,"reason":f"Hermes desktop command could not start ({type(exc).__name__})"}
    output=result.stdout.decode("utf-8",errors="replace")
    output=re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]+)",r"\1=[REDACTED]",output)
    output=re.sub(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]{12,}","Bearer [REDACTED]",output)
    return {"available":True,"exit_code":result.returncode,
            "output":output[:20_000],"truncated":len(result.stdout)>20_000}


def _desktop_root() -> Path|None:
    override=os.environ.get("HERMES_DESKTOP_HERMES_ROOT","").strip()
    candidates=[]
    if override:
        candidates.append(Path(override).expanduser())
    hermes_home=Path(os.environ.get("HERMES_HOME",str(Path.home()/".hermes"))).expanduser()
    candidates.append(hermes_home/"hermes-agent")
    for candidate in candidates:
        try:
            root=candidate.resolve(strict=True)
        except OSError:
            continue
        if (root/"apps"/"desktop").is_dir():
            return root
    return None


def hermes_desktop_rebuild(args: dict[str,Any]) -> dict[str,Any]:
    """Report the configured Hermes desktop build or invoke its guarded rebuild."""
    action=str(args.get("action") or "status").strip().casefold()
    if action not in {"status","start"}:
        raise ValueError("action must be status or start")
    executable=shutil.which(os.environ.get("HERMES_CLI_PATH","hermes"))
    if not executable:
        return {"available":False,"action":action,
                "reason":"Hermes CLI was not found; set HERMES_CLI_PATH if it is installed under another name"}
    if action=="status":
        version=_run(executable,["--version"],20)
        if not version.get("available") or version.get("exit_code")!=0:
            return {"available":False,"action":"status","version":version,
                    "reason":"Hermes version command failed"}
        root=_desktop_root()
        desktop_dir=(root/"apps"/"desktop") if root else None
        hermes_home=Path(os.environ.get("HERMES_HOME",str(Path.home()/".hermes"))).expanduser()
        stamp=hermes_home/"desktop-build-stamp.json"
        return {"available":True,"action":"status","version_output":version.get("output",""),
                "desktop_root":str(root) if root else None,
                "desktop_source_available":bool(desktop_dir and desktop_dir.is_dir()),
                "unpacked_build_available":bool(desktop_dir and (desktop_dir/"release").is_dir()),
                "successful_build_stamp_present":stamp.is_file(),
                "reason":None if desktop_dir else
                         "Hermes desktop CLI is installed, but no configured source checkout was found"}
    confirm=bool(args.get("confirm",False))
    relaunch=bool(args.get("relaunch",True))
    force_build=bool(args.get("force_build",False))
    command=["desktop"]
    if not relaunch:
        command.append("--build-only")
    if force_build:
        command.append("--force-build")
    if not confirm:
        return {"available":True,"action":"start","changed":False,
                "command":[executable,*command],"relaunch":relaunch,"force_build":force_build,
                "reason":"Preview only; set confirm=true to build the Hermes desktop app"}
    result=_run(executable,command,1800)
    result.update({"action":"start","relaunch":relaunch,"force_build":force_build,
                   "changed":bool(result.get("available") and result.get("exit_code")==0)})
    if result.get("available") and result.get("exit_code")!=0:
        result["reason"]="Hermes desktop build or launch failed; see bounded command output"
    return result
