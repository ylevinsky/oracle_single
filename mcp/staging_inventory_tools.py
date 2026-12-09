from __future__ import annotations

import os
import re
import shutil
from typing import Any

from aws_account_tools import (_PROFILE_RE, _REGION_RE, _configured_region, _identity,
                               _run as _aws_run)
from azure_tools import _run as _az_run
from gcp_sql_tools import _PROJECT, _gcloud_json


_STAGING = re.compile(r"(?:staging|e2e|preprod)", re.IGNORECASE)
_ENV_KEYS = {"environment", "env", "stage", "deploymentstage", "lifecycle"}
_MAX_RESULTS = 500


def _labels(value: Any) -> dict[str, str]:
    if isinstance(value, dict):
        return {str(key).casefold().replace("_", "").replace("-", ""): str(item or "")
                for key, item in value.items()}
    if isinstance(value, list):
        return {str(item.get("Key") or item.get("key") or "").casefold().replace("_", "").replace("-", ""):
                str(item.get("Value") or item.get("value") or "")
                for item in value if isinstance(item, dict)}
    return {}


def _candidate(name: str, labels: Any, name_contains: str) -> tuple[bool, str | None]:
    if not name or (name_contains and name_contains.casefold() not in name.casefold()):
        return False, None
    folded = _labels(labels)
    environment = next((value for key, value in folded.items() if key in _ENV_KEYS and value.strip()), "")
    marker = environment if _STAGING.search(environment) else name if _STAGING.search(name) else ""
    return bool(marker), environment[:128] or None


def _row(cloud: str, name: str, region: str, project: str | None, version: Any,
         state: Any, environment: str | None) -> dict[str, Any]:
    return {"cloud": cloud, "name": name[:256], "region": region[:128] or None,
            "project": project[:256] if project else None,
            "database_version": str(version)[:128] if version else None,
            "state": str(state)[:64] if state else None,
            "environment": environment}


def _aws_inventory(args: dict[str, Any], name_contains: str,
                   results: list[dict[str, Any]], failures: list[dict[str, str]]) -> None:
    aws = shutil.which("aws")
    if not aws:
        failures.append({"cloud": "aws", "reason": "AWS CLI was not found on PATH"})
        return
    profile = str(args.get("aws_profile") or os.environ.get("AWS_PROFILE") or "default").strip()
    if not _PROFILE_RE.fullmatch(profile):
        raise ValueError("aws_profile contains unsupported characters")
    raw_regions = args.get("aws_regions") or []
    if not isinstance(raw_regions, list) or len(raw_regions) > 40:
        raise ValueError("aws_regions must contain at most 40 regions")
    regions: list[str] = []
    for raw in raw_regions:
        region = str(raw).strip()
        if not _REGION_RE.fullmatch(region):
            raise ValueError("aws_regions contains an invalid region")
        if region not in regions:
            regions.append(region)
    if not regions:
        configured = _configured_region(profile)
        identity_region = configured or "us-east-1"
        listed, error = _aws_run(aws, ["ec2", "describe-regions", "--all-regions"],
                                 profile, identity_region, 45)
        if error:
            failures.append({"cloud": "aws", "reason": error})
            return
        rows = listed.get("Regions") if isinstance(listed, dict) else None
        if not isinstance(rows, list):
            failures.append({"cloud": "aws", "reason": "AWS returned an unexpected Region list"})
            return
        regions = sorted({str(row.get("RegionName")) for row in rows if isinstance(row, dict)
                          and _REGION_RE.fullmatch(str(row.get("RegionName") or ""))
                          and row.get("OptInStatus") in {"opt-in-not-required", "opted-in"}})
        regions = regions[:40]
    identity_region = regions[0] if regions else (_configured_region(profile) or "us-east-1")
    account_id, error, _ = _identity(aws, profile, identity_region, auto_login=False)
    if error:
        failures.append({"cloud": "aws", "reason": error})
        return
    for region in regions:
        data, error = _aws_run(aws, ["rds", "describe-db-instances"], profile, region, 60)
        if error:
            failures.append({"cloud": "aws", "region": region, "reason": error})
            continue
        dbs = data.get("DBInstances") if isinstance(data, dict) else None
        if not isinstance(dbs, list):
            failures.append({"cloud": "aws", "region": region,
                             "reason": "AWS returned an unexpected RDS instance list"})
            continue
        for item in dbs:
            if not isinstance(item, dict):
                continue
            name = str(item.get("DBInstanceIdentifier") or "")
            matches, environment = _candidate(name, item.get("TagList"), name_contains)
            if not matches:
                continue
            results.append(_row("aws", name, region, account_id,
                                item.get("EngineVersion") or item.get("Engine"),
                                item.get("DBInstanceStatus"), environment))
            if len(results) >= _MAX_RESULTS:
                return


