from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


_HOST_KEYS = {"hostname", "host", "endpoint", "address", "fqdn"}
_PASSWORD_KEYS = {"password", "passwd", "db_password", "database_password"}


def _records(paths: list[Path]) -> list[tuple[str, dict[str, Any]]]:
    from database_registry_tools import _load, _walk_records

    records: list[tuple[str, dict[str, Any]]] = []
    for file in paths:
        data = _load(file)
        records.extend((f"{file}#{location}", entry) for location, entry in _walk_records(data))
    return records


def _host(record: dict[str, Any]) -> str:
    lowered = {str(key).casefold(): value for key, value in record.items()}
    return str(next((lowered[key] for key in _HOST_KEYS if lowered.get(key) not in (None, "")), "")).strip()


def _passwords(record: dict[str, Any]) -> dict[str, str]:
    lowered = {str(key).casefold(): value for key, value in record.items()}
    return {key: str(lowered[key]) for key in _PASSWORD_KEYS if lowered.get(key) not in (None, "")}


def verify_db_info_passwords(args: dict[str, Any]) -> dict[str, Any]:
    environment = str(args.get("environment") or "").strip().casefold()
    region = str(args.get("region") or "").strip().casefold()
    profile = str(args.get("profile") or "").strip()
    if environment not in {"production", "staging", "development"}:
        raise ValueError("environment must be production, staging, or development")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple identifier")
    requested = args.get("hostnames") or []
    if not isinstance(requested, list) or len(requested) > 100:
        raise ValueError("hostnames must contain at most 100 entries")
    hostnames = []
    for raw in requested:
        hostname = str(raw).strip().rstrip(".").casefold()
        if not hostname or len(hostname) > 253 or any(ch.isspace() or ord(ch) < 32 for ch in hostname):
            raise ValueError("hostnames must be valid non-empty host identifiers")
        if hostname not in hostnames:
            hostnames.append(hostname)
    reference_hostname = str(args.get("reference_hostname") or "").strip().rstrip(".").casefold()
    if reference_hostname and (len(reference_hostname) > 253 or any(ch.isspace() or ord(ch) < 32 for ch in reference_hostname)):
        raise ValueError("reference_hostname must be a valid host identifier")
    if not reference_hostname:
        return {"available": False, "verified": False,
                "reason": "reference_hostname is required to select the reference credential record"}
    from database_registry_tools import _files

    target_paths = _files(None, "POSTGRES_COMMON_DB_INFO_REGISTRY_FILES")
    reference_selector = str(args.get("reference_path") or "").strip()
    if reference_selector:
        reference_env = "POSTGRES_COMMON_DB_INFO_REFERENCE_" + reference_selector.replace("-", "_").upper() + "_FILE"
    else:
        reference_env = "POSTGRES_COMMON_DB_INFO_REFERENCE_FILE"
    reference_file = os.environ.get(reference_env, "").strip()
    if not reference_file:
        return {"available": False, "verified": False,
                "reason": f"Set {reference_env} to the selected reference registry file"}
    reference_paths = _files([reference_file], reference_env)
    if not target_paths:
        return {"available": False, "verified": False, "reason": "No DB-info registry files are configured"}
    if not reference_paths:
        return {"available": False, "verified": False, "reason": "The selected reference registry file could not be read"}
    try:
        targets = _records(target_paths)
        references = _records(reference_paths)
    except Exception as exc:
        return {"available": False, "verified": False,
                "reason": f"Credential registry could not be read ({type(exc).__name__})"}

    def matches_context(record: dict[str, Any], wanted_host: str) -> bool:
        values = {str(key).casefold(): str(value).strip().casefold() for key, value in record.items()
                  if value is not None and not isinstance(value, (dict, list))}
        record_environment = values.get("environment", values.get("env", "")).casefold()
        record_region = values.get("region", values.get("location", "")).casefold()
        if record_environment != environment or record_region != region or _host(record).rstrip(".").casefold() != wanted_host:
            return False
        if profile and values.get("profile", "").casefold() != profile.casefold():
            return False
        return True

    refs = [record for _, record in references if matches_context(record, reference_hostname)]
    if len(refs) != 1:
        return {"available": True, "verified": False, "reference_matches": len(refs),
                "reason": "Reference selection must resolve to exactly one credential record"}
    reference_passwords = _passwords(refs[0])
    if not reference_passwords:
        return {"available": True, "verified": False, "reference_matches": 1,
                "reason": "The selected reference record has no password value"}
    results = []
    for hostname in hostnames:
        matches = [record for _, record in targets if matches_context(record, hostname)]
        if len(matches) != 1:
            results.append({"hostname": hostname, "record_matches": len(matches), "password_present": False,
                            "matches_reference": False, "status": "missing" if not matches else "ambiguous"})
            continue
        passwords = _passwords(matches[0])
        present = all(key in passwords for key in reference_passwords)
        equal = present and all(passwords[key] == reference_passwords[key] for key in reference_passwords)
        results.append({"hostname": hostname, "record_matches": 1, "password_present": bool(passwords),
                        "matches_reference": equal, "status": "match" if equal else "mismatch"})
    return {"available": True, "verified": bool(results) and all(row["matches_reference"] for row in results),
            "environment": environment, "region": region, "profile": profile or None,
            "reference_hostname": reference_hostname, "checked_count": len(results), "results": results,
            "note": "Password values were compared in memory and are never returned."}
