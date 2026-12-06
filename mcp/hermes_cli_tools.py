from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from hermes_update_tools import _run


_SENSITIVE_ARG_RE = re.compile(r"(?i)^--?(?:api[-_]?key|token|password|secret|credential)(?:=|$)")
_TRANSIENT_RE = re.compile(
    r"(?i)temporarily unavailable|try again|rate.?limit|too many requests|"
    r"connection reset|connection refused|timed? out|econnreset|eai_again|503|502|504"
)
_BENIGN_OPTION_RE = re.compile(r"(?i)(?:unknown option|unrecognized arguments?):?\s*['\"]?(--no-color|--no-ansi)['\"]?")
_SECRET_OUTPUT_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|credential)\s*[:=]\s*([^\s,;]+)"
)


def _sanitize_argv(argv: list[str]) -> list[str]:
    result = []
    redact_next = False
    for arg in argv:
        if redact_next:
            result.append("[REDACTED]")
            redact_next = False
            continue
        if _SENSITIVE_ARG_RE.match(arg):
            if "=" in arg:
                result.append(arg.split("=", 1)[0] + "=[REDACTED]")
            else:
                result.append(arg)
                redact_next = True
        else:
            result.append(arg[:500])
    return result


def _repair_argv(argv: list[str], output: str) -> list[str] | None:
    match = _BENIGN_OPTION_RE.search(output)
    if not match:
        return None
    option = match.group(1)
    repaired = [arg for arg in argv if arg != option and not arg.startswith(option + "=")]
    return repaired if repaired != argv else None


def hermes_cli_run(args: dict[str, Any]) -> dict[str, Any]:
    """Run bounded Hermes CLI arguments with explicit confirmation and safe retries."""
    argv = args.get("argv")
    if not isinstance(argv, list) or not argv or len(argv) > 100:
        raise ValueError("argv must contain between 1 and 100 Hermes CLI arguments")
    if any(not isinstance(item, str) or not item or len(item) > 4096 or "\x00" in item for item in argv):
        raise ValueError("each argv item must be a non-empty string of at most 4096 characters")
    argv = list(argv)
    for index, item in enumerate(argv):
        if _SENSITIVE_ARG_RE.match(item):
            raise ValueError("pass secrets through the Hermes environment or credential store, not argv")
        if index and _SENSITIVE_ARG_RE.match(argv[index - 1]):
            raise ValueError("pass secrets through the Hermes environment or credential store, not argv")
    attempts = max(1, min(int(args.get("max_attempts", 3)), 5))
    timeout = max(1, min(int(args.get("timeout_seconds", 180)), 300))
    expected = str(args.get("expect") or "")
    if len(expected) > 500:
        raise ValueError("expect pattern is limited to 500 characters")
    try:
        expected_re = re.compile(expected) if expected else None
    except re.error:
        raise ValueError("expect must be a valid regular expression") from None
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    executable_name = os.environ.get("HERMES_CLI_PATH", "hermes")
    executable = shutil.which(executable_name)
    if not executable:
        return {"available": False, "attempts": [],
                "reason": "Hermes CLI was not found; set HERMES_CLI_PATH if it is installed under another name"}
    safe_command = [Path(executable).name, *_sanitize_argv(argv)]
    if dry_run or not confirm:
        return {"available": True, "executed": False, "dry_run": dry_run,
                "confirm": confirm, "command": safe_command,
                "reason": "Set dry_run=false and confirm=true to execute Hermes CLI arguments"}
    attempts_log: list[dict[str, Any]] = []
    current_argv = argv
    repaired = False
    for attempt in range(1, attempts + 1):
        result = _run(executable, current_argv, timeout)
        if not result.get("available"):
            attempts_log.append({"attempt": attempt, "available": False,
                                 "reason": result.get("reason", "Hermes command failed to start")})
            break
        output = str(result.get("output") or "")
        output = _SECRET_OUTPUT_RE.sub(r"\1=[REDACTED]", output)
        matched = bool(expected_re.search(output)) if expected_re else None
        attempt_row = {"attempt": attempt, "exit_code": result.get("exit_code"),
                       "expect_matched": matched, "output": output[:20_000],
                       "truncated": bool(result.get("truncated"))}
        attempts_log.append(attempt_row)
        if result.get("exit_code") == 0 and matched is not False:
            break
        if attempt < attempts:
            fixed = _repair_argv(current_argv, output)
            if fixed is not None and not repaired:
                current_argv = fixed
                repaired = True
                continue
            if _TRANSIENT_RE.search(output):
                time.sleep(min(0.5 * (2 ** (attempt - 1)), 4.0))
                continue
        break
    final = attempts_log[-1] if attempts_log else {}
    succeeded = final.get("exit_code") == 0 and final.get("expect_matched") is not False
    return {"available": True, "executed": True, "succeeded": succeeded,
            "attempt_count": len(attempts_log), "max_attempts": attempts,
            "repaired_invocation": repaired,
            "command": [Path(executable).name, *_sanitize_argv(current_argv)],
            "attempts": attempts_log,
            "reason": None if succeeded else "Hermes command failed or did not match the expected output"}
