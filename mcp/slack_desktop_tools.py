from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any


_SLUG = re.compile(r"[#@]?[A-Za-z0-9._:-]{1,127}\Z")


def slack_desktop_post(args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 40000 or "\x00" in text:
        raise ValueError("text must contain 1 to 40000 characters and no NUL bytes")
    channel = str(args.get("channel") or "").strip()
    team = str(args.get("team") or "").strip()
    expect_name = str(args.get("expect_name") or "").strip()
    for field, value in (("channel", channel), ("team", team)):
        if value and not _SLUG.fullmatch(value):
            raise ValueError(f"{field} contains unsupported characters")
    if expect_name and (len(expect_name) > 256 or any(ord(ch) < 32 for ch in expect_name)):
        raise ValueError("expect_name must be at most 256 characters without controls")
    dry_run = bool(args.get("dry_run", False))
    payload = {"text": text, "channel": channel, "team": team or None,
               "expect_name": expect_name or None,
               "replace_draft": bool(args.get("replace_draft", False)),
               "dry_run": dry_run, "inspect": bool(args.get("inspect", False)),
               "relaunch_slack": bool(args.get("relaunch_slack", False))}
    result: dict[str, Any] = {"available": True, "sent": False, "dry_run": dry_run,
                              "channel": channel, "team": team or None,
                              "text_length": len(text)}
    if dry_run:
        return {**result, "preview": text}
    variable = "POSTGRES_COMMON_SLACK_DESKTOP_POST_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {**result, "available": False,
                "reason": f"Set {variable} to the configured Slack desktop bridge"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        completed = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   timeout=120, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {**result, "available": True, "timed_out": True, "output_suppressed": True}
    except OSError as exc:
        return {**result, "available": False,
                "reason": f"Slack desktop bridge could not start ({type(exc).__name__})"}
    if completed.returncode != 0:
        return {**result, "available": False, "exit_code": completed.returncode,
                "output_suppressed": True,
                "reason": "Slack desktop bridge failed; output was suppressed"}
    return {**result, "sent": not bool(args.get("inspect", False)),
            "inspected": bool(args.get("inspect", False)), "output_suppressed": True}
