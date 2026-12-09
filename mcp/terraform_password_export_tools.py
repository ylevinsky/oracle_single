from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


_WORKSPACE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_ADDRESS = re.compile(r"(?:module\.[A-Za-z0-9_-]+(?:\[[^\]\r\n]+\])?\.)*(?:[A-Za-z][A-Za-z0-9_-]*\.)[A-Za-z0-9_-]+(?:\[[^\]\r\n]+\])?\Z")
_ENVIRONMENTS = {"production", "staging", "development"}


def _payload(args: dict[str, Any]) -> dict[str, Any]:
    environment = str(args.get("environment") or "").strip().casefold()
    workspace = str(args.get("workspace") or "").strip()
    address = str(args.get("resource_address") or "").strip()
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be production, staging, or development")
    if not _WORKSPACE.fullmatch(workspace):
        raise ValueError("workspace contains unsupported characters")
    if not _ADDRESS.fullmatch(address) or address.startswith("-"):
        raise ValueError("resource_address must be a Terraform resource address")
    return {"environment": environment, "workspace": workspace, "resource_address": address}


def _command(variable: str, payload: dict[str, Any], *, dry_run: bool, auto_login: bool = False) -> dict[str, Any]:
    request = {**payload, "dry_run": dry_run, "auto_login": auto_login, "return_secret": False}
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "plan": request, "reason": f"Set {variable} to the approved Terraform secret-export workflow"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(request).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=900, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "completed": False, "dry_run": dry_run, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "reason": f"Terraform secret-export workflow could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536,
            "secret_returned": False}


def validate_terraform_password_export(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("dry_run", True) is not True:
        raise ValueError("dry_run must remain true for export validation")
    payload = _payload(args)
    return _command("POSTGRES_COMMON_VALIDATE_TERRAFORM_PASSWORD_EXPORT_COMMAND",
                    payload, dry_run=True)


def export_terraform_password(args: dict[str, Any]) -> dict[str, Any]:
    payload = _payload(args)
    dry_run = bool(args.get("dry_run", True))
    destination = str(args.get("destination") or "").strip()
    if destination and destination not in {"private-choice-1", "private-choice-2"}:
        raise ValueError("destination must be private-choice-1 or private-choice-2")
    return _command("POSTGRES_COMMON_EXPORT_TERRAFORM_PASSWORD_COMMAND",
                    {**payload, "destination": destination or None}, dry_run=dry_run,
                    auto_login=bool(args.get("auto_login", True)))


def export_rds_password_from_remote_state(args: dict[str, Any]) -> dict[str, Any]:
    workspace = str(args.get("workspace") or "").strip()
    identifier = str(args.get("db_instance_identifier") or "").strip()
    if not _WORKSPACE.fullmatch(workspace):
        raise ValueError("workspace contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", identifier):
        raise ValueError("db_instance_identifier contains unsupported characters")
    destination = str(args.get("destination") or "").strip()
    if destination and destination not in {"private-choice-1", "private-choice-2"}:
        raise ValueError("destination must be private-choice-1 or private-choice-2")
    payload = {"workspace": workspace, "db_instance_identifier": identifier,
               "destination": destination or None}
    return _command("POSTGRES_COMMON_EXPORT_RDS_PASSWORD_FROM_REMOTE_STATE_COMMAND",
                    payload, dry_run=False, auto_login=bool(args.get("auto_login", True)))
