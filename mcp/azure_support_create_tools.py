from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import quote

from azure_tools import _run


_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")
_CLASSIFICATION = re.compile(r"(/providers/Microsoft\.Support/services/[^/]+)/problemClassifications/[^/]+\Z", re.I)
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+\Z")


def _text(args: dict[str, Any], name: str, required: bool = False, maximum: int = 4000) -> str:
    value = args.get(name)
    if value is None:
        if required:
            raise ValueError(f"{name} is required")
        return ""
    if not isinstance(value, str) or len(value) > maximum or any(ord(ch) == 0 for ch in value):
        raise ValueError(f"{name} must be a string of at most {maximum} characters")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{name} must not be empty")
    return value


def create_azure_support_ticket(args: dict[str, Any]) -> dict[str, Any]:
    title = _text(args, "title", required=True, maximum=160)
    description = _text(args, "description", required=True, maximum=20000)
    classification = _text(args, "problem_classification", required=True, maximum=1024)
    classification_match = _CLASSIFICATION.fullmatch(classification)
    if not classification_match:
        raise ValueError("problem_classification must be the full Azure Support problem classification resource ID")
    service_id = classification_match.group(1)
    subscription = _text(args, "subscription_id", maximum=64)
    if subscription and not _UUID.fullmatch(subscription):
        raise ValueError("subscription_id must be a UUID")
    issue_type = str(args.get("issue_type") or "technical").casefold()
    if issue_type not in {"billing", "quota", "subscription", "technical"}:
        raise ValueError("issue_type must be billing, quota, subscription, or technical")
    severity = str(args.get("severity") or "minimal").casefold()
    if severity not in {"critical", "highestcriticalimpact", "minimal", "moderate"}:
        raise ValueError("severity is not a supported Azure Support severity")
    contact_method = str(args.get("contact_method") or "email").casefold()
    if contact_method not in {"email", "phone"}:
        raise ValueError("contact_method must be email or phone")
    email = _text(args, "contact_email", maximum=254)
    phone = _text(args, "contact_phone_number", maximum=64)
    if not _EMAIL.fullmatch(email):
        raise ValueError("contact_email is required and must be valid")
    if (contact_method == "phone" or severity in {"critical", "highestcriticalimpact"}) and not phone:
        raise ValueError("contact_phone_number is required for phone contact and critical severity")
    first_name = _text(args, "contact_first_name", maximum=100)
    last_name = _text(args, "contact_last_name", maximum=100)
    if not first_name or not last_name:
        raise ValueError("contact_first_name and contact_last_name are required by Azure Support")
    country = _text(args, "contact_country", maximum=3).upper()
    if country and not re.fullmatch(r"[A-Z]{3}", country):
        raise ValueError("contact_country must be a three-letter ISO country code")
    language = _text(args, "contact_language", maximum=16) or "en-US"
    if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", language):
        raise ValueError("contact_language must be a standard language tag")
    timezone = _text(args, "contact_timezone", maximum=128)
    extra_emails = args.get("contact_additional_emails") or []
    if not isinstance(extra_emails, list) or len(extra_emails) > 20:
        raise ValueError("contact_additional_emails must contain at most 20 addresses")
    normalized_emails = []
    for address in extra_emails:
        if not isinstance(address, str) or len(address) > 254 or not _EMAIL.fullmatch(address.strip()):
            raise ValueError("contact_additional_emails contains an invalid address")
        normalized_emails.append(address.strip())

    ticket_name = _text(args, "ticket_name", maximum=64) or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ticket_name):
        raise ValueError("ticket_name may contain only letters, numbers, underscores, and hyphens")
    resource = _text(args, "technical_resource", maximum=2048)
    if resource and (not resource.startswith("/subscriptions/") or any(ord(ch) < 32 for ch in resource)):
        raise ValueError("technical_resource must be an Azure resource ID")
    if issue_type == "technical" and not resource:
        raise ValueError("technical_resource is required for technical support tickets")
    start_time = _text(args, "start_time", maximum=64)
    if start_time:
        try:
            datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("start_time must be an ISO 8601 date-time") from None
    jira_key = _text(args, "jira_issue_key", maximum=64)
    if jira_key and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*-[0-9]+", jira_key):
        raise ValueError("jira_issue_key must use PROJECT-123 format")
    if jira_key:
        description += f"\n\nRelated Jira issue: {jira_key}"

    properties: dict[str, Any] = {
        "title": title,
        "description": description,
        "problemClassificationId": classification,
        "serviceId": service_id,
        "severity": severity,
        "advancedDiagnosticConsent": str(args.get("advanced_diagnostic_consent") or "Yes"),
        "contactDetails": {
            "firstName": first_name,
            "lastName": last_name,
            "primaryEmailAddress": email,
            "preferredContactMethod": contact_method,
            "preferredSupportLanguage": language,
        },
    }
    if not re.fullmatch(r"Yes|No", properties["advancedDiagnosticConsent"]):
        raise ValueError("advanced_diagnostic_consent must be Yes or No")
    if country:
        properties["contactDetails"]["country"] = country
    if timezone:
        properties["contactDetails"]["preferredTimeZone"] = timezone
    if phone:
        properties["contactDetails"]["phoneNumber"] = phone
    if normalized_emails:
        properties["contactDetails"]["additionalEmailAddresses"] = normalized_emails
    if resource:
        properties["technicalTicketDetails"] = {"resourceId": resource}
    if start_time:
        properties["problemStartTime"] = start_time
    if issue_type == "quota":
        quota_subtype = _text(args, "quota_change_subtype", maximum=128)
        raw_requests = args.get("quota_change_requests")
        if not isinstance(raw_requests, list) or not raw_requests or len(raw_requests) > 100:
            raise ValueError("quota_change_requests must contain 1 to 100 region/payload records for quota tickets")
        quota_requests = []
        for request in raw_requests:
            if not isinstance(request, dict):
                raise ValueError("each quota_change_requests item must be an object")
            region = request.get("region")
            payload = request.get("payload")
            if not isinstance(region, str) or not region.strip() or len(region) > 128:
                raise ValueError("each quota request requires a region")
            if isinstance(payload, dict):
                payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            if not isinstance(payload, str) or not payload.strip() or len(payload) > 20000:
                raise ValueError("each quota request requires a JSON payload")
            try:
                decoded = json.loads(payload)
            except ValueError:
                raise ValueError("quota request payload must be valid JSON") from None
            if not isinstance(decoded, dict):
                raise ValueError("quota request payload must be a JSON object")
            quota_requests.append({"region": region.strip(), "payload": payload})
        details: dict[str, Any] = {"quotaChangeRequests": quota_requests, "quotaChangeRequestVersion": "1.0"}
        if quota_subtype:
            details["quotaChangeRequestSubType"] = quota_subtype
        properties["quotaTicketDetails"] = details
    body = {"properties": properties}
    body_json = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    if len(body_json.encode("utf-8")) > 100_000:
        raise ValueError("Azure Support ticket request body exceeds 100 KB")
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    result: dict[str, Any] = {
        "available": True, "created": False, "dry_run": dry_run, "confirmed": confirm,
        "subscription_id": subscription or None, "ticket_name": ticket_name,
        "issue_type": issue_type, "severity": severity,
        "title": title, "problem_classification": classification,
    }
    if dry_run or not confirm:
        result["confirmation_required"] = "Set dry_run=false and confirm=true to create this Azure Support ticket."
        return result
    if not subscription:
        code, account = _run(["account", "show", "--output", "json"], timeout=30)
        subscription = str(account.get("id") or "") if code == 0 and isinstance(account, dict) else ""
        if not _UUID.fullmatch(subscription):
            return {**result, "available": False, "reason": "Provide subscription_id or sign in to Azure CLI"}
        result["subscription_id"] = subscription
    url = (f"https://management.azure.com/subscriptions/{quote(subscription, safe='')}"
           "/providers/Microsoft.Support/supportTickets/" + quote(ticket_name, safe="") + "?api-version=2024-04-01")
    code, response = _run(["rest", "--method", "put", "--url", url,
                           "--headers", "Content-Type=application/json",
                           "--body", body_json,
                           "--output", "json"], timeout=120)
    if code:
        return {**result, "available": False, "reason": "Azure Support rejected or could not submit the ticket"}
    data = response.get("properties") if isinstance(response, dict) and isinstance(response.get("properties"), dict) else {}
    return {**result, "created": True if isinstance(response, dict) and response.get("id") else None,
            "submitted": True, "dry_run": False,
            "ticket_id": response.get("id") if isinstance(response, dict) else None,
            "support_ticket_id": data.get("supportTicketId"),
            "status": data.get("status"), "submission": "accepted",
            "diagnostic_consent_note": "The Azure Support API does not currently honor diagnostic consent values submitted in the request."}
