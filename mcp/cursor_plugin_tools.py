from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any


_KEY_PREFIX = "cursor.plugins.installedIds."


def _state_db() -> Path:
    home = Path.home()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    elif __import__("sys").platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    return base / "Cursor" / "User" / "globalStorage" / "state.vscdb"


def _entry_id(entry: Any) -> str | None:
    value = entry.get("id") if isinstance(entry, dict) else entry
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and value.isdecimal():
        return value
    return None


def _rows_for_scope(connection: sqlite3.Connection, scope: str, team_id: str,
                    workspace: str) -> list[tuple[str, str]]:
    prefix = _KEY_PREFIX + team_id + "|"
    rows = connection.execute("SELECT key,value FROM ItemTable WHERE substr(key,1,?)=? ORDER BY key",
                              (len(prefix), prefix)).fetchall()
    selected = []
    for key, value in rows:
        suffix = key[len(prefix):] if key.startswith(prefix) else ""
        if scope == "all" or (scope == "global" and suffix == "no-workspace") or (scope == "workspace" and suffix == workspace):
            selected.append((key, value))
    return selected


def cursor_plugin_toggle(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status").casefold()
    scope = str(args.get("scope") or "global").casefold()
    plugin = str(args.get("plugin") or "").strip()
    team_id = str(args.get("team_id") or "no-team").strip()
    if action not in {"status", "enable", "disable"}:
        raise ValueError("action must be status, enable, or disable")
    if scope not in {"global", "workspace", "all"}:
        raise ValueError("scope must be global, workspace, or all")
    if not re.fullmatch(r"[0-9]{1,20}", plugin):
        raise ValueError("plugin must be the numeric Cursor marketplace plugin ID")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", team_id):
        raise ValueError("team_id must be a simple team identifier")
    database = _state_db()
    if database.is_symlink() or not database.is_file():
        return {"available": True, "action": action, "plugin": plugin,
                "scope": scope, "enabled": None, "changed": False,
                "reason": "Cursor plugin state database was not found"}
    workspace = Path.cwd().resolve().as_uri()
    dry_run = bool(args.get("dry_run", True))
    if action != "status" and (dry_run or not args.get("confirm", False)):
        preview = True
    else:
        preview = False
    try:
        connection = sqlite3.connect(
            f"file:{database.as_posix()}?mode={'ro' if action == 'status' or preview else 'rw'}",
            uri=True, timeout=5, isolation_level=None)
        connection.execute("PRAGMA busy_timeout=5000")
        try:
            if not preview and action != "status":
                connection.execute("BEGIN IMMEDIATE")
            rows = _rows_for_scope(connection, scope, team_id, workspace)
            if not rows:
                if not preview and action != "status":
                    connection.rollback()
                return {"available": True, "action": action, "plugin": plugin,
                        "scope": scope, "enabled": None,
                        "changed": False, "reason": "No Cursor plugin state row matches this scope",
                        "workspace_uri": workspace if scope != "global" else None}
            decoded: list[tuple[str, list[Any], bool]] = []
            for key, raw in rows:
                try:
                    value = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    raise ValueError("Cursor plugin state contains invalid JSON; no changes were made")
                if not isinstance(value, list):
                    raise ValueError("Cursor plugin state is not a JSON list; no changes were made")
                enabled = any(_entry_id(entry) == plugin for entry in value)
                decoded.append((key, value, enabled))
            enabled_any = any(item[2] for item in decoded)
            if action == "status":
                connection.close()
                return {"available": True, "action": action, "plugin": plugin,
                        "scope": scope, "enabled": enabled_any,
                        "rows": [{"state_key": key, "enabled": enabled}
                                 for key, _, enabled in decoded]}
            if preview:
                connection.close()
                return {"available": True, "action": action, "plugin": plugin,
                        "scope": scope, "dry_run": True,
                        "confirm_required": not bool(args.get("confirm", False)),
                        "currently_enabled": enabled_any,
                        "state_keys": [key for key, _, _ in decoded]}
            changed = False
            for key, value, enabled in decoded:
                if action == "disable" and enabled:
                    value = [entry for entry in value if _entry_id(entry) != plugin]
                    changed = True
                elif action == "enable" and not enabled:
                    value.append({"id": int(plugin), "sources": ["user"]})
                    changed = True
                if (action == "enable" and not enabled) or (action == "disable" and enabled):
                    connection.execute("UPDATE ItemTable SET value=? WHERE key=?",
                                       (json.dumps(value, separators=(",", ":")), key))
            connection.commit()
            connection.close()
            return {"available": True, "action": action, "plugin": plugin,
                    "scope": scope, "dry_run": False, "changed": changed,
                    "enabled": action == "enable" if changed else enabled_any,
                    "state_keys_updated": sum(1 for _, _, enabled in decoded
                                               if (action == "enable" and not enabled) or
                                               (action == "disable" and enabled))}
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            connection.close()
            raise
    except sqlite3.Error as exc:
        return {"available": False, "action": action, "plugin": plugin,
                "scope": scope, "changed": False,
                "reason": f"Cursor plugin state could not be accessed ({type(exc).__name__})"}
