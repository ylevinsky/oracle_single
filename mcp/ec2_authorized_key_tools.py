from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import shutil
import struct
from typing import Any

from aws_account_tools import _identity, _resolve_project, _run


_KEY_LINE = re.compile(
    r"(ssh-rsa|ssh-ed25519|ecdsa-sha2-nistp(?:256|384|521)|"
    r"sk-ssh-ed25519@openssh\.com|sk-ecdsa-sha2-nistp256@openssh\.com) "
    r"([A-Za-z0-9+/]+={0,2})(?: ([^\r\n\x00]{1,256}))?\Z"
)


def append_ec2_authorized_key_via_ssm(args: dict[str, Any]) -> dict[str, Any]:
    project = str(args.get("project_name") or "").strip()
    if project not in {"private-choice-1", "private-choice-2", "private-choice-3"}:
        raise ValueError("project_name must be one of the documented AWS project aliases")
    instance_id = str(args.get("instance_id") or "").strip()
    if not re.fullmatch(r"i-[0-9a-f]{8}(?:[0-9a-f]{9})?", instance_id):
        raise ValueError("instance_id must be an EC2 instance ID")
    key_line = args.get("public_key_line")
    if not isinstance(key_line, str) or len(key_line) > 16384 or "\r" in key_line or "\n" in key_line:
        raise ValueError("public_key_line must contain exactly one SSH public key line")
    match = _KEY_LINE.fullmatch(key_line.strip())
    if not match:
        raise ValueError("public_key_line must use a supported OpenSSH public-key format")
    try:
        key_blob = base64.b64decode(match.group(2), validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("public_key_line has invalid base64 key data") from None
    if not key_blob or len(key_blob) > 8192:
        raise ValueError("public_key_line key data is empty or too large")
    if len(key_blob) < 4:
        raise ValueError("public_key_line key data is malformed")
    algorithm_length = struct.unpack(">I", key_blob[:4])[0]
    algorithm = key_blob[4:4 + algorithm_length].decode("ascii", errors="ignore")
    if algorithm_length > len(key_blob) - 4 or algorithm != match.group(1):
        raise ValueError("public_key_line key type does not match its encoded key data")
    ssh_user = str(args.get("ssh_user") or "ec2-user").strip()
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", ssh_user):
        raise ValueError("ssh_user must be a simple Unix account name")
    profile_arg = str(args.get("profile") or "").strip()
    region_arg = str(args.get("region") or "").strip()
    profile, region, error = _resolve_project(project, profile_arg, region_arg)
    if error or not profile or not region:
        return {"available": False, "changed": False, "reason": error or "AWS project profile is unavailable"}

    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key_blob).digest()).decode("ascii").rstrip("=")
    result: dict[str, Any] = {
        "available": True, "changed": None, "dry_run": dry_run, "confirmed": confirm,
        "project_name": project, "profile": profile, "region": region,
        "instance_id": instance_id, "ssh_user": ssh_user,
        "key_type": match.group(1), "key_fingerprint": fingerprint,
        "comment": match.group(3), "operation": "append_if_missing",
    }
    if dry_run or not confirm:
        result["confirmation_required"] = "Set dry_run=false and confirm=true to append the key."
        return result

    aws = shutil.which("aws")
    if not aws:
        return {**result, "available": False, "reason": "AWS CLI was not found"}
    _, identity_error, login_attempted = _identity(aws, profile, region, False)
    if identity_error:
        return {**result, "available": False, "auto_login_attempted": login_attempted, "reason": identity_error}
    def run(arguments: list[str], timeout: int = 45) -> tuple[dict[str, Any] | None, str | None]:
        return _run(aws, arguments, profile, region, timeout)

    instances, error = run(["ssm", "describe-instance-information", "--filters",
                            f"Key=InstanceIds,Values={instance_id}", "--max-results", "10"])
    if error:
        return {**result, "available": False, "reason": error}
    rows = instances.get("InstanceInformationList") if isinstance(instances, dict) else None
    managed = next((row for row in rows if isinstance(row, dict) and row.get("InstanceId") == instance_id), None) if isinstance(rows, list) else None
    if not managed or managed.get("PingStatus") != "Online":
        return {**result, "available": True, "reason": "The exact EC2 instance is not online as an SSM managed node"}

    encoded_key = base64.b64encode(key_line.strip().encode("utf-8")).decode("ascii")
    remote_script = (
        "set -eu; "
        f"user={ssh_user}; "
        f"key_b64={encoded_key}; "
        "entry=$(printf '%s' \"$key_b64\" | base64 -d); "
        "home=$(getent passwd \"$user\" | cut -d: -f6); "
        "test -n \"$home\" && test -d \"$home\"; "
        "group=$(id -gn \"$user\"); "
        "ssh_dir=\"$home/.ssh\"; key_file=\"$ssh_dir/authorized_keys\"; "
        "install -d -m 700 -o \"$user\" -g \"$group\" \"$ssh_dir\"; "
        "touch \"$key_file\"; chown \"$user\":\"$group\" \"$key_file\"; chmod 600 \"$key_file\"; "
        "if grep -Fqx -- \"$entry\" \"$key_file\"; then echo already_present; "
        "else printf '%s\\n' \"$entry\" >> \"$key_file\"; echo appended; fi"
    )
    parameters = json.dumps({"commands": [remote_script]}, separators=(",", ":"))
    command, error = run(["ssm", "send-command", "--instance-ids", instance_id,
                          "--document-name", "AWS-RunShellScript", "--parameters", parameters,
                          "--comment", "Append a specified SSH public key if absent"], 60)
    if error:
        return {**result, "available": False, "reason": error}
    metadata = command.get("Command") if isinstance(command, dict) else None
    command_id = metadata.get("CommandId") if isinstance(metadata, dict) else None
    if not isinstance(command_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{32,36}", command_id):
        return {**result, "available": False, "reason": "SSM returned no valid command ID"}
    return {**result, "dry_run": False, "command_submitted": True,
            "command_id": command_id, "status": "submitted"}
