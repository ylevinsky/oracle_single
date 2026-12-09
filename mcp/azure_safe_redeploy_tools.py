from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


def safe_redeploy_azure_db(args: dict[str, Any]) -> dict[str, Any]:
    environment_name = str(args.get("environment_name") or "").strip()
    environment_id = str(args.get("environment_id") or "").strip()
    deployment_id = str(args.get("deployment_id") or "").strip()
    if any(len(value) > 256 or any(ord(ch) < 32 for ch in value)
           for value in (environment_name, environment_id, deployment_id)):
        raise ValueError("Env0 names and IDs must be at most 256 characters without controls")
    repo_path = str(args.get("repo_path") or "").strip()
    repo: Path | None = None
    if repo_path:
        candidate = Path(repo_path).expanduser()
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("repo_path must not be a symlink or junction")
        if not candidate.is_dir():
            raise ValueError("repo_path must identify an existing directory")
        repo = candidate.resolve()
    override = str(args.get("override_file") or "").strip()
    if override and (len(override) > 1024 or any(ord(ch) < 32 for ch in override)):
        raise ValueError("override_file must be at most 1024 characters without controls")
    raw_subscriptions = args.get("subscription_by_region") or {}
    if not isinstance(raw_subscriptions, dict) or len(raw_subscriptions) > 100:
        raise ValueError("subscription_by_region must be an object with at most 100 entries")
    subscriptions: dict[str, str] = {}
    for region, subscription in raw_subscriptions.items():
        region_text, subscription_text = str(region).strip(), str(subscription).strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region_text):
            raise ValueError("subscription_by_region contains an invalid region")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,128}", subscription_text):
            raise ValueError("subscription_by_region contains an invalid subscription ID")
        subscriptions[region_text] = subscription_text
    try:
        timeout = max(0.0, min(7200.0, float(args.get("wait_timeout_seconds", 7200))))
        poll = max(1.0, min(300.0, float(args.get("poll_interval_seconds", 30))))
    except (TypeError, ValueError):
        raise ValueError("wait_timeout_seconds and poll_interval_seconds must be numeric") from None
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"environment_name": environment_name or None, "environment_id": environment_id or None,
               "deployment_id": deployment_id or None, "override_file": override or None,
               "repo_path": str(repo) if repo else None, "subscription_by_region": subscriptions,
               "deploy": bool(args.get("deploy", True)), "dry_run": dry_run,
               "compare_live": bool(args.get("compare_live", True)),
               "pin_on_fail": bool(args.get("pin_on_fail", True)),
               "open_pr": bool(args.get("open_pr", True)), "push_pr": bool(args.get("push_pr", True)),
               "cancel_on_fail": bool(args.get("cancel_on_fail", True)),
               "jira_key": str(args.get("jira_key") or "").strip() or None,
               "wait_timeout_seconds": timeout, "poll_interval_seconds": poll,
               "approve": False, "apply": False}
    jira = payload["jira_key"]
    if jira and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]+-\d+", jira):
        raise ValueError("jira_key must be a Jira project key followed by a numeric issue ID")
    if not dry_run and not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_SAFE_REDEPLOY_AZURE_DB_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured Azure redeploy planner"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=max(60, int(timeout) + 60), shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "completed": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"Azure redeploy planner could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "completed": result.returncode == 0,
            "dry_run": dry_run, "approved": False, "applied": False,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
