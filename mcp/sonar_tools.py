from __future__ import annotations

import base64
import json
import os
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


_PROJECT = re.compile(r"[A-Za-z0-9_.:-]{1,256}\Z")


def sonar_pr_diagnostics(args: dict[str, Any]) -> dict[str, Any]:
    project = args.get("project_key")
    pull_request = args.get("pull_request")
    if not isinstance(project, str) or not _PROJECT.fullmatch(project):
        raise ValueError("project_key must be a valid Sonar project key")
    if isinstance(pull_request, bool) or not isinstance(pull_request, int) or pull_request < 1:
        raise ValueError("pull_request must be a positive integer")
    base = os.environ.get("SONAR_HOST_URL", "").strip().rstrip("/")
    token = os.environ.get("SONAR_TOKEN", "").strip()
    if not base or not token:
        return {"available": False, "project_key": project, "pull_request": pull_request,
                "reason": "Set SONAR_HOST_URL and SONAR_TOKEN to use Sonar diagnostics"}
    parts = urlsplit(base)
    if (parts.scheme.casefold() != "https" or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment):
        raise ValueError("SONAR_HOST_URL must be credential-free HTTPS without query or fragment")
    origin = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    authorization = "Basic " + base64.b64encode((token + ":").encode("utf-8")).decode("ascii")

    def get(path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = origin + path + "?" + urlencode(params)
        request = Request(url, headers={"Accept": "application/json",
                                        "Authorization": authorization,
                                        "User-Agent": "postgres-common-mcp/1"})
        try:
            with urlopen(request, timeout=25) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
        except HTTPError as exc:
            raise RuntimeError(f"Sonar diagnostics request failed (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Sonar diagnostics request failed ({type(exc).__name__})") from None
        if len(raw) > 2 * 1024 * 1024:
            raise RuntimeError("Sonar diagnostics response exceeded 2 MiB")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise RuntimeError("Sonar diagnostics returned invalid JSON") from None
        if not isinstance(payload, dict):
            raise RuntimeError("Sonar diagnostics returned an unexpected response")
        return payload

    common = {"projectKey": project, "pullRequest": pull_request}
    try:
        gate_payload = get("/api/qualitygates/project_status", common)
        issue_payload = get("/api/issues/search", {**common, "ps": 100, "p": 1,
                                                   "additionalFields": "comments,transitions"})
    except RuntimeError as exc:
        return {"available": False, "project_key": project,
                "pull_request": pull_request, "reason": str(exc)}
    gate = gate_payload.get("projectStatus")
    gate_result = None
    if isinstance(gate, dict):
        gate_result = {"status": gate.get("status"),
                       "conditions": [{"metric": row.get("metricKey"), "status": row.get("status"),
                                       "actual": row.get("actualValue"), "threshold": row.get("errorThreshold")}
                                      for row in gate.get("conditions", []) if isinstance(row, dict)]}
    issues = issue_payload.get("issues")
    if not isinstance(issues, list):
        return {"available": False, "project_key": project,
                "pull_request": pull_request, "reason": "Sonar issues response did not contain an issues list"}
    normalized = []
    for issue in issues[:100]:
        if not isinstance(issue, dict):
            continue
        row = {key: issue.get(source) for key, source in
               (("key", "key"), ("rule", "rule"), ("severity", "severity"),
                ("type", "type"), ("component", "component"), ("line", "line"),
                ("status", "status"), ("message", "message")) if issue.get(source) is not None}
        if isinstance(row.get("message"), str):
            row["message"] = row["message"][:2000]
        normalized.append(row)
    paging = issue_payload.get("paging")
    total = paging.get("total") if isinstance(paging, dict) and isinstance(paging.get("total"), int) else len(issues)
    return {"available": True, "project_key": project, "pull_request": pull_request,
            "quality_gate": gate_result, "issue_count": total, "issues": normalized,
            "issues_truncated": total > len(normalized)}
