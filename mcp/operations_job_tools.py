from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


def run_operations_job(args: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    jira_key = str(args.get("jira_key") or "").strip()
    if jira_key and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]+-\d+", jira_key):
        raise ValueError("jira_key must be a Jira project key followed by a numeric issue ID")
    repo_value = str(args.get("repo_path") or "").strip()
    repo: Path | None = None
    if repo_value:
        candidate = Path(repo_value).expanduser()
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("repo_path must not be a symlink or junction")
        if not candidate.exists() or not candidate.is_dir():
            raise ValueError("repo_path must identify an existing directory")
        repo = candidate.resolve()
    payload = {
        "dry_run": dry_run,
        "jira_key": jira_key or None,
        "only_last_deploy_success": bool(args.get("only_last_deploy_success", True)),
        "skip_describe": bool(args.get("skip_describe", False)),
        "repo_path": str(repo) if repo else None,
    }
    if not dry_run and not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_RUN_OPERATIONS_JOB_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured operations-job command"}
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
        return {"available": True, "completed": False, "dry_run": dry_run, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "reason": f"Operations-job command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
