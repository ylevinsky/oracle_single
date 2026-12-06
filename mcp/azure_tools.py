from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


_SERVER_FIELDS = (
    "id", "name", "type", "location", "state", "fullyQualifiedDomainName",
    "version", "administratorLogin", "sku", "storage", "highAvailability",
    "replicationRole", "replicaCapacity", "sourceServerResourceId", "network",
    "backup", "createMode", "pointInTimeUtc",
)


def _az_executable() -> str | None:
    executable = shutil.which("az")
    if executable:
        return executable
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if base:
            candidate = Path(base) / "Microsoft SDKs" / "Azure" / "CLI2" / "wbin" / "az.cmd"
            if candidate.is_file():
                return str(candidate)
    return None


def _command(executable: str, arguments: list[str]) -> list[str]:
    if os.name == "nt" and Path(executable).suffix.casefold() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline([executable, *arguments])]
    return [executable, *arguments]


def _run(arguments: list[str], timeout: int = 90) -> tuple[int, Any]:
    executable = _az_executable()
    if not executable:
        return -1, {"reason": "Azure CLI was not found"}
    try:
        completed = subprocess.run(_command(executable, arguments), shell=False, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=timeout,
                                   check=False, env={**os.environ, "AZURE_CORE_ONLY_SHOW_ERRORS": "true"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, {"error_type": type(exc).__name__}
    if completed.returncode:
        return completed.returncode, {"reason": "Azure CLI command failed; output suppressed"}
    if not completed.stdout.strip():
        return 0, {}
    try:
        return 0, json.loads(completed.stdout)
    except json.JSONDecodeError:
        return 0, {"output_available": True}


def _server_args(args: dict[str, Any]) -> list[str]:
    subscription = str(args["subscription"]).strip()
    resource_group = str(args["resource_group"]).strip()
    name = str(args["name"]).strip()
    if not subscription or not resource_group or not name:
        raise ValueError("subscription, resource_group, and name must be non-empty")
    if any(value.startswith("-") or any(ord(char) < 32 for char in value)
           for value in (subscription, resource_group, name)):
        raise ValueError("Azure resource selectors cannot start with '-' or contain control characters")
    return ["--subscription", subscription, "--resource-group", resource_group, "--name", name]


def azure_flexible_server_get(args: dict[str, Any]) -> dict[str, Any]:
    command = ["postgres", "flexible-server", "show", *_server_args(args), "--output", "json"]
    code, result = _run(command)
    if code:
        return {"available": False, "exit_code": code, **result}
    if not isinstance(result, dict):
        return {"available": False, "reason": "Azure CLI returned an unexpected response"}
    return {"available": True, "server": {key: result[key] for key in _SERVER_FIELDS if key in result}}


def azure_flexible_server_restart(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status")
    if action not in {"status", "restart"}:
        raise ValueError("action must be status or restart")
    server_args = _server_args(args)
    if action == "status":
        return azure_flexible_server_get(args)
    if not args.get("confirm", False):
        return {"available": True, "action": "restart", "changed": False,
                "confirm_required": True, "resource": {
                    "subscription": args["subscription"], "resource_group": args.get("resource_group"),
                    "name": args["name"]}}
    code, result = _run(["postgres", "flexible-server", "restart", *server_args, "--output", "json"], timeout=900)
    if code:
        return {"available": False, "action": "restart", "changed": False, "exit_code": code, **result}
    return {"available": True, "action": "restart", "changed": True,
            "resource": {"subscription": args["subscription"], "resource_group": args.get("resource_group"),
                         "name": args["name"]}, "result": result}


def azure_tenant_id(args: dict[str, Any]) -> dict[str, Any]:
    subscription = str(args.get("subscription") or "").strip()
    environment = str(args.get("environment") or "").strip()
    if not subscription and environment:
        suffix = "".join(char if char.isalnum() else "_" for char in environment).upper()
        subscription = os.environ.get(f"POSTGRES_COMMON_AZURE_SUBSCRIPTION_{suffix}", "").strip()
        if not subscription:
            return {"available": False, "environment": environment,
                    "reason": f"Set POSTGRES_COMMON_AZURE_SUBSCRIPTION_{suffix} or provide subscription"}
    arguments = ["account", "show"]
    if subscription:
        if subscription.startswith("-") or any(ord(char) < 32 for char in subscription):
            raise ValueError("subscription cannot start with '-' or contain control characters")
        arguments.extend(["--subscription", subscription])
    arguments.extend(["--output", "json"])
    code, result = _run(arguments)
    if code:
        return {"available": False, "environment": environment or None,
                "subscription": subscription or None, "exit_code": code, **result}
    if not isinstance(result, dict):
        return {"available": False, "reason": "Azure CLI returned an unexpected response"}
    allowed = {key: result[key] for key in ("id", "name", "tenantId", "state", "environmentName") if key in result}
    if not allowed.get("tenantId"):
        return {"available": False, "reason": "Azure CLI response did not include tenantId"}
    return {"available": True, "environment": environment or None,
            "subscription": allowed.get("id"), "tenant_id": allowed.get("tenantId"),
            "subscription_name": allowed.get("name"), "state": allowed.get("state"),
            "cloud": allowed.get("environmentName")}
