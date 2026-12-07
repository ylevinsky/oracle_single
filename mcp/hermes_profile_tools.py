from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_PROFILE_RE=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_DESCRIPTION_RE=re.compile(r"[A-Za-z0-9 .,;:_()/-]{1,256}\Z")


def _cli(executable: str, arguments: list[str]) -> list[str] | None:
    if os.name=="nt" and Path(executable).suffix.casefold() in {".cmd",".bat"}:
        # Avoid passing free-form strings through cmd.exe, where quoting cannot
        # safely preserve arbitrary shell metacharacters.
        if any(re.search(r"[&|<>^%!\r\n]",value) for value in arguments):
            return None
        return [os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",
                subprocess.list2cmdline([executable,*arguments])]
    return [executable,*arguments]


def hermes_profile(args: dict[str,Any]) -> dict[str,Any]:
    action=str(args.get("action") or "list").strip().casefold()
    if action not in {"list","create","delete","rename","heal_rename"}:
        raise ValueError("action must be list, create, delete, rename, or heal_rename")
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    name=str(args.get("name") or "").strip()
    old_name=str(args.get("old_name") or name).strip()
    new_name=str(args.get("new_name") or "").strip()
    clone_from=str(args.get("clone_from") or "").strip()
    description=str(args.get("description") or "").strip()
    for label,value in (("name",name),("old_name",old_name),("new_name",new_name),("clone_from",clone_from)):
        if value and not _PROFILE_RE.fullmatch(value):
            raise ValueError(f"{label} must contain only letters, numbers, underscores, and hyphens")
    if description and not _DESCRIPTION_RE.fullmatch(description):
        raise ValueError("description may contain only letters, numbers, spaces, and simple punctuation (max 256 chars)")

    if action=="list":
        command=["profile","list"]
    elif action=="create":
        if not name:
            raise ValueError("name is required for create")
        command=["profile","create",name]
        if clone_from:
            command.extend(["--clone-from",clone_from])
        if description:
            command.extend(["--description",description])
    elif action=="delete":
        if not name:
            raise ValueError("name is required for delete")
        if name=="default":
            raise ValueError("the default Hermes profile cannot be deleted")
        command=["profile","delete",name,"--yes"]
    elif action=="rename":
        if not old_name or not new_name:
            raise ValueError("old_name and new_name are required for rename")
        if old_name=="default" or new_name=="default":
            raise ValueError("the default profile cannot be renamed")
        command=["profile","rename",old_name,new_name]
    else:
        if not old_name or not new_name:
            raise ValueError("old_name and new_name are required for heal_rename")
        command=["profile","migrate-identity",old_name,new_name]

    mutation=action!="list"
    if mutation and dry_run:
        return {"available":True,"action":action,"dry_run":True,"changed":False,
                "command":command,"reason":"Preview only; set dry_run=false and confirm=true to apply"}
    if mutation and not confirm:
        return {"available":True,"action":action,"dry_run":False,"changed":False,
                "command":command,"reason":"Set confirm=true to apply this profile change"}
    executable=shutil.which(os.environ.get("HERMES_CLI_PATH","hermes"))
    if not executable:
        return {"available":False,"action":action,"dry_run":dry_run,
                "reason":"Hermes CLI was not found; set HERMES_CLI_PATH if it is installed under another name"}
    cli_args=_cli(executable,command)
    if cli_args is None:
        return {"available":False,"action":action,"dry_run":dry_run,
                "reason":"This Hermes command cannot be passed safely through the Windows command shim"}
    try:
        result=subprocess.run(cli_args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,timeout=90,shell=False,check=False)
    except subprocess.TimeoutExpired:
        return {"available":False,"action":action,"dry_run":dry_run,"changed":False,
                "reason":"Hermes CLI command timed out"}
    except OSError as exc:
        return {"available":False,"action":action,"dry_run":dry_run,"changed":False,
                "reason":f"Hermes CLI could not start ({type(exc).__name__})"}
    output=result.stdout.decode("utf-8",errors="replace")[:20_000]
    output=re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]+)",r"\1=[REDACTED]",output)
    output=re.sub(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]{12,}","Bearer [REDACTED]",output)
    if result.returncode:
        return {"available":False,"action":action,"dry_run":dry_run,"changed":False,
                "exit_code":result.returncode,"output":output,
                "reason":"Hermes CLI command failed; diagnostic output suppressed"}
    return {"available":True,"action":action,"dry_run":dry_run,"changed":mutation,
            "output":output,"truncated":len(result.stdout)>20_000}


def configure_hermes_bots(args: dict[str, Any]) -> dict[str, Any]:
    profiles = args.get("profiles")
    if not isinstance(profiles, list) or not profiles:
        raise ValueError("profiles must be a non-empty array of Hermes profile names")
    if any(not isinstance(profile, str) or not _PROFILE_RE.fullmatch(profile) or profile == "default" for profile in profiles):
        raise ValueError("profiles must contain non-default profile names using letters, numbers, underscores, and hyphens")
    if len(set(profiles)) != len(profiles):
        raise ValueError("profiles must not contain duplicates")
    clone_from = str(args.get("clone_from") or "default").strip()
    if not _PROFILE_RE.fullmatch(clone_from):
        raise ValueError("clone_from must be a simple Hermes profile name")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    results = []
    for profile in profiles:
        result = hermes_profile({
            "action": "create", "name": profile, "clone_from": clone_from,
            "dry_run": dry_run, "confirm": confirm,
        })
        results.append({"profile": profile, **result})
        if not result.get("available", True):
            break
    return {
        "available": all(item.get("available", True) for item in results),
        "dry_run": dry_run,
        "changed": sum(bool(item.get("changed")) for item in results),
        "requested": len(profiles),
        "processed": len(results),
        "results": results,
    }
