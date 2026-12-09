from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


_REPLICATED_MINIMUMS = {
    "max_connections",
    "max_prepared_transactions",
    "max_locks_per_transaction",
    "max_wal_senders",
    "max_worker_processes",
}
_PARAM = re.compile(r"^[A-Za-z][A-Za-z0-9_.]*$")


def _read_overrides(path: Path, cloud: str | None) -> dict[str, Any]:
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
        raise ValueError("override_file must name a regular non-link JSON file")
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("override_file exceeds the 2 MiB limit")
    try:
        root = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"override_file could not be read as JSON ({type(exc).__name__})") from exc
    if not isinstance(root, dict):
        raise ValueError("override_file must contain a JSON object")
    clouds = root.get("clouds")
    if isinstance(clouds, dict) and cloud:
        selected = clouds.get(cloud)
        if selected is not None:
            if not isinstance(selected, dict):
                raise ValueError(f"cloud override for {cloud} must be an object")
            return selected
    return root


def _limits_for(instance: dict[str, Any], overrides: dict[str, Any], cloud: str | None) -> dict[str, Any]:
    limits: dict[str, Any] = {}
    supplied = instance.get("caps", instance.get("limits", {}))
    if isinstance(supplied, dict):
        limits.update(supplied)
    root_limits = overrides.get("caps", overrides.get("limits", {}))
    if isinstance(root_limits, dict):
        limits.update(root_limits)
    cloud_limits = overrides.get("clouds", {}).get(cloud, {}) if cloud and isinstance(overrides.get("clouds"), dict) else {}
    if isinstance(cloud_limits, dict):
        by_size = cloud_limits.get("instance_types", cloud_limits.get("tiers", {}))
        tier = str(instance.get("tier") or instance.get("sku") or instance.get("instance_type") or "")
        if isinstance(by_size, dict) and isinstance(by_size.get(tier), dict):
            tier_caps = by_size[tier].get("caps", by_size[tier].get("limits", {}))
            if isinstance(tier_caps, dict):
                limits.update(tier_caps)
        if isinstance(cloud_limits.get("caps"), dict):
            limits.update(cloud_limits["caps"])
    return limits


def verify_postgres_param_caps(args: dict[str, Any]) -> dict[str, Any]:
    cloud = str(args.get("cloud") or "").strip().casefold() or None
    raw_instances = args.get("instances") or []
    if not isinstance(raw_instances, list) or len(raw_instances) > 200:
        raise ValueError("instances must be a list of at most 200 objects")
    if any(not isinstance(instance, dict) for instance in raw_instances):
        raise ValueError("each instance must be an object")
    names = args.get("names") or []
    if not isinstance(names, list) or len(names) > 500 or any(not isinstance(name, str) or not _PARAM.fullmatch(name.strip()) for name in names):
        raise ValueError("names must contain at most 500 PostgreSQL parameter names")
    selected = {name.strip() for name in names} if names else None
    override_file = str(args.get("override_file") or "").strip()
    repo_path = str(args.get("repo_path") or "").strip()
    source: Path | None = Path(override_file).expanduser() if override_file else None
    if source is None and repo_path:
        base = Path(repo_path).expanduser().resolve()
        for relative in ("postgres-param-caps.json", "config/postgres-param-caps.json", ".codex/postgres-param-caps.json"):
            candidate = base / relative
            if candidate.is_file() and not candidate.is_symlink():
                source = candidate
                break
    overrides: dict[str, Any] = {}
    if source is not None:
        overrides = _read_overrides(source, cloud)

    findings: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    by_role: dict[str, dict[str, Any]] = {}
    for index, instance in enumerate(raw_instances):
        label = str(instance.get("name") or instance.get("id") or f"instance-{index + 1}")
        role = str(instance.get("role") or instance.get("type") or "").casefold()
        params = instance.get("parameters", instance.get("params", {}))
        if not isinstance(params, dict):
            findings.append({"instance": label, "code": "invalid_parameters", "reason": "parameters must be an object"})
            continue
        limits = _limits_for(instance, overrides, cloud)
        checked = 0
        for parameter, value in params.items():
            parameter = str(parameter)
            if selected is not None and parameter not in selected:
                continue
            checked += 1
            bound = limits.get(parameter)
            if not isinstance(bound, dict):
                continue
            try:
                numeric_value = float(value)
            except (TypeError, ValueError):
                continue
            for bound_name, relation in (("min", lambda actual, cap: actual < cap), ("max", lambda actual, cap: actual > cap)):
                cap = bound.get(bound_name)
                if cap is None:
                    continue
                try:
                    numeric_cap = float(cap)
                except (TypeError, ValueError):
                    findings.append({"instance": label, "parameter": parameter, "code": "invalid_cap", "bound": bound_name})
                    continue
                if relation(numeric_value, numeric_cap):
                    findings.append({"instance": label, "parameter": parameter, "code": f"above_{bound_name}" if bound_name == "max" else "below_min", "value": value, "cap": cap})
        summaries.append({"name": label, "role": role or None, "parameters_checked": checked,
                          "caps_available": len(limits)})
        if role in {"primary", "writer", "source"}:
            by_role["primary"] = params
        elif role in {"replica", "read_replica", "standby"}:
            by_role[label] = params

    primary = by_role.get("primary")
    if isinstance(primary, dict):
        for label, replica in by_role.items():
            if label == "primary" or not isinstance(replica, dict):
                continue
            for parameter in _REPLICATED_MINIMUMS:
                if selected is not None and parameter not in selected:
                    continue
                try:
                    primary_value = float(primary[parameter])
                    replica_value = float(replica[parameter])
                except (KeyError, TypeError, ValueError):
                    continue
                if replica_value < primary_value:
                    findings.append({"instance": label, "parameter": parameter,
                                     "code": "replica_below_primary_requirement",
                                     "primary_value": primary[parameter], "replica_value": replica[parameter]})
    return {"available": True, "cloud": cloud, "override_source": str(source) if source else None,
            "instances": summaries, "instance_count": len(raw_instances),
            "parameters_selected": sorted(selected) if selected is not None else None,
            "findings": findings, "valid": not findings,
            "note": "Provider limits are checked only when explicit caps are supplied inline or in the selected JSON override file."}
