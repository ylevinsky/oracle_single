from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}\Z")
_E2E_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


def build_e2e_teardown_branches(args: dict[str, Any]) -> dict[str, Any]:
    raw_branches = args.get("branches")
    if not isinstance(raw_branches, list) or not raw_branches or len(raw_branches) > 30:
        raise ValueError("branches must contain between 1 and 30 entries")
    branches: list[dict[str, Any]] = []
    names: set[str] = set()
    for entry in raw_branches:
        if not isinstance(entry, dict):
            raise ValueError("each branch entry must be an object")
        branch_name = str(entry.get("branch_name") or "").strip()
        cloud = str(entry.get("cloud") or "").strip()
        environment_id = str(entry.get("env0_env_id") or "").strip()
        override = str(entry.get("override_relpath") or "").strip().replace("\\", "/")
        e2e_key = str(entry.get("e2e_key") or "").strip()
        if not _BRANCH.fullmatch(branch_name) or branch_name.startswith(("/", "-")) or ".." in branch_name:
            raise ValueError("branch_name must be a safe relative git branch name")
        if branch_name.casefold() in names:
            raise ValueError("branch_name values must be unique")
        names.add(branch_name.casefold())
        if cloud not in {"AWS", "Azure", "GCP"}:
            raise ValueError("cloud must be AWS, Azure, or GCP")
        if not environment_id or len(environment_id) > 256 or any(ord(ch) < 32 for ch in environment_id):
            raise ValueError("env0_env_id must be a non-empty identifier")
        rel = Path(override)
        if not override or rel.is_absolute() or ".." in rel.parts or len(override) > 512:
            raise ValueError("override_relpath must stay within the selected repository")
        if not _E2E_KEY.fullmatch(e2e_key):
            raise ValueError("e2e_key must be a simple identifier")
        jira_message = str(entry.get("jira_message") or "").strip()
        customer = str(entry.get("customer") or "").strip()
        for field, value in (("jira_message", jira_message), ("customer", customer)):
            if len(value) > 1000 or any(ord(ch) < 32 and ch not in "\t" for ch in value):
                raise ValueError(f"{field} must be at most 1000 characters without control characters")
        branches.append({"branch_name": branch_name, "cloud": cloud, "env0_env_id": environment_id,
                         "override_relpath": rel.as_posix(), "e2e_key": e2e_key,
                         "jira_message": jira_message or None, "skip_drift_pins": bool(entry.get("skip_drift_pins", False)),
                         "customer": customer or None, "force_push": bool(entry.get("force_push", False))})
    repo_value = str(args.get("repo_path") or "").strip()
    repo: Path | None = None
    if repo_value:
        candidate = Path(repo_value).expanduser()
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("repo_path must not be a symlink or junction")
        if not candidate.is_dir():
            raise ValueError("repo_path must identify an existing directory")
        repo = candidate.resolve()
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"branches": branches, "dry_run": dry_run, "repo_path": str(repo) if repo else None,
               "create_pull_requests": False, "apply_env0": False}
    if not dry_run and not confirm:
        return {"available": True, "published": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_BUILD_E2E_TEARDOWN_BRANCHES_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "published": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured branch builder"}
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
        return {"available": True, "published": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "published": False,
                "reason": f"Branch builder could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "published": result.returncode == 0 and not dry_run,
            "completed": result.returncode == 0, "dry_run": dry_run,
            "pull_requests_created": False, "env0_plans_applied": False,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}
