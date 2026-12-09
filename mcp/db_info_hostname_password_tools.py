from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


def set_db_info_hostname_password(args: dict[str, Any]) -> dict[str, Any]:
    environment = str(args.get("environment") or "").strip().casefold()
    if environment not in {"production", "staging", "development"}:
        raise ValueError("environment must be production, staging, or development")
    region = str(args.get("region") or "").strip()
    hostname = str(args.get("hostname") or "").strip().rstrip(".")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple identifier")
    if len(hostname) > 253 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", hostname) or ".." in hostname:
        raise ValueError("hostname must be a valid DNS hostname")
    source_path = str(args.get("source_path") or "").strip()
    if source_path and source_path not in {"private-choice-1", "private-choice-2"}:
        raise ValueError("source_path must be private-choice-1 or private-choice-2")
    aws_profile = str(args.get("aws_profile") or "").strip()
    if aws_profile and not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}", aws_profile):
        raise ValueError("aws_profile contains unsupported characters")
    cmk_alias = str(args.get("cmk_alias") or "").strip()
    if cmk_alias and not re.fullmatch(r"(?:alias/)?[A-Za-z0-9/_-]{1,256}", cmk_alias):
        raise ValueError("cmk_alias must be a simple KMS key alias")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"environment": environment, "region": region, "hostname": hostname,
               "source_path": source_path or None, "aws_profile": aws_profile or None,
               "cmk_alias": cmk_alias or None, "dry_run": dry_run,
               "confirm": confirm, "return_password": False}
    if not dry_run and not confirm:
        return {"available": True, "changed": False, "dry_run": True,
                "confirm_required": True, "plan": {k:v for k,v in payload.items() if k != "confirm"}}
    variable = "POSTGRES_COMMON_SET_DB_INFO_HOSTNAME_PASSWORD_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "changed": False, "dry_run": dry_run,
                "reason": f"Set {variable} to the configured encrypted DB-info updater"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=900, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": True, "changed": False, "timed_out": True,
                "output_suppressed": True, "password_returned": False}
    except OSError as exc:
        return {"available": False, "changed": False,
                "reason": f"DB-info updater could not start ({type(exc).__name__})"}
    return {"available": True, "changed": result.returncode == 0 and not dry_run,
            "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode, "output_suppressed": True,
            "password_returned": False}
