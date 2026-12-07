from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from aws_account_tools import _configured_region, _identity, _resolve_project, _run


_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+\Z")
_PROFILE = re.compile(r"[A-Za-z0-9+=,.@_-]{1,128}\Z")
_CODE = re.compile(r"[A-Za-z0-9_.:/-]{1,128}\Z")


def _string(args: dict[str, Any], name: str, maximum: int, required: bool = False) -> str:
    value = args.get(name)
    if value is None:
        if required:
            raise ValueError(f"{name} is required")
        return ""
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        raise ValueError(f"{name} must be a string of at most {maximum} characters")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{name} must not be empty")
    return value


def create_aws_support_case(args: dict[str, Any]) -> dict[str, Any]:
    subject = _string(args, "subject", 250, True)
    communication = _string(args, "communication_body", 8000)
    body_alias = _string(args, "body", 8000)
    if communication and body_alias and communication != body_alias:
        raise ValueError("body and communication_body must match when both are supplied")
    communication = communication or body_alias
    if not communication:
        raise ValueError("communication_body is required")
    service = _string(args, "service_code", 128, True)
    category = _string(args, "category_code", 128, True)
    if not _CODE.fullmatch(service) or not _CODE.fullmatch(category):
        raise ValueError("service_code and category_code must be valid AWS Support codes")
    severity = str(args.get("severity_code") or "low").casefold()
    if severity not in {"critical", "high", "low", "normal", "urgent"}:
        raise ValueError("severity_code is not supported")
    issue_type_arg = str(args.get("issue_type") or "technical").casefold()
    if issue_type_arg not in {"private-choice-1", "technical"}:
        raise ValueError("issue_type is not supported")
    issue_type = "customer-service" if issue_type_arg == "private-choice-1" else "technical"
    language = str(args.get("language") or "en").casefold()
    if language not in {"en", "ja", "ko", "zh"}:
        raise ValueError("language must be en, ja, ko, or zh")
    cc = args.get("cc_email_addresses") or []
    if not isinstance(cc, list) or len(cc) > 10:
        raise ValueError("cc_email_addresses must contain at most 10 email addresses")
    cc_addresses = []
    for address in cc:
        if not isinstance(address, str) or len(address) > 254 or not _EMAIL.fullmatch(address.strip()):
            raise ValueError("cc_email_addresses contains an invalid email address")
        cc_addresses.append(address.strip())

    project = _string(args, "project_name", 128)
    profile_arg = _string(args, "profile", 128)
    if project:
        profile, _, reason = _resolve_project(project, profile_arg, "us-east-1")
        if reason or not profile:
            return {"available": False, "created": False,
                    "reason": reason or "AWS project profile is unavailable"}
    else:
        profile = profile_arg or os.environ.get("AWS_PROFILE", "default").strip() or "default"
        if not _PROFILE.fullmatch(profile):
            raise ValueError("profile contains unsupported characters")
    identity_region = os.environ.get("AWS_REGION", "").strip() or os.environ.get("AWS_DEFAULT_REGION", "").strip()
    identity_region = identity_region or _configured_region(profile) or "us-east-1"
    payload: dict[str, Any] = {
        "subject": subject,
        "communicationBody": communication,
        "serviceCode": service,
        "categoryCode": category,
        "severityCode": severity,
        "issueType": issue_type,
        "language": language,
    }
    if cc_addresses:
        payload["ccEmailAddresses"] = cc_addresses
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    result: dict[str, Any] = {
        "available": True, "created": False, "dry_run": dry_run, "confirmed": confirm,
        "project_name": project or None, "profile": profile, "support_region": "us-east-1",
        "subject": subject, "service_code": service, "category_code": category,
        "severity_code": severity, "issue_type": issue_type, "language": language,
        "cc_count": len(cc_addresses),
    }
    if dry_run or not confirm:
        result["confirmation_required"] = "Set dry_run=false and confirm=true to create the AWS Support case."
        return result
    aws = shutil.which("aws")
    if not aws:
        return {**result, "available": False, "reason": "AWS CLI was not found"}
    _, identity_error, login_attempted = _identity(aws, profile, identity_region, False)
    if identity_error:
        return {**result, "available": False, "auto_login_attempted": login_attempted,
                "reason": identity_error}
    try:
        with tempfile.TemporaryDirectory(prefix="postgres_common_aws_case_") as directory:
            input_path = Path(directory) / "create_case.json"
            input_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            file_uri = "file://" + input_path.resolve().as_posix()
            case, error = _run(aws, ["support", "create-case", "--cli-input-json", file_uri],
                               profile, "us-east-1", 90)
    except OSError as exc:
        return {**result, "available": False, "reason": f"Could not prepare the AWS Support request ({type(exc).__name__})"}
    if error:
        return {**result, "available": False, "reason": error}
    case_id = case.get("caseId") if isinstance(case, dict) else None
    if not isinstance(case_id, str) or not re.fullmatch(r"case-[A-Za-z0-9-]{8,128}", case_id):
        return {**result, "available": False, "reason": "AWS Support returned no valid case ID"}
    return {**result, "created": True, "dry_run": False, "case_id": case_id}
