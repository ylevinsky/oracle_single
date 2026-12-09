from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any


_COLLECTIONS = {"packages", "servers", "mcpservers", "package_configs", "packageconfigs"}
_ID_FIELDS = ("package", "package_id", "packageId", "id", "name")


def _find_packages(root: Any, requested: str) -> list[tuple[Any, Any, Any, str]]:
    matches: list[tuple[Any, Any, Any, str]] = []
    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).casefold() in _COLLECTIONS:
                    if isinstance(value, dict):
                        for package_key, package_value in value.items():
                            if (str(package_key) == requested or
                                isinstance(package_value, dict) and any(str(package_value.get(field, "")) == requested for field in _ID_FIELDS)):
                                matches.append((value, package_key, package_value, str(package_key)))
                    elif isinstance(value, list):
                        for index, package_value in enumerate(value):
                            if isinstance(package_value, dict) and any(str(package_value.get(field, "")) == requested for field in _ID_FIELDS):
                                matches.append((value, index, package_value, requested))
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(root)
    unique: dict[tuple[int, str], tuple[Any, Any, Any, str]] = {}
    for match in matches:
        unique[(id(match[0]), str(match[1]))] = match
    return list(unique.values())


def _atomic_json(path: Path, document: Any) -> None:
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("Super-MCP config must not be a symbolic link or junction")
    encoded = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(encoded) > 16 * 1024 * 1024:
        raise ValueError("Super-MCP config exceeds the 16 MiB limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def super_mcp_package(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status").casefold()
    package = str(args.get("package") or "").strip()
    if action not in {"status", "enable", "disable", "remove"}:
        raise ValueError("action must be status, enable, disable, or remove")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@/-]{0,127}", package):
        raise ValueError("package must be a simple configured package identifier")
    home = Path.home()
    path = Path(os.environ.get("SUPER_MCP_CONFIG_PATH") or home / ".super-mcp" / "config.json").expanduser()
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
        return {"available": False, "action": action, "package": package,
                "configured": False, "changed": False,
                "reason": "Configured Super-MCP JSON file was not found as a regular file"}
    if path.stat().st_size > 16 * 1024 * 1024:
        return {"available": False, "action": action, "package": package,
                "changed": False, "reason": "Super-MCP config exceeds the 16 MiB limit"}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"available": False, "action": action, "package": package,
                "changed": False, "reason": f"Super-MCP config could not be read ({type(exc).__name__})"}
    matches = _find_packages(document, package)
    if len(matches) != 1:
        return {"available": len(matches) == 0, "action": action, "package": package,
                "configured": False, "changed": False,
                "reason": "Package was not found" if not matches else "Package identifier matched multiple config entries"}
    collection, key, entry, matched_name = matches[0]
    enabled = entry.get("enabled") if isinstance(entry, dict) else None
    if action == "status":
        return {"available": True, "action": action, "package": matched_name,
                "configured": True, "enabled": enabled if isinstance(enabled, bool) else None,
                "path": str(path)}
    desired = {"enable": True, "disable": False}.get(action)
    if action != "remove" and not isinstance(entry, dict):
        return {"available": False, "action": action, "package": matched_name,
                "configured": True, "changed": False,
                "reason": "Package entry is not an object that supports an enabled setting"}
    if action == "remove":
        summary = {"action": action, "package": matched_name, "path": str(path),
                   "would_remove": True}
    else:
        summary = {"action": action, "package": matched_name, "path": str(path),
                   "current_enabled": enabled if isinstance(enabled, bool) else None,
                   "desired_enabled": desired}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "action": action, "package": matched_name,
                "configured": True, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)),
                "changed": False, "plan": summary}
    if action == "remove":
        if isinstance(collection, dict):
            del collection[key]
        else:
            collection.pop(key)
    else:
        entry["enabled"] = desired
    try:
        _atomic_json(path, document)
    except (OSError, ValueError) as exc:
        return {"available": False, "action": action, "package": matched_name,
                "configured": True, "changed": False,
                "reason": f"Super-MCP config update failed ({type(exc).__name__})"}
    return {"available": True, "action": action, "package": matched_name,
            "configured": action != "remove", "enabled": desired if action != "remove" else None,
            "changed": True, "dry_run": False, "path": str(path)}
