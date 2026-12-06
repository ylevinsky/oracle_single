from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_PROFILE_RE = re.compile(r"[A-Za-z0-9+=,.@_-]{1,128}\Z")
_REGION_RE = re.compile(r"[A-Za-z0-9-]{3,64}\Z")
_PROJECT_ALIASES = {f"private-choice-{index}" for index in range(1, 5)}


def _project_config(project_name: str) -> dict[str, str]:
    raw = os.environ.get("POSTGRES_COMMON_AWS_PROJECTS_JSON", "")
    if not raw:
        return {}
    try:
        projects = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("POSTGRES_COMMON_AWS_PROJECTS_JSON must be a JSON object") from None
    if not isinstance(projects, dict):
        raise ValueError("POSTGRES_COMMON_AWS_PROJECTS_JSON must be a JSON object")
    value = projects.get(project_name)
    if isinstance(value, str):
        return {"profile": value.strip()}
    if isinstance(value, dict):
        return {key: value[key].strip() for key in ("profile", "region")
                if isinstance(value.get(key), str) and value[key].strip()}
    return {}


def _configured_region(profile: str) -> str | None:
    for key in ("AWS_REGION", "AWS_DEFAULT_REGION"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    path = Path(os.environ.get("AWS_CONFIG_FILE", str(Path.home() / ".aws" / "config"))).expanduser()
    if not path.is_file() or path.is_symlink():
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8")
        section = "default" if profile == "default" else f"profile {profile}"
        value = parser.get(section, "region", fallback="").strip()
        return value or None
    except (OSError, configparser.Error):
        return None


def _command(executable: str, arguments: list[str]) -> list[str]:
    if os.name == "nt" and Path(executable).suffix.casefold() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline([executable, *arguments])]
    return [executable, *arguments]


