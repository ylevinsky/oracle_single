from __future__ import annotations

import json
import re
import shutil
import time
from typing import Any

from aws_account_tools import _identity, _resolve_project, _run


def ssm_run_shell_on_instance(args: dict[str, Any]) -> dict[str, Any]:
    instance_id = str(args.get("instance_id") or "").strip()
    if not re.fullmatch(r"i-[0-9a-f]{8}(?:[0-9a-f]{9})?", instance_id):
        raise ValueError("instance_id must be a valid EC2 instance ID")
    commands = args.get("commands")
    if not isinstance(commands, list) or not commands or len(commands) > 50:
        raise ValueError("commands must contain between 1 and 50 shell command strings")
    if any(not isinstance(command, str) or not command.strip() or len(command) > 8192 or "\x00" in command
           for command in commands):
        raise ValueError("each command must contain 1 to 8192 characters and no NUL bytes")
    project = str(args.get("project_name") or "").strip()
    if project not in {"private-choice-1", "private-choice-2", "private-choice-3"}:
        raise ValueError("project_name must be one of the documented AWS project aliases")
    profile, region, error = _resolve_project(project, str(args.get("profile") or "").strip(),
                                               str(args.get("region") or "").strip())
    if error or not profile or not region:
        return {"available": False, "submitted": False, "reason": error or "AWS project profile is unavailable"}
    try:
        wait_timeout = max(0.0, min(900.0, float(args.get("wait_timeout_s", 90))))
    except (TypeError, ValueError):
        raise ValueError("wait_timeout_s must be numeric") from None
    aws = shutil.which("aws") or shutil.which("aws.cmd")
    if not aws:
        return {"available": False, "submitted": False, "reason": "AWS CLI was not found"}
    _, identity_error, login_attempted = _identity(aws, profile, region, False)
    if identity_error:
        return {"available": False, "submitted": False, "reason": identity_error,
                "auto_login_attempted": login_attempted}

    def run(arguments: list[str], timeout: int = 45) -> tuple[dict[str, Any] | None, str | None]:
        return _run(aws, arguments, profile, region, timeout)

    response, error = run(["ssm", "describe-instance-information", "--filters",
                           f"Key=InstanceIds,Values={instance_id}", "--max-results", "10"])
    if error:
        return {"available": False, "submitted": False, "reason": error}
    rows = response.get("InstanceInformationList") if isinstance(response, dict) else None
    node = next((row for row in rows if isinstance(row, dict) and row.get("InstanceId") == instance_id), None) if isinstance(rows, list) else None
    if not node or node.get("PingStatus") != "Online":
        return {"available": True, "submitted": False, "instance_id": instance_id,
                "reason": "The exact EC2 instance is not online as an SSM managed node"}
    parameters = json.dumps({"commands": commands}, separators=(",", ":"))
    submitted, error = run(["ssm", "send-command", "--instance-ids", instance_id,
                            "--document-name", "AWS-RunShellScript", "--parameters", parameters,
                            "--comment", "postgres-common confirmed SSM shell request"], 60)
    if error:
        return {"available": False, "submitted": False, "reason": error}
    metadata = submitted.get("Command") if isinstance(submitted, dict) else None
    command_id = str(metadata.get("CommandId") or "") if isinstance(metadata, dict) else ""
    if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", command_id):
        return {"available": False, "submitted": False, "reason": "SSM returned no valid command ID"}
    result: dict[str, Any] = {"available": True, "submitted": True, "command_id": command_id,
                              "instance_id": instance_id, "profile": profile, "region": region,
                              "status": "submitted", "completed": False}
    if wait_timeout <= 0:
        return result
    deadline = time.monotonic() + wait_timeout
    terminal = {"Success", "Cancelled", "TimedOut", "Failed", "Cancelling"}
    while time.monotonic() < deadline:
        invocation, error = run(["ssm", "get-command-invocation", "--command-id", command_id,
                                 "--instance-id", instance_id], 30)
        if error:
            return {**result, "reason": error}
        status = str((invocation or {}).get("Status") or "Unknown")
        if status in terminal:
            from database_registry_tools import _redact
            stdout = str((invocation or {}).get("StandardOutputContent") or "")
            stderr = str((invocation or {}).get("StandardErrorContent") or "")
            return {**result, "status": status, "completed": True,
                    "response_code": (invocation or {}).get("ResponseCode"),
                    "stdout": _redact(stdout[:20000]), "stderr": _redact(stderr[:10000]),
                    "stdout_truncated": len(stdout) > 20000, "stderr_truncated": len(stderr) > 10000}
        time.sleep(min(2.0, max(0.0, deadline - time.monotonic())))
    return {**result, "timed_out": True, "status": "in_progress",
            "reason": "SSM command remains active; use command_id and instance_id to retrieve its status"}
