from __future__ import annotations

import json
import os
import shlex
import subprocess
from typing import Any


def github_app_private_key(args: dict[str, Any]) -> dict[str, Any]:
    environment = str(args.get("environment") or "staging").strip().casefold()
    if environment not in {"staging", "production"}:
        raise ValueError("environment must be staging or production")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    store = bool(args.get("store", False))
    replace = bool(args.get("replace", False))
    plan = {"environment": environment, "dry_run": dry_run,
            "store": store, "replace": replace, "private_key_returned": False}
    if not dry_run and not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": True, "plan": plan}
    variable = "POSTGRES_COMMON_GITHUB_APP_PRIVATE_KEY_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "plan": plan, "reason": f"Set {variable} to the configured GitHub App key manager"}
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
        return {"available": True, "completed": False, "timed_out": True,
                "output_suppressed": True, "private_key_returned": False}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"GitHub App key manager could not start ({type(exc).__name__})"}
    return {"available": True, "completed": result.returncode == 0,
            "dry_run": dry_run, "stored": store and not dry_run and result.returncode == 0,
            "exit_code": result.returncode, "output_suppressed": True,
            "private_key_returned": False}
