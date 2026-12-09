from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


_SAFE_FIELDS = {"status", "state", "job_id", "resource", "name", "created_at", "updated_at",
                "started_at", "finished_at", "result", "summary", "error", "checks"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _request(path: str, query: dict[str, str]) -> dict[str, Any]:
    base = os.environ.get("POSTGRES_COMMON_STAGING_E2E_API_URL", "").strip().rstrip("/")
    if not base:
        return {"available": False, "reason": "Set POSTGRES_COMMON_STAGING_E2E_API_URL to the staging E2E API base URL"}
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        return {"available": False, "reason": "Configured staging E2E API URL is invalid"}
    if parsed.scheme == "http" and parsed.hostname.casefold() not in {"localhost", "127.0.0.1", "::1"}:
        return {"available": False, "reason": "Staging E2E API must use HTTPS outside loopback"}
    token = os.environ.get("POSTGRES_COMMON_STAGING_E2E_API_TOKEN", "").strip()
    url = base + path + ("?" + urllib.parse.urlencode(query) if query else "")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=30) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                return {"available": False, "reason": "Staging E2E API response exceeds the 1 MiB limit"}
            data = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"available": False, "http_status": exc.code,
                "reason": "Staging E2E API returned an HTTP error"}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"available": False, "reason": f"Staging E2E API request failed ({type(exc).__name__})"}
    except (UnicodeError, json.JSONDecodeError):
        return {"available": False, "reason": "Staging E2E API returned invalid JSON"}
    if not isinstance(data, dict):
        return {"available": False, "reason": "Staging E2E API response must be a JSON object"}
    from database_registry_tools import _redact

    safe: dict[str, Any] = {}
    for key, value in data.items():
        normalized = str(key).casefold()
        if normalized not in _SAFE_FIELDS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[normalized] = _redact(str(value)) if isinstance(value, str) else value
        elif normalized == "checks" and isinstance(value, list):
            safe[normalized] = [
                {str(k): _redact(v) if isinstance(v, str) else v
                 for k, v in item.items()
                 if str(k).casefold() in {"name", "status", "state", "passed", "result"}
                 and isinstance(v, (str, int, float, bool, type(None)))}
                for item in value[:100] if isinstance(item, dict)
            ]
    return {"available": True, **safe}


def infrastructure_staging_e2e_status(args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id") or "")
    if not re.fullmatch(r"[0-9a-f]{12}", job_id):
        raise ValueError("job_id must contain exactly 12 lowercase hexadecimal characters")
    return _request("/jobs/" + urllib.parse.quote(job_id, safe=""), {})


def infrastructure_staging_e2e_api_status(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    resource = str(args.get("resource") or "").strip()
    if not name or len(name) > 256 or any(ord(char) < 32 for char in name):
        raise ValueError("name must be a non-empty identifier of at most 256 characters")
    if resource and resource not in {"bucket", "node", "db"}:
        raise ValueError("resource must be bucket, node, or db")
    query = {"name": name}
    for key in ("organization_region", "repo"):
        value = str(args.get(key) or "").strip()
        if value:
            if len(value) > 256 or any(ord(char) < 32 for char in value):
                raise ValueError(f"{key} must be at most 256 characters without control characters")
            query[key] = value
    if resource:
        query["resource"] = resource
    return _request("/status", query)
