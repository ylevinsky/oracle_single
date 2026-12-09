from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


_RULE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _merge_fragment(current: dict[str, Any], fragment: dict[str, Any]) -> dict[str, Any]:
    merged = dict(current)
    for key, value in fragment.items():
        if key not in merged:
            merged[key] = value
        elif isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _merge_fragment(merged[key], value)
        elif merged[key] == value:
            continue
        else:
            raise ValueError(f"hook fragment conflicts with existing key: {key}")
    return merged


def _terminal_approval(hook_text: str, rule_text: str, timeout: int) -> bool:
    if os.name != "posix" or not Path("/usr/bin/osascript").is_file():
        return False
    message = "Review the exact hook and rule below. Approve to add them.\n\nHOOK:\n" + hook_text + "\n\nRULE:\n" + rule_text
    # AppleScript source is passed as argv, so user text is never interpolated into code.
    script = (
        "on run argv\n"
        "set dialogText to item 1 of argv\n"
        "try\n"
        "display dialog dialogText with title \"Add global hook and rule\" buttons {\"Cancel\", \"Add exactly this text\"} default button \"Cancel\" giving up after "
        + str(timeout)
        + "\n"
        "if gave up of result then return \"timeout\"\n"
        "return button returned of result\n"
        "on error number -128\nreturn \"Cancel\"\nend try\n"
        "end run"
    )
    try:
        result = subprocess.run(["/usr/bin/osascript", "-e", script, message],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout + 10,
                                check=False, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "Add exactly this text"


def add_global_hook_and_rule(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("cancellation_only"):
        return {"cancelled": False, "status": "no_matching_interactive_request",
                "message": "This server has no pending interactive request to cancel."}
    hook_text = args.get("hook_text", "")
    rule_text = args.get("rule_text", "")
    rule_name = args.get("rule_name", "")
    description = args.get("rule_description", "")
    if not isinstance(hook_text, str) or len(hook_text.encode("utf-8")) > 65536:
        raise ValueError("hook_text must be a string of at most 65536 UTF-8 bytes")
    if not isinstance(rule_text, str) or len(rule_text.encode("utf-8")) > 262144:
        raise ValueError("rule_text must be a string of at most 262144 UTF-8 bytes")
    if not isinstance(rule_name, str) or not _RULE_NAME.fullmatch(rule_name):
        raise ValueError("rule_name must be 2-63 lowercase letters, digits, and hyphens")
    if not isinstance(description, str) or len(description) > 500:
        raise ValueError("rule_description must be a string of at most 500 characters")
    timeout = args.get("timeout_seconds", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 5 <= timeout <= 300:
        raise ValueError("timeout_seconds must be an integer from 5 through 300")
    if args.get("remove_hook_command"):
        return {"available": False, "reason": "remove_hook_command is not supported by this add-only operation"}
    try:
        fragment = json.loads(hook_text) if hook_text.strip() else {}
    except json.JSONDecodeError as exc:
        raise ValueError("hook_text must be a JSON object containing the hook configuration fragment") from exc
    if not isinstance(fragment, dict):
        raise ValueError("hook_text must decode to a JSON object")

    root = Path.home() / ".codex"
    hooks_path = root / "hooks.json"
    rule_path = root / "rules" / (rule_name + ".md")
    if hooks_path.is_symlink() or rule_path.is_symlink():
        return {"available": False, "reason": "Target configuration path must not be a symbolic link"}
    if rule_path.exists():
        return {"available": False, "reason": "A rule with this name already exists", "rule_path": str(rule_path)}
    try:
        existing = json.loads(hooks_path.read_text(encoding="utf-8")) if hooks_path.exists() else {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"available": False, "reason": f"Existing hooks configuration is unreadable ({type(exc).__name__})"}
    if not isinstance(existing, dict):
        return {"available": False, "reason": "Existing hooks configuration must be a JSON object"}
    merged = _merge_fragment(existing, fragment)
    rule_body = rule_text if rule_text.endswith("\n") or not rule_text else rule_text + "\n"
    rule_content = f"---\nname: {rule_name}\ndescription: {description}\n---\n\n{rule_body}"
    plan = {"hooks_path": str(hooks_path), "rule_path": str(rule_path),
            "hook_fragment_bytes": len(hook_text.encode("utf-8")),
            "rule_bytes": len(rule_content.encode("utf-8"))}
    if args.get("dry_run", True):
        return {"available": True, "dry_run": True, "plan": plan,
                "message": "Preview only; set dry_run=false and confirm=true to request approval and apply."}
    if not args.get("confirm", False):
        return {"available": True, "dry_run": True, "confirm_required": True, "plan": plan}
    if args.get("interactive", False):
        if not _terminal_approval(hook_text, rule_text, timeout):
            return {"available": False, "cancelled": True, "plan": plan,
                    "reason": "Interactive approval was cancelled, timed out, or is unavailable on this host"}
    elif not args.get("confirm", False):
        return {"available": True, "dry_run": True, "confirm_required": True, "plan": plan}

    old_hooks = hooks_path.read_text(encoding="utf-8") if hooks_path.exists() else None
    hooks_written = False
    try:
        _atomic_write(hooks_path, json.dumps(merged, ensure_ascii=False, indent=2) + "\n")
        hooks_written = True
        _atomic_write(rule_path, rule_content)
    except OSError as exc:
        if hooks_written:
            try:
                if old_hooks is None:
                    hooks_path.unlink(missing_ok=True)
                else:
                    _atomic_write(hooks_path, old_hooks)
            except OSError:
                pass
        return {"available": False, "plan": plan,
                "reason": f"Could not write hook and rule files ({type(exc).__name__})"}
    return {"available": True, "dry_run": False, "changed": True, "plan": plan,
            "message": "Hook fragment merged and rule created after confirmation."}
