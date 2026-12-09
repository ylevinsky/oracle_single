from __future__ import annotations

import os
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_ENVIRONMENTS = {"staging", "production", "development"}


def verify_shared_cache_params(args: dict[str, Any]) -> dict[str, Any]:
    region = str(args.get("region") or "").strip()
    environment = str(args.get("environment") or "production").strip().casefold()
    tls_mode = str(args.get("tls_verification_mode") or "none").strip().casefold()
    profile = str(args.get("aws_profile") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple AWS region identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tls_mode):
        raise ValueError("tls_verification_mode must be a simple mode identifier")
    if profile and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", profile):
        raise ValueError("aws_profile must be a simple AWS profile name")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS CLI was not found"}
    command = [aws, "ssm", "get-parameter", "--name", "shared_cache_params", "--with-decryption",
               "--region", region, "--query", "Parameter.Value", "--output", "text"]
    if profile:
        command.extend(["--profile", profile])
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=45, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS Systems Manager parameter lookup timed out"}
    except OSError as exc:
        return {"available": False, "region": region, "environment": environment,
                "reason": f"AWS CLI could not start ({type(exc).__name__})"}
    if result.returncode:
        from database_registry_tools import _redact

        error = _redact(result.stderr[:4096].decode("utf-8", errors="replace"))
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS Systems Manager parameter lookup failed", "detail": error}
    try:
        value = json.loads(result.stdout.decode("utf-8", errors="strict").strip())
    except (UnicodeError, json.JSONDecodeError):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params is not valid JSON"}
    if not isinstance(value, dict):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params must contain a JSON object"}
    settings = value.get("params", value.get("parameters", value))
    if not isinstance(settings, dict):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params has no parameter object"}
    actual_region = settings.get("region", settings.get("aws_region"))
    actual_environment = settings.get("environment", settings.get("env"))
    actual_tls = settings.get("tls_verification_mode", settings.get("tlsVerificationMode"))
    checks = {
        "region": {"expected": region, "actual": actual_region, "matches": str(actual_region or "").casefold() == region.casefold()},
        "environment": {"expected": environment, "actual": actual_environment,
                        "matches": str(actual_environment or "").casefold() == environment},
        "tls_verification_mode": {"expected": tls_mode, "actual": actual_tls,
                                  "matches": str(actual_tls or "").casefold() == tls_mode},
    }
    complete = all(item["actual"] is not None for item in checks.values())
    return {"available": True, "region": region, "environment": environment,
            "parameter": "shared_cache_params", "checks": checks,
            "valid": complete and all(item["matches"] for item in checks.values()),
            "missing_fields": [key for key, item in checks.items() if item["actual"] is None]}


def run_shared_cache_script(args: dict[str, Any]) -> dict[str, Any]:
    region = str(args.get("region") or "").strip()
    environment = str(args.get("environment") or "production").strip().casefold()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple region identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    configured = os.environ.get("POSTGRES_COMMON_SHARED_CACHE_SCRIPT", "").strip()
    if not configured:
        return {"available": False, "region": region, "environment": environment,
                "reason": "Set POSTGRES_COMMON_SHARED_CACHE_SCRIPT to the configured setup script"}
    path = Path(configured).expanduser()
    if path.is_symlink() or not path.is_file():
        return {"available": False, "region": region, "environment": environment,
                "reason": "Configured shared-cache script must be a regular non-symlink file"}
    script = str(path.resolve())
    if os.name == "nt" and Path(script).suffix.casefold() in {".ps1", ".cmd", ".bat"}:
        if Path(script).suffix.casefold() == ".ps1":
            executable = shutil.which("pwsh") or shutil.which("powershell")
            command = [executable, "-NoProfile", "-NonInteractive", "-File", script,
                       "-Region", region, "-Environment", environment] if executable else None
        else:
            command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", script,
                       "--region", region, "--environment", environment]
    else:
        command = [script, "--region", region, "--environment", environment]
    if command is None:
        return {"available": False, "region": region, "environment": environment,
                "reason": "PowerShell executable was not found"}
    plan = {"script": script, "region": region, "environment": environment}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "started": False, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=3600, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "started": True, "timed_out": True,
                "plan": plan, "reason": "Shared-cache setup exceeded the 3600 second limit"}
    except OSError as exc:
        return {"available": False, "started": False, "plan": plan,
                "reason": f"Shared-cache setup could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error

    output = result.stdout[:65536].decode("utf-8", errors="replace")
    output = _redact(_sanitize_error(output))
    return {"available": True, "started": True, "completed": result.returncode == 0,
            "exit_code": result.returncode, "plan": plan,
            "output": output, "output_truncated": len(result.stdout) > 65536}