def _azure_inventory(name_contains: str, results: list[dict[str, Any]],
                     failures: list[dict[str, str]]) -> None:
    code, account = _az_run(["account", "show", "--output", "json"], timeout=30)
    if code or not isinstance(account, dict):
        failures.append({"cloud": "azure", "reason": "Azure CLI could not resolve the active subscription"})
        return
    subscription = str(account.get("id") or "")
    code, servers = _az_run(["postgres", "flexible-server", "list", "--output", "json"], timeout=90)
    if code or not isinstance(servers, list):
        failures.append({"cloud": "azure", "reason": "Azure CLI could not list PostgreSQL Flexible Servers"})
        return
    for item in servers:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        matches, environment = _candidate(name, item.get("tags"), name_contains)
        if not matches:
            continue
        results.append(_row("azure", name, str(item.get("location") or ""), subscription,
                            item.get("version"),
                            item.get("state"), environment))
        if len(results) >= _MAX_RESULTS:
            return


def _gcp_inventory(args: dict[str, Any], name_contains: str,
                    results: list[dict[str, Any]], failures: list[dict[str, str]]) -> None:
    gcloud = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not gcloud:
        failures.append({"cloud": "gcp", "reason": "gcloud CLI was not found on PATH"})
        return
    raw_projects = args.get("gcp_projects") or []
    if not isinstance(raw_projects, list) or len(raw_projects) > 50:
        raise ValueError("gcp_projects must contain at most 50 project IDs")
    projects: list[str] = []
    for raw in raw_projects:
        project = str(raw).strip()
        if not _PROJECT.fullmatch(project):
            raise ValueError("gcp_projects contains an invalid project ID")
        if project not in projects:
            projects.append(project)
    if not projects:
        try:
            active = _gcloud_json(gcloud, ["config", "get-value", "project", "--quiet", "--format=json"],
                                  "active project lookup")
        except RuntimeError as exc:
            failures.append({"cloud": "gcp", "reason": str(exc)[:300]})
            return
        if not isinstance(active, str) or not _PROJECT.fullmatch(active):
            failures.append({"cloud": "gcp", "reason": "No valid active gcloud project is configured"})
            return
        projects = [active]
    for project in projects:
        try:
            instances = _gcloud_json(gcloud, ["sql", "instances", "list", "--project", project,
                                               "--format=json"], "Cloud SQL inventory")
            if not isinstance(instances, list):
                raise RuntimeError("gcloud returned an unexpected Cloud SQL instance list")
        except RuntimeError as exc:
            failures.append({"cloud": "gcp", "project": project, "reason": str(exc)[:300]})
            continue
        for item in instances:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            settings = item.get("settings") if isinstance(item.get("settings"), dict) else {}
            labels = settings.get("userLabels") or item.get("labels")
            matches, environment = _candidate(name, labels, name_contains)
            if not matches:
                continue
            results.append(_row("gcp", name, str(item.get("region") or ""), project,
                                item.get("databaseVersion"), item.get("state"), environment))
            if len(results) >= _MAX_RESULTS:
                return


def list_e2e_staging_instances(args: dict[str, Any]) -> dict[str, Any]:
    raw_clouds = args.get("clouds") or ["aws", "azure", "gcp"]
    if not isinstance(raw_clouds, list) or len(raw_clouds) > 3:
        raise ValueError("clouds must contain up to three cloud names")
    clouds = list(dict.fromkeys(str(item).strip().casefold() for item in raw_clouds))
    if any(cloud not in {"aws", "azure", "gcp"} for cloud in clouds):
        raise ValueError("clouds may contain only aws, azure, and gcp")
    name_contains = str(args.get("name_contains") or "").strip()
    if len(name_contains) > 128 or any(ord(char) < 32 for char in name_contains):
        raise ValueError("name_contains must be at most 128 printable characters")
    results: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    if "aws" in clouds:
        _aws_inventory(args, name_contains, results, failures)
    if "azure" in clouds and len(results) < _MAX_RESULTS:
        _azure_inventory(name_contains, results, failures)
    if "gcp" in clouds and len(results) < _MAX_RESULTS:
        _gcp_inventory(args, name_contains, results, failures)
    results.sort(key=lambda row: (str(row["cloud"]), str(row["project"] or ""),
                                  str(row["region"] or ""), str(row["name"])))
    return {"available": not failures or bool(results), "partial": bool(failures),
            "clouds_requested": clouds, "name_contains": name_contains or None,
            "instance_count": len(results), "instances": results, "failures": failures,
            "truncated": len(results) >= _MAX_RESULTS,
            "note": "Read-only database-server inventory; only names or environment labels marked staging, E2E, or preproduction are returned."}
