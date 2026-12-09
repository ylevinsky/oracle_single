from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from super_mcp_package_tools import _atomic_json


def _expert_entries(document: Any) -> list[tuple[Any, Any, dict[str, Any], str]]:
    found: list[tuple[Any, Any, dict[str, Any], str]] = []
    seen: set[tuple[int, str]] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).casefold() in {"packages", "servers", "mcpservers", "package_configs", "packageconfigs"}:
                    entries = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
                    for item_key, entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        tags = entry.get("tags", entry.get("categories", []))
                        marked = entry.get("expert") is True or entry.get("expert_enabled") is True
                        if isinstance(tags, list):
                            marked = marked or any(isinstance(tag, str) and tag.casefold() in {"expert", "specialist"} for tag in tags)
                        if not marked:
                            continue
                        label = next((str(entry[k]) for k in ("package", "package_id", "packageId", "id", "name") if entry.get(k)), str(item_key))
                        identity = (id(value), str(item_key))
                        if identity not in seen:
                            seen.add(identity)
                            found.append((value, item_key, entry, label))
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(document)
    return found


def expert_package_config(args: dict[str, Any]) -> dict[str, Any]:
    path = Path(os.environ.get("SUPER_MCP_CONFIG_PATH") or Path.home() / ".super-mcp" / "config.json").expanduser()
    dry_run = bool(args.get("dry_run", True))
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
        return {"available": False, "configured": False, "changed": False,
                "reason": "Configured Super-MCP JSON file was not found as a regular file"}
    if path.stat().st_size > 16 * 1024 * 1024:
        return {"available": False, "configured": False, "changed": False,
                "reason": "Super-MCP config exceeds the 16 MiB limit"}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"available": False, "configured": False, "changed": False,
                "reason": f"Super-MCP config could not be read ({type(exc).__name__})"}
    entries = _expert_entries(document)
    plan = [{"package": label, "enabled": bool(entry.get("enabled", False)), "expert_enabled": bool(entry.get("expert_enabled", entry.get("expert", False)))}
            for _, _, entry, label in entries]
    changes = [row["package"] for row in plan if not row["expert_enabled"]]
    preview = {"available": True, "configured": bool(entries), "path": str(path),
               "dry_run": True, "packages": plan, "would_enable": changes,
               "changed": False}
    if not changes or dry_run or not bool(args.get("confirm", False)):
        if changes and not bool(args.get("confirm", False)):
            preview["confirm_required"] = True
        return preview
    for _, _, entry, _ in entries:
        entry["expert_enabled"] = True
    try:
        _atomic_json(path, document)
    except (OSError, ValueError) as exc:
        return {"available": False, "configured": bool(entries), "changed": False,
                "reason": f"Super-MCP config update failed ({type(exc).__name__})"}
    return {**preview, "configured": True, "dry_run": False, "changed": True,
            "updated_count": len(changes)}
