from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


_REGION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_ENVIRONMENTS = {"Production", "Staging", "private-choice-3"}
_ACTIONS = {"dryrun", "deploy", "replace"}


def _base_url() -> str:
    value = os.environ.get("JENKINS_URL", "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("JENKINS_URL must be a configured HTTP(S) controller URL without embedded credentials")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("JENKINS_URL must use HTTPS except for a loopback controller")
    return value


def _auth_headers() -> dict[str, str]:
    username = os.environ.get("JENKINS_USER", "").strip()
    token = os.environ.get("JENKINS_API_TOKEN", "")
    if not username or not token:
        raise RuntimeError("Configure JENKINS_USER and JENKINS_API_TOKEN in the server environment")
    encoded = base64.b64encode(f"{username}:{token}".encode("utf-8")).decode("ascii")
    return {"Authorization": "Basic " + encoded, "Accept": "application/json"}


def _request(url: str, headers: dict[str, str], data: bytes | None = None,
             timeout: float = 30) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers.items()), response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        # Do not include controller response bodies, which can contain internal data.
        return exc.code, dict(exc.headers.items()), b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Jenkins request failed ({type(exc).__name__})") from exc


def _same_controller(base: str, candidate: str) -> bool:
    root = urllib.parse.urlsplit(base)
    target = urllib.parse.urlsplit(urllib.parse.urljoin(base + "/", candidate))
    return (target.scheme, target.hostname, target.port) == (root.scheme, root.hostname, root.port)


def start_jump_db(args: dict[str, Any]) -> dict[str, Any]:
    regions = args.get("regions")
    if not isinstance(regions, list) or not regions or len(regions) > 50:
        raise ValueError("regions must contain between 1 and 50 region names")
    normalized: list[str] = []
    for region in regions:
        if not isinstance(region, str) or not _REGION.fullmatch(region.strip()):
            raise ValueError("regions must contain simple region identifiers")
        if region.strip() not in normalized:
            normalized.append(region.strip())
    environment = str(args.get("environment", ""))
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be Production, Staging, or private-choice-3")
    action = str(args.get("action") or "deploy").casefold()
    if action not in _ACTIONS:
        raise ValueError("action must be dryrun, deploy, or replace")
    dry_run = bool(args.get("dry_run", False)) or action == "dryrun"
    wait = bool(args.get("wait", True))
    wait_timeout = float(args.get("wait_timeout_seconds", 900))
    poll_interval = float(args.get("poll_interval_seconds", 10))
    if not 1 <= wait_timeout <= 21600:
        raise ValueError("wait_timeout_seconds must be between 1 and 21600")
    if not 0.5 <= poll_interval <= 120:
        raise ValueError("poll_interval_seconds must be between 0.5 and 120")
    username = args.get("jenkins_user")
    if username is not None and (not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,128}", username)):
        raise ValueError("jenkins_user must be a simple account name")
    job_path = os.environ.get("JENKINS_JUMP_DB_JOB", "").strip().strip("/")
    if not job_path or any(not re.fullmatch(r"[A-Za-z0-9_. -]{1,128}", part)
                           for part in job_path.split("/")):
        raise RuntimeError("Set JENKINS_JUMP_DB_JOB to the configured Jenkins job path")
    base = _base_url()
    plan = {"regions": normalized, "environment": environment,
            "action": action, "dry_run": dry_run, "wait": wait,
            "job": job_path}
    if dry_run:
        return {"available": True, "dry_run": True, "queued": False,
                "plan": plan, "message": "No deployment was queued."}
    headers = _auth_headers()
    crumb_status, _, crumb_body = _request(base + "/crumbIssuer/api/json", headers)
    if crumb_status == 200:
        try:
            crumb = json.loads(crumb_body)
            crumb_field = str(crumb.get("crumbRequestField", ""))
            crumb_value = str(crumb.get("crumb", ""))
        except (json.JSONDecodeError, AttributeError):
            raise RuntimeError("Jenkins returned an invalid CSRF crumb response")
        if crumb_field and crumb_value and re.fullmatch(r"[A-Za-z0-9-]{1,128}", crumb_field):
            headers[crumb_field] = crumb_value
    elif crumb_status not in {404, 403}:
        raise RuntimeError(f"Jenkins CSRF endpoint returned HTTP {crumb_status}")
    parameters = {
        "REGIONS": ",".join(normalized),
        "ENVIRONMENT": environment,
        "ACTION": action,
        "DRY_RUN": "true" if dry_run else "false",
    }
    if username:
        parameters["JENKINS_USER"] = username
    data = urllib.parse.urlencode(parameters).encode("utf-8")
    url = base + "/job/" + "/job/".join(urllib.parse.quote(part, safe="") for part in job_path.split("/")) + "/buildWithParameters"
    status, response_headers, _ = _request(url, headers, data=data)
    if status not in {200, 201, 202}:
        return {"available": False, "queued": False, "plan": plan,
                "http_status": status, "reason": "Jenkins rejected the deployment request"}
    queue_url = response_headers.get("Location") or response_headers.get("location")
    if not queue_url:
        return {"available": True, "queued": True, "plan": plan,
                "queue_status": "accepted_without_queue_location"}
    queue_url = urllib.parse.urljoin(base + "/", queue_url)
    if not _same_controller(base, queue_url):
        return {"available": False, "queued": True, "plan": plan,
                "reason": "Jenkins returned a queue URL outside the configured controller"}
    if not wait:
        return {"available": True, "queued": True, "plan": plan,
                "queue_url": queue_url, "queue_status": "pending"}
    deadline = time.monotonic() + wait_timeout
    while time.monotonic() < deadline:
        poll_status, _, body = _request(queue_url.rstrip("/") + "/api/json", headers,
                                        timeout=min(30, max(3, deadline - time.monotonic())))
        if poll_status != 200:
            return {"available": False, "queued": True, "plan": plan,
                    "http_status": poll_status, "queue_status": "status_unavailable"}
        try:
            queue = json.loads(body)
        except json.JSONDecodeError:
            return {"available": False, "queued": True, "plan": plan,
                    "queue_status": "invalid_status_response"}
        executable = queue.get("executable") if isinstance(queue, dict) else None
        if executable and executable.get("url"):
            build_url = urllib.parse.urljoin(base + "/", str(executable["url"]))
            if not _same_controller(base, build_url):
                return {"available": False, "queued": True, "plan": plan,
                        "reason": "Jenkins returned a build URL outside the configured controller"}
            build_status, _, build_body = _request(build_url.rstrip("/") + "/api/json", headers)
            if build_status != 200:
                return {"available": False, "queued": True, "plan": plan,
                        "build_number": executable.get("number"), "http_status": build_status}
            try:
                build = json.loads(build_body)
            except json.JSONDecodeError:
                return {"available": False, "queued": True, "plan": plan,
                        "queue_status": "invalid_build_response"}
            if not build.get("building", False):
                return {"available": True, "queued": True, "plan": plan,
                        "build_number": build.get("number"),
                        "result": build.get("result"),
                        "completed": True}
            time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))
            continue
        if queue.get("cancelled"):
            return {"available": True, "queued": False, "plan": plan,
                    "queue_status": "cancelled"}
        time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))
    return {"available": True, "queued": True, "plan": plan,
            "queue_url": queue_url, "queue_status": "wait_timed_out"}
