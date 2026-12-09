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


_INSTANCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


def _controller() -> str:
    value = os.environ.get("JENKINS_URL", "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("JENKINS_URL must be a configured HTTP(S) URL without embedded credentials")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("JENKINS_URL must use HTTPS except for a loopback controller")
    return value


def _headers() -> dict[str, str]:
    username, token = os.environ.get("JENKINS_USER", "").strip(), os.environ.get("JENKINS_API_TOKEN", "")
    if not username or not token:
        raise RuntimeError("Configure JENKINS_USER and JENKINS_API_TOKEN for Jenkins")
    value = base64.b64encode(f"{username}:{token}".encode()).decode("ascii")
    return {"Authorization": "Basic " + value, "Accept": "application/json"}


def _request(url: str, headers: dict[str, str], data: bytes | None = None,
             timeout: float = 30) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers.items()), response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Jenkins request failed ({type(exc).__name__})") from exc


def _local(base: str, url: str) -> bool:
    root = urllib.parse.urlsplit(base)
    target = urllib.parse.urlsplit(urllib.parse.urljoin(base + "/", url))
    return (target.scheme, target.hostname, target.port) == (root.scheme, root.hostname, root.port)


def start_gcp_rdr_instances(args: dict[str, Any]) -> dict[str, Any]:
    instances = args.get("instances")
    if not isinstance(instances, list) or not instances or len(instances) > 100:
        raise ValueError("instances must contain between 1 and 100 Cloud SQL instance names")
    selected: list[str] = []
    for instance in instances:
        if not isinstance(instance, str) or not _INSTANCE.fullmatch(instance.strip()):
            raise ValueError("instances must contain simple Cloud SQL instance selectors")
        if instance.strip() not in selected:
            selected.append(instance.strip())
    environment = str(args.get("environment") or "production").casefold()
    if environment not in {"production", "staging"}:
        raise ValueError("environment must be production or staging")
    wait_timeout = float(args.get("wait_timeout_seconds", 7200))
    poll_interval = float(args.get("poll_interval_seconds", 60))
    if not 1 <= wait_timeout <= 21600:
        raise ValueError("wait_timeout_seconds must be between 1 and 21600")
    if not 0.5 <= poll_interval <= 300:
        raise ValueError("poll_interval_seconds must be between 0.5 and 300")
    jenkins_user = args.get("jenkins_user")
    if jenkins_user is not None and (not isinstance(jenkins_user, str) or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,128}", jenkins_user)):
        raise ValueError("jenkins_user must be a simple Jenkins account name")
    job = os.environ.get("JENKINS_GCP_RDR_JOB", "").strip().strip("/")
    if not job or any(not re.fullmatch(r"[A-Za-z0-9_. -]{1,128}", part) for part in job.split("/")):
        raise RuntimeError("Set JENKINS_GCP_RDR_JOB to the configured recovery job path")
    plan = {"instances": selected, "environment": environment, "job": job}
    if args.get("dry_run", False):
        return {"available": True, "dry_run": True, "queued": False,
                "plan": plan, "message": "No recovery instances were started."}
    base = _controller()
    headers = _headers()
    crumb_status, _, body = _request(base + "/crumbIssuer/api/json", headers)
    if crumb_status == 200:
        try:
            crumb = json.loads(body)
            field, value = str(crumb.get("crumbRequestField", "")), str(crumb.get("crumb", ""))
        except (json.JSONDecodeError, AttributeError):
            raise RuntimeError("Jenkins returned an invalid CSRF crumb response")
        if field and value and re.fullmatch(r"[A-Za-z0-9-]{1,128}", field):
            headers[field] = value
    elif crumb_status not in {404, 403}:
        raise RuntimeError(f"Jenkins CSRF endpoint returned HTTP {crumb_status}")
    parameters = {"INSTANCES": ",".join(selected), "ENVIRONMENT": environment}
    if jenkins_user:
        parameters["JENKINS_USER"] = jenkins_user
    job_url = base + "/job/" + "/job/".join(urllib.parse.quote(part, safe="") for part in job.split("/")) + "/buildWithParameters"
    status, response_headers, _ = _request(job_url, headers, urllib.parse.urlencode(parameters).encode())
    if status not in {200, 201, 202}:
        return {"available": False, "queued": False, "plan": plan,
                "http_status": status, "reason": "Jenkins rejected the recovery request"}
    queue_url = response_headers.get("Location") or response_headers.get("location")
    if not queue_url:
        return {"available": True, "queued": True, "plan": plan,
                "queue_status": "accepted_without_queue_location"}
    queue_url = urllib.parse.urljoin(base + "/", queue_url)
    if not _local(base, queue_url):
        return {"available": False, "queued": True, "plan": plan,
                "reason": "Jenkins returned a queue URL outside the configured controller"}
    if not args.get("wait", True):
        return {"available": True, "queued": True, "plan": plan,
                "queue_url": queue_url, "queue_status": "pending"}
    deadline = time.monotonic() + wait_timeout
    while time.monotonic() < deadline:
        poll, _, response = _request(queue_url.rstrip("/") + "/api/json", headers,
                                     timeout=min(30, max(3, deadline - time.monotonic())))
        if poll != 200:
            return {"available": False, "queued": True, "plan": plan,
                    "http_status": poll, "queue_status": "status_unavailable"}
        try:
            queued = json.loads(response)
        except json.JSONDecodeError:
            return {"available": False, "queued": True, "plan": plan,
                    "queue_status": "invalid_status_response"}
        executable = queued.get("executable") if isinstance(queued, dict) else None
        if executable and executable.get("url"):
            build_url = urllib.parse.urljoin(base + "/", str(executable["url"]))
            if not _local(base, build_url):
                return {"available": False, "queued": True, "plan": plan,
                        "reason": "Jenkins returned a build URL outside the configured controller"}
            build_status, _, build_response = _request(build_url.rstrip("/") + "/api/json", headers)
            if build_status != 200:
                return {"available": False, "queued": True, "plan": plan,
                        "http_status": build_status, "build_number": executable.get("number")}
            try:
                build = json.loads(build_response)
            except json.JSONDecodeError:
                return {"available": False, "queued": True, "plan": plan,
                        "queue_status": "invalid_build_response"}
            if not build.get("building", False):
                return {"available": True, "queued": True, "completed": True,
                        "build_number": build.get("number"), "result": build.get("result"), "plan": plan}
        elif queued.get("cancelled"):
            return {"available": True, "queued": False, "queue_status": "cancelled", "plan": plan}
        time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))
    return {"available": True, "queued": True, "queue_url": queue_url,
            "queue_status": "wait_timed_out", "plan": plan}
