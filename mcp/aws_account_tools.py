from __future__ import annotations

import configparser
from datetime import date, datetime
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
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


def ec2_instance_connect_probe(args: dict[str, Any]) -> dict[str, Any]:
    """Push a one-use EC2 Instance Connect key and make a bounded SSH probe."""
    instance_id = str(args.get("instance_id") or "").strip()
    if not re.fullmatch(r"i-[0-9a-fA-F]{8,17}", instance_id):
        raise ValueError("instance_id must be a valid EC2 instance ID")
    project_name = str(args.get("project_name") or "private-choice-1")
    if project_name not in {"private-choice-1", "private-choice-2", "private-choice-3"}:
        raise ValueError("project_name must be one of the documented project aliases")
    ssh_user = str(args.get("ssh_user") or "ec2-user").strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}", ssh_user):
        raise ValueError("ssh_user must be a valid Linux account name")
    profile, region, error = _resolve_project(
        project_name, str(args.get("profile") or ""), str(args.get("region") or ""))
    if error:
        return {"available": False, "reachable": False, "project_name": project_name,
                "instance_id": instance_id, "reason": error}
    aws = shutil.which("aws")
    ssh = shutil.which("ssh")
    keygen = shutil.which("ssh-keygen")
    if not aws:
        reason = "AWS CLI was not found"
    elif not ssh or not keygen:
        reason = "OpenSSH client and ssh-keygen are required"
    else:
        reason = ""
    if reason:
        return {"available": False, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "reason": reason}

    payload, error = _run(aws, ["ec2", "describe-instances", "--instance-ids", instance_id],
                          profile, region, 30)
    if error:
        return {"available": False, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "reason": error}
    reservations = payload.get("Reservations")
    instance = next((item for reservation in reservations if isinstance(reservation, dict)
                     for item in reservation.get("Instances", [])
                     if isinstance(item, dict) and item.get("InstanceId") == instance_id),
                    None) if isinstance(reservations, list) else None
    if not isinstance(instance, dict):
        return {"available": True, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "reason": "Instance was not found in the selected account and Region"}
    state = instance.get("State", {}).get("Name") if isinstance(instance.get("State"), dict) else None
    az = instance.get("Placement", {}).get("AvailabilityZone") if isinstance(instance.get("Placement"), dict) else None
    if state != "running":
        return {"available": True, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "instance_state": state, "reason": "Instance is not running"}
    if not isinstance(az, str) or not az:
        return {"available": True, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "reason": "AWS did not return the instance Availability Zone"}
    host = instance.get("PublicIpAddress") or instance.get("PrivateIpAddress")
    if not isinstance(host, str) or not host or any(char not in "0123456789abcdefABCDEF:." for char in host):
        return {"available": True, "reachable": False, "project_name": project_name,
                "profile": profile, "region": region, "instance_id": instance_id,
                "reason": "Instance has no usable IP address for an SSH probe"}

    with tempfile.TemporaryDirectory(prefix="ec2-eic-probe-") as temp_dir:
        key_path = str(Path(temp_dir) / "probe_key")
        try:
            generated = subprocess.run(
                _command(keygen, ["-q", "-t", "ed25519", "-N", "", "-f", key_path]),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=15, shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "reachable": False, "project_name": project_name,
                    "profile": profile, "region": region, "instance_id": instance_id,
                    "reason": f"Temporary SSH key generation failed ({type(exc).__name__})"}
        if generated.returncode != 0:
            return {"available": False, "reachable": False, "project_name": project_name,
                    "profile": profile, "region": region, "instance_id": instance_id,
                    "reason": "Temporary SSH key generation failed"}
        _, error = _run(aws, ["ec2-instance-connect", "send-ssh-public-key",
                              "--instance-id", instance_id, "--availability-zone", az,
                              "--instance-os-user", ssh_user,
                              "--ssh-public-key", "file://" + key_path + ".pub"], profile, region, 20)
        if error:
            return {"available": True, "reachable": False, "project_name": project_name,
                    "profile": profile, "region": region, "instance_id": instance_id,
                    "instance_state": state, "reason": "EC2 Instance Connect rejected or could not deliver the temporary key"}
        known_hosts = str(Path(temp_dir) / "known_hosts")
        try:
            probe = subprocess.run(
                _command(ssh, ["-i", key_path, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                               "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + known_hosts,
                               "-o", "ConnectTimeout=8", "-o", "ConnectionAttempts=1",
                               "-o", "LogLevel=ERROR", f"{ssh_user}@{host}", "true"]),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=12, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return {"available": True, "reachable": False, "project_name": project_name,
                    "profile": profile, "region": region, "instance_id": instance_id,
                    "instance_state": state, "reason": "SSH probe timed out"}
        except OSError as exc:
            return {"available": False, "reachable": False, "project_name": project_name,
                    "profile": profile, "region": region, "instance_id": instance_id,
                    "reason": f"SSH probe could not start ({type(exc).__name__})"}
    return {"available": True, "reachable": probe.returncode == 0,
            "project_name": project_name, "profile": profile, "region": region,
            "instance_id": instance_id, "instance_state": state,
            "ssh_user": ssh_user, "host_type": "public" if instance.get("PublicIpAddress") else "private",
            "reason": "SSH probe succeeded" if probe.returncode == 0 else
                     "SSH connection or authentication failed; diagnostic output suppressed"}


def check_aws_cost(args: dict[str, Any]) -> dict[str, Any]:
    """Return bounded Cost Explorer totals for one or more configured projects."""
    project_name = str(args.get("project_name") or "")
    if project_name != "all" and project_name not in _PROJECT_ALIASES:
        raise ValueError("project_name must be a documented project alias or all")
    start = str(args.get("start") or "").strip()
    end = str(args.get("end") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end):
        return {"available": False, "project_name": project_name,
                "reason": "Provide start and end as ISO dates (end is exclusive)"}
    try:
        start_day = date.fromisoformat(start)
        end_day = date.fromisoformat(end)
    except ValueError:
        return {"available": False, "project_name": project_name,
                "reason": "Provide start and end as ISO dates (end is exclusive)"}
    if end_day <= start_day or (end_day - start_day).days > 400:
        raise ValueError("date range must be positive and no longer than 400 days")
    granularity = str(args.get("granularity") or "MONTHLY").upper()
    if granularity not in {"DAILY", "MONTHLY", "HOURLY"}:
        raise ValueError("granularity must be DAILY, MONTHLY, or HOURLY")
    metric = str(args.get("metric") or "UnblendedCost")
    allowed_metrics = {"AmortizedCost", "BlendedCost", "NetAmortizedCost", "NetUnblendedCost",
                       "NormalizedUsageAmount", "UnblendedCost", "UsageQuantity"}
    if metric not in allowed_metrics:
        raise ValueError("metric must be a supported Cost Explorer metric")
    if not shutil.which("aws"):
        return {"available": False, "project_name": project_name, "reason": "AWS CLI was not found"}
    aliases = sorted(_PROJECT_ALIASES) if project_name == "all" else [project_name]
    results = []
    for alias in aliases:
        profile_arg = str(args.get("profile") or "") if project_name != "all" else ""
        profile, region, error = _resolve_project(alias, profile_arg)
        if error:
            results.append({"project_name": alias, "available": False, "reason": error})
            continue
        account_id, error, _ = _identity(shutil.which("aws") or "aws", profile, region)
        if error:
            results.append({"project_name": alias, "profile": profile, "region": region,
                            "available": False, "reason": error})
            continue
        payload, error = _run(shutil.which("aws") or "aws", [
            "ce", "get-cost-and-usage", "--time-period", f"Start={start},End={end}",
            "--granularity", granularity, "--metrics", metric], profile, region, 60)
        if error:
            results.append({"project_name": alias, "profile": profile, "region": region,
                            "account_id": account_id, "available": False, "reason": error})
            continue
        periods = payload.get("ResultsByTime")
        if not isinstance(periods, list):
            results.append({"project_name": alias, "profile": profile, "region": region,
                            "account_id": account_id, "available": False,
                            "reason": "AWS returned an unexpected Cost Explorer response"})
            continue
        rows = []
        for period in periods:
            if not isinstance(period, dict):
                continue
            interval = period.get("TimePeriod")
            total = period.get("Total")
            value = total.get(metric) if isinstance(total, dict) else None
            if isinstance(interval, dict) and isinstance(value, dict):
                rows.append({"start": interval.get("Start"), "end": interval.get("End"),
                             "amount": value.get("Amount"), "unit": value.get("Unit"),
                             "estimated": period.get("Estimated")})
        results.append({"project_name": alias, "profile": profile, "region": region,
                        "account_id": account_id, "available": True, "metric": metric,
                        "granularity": granularity, "period_count": len(rows), "periods": rows})
    return {"available": any(item.get("available") for item in results),
            "project_name": project_name, "start": start, "end": end, "metric": metric,
            "granularity": granularity, "results": results}


def get_aws_support_case_communications(args: dict[str, Any]) -> dict[str, Any]:
    """Read one paged set of communications from an AWS Support case."""
    case_id = str(args.get("case_id") or "").strip()
    display_id = str(args.get("display_id") or "").strip()
    project_name = str(args.get("project_name") or "")
    if bool(case_id) == bool(display_id):
        raise ValueError("provide exactly one of case_id or display_id")
    if case_id and not re.fullmatch(r"[A-Za-z0-9-]{1,256}", case_id):
        raise ValueError("case_id contains unsupported characters")
    if display_id and not re.fullmatch(r"\d{1,32}", display_id):
        raise ValueError("display_id must contain 1 to 32 digits")
    if project_name not in _PROJECT_ALIASES:
        return {"available": False, "reason": "Select a configured project_name alias"}
    limit = args.get("max_results", 25)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 10 <= limit <= 100:
        raise ValueError("max_results must be an integer from 10 to 100")
    next_token = str(args.get("next_token") or "")
    if len(next_token) > 4096 or any(ord(char) < 32 for char in next_token):
        raise ValueError("next_token is invalid or too long")
    after_time = str(args.get("after_time") or "").strip()
    before_time = str(args.get("before_time") or "").strip()
    try:
        after_dt = datetime.fromisoformat(after_time.replace("Z", "+00:00")) if after_time else None
        before_dt = datetime.fromisoformat(before_time.replace("Z", "+00:00")) if before_time else None
    except ValueError:
        raise ValueError("after_time and before_time must be ISO-8601 timestamps") from None
    if after_dt and before_dt and after_dt >= before_dt:
        raise ValueError("after_time must be earlier than before_time")
    profile, region, error = _resolve_project(project_name, str(args.get("profile") or ""), "us-east-1")
    if error:
        return {"available": False, "project_name": project_name, "reason": error}
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "reason": "AWS CLI was not found"}
    if display_id:
        case_payload, error = _run(aws, ["support", "describe-cases", "--display-id", display_id,
                                         "--include-resolved-cases", "--no-include-communications",
                                         "--max-items", "2", "--no-paginate"], profile, region, 45)
        if error:
            return {"available": False, "project_name": project_name, "profile": profile,
                    "region": region, "reason": error}
        cases = case_payload.get("cases")
        if not isinstance(cases, list):
            return {"available": False, "project_name": project_name, "profile": profile,
                    "region": region, "reason": "AWS returned an unexpected support case list"}
        matched = [item for item in cases if isinstance(item, dict) and item.get("displayId") == display_id]
        if len(matched) != 1 or not isinstance(matched[0].get("caseId"), str):
            return {"available": False, "project_name": project_name, "profile": profile,
                    "region": region, "display_id": display_id,
                    "reason": "AWS did not resolve the display ID to exactly one case"}
        case_id = matched[0]["caseId"]
    command = ["support", "describe-communications", "--case-id", case_id,
               "--max-results", str(limit), "--no-paginate"]
    if after_time:
        command.extend(["--after-time", after_time])
    if before_time:
        command.extend(["--before-time", before_time])
    if next_token:
        command.extend(["--next-token", next_token])
    payload, error = _run(aws, command, profile, region, 60)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "case_id": case_id, "reason": error}
    source_rows = payload.get("communications")
    if not isinstance(source_rows, list):
        return {"available": False, "project_name": project_name, "profile": profile,
                "region": region, "case_id": case_id,
                "reason": "AWS returned an unexpected communications list"}
    communications = []
    for source in source_rows[:limit]:
        if not isinstance(source, dict):
            continue
        item = {key: source[key] for key in ("communicationId", "timeCreated", "submittedBy") if key in source}
        body = source.get("body")
        if isinstance(body, str):
            item["body"] = body[:20000]
            if len(body) > 20000:
                item["body_truncated"] = True
        attachments = source.get("attachmentSet")
        if isinstance(attachments, list):
            item["attachments"] = [{key: attachment[key] for key in ("attachmentId", "fileName")
                                    if key in attachment}
                                   for attachment in attachments if isinstance(attachment, dict)][:20]
        communications.append(item)
    return {"available": True, "project_name": project_name, "profile": profile, "region": region,
            "case_id": case_id, "display_id": display_id or None,
            "communication_count": len(communications), "communications": communications,
            "next_token": payload.get("nextToken")}


