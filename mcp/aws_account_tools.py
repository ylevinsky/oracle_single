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


def list_aws_account_regions(args: dict[str, Any]) -> dict[str, Any]:
    project_name = str(args["project_name"])
    if project_name not in _PROJECT_ALIASES:
        raise ValueError("project_name must be one of the documented project aliases")
    config = _project_config(project_name)
    profile = str(args.get("profile") or config.get("profile") or "").strip()
    if not profile:
        return {"available": False, "project_name": project_name,
                "reason": "Select profile or map project_name to a profile in POSTGRES_COMMON_AWS_PROJECTS_JSON"}
    if not _PROFILE_RE.fullmatch(profile):
        raise ValueError("profile contains unsupported characters")
    region = config.get("region") or _configured_region(profile)
    if not region or not _REGION_RE.fullmatch(region):
        return {"available": False, "project_name": project_name, "profile": profile,
                "reason": "Set a valid AWS region in the selected profile or AWS_REGION/AWS_DEFAULT_REGION"}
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

    identity, error = _run(aws, ["sts", "get-caller-identity"], profile, region, 20)
    if error:
        return {"available": False, "project_name": project_name, "profile": profile, "reason": error}
    account_id = identity.get("Account")
    if not isinstance(account_id, str) or not re.fullmatch(r"\d{12}", account_id):
        return {"available": False, "project_name": project_name, "profile": profile,
                "reason": "AWS identity response did not include a valid account ID"}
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
