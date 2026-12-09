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
    def invoke(action: str) -> tuple[dict[str, Any] | None, str | None]:
        request_payload = {**payload, "action": action}
        try:
            completed = subprocess.run([*command, "--json-stdin"], input=json.dumps(request_payload).encode("utf-8"),
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       timeout=120, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return None, "Slack desktop bridge timed out"
        except OSError as exc:
            return None, f"Slack desktop bridge could not start ({type(exc).__name__})"
        if completed.returncode != 0:
            return None, "Slack desktop bridge failed; output was suppressed"
        if len(completed.stdout) > 256 * 1024:
            return None, "Slack desktop bridge response exceeded the size limit"
        try:
            response = json.loads(completed.stdout.decode("utf-8"))
        except (UnicodeError, ValueError):
            return None, "Slack desktop bridge returned invalid JSON"
        return (response, None) if isinstance(response, dict) else (None, "Slack desktop bridge returned an unexpected response")

    if bool(args.get("inspect", False)):
        response, error = invoke("inspect")
        if error:
            return {**result, "available": False, "reason": error, "output_suppressed": True}
        return {**result, "inspected": bool(response.get("available", True)),
                "user_name": str(response.get("user_name") or response.get("name") or "")[:256] or None,
                "team": str(response.get("team") or response.get("team_name") or "")[:256] or None,
                "output_suppressed": True}

    identity, error = invoke("inspect")
    if error:
        return {**result, "available": False, "reason": error, "output_suppressed": True}
    identity_name = str(identity.get("user_name") or identity.get("name") or "").strip()
    identity_team = str(identity.get("team") or identity.get("team_name") or "").strip()
    if not identity_name or (expect_name and identity_name.casefold() != expect_name.casefold()):
        return {**result, "available": False, "reason": "Active Slack user did not match expect_name",
                "output_suppressed": True}
    if team and identity_team.casefold() != team.casefold():
        return {**result, "available": False, "reason": "Active Slack team did not match team",
                "output_suppressed": True}
    response, error = invoke("send")
    if error:
        return {**result, "available": False, "reason": error, "output_suppressed": True}
    sent = response.get("sent") is True
    return {**result, "available": bool(response.get("available", True)), "sent": sent,
            "user_name": identity_name[:256], "team": identity_team[:256] or None,
            "timestamp": str(response.get("timestamp") or "")[:64] or None,
            "output_suppressed": True,
            "reason": None if sent else "Slack desktop bridge did not confirm that the message was sent"}
