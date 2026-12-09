from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any


def infrastructure_tier_b_admission(args: dict[str, Any]) -> dict[str, Any]:
    repo = Path(str(args.get("repo") or os.getcwd()).strip()).expanduser()
    if not repo.is_dir() or repo.is_symlink() or getattr(repo, "is_junction", lambda: False)():
        raise ValueError("repo must be an existing regular directory")
    root = repo.resolve()
    policy_value = os.environ.get("POSTGRES_COMMON_TIER_B_ADMISSION_POLICY", "").strip()
    policy_path = Path(policy_value).expanduser() if policy_value else root / ".infrastructure" / "tier-b-admission.json"
    if policy_path.is_symlink() or getattr(policy_path, "is_junction", lambda: False)() or not policy_path.is_file():
        return {"available": False, "admissible": False, "confirmed": False,
                "repo": str(root), "reason": "Tier B admission policy file was not found"}
    try:
        if policy_path.stat().st_size > 1024 * 1024:
            return {"available": False, "admissible": False, "confirmed": False,
                    "reason": "Tier B admission policy exceeds the 1 MiB limit"}
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"available": False, "admissible": False, "confirmed": False,
                "reason": f"Tier B admission policy could not be read ({type(exc).__name__})"}
    if not isinstance(policy, dict):
        return {"available": False, "admissible": False, "confirmed": False,
                "reason": "Tier B admission policy must contain an object"}
    required = policy.get("required_files", [])
    blocked = policy.get("blocked_paths", [])
    if (not isinstance(required, list) or len(required) > 100 or
            not isinstance(blocked, list) or len(blocked) > 100 or
            any(not isinstance(item, str) or not item.strip() for item in required + blocked)):
        return {"available": False, "admissible": False, "confirmed": False,
                "reason": "Admission policy required_files and blocked_paths must be bounded string lists"}
    missing: list[str] = []
    for relative in required:
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts:
            return {"available": False, "admissible": False, "confirmed": False,
                    "reason": "Admission policy paths must be repository-relative"}
        resolved = (root / candidate).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            return {"available": False, "admissible": False, "confirmed": False,
                    "reason": "Admission policy path resolves outside the repository"}
        if not resolved.exists():
            missing.append(relative)
    present_blocked: list[str] = []
    for relative in blocked:
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts:
            return {"available": False, "admissible": False, "confirmed": False,
                    "reason": "Admission policy paths must be repository-relative"}
        if (root / candidate).exists():
            present_blocked.append(relative)
    blockers = ([{"code": "required_file_missing", "path": item} for item in missing] +
                [{"code": "blocked_path_present", "path": item} for item in present_blocked])
    admissible = not blockers
    plan = {"available": True, "admissible": admissible, "confirmed": False,
            "repo": str(root), "policy": str(policy_path), "blockers": blockers}
    if not admissible or not bool(args.get("confirm", False)):
        if admissible:
            plan["confirm_required"] = True
        return plan
    configured = os.environ.get("POSTGRES_COMMON_TIER_B_ADMISSION_COMMAND", "").strip()
    if not configured:
        return {**plan, "reason": "Set POSTGRES_COMMON_TIER_B_ADMISSION_COMMAND to the Tier B queue/admission command"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(item, str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_TIER_B_ADMISSION_COMMAND must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--repo", str(root)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=300, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {**plan, "confirmed": True, "queued": False, "timed_out": True,
                "reason": "Tier B admission command exceeded the 300 second limit"}
    except OSError as exc:
        return {**plan, "confirmed": True, "queued": False,
                "reason": f"Tier B admission command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact

    output = _redact(result.stdout[:32768].decode("utf-8", errors="replace"))
    return {**plan, "confirmed": True, "queued": result.returncode == 0,
            "exit_code": result.returncode, "output": output,
            "output_truncated": len(result.stdout) > 32768}
