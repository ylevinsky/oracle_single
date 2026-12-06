from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from aws_account_tools import _PROFILE_RE, _command


_WORKSPACE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_DB_RESOURCE_TYPES = {"aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance"}


def _backend_profile() -> str:
    profile = os.environ.get("POSTGRES_COMMON_TERRAFORM_AWS_PROFILE", "").strip()
    if not profile:
        profile = os.environ.get("AWS_PROFILE", "").strip()
    if profile and not _PROFILE_RE.fullmatch(profile):
        raise ValueError("configured Terraform AWS profile contains unsupported characters")
    return profile


def _endpoint(attributes: dict[str, Any]) -> tuple[str | None, int | None]:
    host = attributes.get("address")
    port = attributes.get("port")
    endpoint = attributes.get("endpoint")
    if isinstance(endpoint, str):
        match = re.fullmatch(r"([A-Za-z0-9.-]{1,253}):([0-9]{1,5})", endpoint)
        if match:
            endpoint_host, endpoint_port = match.groups()
            if not isinstance(host, str):
                host = endpoint_host
            if port is None:
                port = int(endpoint_port)
        elif not isinstance(host, str):
            host = endpoint
    if not isinstance(host, str):
        host = None
    if host and (len(host) > 253 or not re.fullmatch(r"[A-Za-z0-9.-]+", host)
                 or host.startswith((".", "-")) or host.endswith((".", "-")) or ".." in host):
        host = None
    if isinstance(port, str) and port.isdecimal():
        port = int(port)
    if not isinstance(port, int) or not 1 <= port <= 65535:
        port = None
    return host, port


def _resource_address(resource: dict[str, Any], instance: dict[str, Any]) -> str:
    parts = []
    module = resource.get("module")
    if isinstance(module, str) and re.fullmatch(r"(?:module\.[A-Za-z0-9_-]+(?:\[[^\]]+\])?\.)+", module + "."):
        parts.append(module.rstrip("."))
    kind, name = resource.get("type"), resource.get("name")
    if isinstance(kind, str) and isinstance(name, str):
        parts.append(f"{kind}.{name}")
    index = instance.get("index_key")
    if isinstance(index, (int, str)):
        rendered = json.dumps(index, ensure_ascii=False) if isinstance(index, str) else str(index)
        if parts:
            parts[-1] += f"[{rendered}]"
    return ".".join(parts)


def _extract(state: dict[str, Any], workspace: str,
             requested: list[str] | None) -> dict[str, Any]:
    resources = state.get("resources")
    if not isinstance(resources, list):
        return {"available": False, "workspace": workspace, "reason": "Terraform state has no resource list"}
    found = []
    identifiers_found: set[str] = set()
    for resource in resources:
        if not isinstance(resource, dict) or resource.get("type") not in _DB_RESOURCE_TYPES:
            continue
        instances = resource.get("instances")
        if not isinstance(instances, list):
            continue
        for instance in instances:
            if not isinstance(instance, dict) or not isinstance(instance.get("attributes"), dict):
                continue
            attributes = instance["attributes"]
            identifier = next((attributes.get(key) for key in (
                "identifier", "db_instance_identifier", "cluster_identifier", "id")
                if isinstance(attributes.get(key), str) and attributes.get(key)), None)
            if requested and identifier not in requested:
                continue
            host, port = _endpoint(attributes)
            if not host:
                continue
            kind = resource.get("type")
            item: dict[str, Any] = {"resource_address": _resource_address(resource, instance),
                                    "resource_type": kind, "identifier": identifier,
                                    "endpoint": host, "port": port}
            for key, output_key in (("engine", "engine"), ("engine_version", "engine_version"),
                                    ("cluster_identifier", "cluster_identifier")):
                value = attributes.get(key)
                if isinstance(value, str) and len(value) <= 128:
                    item[output_key] = value
            if kind == "aws_rds_cluster":
                reader = attributes.get("reader_endpoint")
                reader_host, _ = _endpoint({"address": reader}) if isinstance(reader, str) else (None, None)
                if reader_host:
                    item["reader_endpoint"] = reader_host
            found.append(item)
            if identifier:
                identifiers_found.add(identifier)
    missing = sorted(set(requested or []) - identifiers_found)
    return {"available": True, "workspace": workspace, "terraform_version": state.get("terraform_version"),
            "serial": state.get("serial"), "resources": found[:100], "resource_count": min(len(found), 100),
            "truncated": len(found) > 100,
            "requested_count": len(requested) if requested is not None else None,
            "missing_identifiers": missing}


