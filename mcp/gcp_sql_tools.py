from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any


_PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,127}\Z")
_REGION = re.compile(r"[a-z]+(?:-[a-z0-9]+)+\Z")


def _gcloud_json(gcloud: str, args: list[str], label: str) -> Any:
    try:
        result = subprocess.run([gcloud, *args], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=60, shell=(os.name == "nt" and gcloud.lower().endswith(".cmd")),
                                check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"gcloud {label} timed out") from None
    except OSError as exc:
        raise RuntimeError(f"gcloud {label} could not be started ({type(exc).__name__})") from None
    if result.returncode != 0:
        raise RuntimeError(f"gcloud {label} failed; CLI diagnostics were suppressed")
    try:
        return json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError(f"gcloud {label} returned invalid JSON") from None


def list_gcp_old_network_arch_instances(args: dict[str, Any]) -> dict[str, Any]:
    raw_projects = args.get("projects") or []
    if not isinstance(raw_projects, list) or len(raw_projects) > 50:
        raise ValueError("projects must be a list containing at most 50 project IDs")
    projects: list[str] = []
    for raw in raw_projects:
        project = str(raw).strip()
        if not _PROJECT.fullmatch(project):
            raise ValueError("projects contains an invalid project ID")
        if project not in projects:
            projects.append(project)
    region = str(args.get("region") or "").strip()
    if region and not _REGION.fullmatch(region):
        raise ValueError("region is not a valid Google Cloud region")
    gcloud = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not gcloud:
        return {"available": False, "reason": "gcloud CLI was not found on PATH", "instances": []}
    if not projects:
        configured = _gcloud_json(gcloud, ["config", "get-value", "project", "--quiet", "--format=json"],
                                  "active project lookup")
        if not isinstance(configured, str) or not _PROJECT.fullmatch(configured):
            return {"available": False, "reason": "No valid active gcloud project is configured", "instances": []}
        projects = [configured]
    matches: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for project in projects:
        try:
            rows = _gcloud_json(gcloud, ["sql", "instances", "list", "--show-sql-network-architecture",
                                         "--project", project, "--format=json"], "Cloud SQL instance listing")
            if not isinstance(rows, list):
                raise RuntimeError("gcloud returned an unexpected instance list shape")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                architecture = str(row.get("sqlNetworkArchitecture") or "").upper()
                location = str(row.get("region") or row.get("location") or "")
                if architecture != "OLD_NETWORK_ARCHITECTURE":
                    continue
                if region and location.casefold() != region.casefold():
                    continue
                matches.append({"project_id": project,
                                "instance_name": str(row.get("name") or "")[:256],
                                "region": location[:128] or None,
                                "database_version": str(row.get("databaseVersion") or "")[:64] or None,
                                "state": str(row.get("state") or "")[:64] or None})
        except RuntimeError as exc:
            failures.append({"project_id": project, "reason": str(exc)[:300]})
    return {"available": not failures, "projects_checked": projects, "region_filter": region or None,
            "instance_count": len(matches), "instances": matches, "failures": failures,
            "note": "Read-only Cloud SQL inventory. Old architecture is identified from sqlNetworkArchitecture."}
