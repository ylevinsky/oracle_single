from __future__ import annotations

import json
import os
import shlex
import subprocess
from typing import Any


def llm_gateway_sync_credentials(args: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    plan = {"dry_run": dry_run, "credential_values_returned": False}
    if not dry_run and not confirm:
        return {"available": True, "synced": False, "dry_run": True,
                "confirm_required": True, "plan": plan}
    variable = "POSTGRES_COMMON_LLM_GATEWAY_SYNC_CREDENTIALS_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "synced": False, "dry_run": dry_run,
                "plan": plan, "reason": f"Set {variable} to the configured gateway credential synchronizer"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(plan).encode("utf-8"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=300, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": True, "synced": False, "timed_out": True,
                "output_suppressed": True, "credential_values_returned": False}
    except OSError as exc:
        return {"available": False, "synced": False,
                "reason": f"Gateway credential synchronizer could not start ({type(exc).__name__})"}
    return {"available": True, "synced": result.returncode == 0 and not dry_run,
            "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode, "output_suppressed": True,
            "credential_values_returned": False}