def _terraform_blocks(text: str, kind: str) -> list[tuple[str, str, str]]:
    pattern = (r'resource\s+"([^"]+)"\s+"([^"]+)"\s*\{' if kind == "resource"
               else r'provider\s+"([^"]+)"\s*\{')
    results=[]
    for match in re.finditer(pattern,text):
        brace=text.find("{",match.start(),match.end())
        depth=0; quoted=False; escaped=False; end=None
        for index in range(brace,len(text)):
            char=text[index]
            if quoted:
                if escaped: escaped=False
                elif char=="\\": escaped=True
                elif char=='"': quoted=False
                continue
            if char=='"': quoted=True
            elif char=="{": depth+=1
            elif char=="}":
                depth-=1
                if depth==0: end=index; break
        if end is None: continue
        label=match.group(2) if kind=="resource" else ""
        results.append((match.group(1),label,text[brace+1:end]))
    return results


def capture_aws_rds_primary_flags(args: dict[str, Any]) -> dict[str, Any]:
    """Read PostgreSQL replication flags from Terraform-referenced RDS parameter groups."""
    root_text=str(args.get("repo_path") or "").strip()
    if not root_text:
        return {"available":False,"reason":"Provide repo_path to the production Terraform configuration"}
    root=Path(root_text).expanduser()
    if not root.exists() or root.is_symlink():
        return {"available":False,"reason":"repo_path is unavailable or is a symbolic link"}
    requested=args.get("files") or []
    if not isinstance(requested,list) or len(requested)>200 or any(not isinstance(item,str) or not item.strip() for item in requested):
        raise ValueError("files must contain at most 200 non-empty paths")
    if requested:
        candidates=[]
        for item in requested:
            source=Path(item).expanduser()
            if not source.is_absolute(): source=root/source
            try: source=source.resolve(strict=True); source.relative_to(root.resolve())
            except (OSError,ValueError): continue
            if source.is_file() and not source.is_symlink(): candidates.append(source)
    elif root.is_file():
        candidates=[root.resolve()]
    else:
        candidates=[]
        for current,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if name.casefold() not in {".git",".terraform","node_modules"}
                     and not (Path(current)/name).is_symlink()]
            for name in names:
                path=Path(current)/name
                low=name.casefold()
                if (low.endswith((".tf",".tfvars")) or low.endswith((".tfvars.json",".tf.json"))) and not path.is_symlink():
                    candidates.append(path)
            if len(candidates)>=500: break
    candidates=sorted(set(candidates))[:500]
    texts=[]; parse_errors=[]
    for path in candidates:
        try:
            if path.stat().st_size>2_000_000: continue
            texts.append((path,path.read_text(encoding="utf-8")))
        except (OSError,UnicodeError) as exc:
            if len(parse_errors)<50: parse_errors.append({"file":str(path),"error_type":type(exc).__name__})
    regions={"":None}; groups={}; instances=[]
    for path,content in texts:
        for kind,label,body in _terraform_blocks(content,"provider"):
            if kind!="aws": continue
            alias=re.search(r'(?m)^\s*alias\s*=\s*"([^"]+)"',body)
            region_match=re.search(r'(?m)^\s*region\s*=\s*"([a-z0-9-]+)"',body)
            if region_match:
                regions[alias.group(1) if alias else ""]=region_match.group(1)
        for kind,label,body in _terraform_blocks(content,"resource"):
            if kind=="aws_db_parameter_group":
                name=re.search(r'(?m)^\s*name\s*=\s*"([A-Za-z0-9_.:-]{1,255})"',body)
                if name: groups[label]=name.group(1)
            elif kind=="aws_db_instance":
                if re.search(r'(?m)^\s*replicate_source_db\s*=',body): continue
                ref=re.search(r'(?m)^\s*parameter_group_name\s*=\s*(.+?)\s*(?:#.*)?$',body)
                if not ref: continue
                value=ref.group(1).strip().strip('"')
                group_ref=re.search(r'aws_db_parameter_group\.([A-Za-z0-9_-]+)\.name',value)
                group_name=groups.get(group_ref.group(1)) if group_ref else value
                if not group_name or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,255}',group_name): continue
                provider=re.search(r'(?m)^\s*provider\s*=\s*aws\.([A-Za-z0-9_-]+)',body)
                region=regions.get(provider.group(1) if provider else "")
                if region: instances.append({"file":str(path),"resource":label,"region":region,"parameter_group":group_name})
    commercial=lambda region: not region.startswith(("cn-","us-gov-","us-iso","us-isob-","us-isof-"))
    targets=[]; seen=set()
    for item in instances:
        key=(item["region"],item["parameter_group"])
        if key not in seen and commercial(item["region"]): seen.add(key); targets.append(item)
    if not targets:
        return {"available":False,"repo_path":str(root),"files_scanned":len(texts),
                "reason":"No commercial-region primary RDS parameter groups with literal Terraform regions were resolved",
                "parse_errors":parse_errors}
    aws=shutil.which("aws")
    if not aws:
        return {"available":False,"repo_path":str(root),"files_scanned":len(texts),
                "reason":"AWS CLI was not found","targets":targets,"parse_errors":parse_errors}
    profile=str(args.get("profile") or "default").strip()
    if not _PROFILE_RE.fullmatch(profile): raise ValueError("profile contains unsupported characters")
    flag_names={"max_worker_processes","max_wal_senders","max_replication_slots"}; results=[]
    for item in targets[:100]:
        payload,error=_run(aws,["rds","describe-db-parameters","--db-parameter-group-name",item["parameter_group"]],profile,item["region"],60)
        if error:
            results.append({**item,"available":False,"reason":error}); continue
        parameters=payload.get("Parameters")
        if not isinstance(parameters,list):
            results.append({**item,"available":False,"reason":"AWS returned an unexpected parameter list"}); continue
        flags={}
        for parameter in parameters:
            if isinstance(parameter,dict) and parameter.get("ParameterName") in flag_names:
                flags[parameter["ParameterName"]]={key:parameter.get(key) for key in
                    ("ParameterValue","Source","ApplyType","ApplyMethod") if key in parameter}
        results.append({**item,"available":True,"flags":flags,
                        "missing_flags":sorted(flag_names-set(flags))})
    return {"available":any(item.get("available") for item in results),"repo_path":str(root),
            "profile":profile,"files_scanned":len(texts),"target_count":len(targets),
            "results":results,"parse_errors":parse_errors}


