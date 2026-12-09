from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from env0_tools import _api_get, _env0_auth, _env0_deployment_record


def queue_env0_cleanup_plan(args: dict[str, Any]) -> dict[str, Any]:
    customer = str(args.get("customer_name") or "").strip()
    environment_id = str(args.get("environment_id") or "").strip()
    project_id = str(args.get("project_id") or "").strip()
    url = str(args.get("url") or "").strip()
    if not customer or len(customer) > 256 or any(ord(ch) < 32 for ch in customer):
        raise ValueError("customer_name must be a non-empty identifier")
    if url:
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        match = re.fullmatch(r"/environments/([A-Za-z0-9_-]{1,256})/?", parsed.path)
        if parsed.scheme != "https" or parsed.hostname != "app.env0.com" or parsed.username or parsed.password or parsed.query or parsed.fragment or not match:
            raise ValueError("url must be an Env0 environment URL")
        if environment_id and environment_id != match.group(1):
            raise ValueError("url and environment_id identify different environments")
        environment_id = match.group(1)
    if environment_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", environment_id):
        raise ValueError("environment_id contains unsupported characters")
    if project_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", project_id):
        raise ValueError("project_id contains unsupported characters")
    identifiers = args.get("resource_identifiers") or []
    if not isinstance(identifiers, list) or len(identifiers) > 500:
        raise ValueError("resource_identifiers must contain at most 500 identifiers")
    if any(not isinstance(value, str) or not value.strip() or len(value) > 512 or any(ord(ch) < 32 for ch in value)
           for value in identifiers):
        raise ValueError("resource_identifiers contains an invalid identifier")
    identifiers = list(dict.fromkeys(value.strip() for value in identifiers))
    try:
        timeout = max(0.0, min(7200.0, float(args.get("plan_timeout_s", 7200))))
        poll = max(0.01, min(60.0, float(args.get("poll_s", 15))))
    except (TypeError, ValueError):
        raise ValueError("plan_timeout_s and poll_s must be numeric") from None
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    plan = {"customer_name": customer, "environment_id": environment_id or None,
            "project_id": project_id or None, "revision": "master",
            "resource_identifiers": identifiers, "apply": False}
    if not environment_id:
        return {"available": False, "queued": False, "dry_run": dry_run, "plan": plan,
                "reason": "Provide environment_id or an Env0 environment url"}
    base, auth = _env0_auth()
    if not base or not auth:
        return {"available": False, "queued": False, "dry_run": dry_run,
                "reason": "Set ENV0_API_KEY and ENV0_API_SECRET to use the Env0 API"}
    try:
        environment = _api_get(base, "/environments/" + quote(environment_id, safe=""), {}, auth)
        if isinstance(environment, dict) and isinstance(environment.get("environment"), dict):
            environment = environment["environment"]
        if not isinstance(environment, dict) or str(environment.get("id") or environment.get("environmentId") or "") != environment_id:
            return {"available": False, "queued": False, "reason": "Env0 returned no exact environment match"}
        env_project = str(environment.get("projectId") or "")
        env_name = str(environment.get("name") or environment.get("environmentName") or "")
        owner_match = customer.casefold() in env_name.casefold()
        project_match = not project_id or env_project == project_id
        active = str(environment.get("status") or "").upper() not in {"INACTIVE", "DELETED", "DISABLED"}
        gates = {"environment_match": True, "customer_match": owner_match,
                 "project_match": project_match, "environment_active": active}
        if dry_run:
            return {"available": True, "queued": False, "dry_run": True, "environment_id": environment_id,
                    "project_id": env_project or None, "environment_name": env_name or None,
                    "revision": "master", "gates": gates, "ready": all(gates.values()),
                    "plan": plan, "apply": False}
        if not confirm:
            return {"available": True, "queued": False, "dry_run": True, "confirm_required": True,
                    "gates": gates, "plan": plan, "apply": False}
        if not all(gates.values()):
            return {"available": True, "queued": False, "dry_run": False,
                    "gates": gates, "reason": "Environment did not pass customer, project, or active-state checks"}
        request = Request(base.rstrip("/") + "/environments/" + quote(environment_id, safe="") + "/deployments",
                          data=json.dumps({"revision": "master"}).encode("utf-8"), method="POST",
                          headers={"Authorization": "Basic " + auth, "Accept": "application/json",
                                   "Content-Type": "application/json", "User-Agent": "postgres-common-mcp/1.0"})
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read(2_000_001)
        except HTTPError as exc:
            return {"available": False, "queued": False, "reason": f"Env0 plan request failed (HTTP {exc.code})"}
        except (URLError, TimeoutError, OSError) as exc:
            return {"available": False, "queued": False, "reason": f"Env0 plan request failed ({type(exc).__name__})"}
        if len(raw) > 2_000_000:
            return {"available": False, "queued": False, "reason": "Env0 plan response exceeded the 2 MB limit"}
        try:
            created = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            return {"available": False, "queued": False, "reason": "Env0 plan response was invalid JSON"}
        if isinstance(created, dict) and isinstance(created.get("deployment"), dict):
            created = created["deployment"]
        deployment_id = str(created.get("id") or created.get("deploymentLogId") or "") if isinstance(created, dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", deployment_id):
            return {"available": False, "queued": False, "reason": "Env0 returned no valid deployment ID"}
        deadline = time.monotonic() + timeout
        terminal = {"SUCCESS", "FAILURE", "TIMEOUT", "CANCELLED", "INTERNAL_FAILURE", "ABORTED"}
        changes = None
        status = "QUEUED"
        deployment: dict[str, Any] = {}
        while True:
            deployment = _env0_deployment_record(base, auth, deployment_id)
            status = str(deployment.get("status") or "UNKNOWN").upper().replace(" ", "_")
            actual_environment = str(deployment.get("environmentId") or "")
            revision = str(deployment.get("revision") or deployment.get("revisionId") or "")
            structured = deployment.get("plan") if isinstance(deployment.get("plan"), dict) else {}
            candidate = structured.get("resourceChanges") or structured.get("resource_changes")
            if isinstance(candidate, list) and actual_environment == environment_id and revision == "master":
                changes = candidate
                break
            remaining = deadline - time.monotonic()
            if status in terminal or remaining <= 0:
                break
            time.sleep(min(poll, remaining))
        if changes is None:
            return {"available": True, "queued": True, "plan_ready": False, "apply": False,
                    "deployment_id": deployment_id, "status": status,
                    "timed_out": status not in terminal,
                    "reason": "The queued deployment did not produce its exact master revision plan before the timeout"}
        selected = []
        malformed = 0
        requested = set(identifiers)
        for change in changes[:5000]:
            if not isinstance(change, dict):
                malformed += 1
                continue
            address = next((change.get(k) for k in ("address", "path", "name", "id")
                            if isinstance(change.get(k), str) and change.get(k).strip()), "")
            raw_actions = change.get("action", change.get("actions"))
            actions = [raw_actions] if isinstance(raw_actions, str) else raw_actions if isinstance(raw_actions, list) else []
            actions = [str(action).casefold() for action in actions]
            destructive = bool(set(actions) & {"delete", "destroy", "replace", "recreate"})
            if not address:
                if destructive:
                    malformed += 1
                continue
            if requested and not any(identifier.casefold() in str(address).casefold() for identifier in requested):
                continue
            selected.append({"address": str(address)[:512], "actions": actions[:10], "destructive": destructive})
        return {"available": True, "queued": True, "plan_ready": True, "apply": False,
                "deployment_id": deployment_id, "environment_id": environment_id,
                "revision": "master", "status": status, "resource_change_count": len(changes),
                "matched_changes": selected[:500], "malformed_destructive_changes": malformed,
                "requested_identifiers": identifiers, "plan_truncated": len(changes) > 5000,
                "note": "This tool only queues and classifies the Env0 plan; it never approves or applies it."}
    except RuntimeError as exc:
        return {"available": False, "queued": False, "reason": str(exc)}