def _run(aws: str, arguments: list[str], profile: str, region: str,
         timeout: int) -> tuple[dict[str, Any] | None, str | None]:
    command = [*arguments, "--profile", profile, "--region", region, "--output", "json", "--no-cli-pager"]
    try:
        result = subprocess.run(_command(aws, command), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=timeout, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return None, "AWS CLI operation timed out"
    except OSError as exc:
        return None, type(exc).__name__
    if result.returncode:
        return None, f"AWS CLI operation failed with exit code {result.returncode}; error output suppressed"
    if len(result.stdout) > 1_000_000:
        return None, "AWS CLI response exceeded the 1 MB limit"
    try:
        payload = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None, "AWS CLI returned invalid JSON"
    if not isinstance(payload, dict):
        return None, "AWS CLI returned an unexpected response"
    return payload, None


def _resolve_project(project_name: str, profile_arg: str = "",
                     region_arg: str = "") -> tuple[str | None, str | None, str | None]:
    if project_name not in _PROJECT_ALIASES:
        raise ValueError("project_name must be one of the documented project aliases")
    config = _project_config(project_name)
    profile = profile_arg.strip() or config.get("profile", "")
    if not profile:
        return None, None, "Select profile or map project_name to a profile in POSTGRES_COMMON_AWS_PROJECTS_JSON"
    if not _PROFILE_RE.fullmatch(profile):
        raise ValueError("profile contains unsupported characters")
    region = region_arg.strip() or config.get("region") or _configured_region(profile)
    if not region or not _REGION_RE.fullmatch(region):
        return profile, None, "Set a valid AWS region in the selected profile or AWS_REGION/AWS_DEFAULT_REGION"
    return profile, region, None


def _identity(aws: str, profile: str, region: str, auto_login: bool = False) -> tuple[str | None, str | None, bool]:
    identity, error = _run(aws, ["sts", "get-caller-identity"], profile, region, 20)
    login_attempted = False
    if error and auto_login:
        from tofu_tools import _maybe_sso_login

        login_attempted, login_error = _maybe_sso_login(profile, 300)
        if login_error:
            return None, login_error, login_attempted
        if login_attempted:
            identity, error = _run(aws, ["sts", "get-caller-identity"], profile, region, 20)
    if error:
        return None, error, login_attempted
    account_id = identity.get("Account")
    if not isinstance(account_id, str) or not re.fullmatch(r"\d{12}", account_id):
        return None, "AWS identity response did not include a valid account ID", login_attempted
    return account_id, None, login_attempted


def _endpoint(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    return {key: value.get(key) for key in ("Address", "Port", "HostedZoneId") if key in value}


def _rds_instance(value: dict[str, Any]) -> dict[str, Any]:
    result = {key: value.get(key) for key in (
        "DBInstanceIdentifier", "DBInstanceClass", "Engine", "EngineVersion", "DBInstanceStatus",
        "AllocatedStorage", "StorageType", "MultiAZ", "AvailabilityZone", "PubliclyAccessible",
        "BackupRetentionPeriod", "DBClusterIdentifier") if key in value}
    result["endpoint"] = _endpoint(value.get("Endpoint"))
    group = value.get("DBSubnetGroup")
    if isinstance(group, dict):
        result["subnet_group"] = {key: group[key] for key in ("DBSubnetGroupName", "VpcId") if key in group}
    return result


def _rds_cluster(value: dict[str, Any]) -> dict[str, Any]:
    result = {key: value.get(key) for key in (
        "DBClusterIdentifier", "Status", "Engine", "EngineVersion", "Endpoint", "ReaderEndpoint",
        "Port", "MultiAZ", "AvailabilityZones", "BackupRetentionPeriod", "StorageEncrypted",
        "IAMDatabaseAuthenticationEnabled", "DatabaseName") if key in value}
    members = value.get("DBClusterMembers")
    if isinstance(members, list):
        result["members"] = [{key: member[key] for key in (
            "DBInstanceIdentifier", "IsClusterWriter", "PromotionTier") if key in member}
            for member in members if isinstance(member, dict)]
    return result


def list_aws_account_regions(args: dict[str, Any]) -> dict[str, Any]:
    project_name = str(args["project_name"])
    profile, region, error = _resolve_project(project_name, str(args.get("profile") or ""))
    if error:
        result = {"available": False, "project_name": project_name, "reason": error}
        if profile:
            result["profile"] = profile
        return result
    requested_regions = args.get("regions") or []
    if not isinstance(requested_regions, list) or len(requested_regions) > 40:
        raise ValueError("regions must be a list containing at most 40 names")
    for item in requested_regions:
        if not isinstance(item, str) or not _REGION_RE.fullmatch(item):
            raise ValueError("regions contains an invalid region name")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "profile": profile,
                "reason": "AWS CLI was not found"}

    account_id, error, _ = _identity(aws, profile, region)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile, "reason": error}
    command = ["ec2", "describe-regions", "--all-regions"]
    if requested_regions:
        command.extend(["--region-names", *requested_regions])
    payload, error = _run(aws, command, profile, region, 45)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile, "reason": error}

    region_rows = payload.get("Regions")
    if not isinstance(region_rows, list):
        return {"available": False, "project_name": project_name, "profile": profile,
                "reason": "AWS returned an unexpected Region list"}
    regions = []
    for item in region_rows:
        name = item.get("RegionName") if isinstance(item, dict) else None
        status = item.get("OptInStatus") if isinstance(item, dict) else None
        if isinstance(name, str):
            regions.append({"region": name, "opt_in_status": status,
                            "enabled": status in {"opt-in-not-required", "opted-in"}})
    regions.sort(key=lambda item: item["region"])
    return {"available": True, "project_name": project_name, "profile": profile,
            "account_id": account_id, "region_count": len(regions), "regions": regions}