def check_rds_drift(args: dict[str, Any]) -> dict[str, Any]:
    """Compare literal aws_db_instance Terraform attributes with live RDS values."""
    project=str(args.get("project_name") or "")
    files=args.get("files") or []
    if not isinstance(files,list) or len(files)>200 or any(not isinstance(x,str) or not x.strip() for x in files):
        raise ValueError("files must contain at most 200 non-empty paths")
    if not files:
        files=[item for item in os.environ.get("POSTGRES_COMMON_TERRAFORM_FILES","").split(os.pathsep) if item]
    if not files:
        return {"available":False,"project_name":project,"reason":"Provide Terraform files or configure POSTGRES_COMMON_TERRAFORM_FILES"}
    repo=Path(__file__).resolve().parent.parent
    paths=[]
    for item in files:
        path=Path(item).expanduser()
        if not path.is_absolute(): path=repo/path
        try:
            path=path.resolve(strict=True)
            if path.is_file() and not path.is_symlink() and path.stat().st_size<=2_000_000: paths.append(path)
        except OSError: continue
    from aws_account_tools import _terraform_blocks
    provider_regions={"":None}; configurations=[]
    for path in sorted(set(paths)):
        try: content=path.read_text(encoding="utf-8")
        except (OSError,UnicodeError): continue
        for kind,_,body in _terraform_blocks(content,"provider"):
            if kind!="aws": continue
            alias=re.search(r'(?m)^\s*alias\s*=\s*"([^"]+)"',body)
            region=re.search(r'(?m)^\s*region\s*=\s*"([a-z0-9-]+)"',body)
            if region: provider_regions[alias.group(1) if alias else ""]=region.group(1)
        for kind,label,body in _terraform_blocks(content,"resource"):
            if kind!="aws_db_instance" or re.search(r'(?m)^\s*replicate_source_db\s*=',body): continue
            def value(attr: str) -> str | None:
                match=re.search(r'(?m)^\s*'+re.escape(attr)+r'\s*=\s*("[^"\n]*"|[0-9]+|true|false)\s*(?:#.*)?$',body,re.I)
                if not match: return None
                raw=match.group(1)
                return raw[1:-1] if raw.startswith('"') else raw.casefold()
            identifier=value("identifier")
            provider=re.search(r'(?m)^\s*provider\s*=\s*aws\.([A-Za-z0-9_-]+)',body)
            region=provider_regions.get(provider.group(1) if provider else "")
            if identifier and region:
                item={"identifier":identifier,"region":region,"file":str(path),"resource":label,"_block_body":body}
                for attr in ("instance_class","allocated_storage","storage_type","iops","multi_az","engine_version",
                             "backup_retention_period","publicly_accessible","deletion_protection","storage_encrypted"):
                    parsed=value(attr)
                    if parsed is not None: item[attr]=parsed
                configurations.append(item)
    profile,_,error=_resolve_project(project,str(args.get("profile") or ""),"us-east-1")
    if error: return {"available":False,"project_name":project,"reason":error,"terraform_instances":len(configurations)}
    aws=shutil.which("aws")
    if not aws: return {"available":False,"project_name":project,"profile":profile,"reason":"AWS CLI was not found"}
    fields={"instance_class":"DBInstanceClass","allocated_storage":"AllocatedStorage","storage_type":"StorageType",
            "iops":"Iops","multi_az":"MultiAZ","engine_version":"EngineVersion",
            "backup_retention_period":"BackupRetentionPeriod","publicly_accessible":"PubliclyAccessible",
            "deletion_protection":"DeletionProtection","storage_encrypted":"StorageEncrypted"}
    selected=args.get("parameters") or list(fields)
    if not isinstance(selected,list) or len(selected)>len(fields) or any(name not in fields for name in selected):
        raise ValueError("parameters contains an unsupported RDS drift field")
    allowed={str(item) for item in (args.get("approve_downgrades") or [])}; results=[]
    terraform=shutil.which("terraform") or shutil.which("tofu")
    planned_edits=[]
    for config in configurations[:100]:
        payload,error=_run(aws,["rds","describe-db-instances","--db-instance-identifier",config["identifier"]],
                           profile,config["region"],45)
        if error:
            results.append({"identifier":config["identifier"],"region":config["region"],"available":False,"reason":error})
            continue
        rows=payload.get("DBInstances")
        if not isinstance(rows,list) or not rows or not isinstance(rows[0],dict):
            results.append({"identifier":config["identifier"],"region":config["region"],"available":False,
                            "reason":"AWS returned no matching RDS instance"})
            continue
        actual=rows[0]; pending=actual.get("PendingModifiedValues")
        if not isinstance(pending,dict): pending={}
        state_values={}; state_error=None
        if args.get("check_state"):
            if not terraform:
                state_error="Terraform or OpenTofu CLI was not found"
            else:
                address="aws_db_instance."+config["resource"]
                try:
                    state_result=subprocess.run([terraform,"state","show","-no-color",address],
                        cwd=str(Path(config["file"]).parent),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,timeout=30,shell=False,check=False)
                    if state_result.returncode:
                        state_error="Terraform state entry was unavailable"
                    elif len(state_result.stdout)>500_000:
                        state_error="Terraform state response exceeded the size limit"
                    else:
                        state_text=state_result.stdout.decode("utf-8",errors="replace")
                        for attr,field in fields.items():
                            found=re.search(r"(?m)^\s*"+re.escape(attr)+r"\s*=\s*(.+?)\s*$",state_text)
                            if found:
                                raw=found.group(1).strip().strip('"')
                                if raw in {"true","false"}: state_values[attr]=raw=="true"
                                else:
                                    try: state_values[attr]=int(raw)
                                    except ValueError: state_values[attr]=raw
                except (OSError,subprocess.TimeoutExpired) as exc:
                    state_error=type(exc).__name__
        drift=[]
        for name in selected:
            if name not in config: continue
            live=actual.get(fields[name]); wanted=config[name]
            try:
                if isinstance(live,bool): wanted_value=wanted=="true"
                elif isinstance(live,int): wanted_value=int(wanted)
                elif isinstance(live,float): wanted_value=float(wanted)
                else: wanted_value=str(wanted)
            except ValueError: continue
            if live==wanted_value: continue
            converging=bool(pending.get(fields[name]) in {live,wanted_value})
            if converging and not args.get("include_converging",False): continue
            downgrade=isinstance(live,(int,float)) and isinstance(wanted_value,(int,float)) and live<wanted_value
            approved=name in allowed or config["identifier"]+":"+name in allowed
            difference={"parameter":name,"terraform_value":wanted_value,"aws_value":live,"converging":converging}
            if args.get("check_state"):
                state_value=state_values.get(name)
                difference["terraform_state_value"]=state_value
                difference["state_matches_aws"]=state_value==live if name in state_values else None
            if args.get("fix"):
                difference["proposed_terraform_value"]=live
                difference["fix_blocked_by_downgrade_gate"]=bool(downgrade and not approved)
                if not downgrade or approved:
                    hcl_value=json.dumps(live) if isinstance(live,str) else str(live).lower() if isinstance(live,bool) else str(live)
                    replacement,count=re.subn(r"(?m)^(\s*"+re.escape(name)+r"\s*=\s*)(?:\"[^\"]*\"|[0-9]+|true|false)(\s*(?:#.*)?)$",
                                               lambda match:match.group(1)+hcl_value+match.group(2),
                                               config["_block_body"],count=1)
                    if count:
                        planned_edits.append({"file":config["file"],"resource":config["resource"],
                                              "attribute":name,"hcl_value":hcl_value})
            drift.append(difference)
        row={"identifier":config["identifier"],"region":config["region"],"file":config["file"],
             "available":True,"drift_count":len(drift),"drift":drift}
        if args.get("check_state"): row["terraform_state_error"]=state_error
        results.append(row)
    fix=bool(args.get("fix"))
    dry_run=bool(args.get("dry_run",True)); confirmed=bool(args.get("confirm",False))
    applied_files=[]; edit_errors=[]
    if fix and not dry_run and confirmed and planned_edits:
        updated={}
        for edit in planned_edits:
            filename=edit["file"]
            if filename not in updated:
                target=Path(filename)
                if target.is_symlink():
                    edit_errors.append({"file":filename,"reason":"symbolic links cannot be edited"}); continue
                try: updated[filename]=target.read_text(encoding="utf-8")
                except (OSError,UnicodeError):
                    edit_errors.append({"file":filename,"reason":"file could not be read"}); continue
            current=updated.get(filename)
            if current is None: continue
            block=next((body for kind,label,body in _terraform_blocks(current,"resource")
                        if kind=="aws_db_instance" and label==edit["resource"]),None)
            if block is None:
                edit_errors.append({"file":filename,"reason":"Terraform resource block could not be located"}); continue
            proposed,count=re.subn(
                r"(?m)^(\s*"+re.escape(edit["attribute"])+r"\s*=\s*)(?:\"[^\"]*\"|[0-9]+|true|false)(\s*(?:#.*)?)$",
                lambda match:match.group(1)+edit["hcl_value"]+match.group(2),block,count=1)
            if count!=1:
                edit_errors.append({"file":filename,"reason":"Literal Terraform attribute could not be replaced"}); continue
            if current.count(block)!=1:
                edit_errors.append({"file":filename,"reason":"Terraform block was ambiguous"}); continue
            updated[filename]=current.replace(block,proposed,1)
        if not edit_errors and updated:
            backups={filename:Path(filename).read_bytes() for filename in updated}
            written=[]
            try:
                import tempfile
                for filename,content in updated.items():
                    target=Path(filename); mode=target.stat().st_mode
                    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="",delete=False,
                                                     dir=str(target.parent),prefix=".codex-drift-") as stream:
                        temp_name=stream.name
                        stream.write(content)
                    os.chmod(temp_name,mode)
                    os.replace(temp_name,filename); written.append(filename)
                applied_files=written
            except OSError as exc:
                edit_errors.append({"reason":type(exc).__name__})
                for filename in reversed(written):
                    try: Path(filename).write_bytes(backups[filename])
                    except OSError: edit_errors.append({"file":filename,"reason":"rollback failed"})
    return {"available":any(item.get("available") for item in results),"project_name":project,"profile":profile,
            "terraform_instances":len(configurations),"checked_instances":len(results),"results":results,
            "check_state_requested":bool(args.get("check_state",False)),"fix_requested":fix,
            "dry_run":dry_run,"confirm_required":fix and (dry_run or not confirmed),
            "fixes_applied":bool(applied_files) if fix and not dry_run and confirmed else False if fix else None,
            "files_changed":applied_files,"edit_errors":edit_errors,
            "proposed_edit_count":len(planned_edits) if fix else 0,
            "note":"Only literal Terraform attributes are compared. Fixes require fix=true, dry_run=false, and confirm=true; numeric decreases require approve_downgrades."}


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


