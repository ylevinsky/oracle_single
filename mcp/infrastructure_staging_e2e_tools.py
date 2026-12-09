from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


_CASES = {f"private-choice-{number}" for number in range(1, 15)}


def run_infrastructure_staging_e2e(args: dict[str, Any]) -> dict[str, Any]:
    resource = str(args.get("resource") or "").strip().casefold()
    if resource and resource not in {"bucket", "node", "db"}:
        raise ValueError("resource must be bucket, node, or db")
    case = str(args.get("case") or "").strip()
    if case and case not in _CASES:
        raise ValueError("case must be one of the documented private-choice values")
    instance_class = str(args.get("instance_class") or "").strip()
    if instance_class and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", instance_class):
        raise ValueError("instance_class must be a simple identifier")
    repo = str(args.get("repo") or "").strip()
    if repo and (len(repo) > 512 or any(ord(ch) < 32 for ch in repo)):
        raise ValueError("repo must be at most 512 characters without control characters")

    def string_list(key: str, limit: int, item_limit: int) -> list[str]:
        values = args.get(key) or []
        if not isinstance(values, list) or len(values) > limit:
            raise ValueError(f"{key} must be an array with at most {limit} entries")
        result = []
        for item in values:
            value = str(item).strip()
            if not value or len(value) > item_limit or any(ord(ch) < 32 for ch in value):
                raise ValueError(f"{key} entries must be non-empty, at most {item_limit} characters, and contain no controls")
            result.append(value)
        return result

    regions = string_list("regions", 20, 128)
    apps = string_list("apps", 50, 256)
    teardown_plan = string_list("teardown_plan", 100, 512)
    payload = {
        "resource": resource or None,
        "regions": regions,
        "apps": apps,
        "create_read_replica": bool(args.get("create_read_replica", False)),
        "dedicated": bool(args.get("dedicated", False)),
        "instance_class": instance_class or None,
        "case": case or None,
        "matrix": bool(args.get("matrix", False)),
        "teardown_plan": teardown_plan,
        "skip_drift_check": bool(args.get("skip_drift_check", False)),
        "repo": repo or None,
        "background": bool(args.get("background", False)),
    }
    confirmation = str(args.get("confirm") or "").strip()
    if confirmation != "RUN_STAGING_E2E":
        return {"available": True, "started": False, "dry_run": True,
                "confirm_required": True, "required_confirmation": "RUN_STAGING_E2E",
                "plan": payload}

    variable = "POSTGRES_COMMON_RUN_INFRASTRUCTURE_STAGING_E2E_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "started": False, "dry_run": False, "plan": payload,
                "reason": f"Set {variable} to the configured staging E2E runner command"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=1800, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "started": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "started": False,
                "reason": f"Staging E2E runner could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "started": result.returncode == 0, "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