def list_organization_ec2_instances(args: dict[str, Any]) -> dict[str, Any]:
    """List bounded EC2 metadata for one explicitly configured project profile."""
    project_name = str(args["project_name"])
    profile, region, error = _resolve_project(
        project_name, str(args.get("profile") or ""), str(args.get("region") or ""))
    if error:
        return {"available": False, "project_name": project_name, "reason": error}
    name_contains = str(args.get("name_contains") or "").strip()
    if len(name_contains) > 128 or any(ord(char) < 32 for char in name_contains):
        raise ValueError("name_contains must be at most 128 printable characters")
    states = args.get("instance_states") or []
    allowed_states = {"pending", "running", "shutting-down", "terminated", "stopping", "stopped"}
    if not isinstance(states, list) or len(states) > 6 or any(
            not isinstance(state, str) or state not in allowed_states for state in states):
        raise ValueError("instance_states must contain valid EC2 states")
    instance_id = str(args.get("describe_instance_id") or "").strip()
    if instance_id and not re.fullmatch(r"i-[0-9a-fA-F]{8,17}", instance_id):
        raise ValueError("describe_instance_id must be a valid EC2 instance ID")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": "AWS CLI was not found"}
    account_id, error, _ = _identity(aws, profile, region)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": error}
    command = ["ec2", "describe-instances"]
    filters = []
    if instance_id:
        filters.append("Name=instance-id,Values=" + instance_id)
    if states:
        filters.append("Name=instance-state-name,Values=" + ",".join(states))
    if filters:
        command.extend(["--filters", *filters])
    payload, error = _run(aws, command, profile, region, 60)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "account_id": account_id, "reason": error}
    reservations = payload.get("Reservations")
    if not isinstance(reservations, list):
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": "AWS returned an unexpected EC2 instance list"}
    instances = []
    for reservation in reservations:
        if not isinstance(reservation, dict):
            continue
        for item in reservation.get("Instances", []):
            if not isinstance(item, dict):
                continue
            tags = item.get("Tags") if isinstance(item.get("Tags"), list) else []
            name = next((tag.get("Value") for tag in tags
                         if isinstance(tag, dict) and tag.get("Key") == "Name"), None)
            if name_contains and (not isinstance(name, str) or name_contains.casefold() not in name.casefold()):
                continue
            instances.append({key: item[key] for key in (
                "InstanceId", "InstanceType", "ImageId", "LaunchTime", "VpcId", "SubnetId",
                "PrivateIpAddress", "PublicIpAddress", "Architecture", "PlatformDetails") if key in item}
                | {"name": name, "state": (item.get("State") or {}).get("Name")
                   if isinstance(item.get("State"), dict) else None})
            if len(instances) > 500:
                return {"available": False, "project_name": project_name, "profile": profile,
                        "region": region, "account_id": account_id,
                        "reason": "EC2 result exceeded the 500 instance safety limit; narrow the filters"}
    instances.sort(key=lambda row: str(row.get("InstanceId") or ""))
    return {"available": True, "project_name": project_name, "profile": profile, "region": region,
            "account_id": account_id, "instance_count": len(instances), "instances": instances}


def describe_rds_instances(args: dict[str, Any]) -> dict[str, Any]:
    project_name = str(args["project_name"])
    profile, region, error = _resolve_project(project_name, region_arg=str(args["region"]))
    if error:
        return {"available": False, "project_name": project_name, "region": args["region"], "reason": error}
    identifiers = args.get("db_instance_identifiers")
    if not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 50:
        raise ValueError("db_instance_identifiers must contain 1 to 50 identifiers")
    if any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", item)
           for item in identifiers):
        raise ValueError("db_instance_identifiers contains an invalid identifier")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "region": region, "reason": "AWS CLI was not found"}
    account_id, error, login_attempted = _identity(aws, profile, region, bool(args.get("auto_login", True)))
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": error, "auto_login_attempted": login_attempted}
    cmd = ["rds", "describe-db-instances", "--filters",
           "Name=db-instance-id,Values=" + ",".join(identifiers)]
    payload, error = _run(aws, cmd, profile, region, 60)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "account_id": account_id, "reason": error,
                "auto_login_attempted": login_attempted}
    rows = payload.get("DBInstances")
    if not isinstance(rows, list):
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": "AWS returned an unexpected RDS instance list"}
    instances = [_rds_instance(item) for item in rows if isinstance(item, dict)]
    return {"available": True, "project_name": project_name, "profile": profile, "region": region,
            "account_id": account_id, "instances": instances, "instance_count": len(instances),
            "requested_count": len(identifiers), "auto_login_attempted": login_attempted}


