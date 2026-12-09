from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


_CASES = {f"private-choice-{index}" for index in range(1, 15)}


def restart_e2e_from_teardown(args: dict[str, Any]) -> dict[str, Any]:
    region = str(args.get("organization_region") or "").strip()
    case = str(args.get("case") or "").strip()
    source_slug = str(args.get("source_slug") or "").strip()
    if region and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", region):
        raise ValueError("organization_region contains unsupported characters")
    if case and case not in _CASES:
        raise ValueError("case must be one of the documented private-choice values")
    if source_slug and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", source_slug):
        raise ValueError("source_slug contains unsupported characters")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"organization_region": region or None, "case": case or None,
               "source_slug": source_slug or None, "dry_run": dry_run,
               "teardown_before_rerun": True, "same_case_and_source": True,
               "apply_env0_plan": False}
    if dry_run or not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": not confirm, "plan": payload}
    variable = "POSTGRES_COMMON_RESTART_E2E_FROM_TEARDOWN_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": False,
                "plan": payload, "reason": f"Set {variable} to the configured teardown/restart coordinator"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=3600, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": True, "completed": False, "timed_out": True,
                "output_suppressed": True, "plan": payload}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"Teardown/restart coordinator could not start ({type(exc).__name__})"}
    if result.returncode != 0:
        return {"available": False, "completed": False, "exit_code": result.returncode,
                "output_suppressed": True, "reason": "Coordinator failed; output was suppressed"}
    if len(result.stdout) > 256 * 1024:
        return {"available": False, "completed": False,
                "reason": "Coordinator response exceeded the 256 KiB limit"}
    try:
        response = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "completed": False,
                "reason": "Coordinator returned invalid JSON; output was suppressed"}
    if not isinstance(response, dict):
        return {"available": False, "completed": False,
                "reason": "Coordinator returned an unexpected response"}
    teardown_done = response.get("teardown_completed") is True
    rerun_started = response.get("rerun_started") is True
    job_id = str(response.get("job_id") or "")
    return {"available": True, "completed": teardown_done and rerun_started,
            "teardown_completed": teardown_done, "rerun_started": rerun_started,
            "job_id": job_id[:128] or None, "dry_run": False,
            "env0_plan_applied": False, "output_suppressed": True,
            "reason": None if teardown_done and rerun_started else "Coordinator did not confirm teardown and rerun"}
