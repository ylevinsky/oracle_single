from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


_PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,127}\Z")


def run_gcp_storage_headroom(args: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    try:
        minimum = float(args.get("min_free", 0.2))
        target = float(args.get("target_free", 0.4))
    except (TypeError, ValueError):
        raise ValueError("min_free and target_free must be numeric ratios") from None
    if not math.isfinite(minimum) or not math.isfinite(target) or not 0 <= minimum <= target <= 1:
        raise ValueError("min_free and target_free must satisfy 0 <= min_free <= target_free <= 1")
    jira_key = str(args.get("jira_key") or "").strip()
    if jira_key and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]+-\d+", jira_key):
        raise ValueError("jira_key must be a Jira project key followed by a numeric issue ID")
    raw_targets = args.get("targets") or []
    if not isinstance(raw_targets, list) or len(raw_targets) > 100:
        raise ValueError("targets must contain at most 100 entries")
    targets: list[dict[str, str | None]] = []
    seen: set[tuple[str, str]] = set()
    for entry in raw_targets:
        if not isinstance(entry, dict):
            raise ValueError("each target must be an object")
        project = str(entry.get("project") or "").strip()
        override = str(entry.get("override") or "").strip()
        if not _PROJECT.fullmatch(project):
            raise ValueError("each target requires a valid GCP project ID")
        if len(override) > 256 or any(ord(ch) < 32 for ch in override):
            raise ValueError("target override must be at most 256 characters without control characters")
        key = (project.casefold(), override.casefold())
        if key not in seen:
            targets.append({"project": project, "override": override or None})
            seen.add(key)
    repo_value = str(args.get("repo_path") or "").strip()
    repo: Path | None = None
    if repo_value:
        candidate = Path(repo_value).expanduser()
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("repo_path must not be a symlink or junction")
        if not candidate.is_dir():
            raise ValueError("repo_path must identify an existing directory")
        repo = candidate.resolve()
    payload = {"dry_run": dry_run, "jira_key": jira_key or None, "targets": targets,
               "min_free": minimum, "target_free": target, "repo_path": str(repo) if repo else None}
    if not dry_run and not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_RUN_GCP_STORAGE_HEADROOM_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured storage headroom workflow"}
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
                "reason": f"Storage headroom workflow could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
