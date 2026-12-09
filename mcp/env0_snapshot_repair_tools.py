from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any
from urllib.parse import urlsplit


def fix_env0_snapshot_destroy_failure(args: dict[str, Any]) -> dict[str, Any]:
    url = str(args.get("url") or "").strip()
    environment_id = str(args.get("environment_id") or "").strip()
    deployment_id = str(args.get("deployment_id") or "").strip()
    project_id = str(args.get("project_id") or "").strip()
    for name, value in (("environment_id", environment_id), ("deployment_id", deployment_id),
                        ("project_id", project_id)):
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", value):
            raise ValueError(f"{name} contains unsupported characters")
    if url:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("url must be a credential-free HTTPS Env0 URL")
        if parsed.hostname.casefold() not in {"app.env0.com", "app.env0.dev"}:
            raise ValueError("url must use the Env0 application host")
    try:
        timeout = max(0.0, min(7200.0, float(args.get("plan_timeout_s", 7200))))
        poll = max(0.01, min(60.0, float(args.get("poll_s", 15))))
    except (TypeError, ValueError):
        raise ValueError("plan_timeout_s and poll_s must be numeric") from None
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"url": url or None, "environment_id": environment_id or None,
               "deployment_id": deployment_id or None, "project_id": project_id or None,
               "dry_run": dry_run, "confirm": confirm,
               "plan_timeout_s": timeout, "poll_s": poll,
               "required_failure_signature": "final_snapshot_identifier",
               "repair_only_when_skip_final_snapshot_false": True,
               "apply_env0_plan": False}
    if dry_run or not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": not confirm, "plan": payload}
    variable = "POSTGRES_COMMON_FIX_ENV0_SNAPSHOT_DESTROY_FAILURE_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": False,
                "plan": payload, "reason": f"Set {variable} to the configured Env0 snapshot repair coordinator"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=max(60, int(timeout) + 60), shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": True, "completed": False, "timed_out": True,
                "output_suppressed": True, "env0_plan_applied": False}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"Env0 snapshot repair coordinator could not start ({type(exc).__name__})"}
    if result.returncode != 0:
        return {"available": False, "completed": False, "exit_code": result.returncode,
                "output_suppressed": True, "env0_plan_applied": False}
    if len(result.stdout) > 256 * 1024:
        return {"available": False, "completed": False,
                "reason": "Coordinator response exceeded the 256 KiB limit", "env0_plan_applied": False}
    try:
        response = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "completed": False,
                "reason": "Coordinator returned invalid JSON", "env0_plan_applied": False}
    if not isinstance(response, dict):
        return {"available": False, "completed": False,
                "reason": "Coordinator returned an unexpected response", "env0_plan_applied": False}
    matched = response.get("failure_matched") is True
    repaired = response.get("repair_completed") is True
    applied = response.get("env0_plan_applied") is True
    return {"available": True, "completed": matched and repaired and not applied,
            "failure_matched": matched, "repair_completed": repaired,
            "env0_plan_applied": applied,
            "deployment_id": str(response.get("deployment_id") or "")[:128] or None,
            "status": str(response.get("status") or "")[:80] or None,
            "output_suppressed": True,
            "reason": None if matched and repaired and not applied else
                      "Coordinator did not confirm the exact failure repair without applying a plan"}
