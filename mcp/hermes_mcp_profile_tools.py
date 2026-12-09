from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any

import yaml


_PROFILE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_CONFIG = 4 * 1024 * 1024


def _load_yaml(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_CONFIG:
        raise ValueError("Hermes config must be a bounded regular file")
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError(f"Hermes config could not be parsed ({type(exc).__name__})") from exc
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Hermes config root must be a YAML object")
    return value


def _write_yaml(path: Path, value: dict[str, Any]) -> None:
    content = yaml.safe_dump(value, allow_unicode=True, sort_keys=False, default_flow_style=False)
    encoded = content.encode("utf-8")
    if len(encoded) > _MAX_CONFIG:
        raise ValueError("updated Hermes config would exceed 4 MiB")
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def connect_hermes_expert_mcp(args: dict[str, Any]) -> dict[str, Any]:
    home = Path(args.get("home") or Path.home() / ".hermes").expanduser()
    source = Path(args.get("config_path") or os.environ.get("HERMES_EXPERT_MCP_CONFIG") or home / "config.yaml").expanduser()
    server_name = os.environ.get("HERMES_EXPERT_MCP_NAME", "expert").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", server_name):
        raise ValueError("HERMES_EXPERT_MCP_NAME must be a simple MCP server name")
    try:
        source_config = _load_yaml(source)
    except ValueError as exc:
        return {"available": False, "changed": False,
                "reason": f"Source Hermes config is unavailable ({exc})"}
    source_servers = source_config.get("mcp_servers")
    if not isinstance(source_servers, dict) or not isinstance(source_servers.get(server_name), dict):
        return {"available": False, "changed": False, "server": server_name,
                "reason": "Source Hermes config does not contain the selected specialist MCP server"}
    server_config = source_servers[server_name]
    profiles_root = home / "profiles"
    targets: list[tuple[str, Path]] = [("default", home / "config.yaml")]
    if profiles_root.is_dir() and not profiles_root.is_symlink():
        for path in sorted(profiles_root.iterdir(), key=lambda item: item.name.casefold()):
            config_path = path / "config.yaml"
            if _PROFILE.fullmatch(path.name) and path.is_dir() and not path.is_symlink() and config_path.is_file() and not config_path.is_symlink():
                targets.append((path.name, config_path))
    unique: dict[str, tuple[str, Path]] = {}
    for profile, path in targets:
        unique[str(path.resolve()).casefold()] = (profile, path)
    targets = list(unique.values())
    plan: list[dict[str, Any]] = []
    parsed: list[tuple[str, Path, dict[str, Any]]] = []
    for profile, path in targets:
        try:
            config = _load_yaml(path) if path.exists() else {}
        except ValueError as exc:
            plan.append({"profile": profile, "path": str(path), "action": "skip_invalid_config",
                         "reason": str(exc)})
            continue
        servers = config.get("mcp_servers")
        if servers is not None and not isinstance(servers, dict):
            plan.append({"profile": profile, "path": str(path), "action": "skip_invalid_mcp_servers"})
            continue
        servers = servers or {}
        previous = servers.get(server_name)
        if previous == server_config:
            action = "already_connected"
        else:
            action = "add" if previous is None else "update"
        plan.append({"profile": profile, "path": str(path), "action": action})
        parsed.append((profile, path, config))
    planned = [item for item in plan if item["action"] in {"add", "update"}]
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if dry_run or not confirm:
        return {"available": True, "server": server_name, "dry_run": True,
                "confirm_required": bool(planned) and not confirm,
                "profiles_scanned": len(plan), "planned": len(planned), "profiles": plan,
                "message": "MCP server configuration values are not returned."}
    changed: list[str] = []
    failures: list[dict[str, str]] = []
    for profile, path, config in parsed:
        servers = config.setdefault("mcp_servers", {})
        if servers.get(server_name) == server_config:
            continue
        servers[server_name] = server_config
        try:
            _write_yaml(path, config)
            changed.append(profile)
        except (OSError, ValueError) as exc:
            failures.append({"profile": profile, "error_type": type(exc).__name__})
    return {"available": not failures, "server": server_name, "dry_run": False,
            "changed": bool(changed), "profiles_updated": changed, "failures": failures,
            "profiles_scanned": len(plan)}


def disconnect_hermes_default_mcp(args: dict[str, Any]) -> dict[str, Any]:
    home = Path(args.get("home") or Path.home() / ".hermes").expanduser()
    server_name = os.environ.get("HERMES_DEFAULT_MCP_NAME", "myoracle").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", server_name):
        raise ValueError("HERMES_DEFAULT_MCP_NAME must be a simple MCP server name")
    targets: list[tuple[str, Path]] = [("default", home / "config.yaml")]
    profiles_root = home / "profiles"
    if profiles_root.is_dir() and not profiles_root.is_symlink():
        for path in sorted(profiles_root.iterdir(), key=lambda item: item.name.casefold()):
            config_path = path / "config.yaml"
            if _PROFILE.fullmatch(path.name) and path.is_dir() and not path.is_symlink() and config_path.is_file() and not config_path.is_symlink():
                targets.append((path.name, config_path))
    plans: list[dict[str, Any]] = []
    parsed: list[tuple[str, Path, dict[str, Any]]] = []
    for profile, path in targets:
        if not path.exists():
            plans.append({"profile": profile, "path": str(path), "action": "skip_missing"})
            continue
        try:
            config = _load_yaml(path)
        except ValueError as exc:
            plans.append({"profile": profile, "path": str(path), "action": "skip_invalid_config",
                          "reason": str(exc)})
            continue
        servers = config.get("mcp_servers")
        if servers is None:
            plans.append({"profile": profile, "path": str(path), "action": "already_disconnected"})
        elif not isinstance(servers, dict):
            plans.append({"profile": profile, "path": str(path), "action": "skip_invalid_mcp_servers"})
        elif server_name not in servers:
            plans.append({"profile": profile, "path": str(path), "action": "already_disconnected"})
        else:
            plans.append({"profile": profile, "path": str(path), "action": "remove"})
            parsed.append((profile, path, config))
    planned = [item for item in plans if item["action"] == "remove"]
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if dry_run or not confirm:
        return {"available": True, "server": server_name, "dry_run": True,
                "confirm_required": bool(planned) and not confirm,
                "profiles_scanned": len(plans), "planned": len(planned), "profiles": plans}
    changed: list[str] = []
    failures: list[dict[str, str]] = []
    for profile, path, config in parsed:
        config["mcp_servers"].pop(server_name, None)
        try:
            _write_yaml(path, config)
            changed.append(profile)
        except (OSError, ValueError) as exc:
            failures.append({"profile": profile, "error_type": type(exc).__name__})
    return {"available": not failures, "server": server_name, "dry_run": False,
            "changed": bool(changed), "profiles_updated": changed, "failures": failures,
            "profiles_scanned": len(plans)}