def request_aws_service_quota_increase(args: dict[str, Any]) -> dict[str, Any]:
    service_code = str(args.get("service_code") or "").strip()
    quota_code = str(args.get("quota_code") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", service_code):
        raise ValueError("service_code contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", quota_code):
        raise ValueError("quota_code contains unsupported characters")
    desired = args.get("desired_value")
    if isinstance(desired, bool) or not isinstance(desired, (int, float)) or not math.isfinite(float(desired)) or desired <= 0:
        raise ValueError("desired_value must be a finite positive number")
    desired = float(desired)
    region_arg = str(args.get("region") or "").strip()
    if not _REGION_RE.fullmatch(region_arg):
        raise ValueError("region contains unsupported characters")
    project_name = str(args.get("project_name") or "").strip()
    profile_arg = str(args.get("profile") or os.environ.get("AWS_PROFILE") or "").strip()
    if project_name:
        profile, region, error = _resolve_project(project_name, profile_arg, region_arg)
        if error:
            return {"available": False, "project_name": project_name, "region": region_arg,
                    "service_code": service_code, "quota_code": quota_code, "reason": error}
    else:
        profile = profile_arg or "default"
        region = region_arg
        if not _PROFILE_RE.fullmatch(profile):
            raise ValueError("profile contains unsupported characters")
    summary = {"project_name": project_name or None, "profile": profile, "region": region,
               "service_code": service_code, "quota_code": quota_code, "desired_value": desired}
    if args.get("dry_run", True):
        return {"available": True, "requested": False, "dry_run": True, **summary,
                "message": "Preview only; pass dry_run=false and confirm=true to submit the quota request."}
    if not args.get("confirm", False):
        raise ValueError("confirm=true is required when dry_run=false")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "requested": False, **summary, "reason": "AWS CLI was not found"}
    account_id, error, login_attempted = _identity(aws, profile, region, auto_login=False)
    if error:
        return {"available": False, "requested": False, **summary, "reason": error,
                "auto_login_attempted": login_attempted}
    response, error = _run(aws, ["service-quotas", "request-service-quota-increase",
                                 "--service-code", service_code, "--quota-code", quota_code,
                                 "--desired-value", format(desired, ".15g")], profile, region, 90)
    if error:
        return {"available": False, "requested": False, **summary, "account_id": account_id,
                "reason": error, "auto_login_attempted": login_attempted}
    requested = response.get("RequestedQuota") if isinstance(response, dict) else None
    if not isinstance(requested, dict):
        return {"available": False, "requested": False, **summary, "account_id": account_id,
                "reason": "AWS returned an unexpected quota request response"}
    return {"available": True, "requested": True, **summary, "account_id": account_id,
            "request_id": requested.get("Id"), "status": requested.get("Status"),
            "quota_arn": requested.get("QuotaArn"), "auto_login_attempted": login_attempted}
