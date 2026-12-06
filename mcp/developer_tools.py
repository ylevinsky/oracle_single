from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_PACKAGE=re.compile(r"(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+(?:@[A-Za-z0-9._-]+)?")


def _windows_command(executable: str, arguments: list[str]) -> list[str]:
    path=Path(executable)
    if os.name=="nt" and path.suffix.casefold() in {".cmd",".bat"}:
        return [os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",subprocess.list2cmdline([executable,*arguments])]
    return [executable,*arguments]


def _find_cli(name: str) -> str | None:
    found=shutil.which(name)
    if found: return found
    candidate=Path(name).expanduser()
    return str(candidate.resolve()) if candidate.is_absolute() and candidate.is_file() else None


def _version(executable: str) -> dict[str,Any]:
    try:
        result=subprocess.run(_windows_command(executable,["--version"]),shell=False,capture_output=True,
                              text=True,encoding="utf-8",errors="replace",timeout=10,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        return {"version_available":False,"version_error":type(exc).__name__}
    raw=(result.stdout or result.stderr).strip().splitlines()
    version=raw[0][:120] if raw else None
    if version and not re.fullmatch(r"[A-Za-z0-9@._+() /:-]{1,120}",version): version="[unrecognized version output]"
    return {"version_available":result.returncode==0,"version":version if result.returncode==0 else None}


def ensure_developer_cli(args:dict[str,Any])->dict[str,Any]:
    executable_name=os.environ.get("POSTGRES_COMMON_DEVELOPER_CLI","codex")
    package=os.environ.get("POSTGRES_COMMON_DEVELOPER_CLI_PACKAGE","@openai/codex")
    if not _PACKAGE.fullmatch(package): raise ValueError("configured developer CLI package must be one npm package identifier")
    executable=_find_cli(executable_name)
    if executable:
        return {"available":True,"executable":executable_name,"path":executable,**_version(executable),
                "installed_now":False,"changed":False}
    npm=shutil.which("npm")
    if not npm:
        return {"available":False,"executable":executable_name,"installed_now":False,"changed":False,
                "reason":"developer CLI was not found and npm is unavailable"}
    if not args.get("apply",False):
        return {"available":False,"executable":executable_name,"package":package,"installer":"npm",
                "installed_now":False,"changed":False,"apply_required":True,
                "note":"Set apply=true, dry_run=false, and confirm=true to install the configured CLI."}
    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry or not confirm:
        return {"available":False,"executable":executable_name,"package":package,"installer":"npm",
                "install_command":["npm","install","--global",package],"installed_now":False,"changed":False,
                "dry_run":dry,"requires_confirm":not confirm}
    try:
        result=subprocess.run(_windows_command(npm,["install","--global",package]),shell=False,capture_output=True,
                              timeout=900,check=False,env={**os.environ,"CI":"1","NPM_CONFIG_FUND":"false",
                                                           "NPM_CONFIG_AUDIT":"false","NPM_CONFIG_UPDATE_NOTIFIER":"false"})
    except (OSError,subprocess.TimeoutExpired) as exc:
        return {"available":False,"executable":executable_name,"package":package,"installed_now":False,
                "changed":False,"reason":"npm installation did not complete","error_type":type(exc).__name__}
    if result.returncode:
        return {"available":False,"executable":executable_name,"package":package,"installed_now":False,
                "changed":False,"install_exit_code":result.returncode,"reason":"npm installation failed; output was suppressed"}
    installed=_find_cli(executable_name)
    if installed:
        return {"available":True,"executable":executable_name,"path":installed,"package":package,
                "installed_now":True,"changed":True,**_version(installed)}
    return {"available":False,"executable":executable_name,"package":package,"installed_now":True,
            "changed":True,"reason":"package installed, but the CLI is not visible on the current PATH"}