def get_rds_endpoint(args: dict[str, Any]) -> dict[str, Any]:
    project_name = str(args["project_name"])
    profile, region, error = _resolve_project(project_name, region_arg=str(args["region"]))
    if error:
        return {"available": False, "project_name": project_name, "region": args["region"], "reason": error}
    instance_id = str(args.get("db_instance_identifier") or "").strip()
    cluster_id = str(args.get("db_cluster_identifier") or "").strip()
    if not instance_id and not cluster_id:
        raise ValueError("provide db_instance_identifier or db_cluster_identifier")
    for value in (instance_id, cluster_id):
        if value and not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", value):
            raise ValueError("database identifier contains unsupported characters")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "region": region, "reason": "AWS CLI was not found"}
    result: dict[str, Any] = {"available": True, "project_name": project_name, "profile": profile, "region": region}
    if instance_id:
        payload, error = _run(aws, ["rds", "describe-db-instances", "--db-instance-identifier", instance_id],
                              profile, region, 45)
        rows = payload.get("DBInstances") if payload else None
        if error or not isinstance(rows, list):
            result["instance_error"] = error or "AWS returned an unexpected RDS instance list"
        else:
            result["instance"] = _rds_instance(rows[0]) if rows and isinstance(rows[0], dict) else None
    if cluster_id:
        payload, error = _run(aws, ["rds", "describe-db-clusters", "--db-cluster-identifier", cluster_id],
                              profile, region, 45)
        rows = payload.get("DBClusters") if payload else None
        if error or not isinstance(rows, list):
            result["cluster_error"] = error or "AWS returned an unexpected RDS cluster list"
        else:
            result["cluster"] = _rds_cluster(rows[0]) if rows and isinstance(rows[0], dict) else None
    return result


def describe_elasticache_endpoints(args: dict[str, Any]) -> dict[str, Any]:
    groups = args.get("groups")
    if not isinstance(groups, list) or not 1 <= len(groups) <= 5:
        raise ValueError("groups must contain 1 to 5 entries")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "reason": "AWS CLI was not found", "groups": []}
    results = []
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("each group must be an object")
        project_name = str(group.get("project_name") or "")
        region = str(group.get("region") or "")
        group_id = str(group.get("replication_group_id") or "").strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,39}", group_id):
            raise ValueError("replication_group_id contains unsupported characters")
        if not _REGION_RE.fullmatch(region):
            raise ValueError("group region contains unsupported characters")
        profile, resolved_region, error = _resolve_project(project_name, region_arg=region)
        if error:
            results.append({"replication_group_id": group_id, "project_name": project_name,
                            "region": region, "available": False, "reason": error})
            continue
        payload, error = _run(aws, ["elasticache", "describe-replication-groups",
                                    "--replication-group-id", group_id], profile, resolved_region, 45)
        if error:
            results.append({"replication_group_id": group_id, "project_name": project_name,
                            "profile": profile, "region": resolved_region, "available": False, "reason": error})
            continue
        rows = payload.get("ReplicationGroups")
        if not isinstance(rows, list):
            results.append({"replication_group_id": group_id, "project_name": project_name,
                            "profile": profile, "region": resolved_region, "available": False,
                            "reason": "AWS returned an unexpected ElastiCache group list"})
            continue
        if not rows or not isinstance(rows[0], dict):
            results.append({"replication_group_id": group_id, "project_name": project_name,
                            "profile": profile, "region": resolved_region, "available": True, "group": None})
            continue
        source = rows[0]
        group_result = {key: source[key] for key in (
            "ReplicationGroupId", "Status", "ClusterEnabled", "MultiAZ",
            "AutomaticFailover", "TransitEncryptionEnabled", "AtRestEncryptionEnabled") if key in source}
        group_result["primary_endpoint"] = _endpoint(source.get("NodeGroups", [{}])[0].get("PrimaryEndpoint")
            if isinstance(source.get("NodeGroups"), list) and source["NodeGroups"]
            and isinstance(source["NodeGroups"][0], dict) else None)
        group_result["reader_endpoint"] = _endpoint(source.get("ReaderEndpoint"))
        results.append({"replication_group_id": group_id, "project_name": project_name, "profile": profile,
                        "region": resolved_region, "available": True, "group": group_result})
    return {"available": True, "group_count": len(results), "groups": results}