def rds_endpoints_from_terraform_state(args: dict[str, Any]) -> dict[str, Any]:
    workspace = str(args["workspace"]).strip()
    if not _WORKSPACE_RE.fullmatch(workspace):
        raise ValueError("workspace contains unsupported characters")
    requested = args.get("db_instance_identifiers")
    if requested is not None:
        if not isinstance(requested, list) or not 1 <= len(requested) <= 50:
            raise ValueError("db_instance_identifiers must contain 1 to 50 values")
        if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", value)
               for value in requested):
            raise ValueError("db_instance_identifiers contains an invalid identifier")

    root_text = os.environ.get("POSTGRES_COMMON_TERRAFORM_DIR", "").strip()
    if not root_text:
        return {"available": False, "workspace": workspace,
                "reason": "Set POSTGRES_COMMON_TERRAFORM_DIR to the initialized Terraform stack directory"}
    root = Path(root_text).expanduser()
    if root.is_symlink() or not root.is_dir():
        return {"available": False, "workspace": workspace,
                "reason": "POSTGRES_COMMON_TERRAFORM_DIR must be a regular initialized directory"}
    root = root.resolve()
    executable = shutil.which("terraform") or shutil.which("tofu")
    if not executable:
        return {"available": False, "workspace": workspace, "reason": "Terraform/OpenTofu CLI was not found"}

    environment = os.environ.copy()
    environment.update({"TF_WORKSPACE": workspace, "TF_INPUT": "0", "TF_IN_AUTOMATION": "1"})
    for key in tuple(environment):
        if key == "TF_CLI_ARGS" or key.startswith("TF_CLI_ARGS_"):
            environment.pop(key, None)
    profile = _backend_profile()
    from tofu_tools import _is_s3_backend, _maybe_sso_login

    login_attempted = False
    if profile and _is_s3_backend(root):
        environment.update({"AWS_PROFILE": profile, "AWS_SDK_LOAD_CONFIG": "1"})
        if bool(args.get("auto_login", True)):
            login_attempted, error = _maybe_sso_login(profile, 300)
            if error:
                return {"available": False, "workspace": workspace, "aws_profile": profile, "reason": error,
                        "auto_login_attempted": login_attempted}
    command = _command(executable, ["state", "pull"])
    try:
        result = subprocess.run(command, cwd=root, env=environment, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
                                shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "workspace": workspace, "reason": "Terraform state pull timed out",
                "auto_login_attempted": login_attempted}
    except OSError as exc:
        return {"available": False, "workspace": workspace, "reason": type(exc).__name__,
                "auto_login_attempted": login_attempted}
    if result.returncode:
        return {"available": False, "workspace": workspace,
                "reason": f"Terraform state pull failed with exit code {result.returncode}; output suppressed",
                "auto_login_attempted": login_attempted}
    if len(result.stdout) > 50_000_000:
        return {"available": False, "workspace": workspace, "reason": "Terraform state exceeds 50 MB",
                "auto_login_attempted": login_attempted}
    try:
        state = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "workspace": workspace, "reason": "Terraform returned invalid state JSON",
                "auto_login_attempted": login_attempted}
    if not isinstance(state, dict):
        return {"available": False, "workspace": workspace, "reason": "Terraform returned an unexpected state object",
                "auto_login_attempted": login_attempted}
    result_data = _extract(state, workspace, requested)
    result_data["auto_login_attempted"] = login_attempted
    return result_data
