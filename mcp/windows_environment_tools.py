from __future__ import annotations

import ctypes
import os
import re
from typing import Any


_ENVIRONMENT_KEY = r"Environment"


def set_gui_login_env(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    value = args.get("value")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name):
        raise ValueError("name must be a simple Windows environment variable name")
    if name.casefold() in {"path", "pathext", "comspec", "userprofile", "systemroot"}:
        raise ValueError("this Windows system variable cannot be replaced by this tool")
    if not isinstance(value, str) or "\x00" in value or len(value) > 32767:
        raise ValueError("value must be a string of at most 32767 characters without NUL bytes")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    result = {"available": True, "name": name, "value_set": False,
              "value_length": len(value), "dry_run": dry_run, "changed": False}
    if dry_run or not confirm:
        result["confirm_required"] = not confirm
        result["message"] = "Preview only; set dry_run=false and confirm=true to update the current user's GUI-session environment"
        return result
    if os.name != "nt":
        return {**result, "available": False,
                "reason": "The GUI-session environment registry is available only on Windows"}
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _ENVIRONMENT_KEY, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
            previous = None
            try:
                previous, _ = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                pass
            if previous == value:
                return {**result, "dry_run": False, "value_set": True,
                        "changed": False, "message": "The GUI-session environment variable already has the requested value"}
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    except OSError as exc:
        return {**result, "available": False,
                "reason": f"Could not update the current user's environment registry ({type(exc).__name__})"}
    broadcast_sent = False
    try:
        result_code = ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, None)
        broadcast_sent = bool(result_code)
    except (AttributeError, OSError):
        pass
    return {**result, "dry_run": False, "value_set": True, "changed": True,
            "broadcast_sent": broadcast_sent,
            "message": "Updated the user's GUI-session environment without returning the value"}