def rds_postgresql_log_auth_failures(args: dict[str, Any]) -> dict[str, Any]:
    project_name = str(args["project_name"])
    region_value = str(args["region"])
    profile, region, error = _resolve_project(project_name, region_arg=region_value)
    if error:
        return {"available": False, "project_name": project_name, "region": region_value, "reason": error}
    instance_id = str(args["db_instance_identifier"]).strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", instance_id):
        raise ValueError("db_instance_identifier contains unsupported characters")
    max_lines = max(1, min(int(args.get("max_lines", 400)), 2000))
    max_log_files = max(1, min(int(args.get("max_log_files", 3)), 10))
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "region": region,
                "reason": "AWS CLI was not found"}
    account_id, error, login_attempted = _identity(
        aws, profile, region, bool(args.get("auto_login", True)))
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": error, "auto_login_attempted": login_attempted}
    listed, error = _run(aws, ["rds", "describe-db-log-files", "--db-instance-identifier", instance_id,
                               "--filename-contains", "postgresql", "--max-records", "100"],
                         profile, region, 45)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "account_id": account_id, "reason": error,
                "auto_login_attempted": login_attempted}
    log_files = listed.get("DescribeDBLogFiles")
    if not isinstance(log_files, list):
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": "AWS returned an unexpected RDS log file list"}
    candidates = [item for item in log_files if isinstance(item, dict)
                  and isinstance(item.get("LogFileName"), str)
                  and len(item["LogFileName"]) <= 255
                  and "postgresql" in item["LogFileName"].casefold()
                  and re.fullmatch(r"[A-Za-z0-9._/-]+", item["LogFileName"])
                  and ".." not in item["LogFileName"].split("/")]
    def last_written(item: dict[str, Any]) -> int:
        value = item.get("LastWritten")
        return value if isinstance(value, int) and value >= 0 else 0
    candidates.sort(key=last_written, reverse=True)
    selected = candidates[:max_log_files]
    root_user = re.compile(r"(?i)\b(?:user|role)\b(?:\s+name)?\s*(?:=|is)?\s*[\"']?root[\"']?(?=\W|$)")
    failed_auth = re.compile(r"(?i)(?:authentication failed|failed authentication|no pg_hba\.conf entry|"
                             r"password authentication failed|role\s+[\"']root[\"']\s+does not exist|"
                             r"not permitted to log in)")
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error

    matches: list[dict[str, str]] = []
    errors = 0
    for item in selected:
        filename = item["LogFileName"]
        payload, error = _run(aws, ["rds", "download-db-log-file-portion", "--no-paginate",
                                    "--db-instance-identifier", instance_id, "--log-file-name", filename],
                              profile, region, 45)
        if error:
            errors += 1
            continue
        text = payload.get("LogFileData")
        if not isinstance(text, str):
            errors += 1
            continue
        for line in reversed(text.splitlines()):
            if root_user.search(line) and failed_auth.search(line):
                clean = str(_redact(_sanitize_error(line)))[:2000]
                matches.append({"log_file": filename, "line": clean})
                if len(matches) > max_lines:
                    break
        if len(matches) > max_lines:
            break
    return {"available": True, "project_name": project_name, "profile": profile, "region": region,
            "account_id": account_id, "db_instance_identifier": instance_id,
            "log_files_scanned": len(selected), "log_files_with_errors": errors,
            "matches": matches[:max_lines], "match_count": min(len(matches), max_lines),
            "truncated": len(matches) > max_lines, "auto_login_attempted": login_attempted}
