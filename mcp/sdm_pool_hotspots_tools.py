from __future__ import annotations

import concurrent.futures
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any


def _connection_map() -> tuple[Path, dict[str, dict[str, str]]]:
    root = Path(os.environ.get("ORACLE_SINGLE_ROOT") or Path(__file__).resolve().parents[1])
    config_path = root / ".db" / "connections.json"
    raw_map = os.environ.get("POSTGRES_COMMON_SDM_CONNECTIONS", "").strip()
    if not raw_map:
        raise RuntimeError("Set POSTGRES_COMMON_SDM_CONNECTIONS to a JSON map of StrongDM resource names to saved connection metadata")
    try:
        document = json.loads(raw_map)
    except json.JSONDecodeError as exc:
        raise ValueError("POSTGRES_COMMON_SDM_CONNECTIONS must be valid JSON") from exc
    if not isinstance(document, dict) or len(document) > 200:
        raise ValueError("POSTGRES_COMMON_SDM_CONNECTIONS must be an object with at most 200 resources")
    resources: dict[str, dict[str, str]] = {}
    for name, entry in document.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,127}", name):
            raise ValueError("StrongDM resource keys must be simple resource names")
        if isinstance(entry, str):
            entry = {"connection": entry}
        if not isinstance(entry, dict):
            raise ValueError("Each StrongDM resource must map to a connection name or metadata object")
        connection = entry.get("connection")
        if not isinstance(connection, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,99}", connection):
            raise ValueError(f"Resource {name} needs a valid saved connection name")
        resources[name] = {"connection": connection,
                           "env": str(entry.get("env") or "").casefold(),
                           "cloud": str(entry.get("cloud") or "").casefold()}
    return config_path, resources


def _probe(config_path: Path, resource: str, metadata: dict[str, str]) -> dict[str, Any]:
    try:
        registry = json.loads(config_path.read_text(encoding="utf-8"))
        record = registry["connections"][metadata["connection"]]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        return {"resource": resource, "available": False,
                "reason": f"Saved PostgreSQL connection could not be loaded ({type(exc).__name__})"}
    required = ("engine", "host", "port", "database", "username", "password")
    if not isinstance(record, dict) or any(record.get(key) in (None, "") for key in required):
        return {"resource": resource, "available": False, "reason": "Saved PostgreSQL connection is incomplete"}
    if str(record["engine"]).casefold() not in {"postgres", "postgresql"}:
        return {"resource": resource, "available": False, "reason": "Saved connection is not PostgreSQL"}
    try:
        from analyze_parallel_remote_tools import _connect

        with _connect(record, 20) as connection:
            connection.set_session(readonly=True, autocommit=False)
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '15000ms'")
                cursor.execute("SELECT current_setting('max_connections')::integer, count(*)::integer FROM pg_stat_activity")
                maximum, current = cursor.fetchone()
        percent = round(100.0 * current / maximum, 1) if maximum else None
        return {"resource": resource, "available": True,
                "database": str(record["database"]), "host": str(record["host"]),
                "port": int(record["port"]), "current_connections": current,
                "max_connections": maximum, "percent_used": percent}
    except Exception as exc:
        return {"resource": resource, "available": False,
                "reason": f"Read-only PostgreSQL probe failed ({type(exc).__name__})"}


def list_sdm_connection_pool_hotspots(args: dict[str, Any]) -> dict[str, Any]:
    minimum = args.get("min_pct", 80)
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not 0 <= minimum <= 100:
        raise ValueError("min_pct must be a number from 0 through 100")
    environment = str(args.get("env") or "").strip().casefold()
    clouds = args.get("clouds") or []
    if not isinstance(clouds, list) or len(clouds) > 20 or any(not isinstance(item, str) for item in clouds):
        raise ValueError("clouds must be a list of at most 20 cloud names")
    selected_clouds = {item.strip().casefold() for item in clouds if item.strip()}
    workers = args.get("workers", 4)
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 32:
        raise ValueError("workers must be an integer from 1 to 32")
    config_path, resources = _connection_map()
    selected = {name: metadata for name, metadata in resources.items()
                if (not environment or metadata["env"] == environment)
                and (not selected_clouds or metadata["cloud"] in selected_clouds)}
    if not selected:
        return {"available": True, "resource_count": 0, "hotspots": [],
                "reason": "No configured StrongDM resources matched the requested environment and clouds"}
    if bool(args.get("dry_run", False)):
        return {"available": True, "dry_run": True, "resource_count": len(selected),
                "resources": sorted(selected), "min_pct": float(minimum),
                "reason": "Set dry_run=false to run read-only connection-count queries"}
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(selected))) as pool:
        futures = {pool.submit(_probe, config_path, name, metadata): name for name, metadata in selected.items()}
        for future in concurrent.futures.as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:
                results.append({"resource": futures[future], "available": False,
                                "reason": f"Probe worker failed ({type(exc).__name__})"})
    results.sort(key=lambda item: item["resource"].casefold())
    hotspots = [row for row in results if row.get("available") and row.get("percent_used") is not None
                and row["percent_used"] >= float(minimum)]
    report: dict[str, Any] = {"available": True, "dry_run": False, "min_pct": float(minimum),
                              "resource_count": len(selected), "queried_count": sum(bool(row.get("available")) for row in results),
                              "hotspots": hotspots, "results": results}
    write_path = str(args.get("write_path") or "").strip()
    if write_path:
        if bool(args.get("dry_run", False)):
            report["write_skipped"] = "dry_run is enabled"
        else:
            destination = Path(write_path).expanduser()
            if destination.is_symlink() or getattr(destination, "is_junction", lambda: False)():
                raise ValueError("write_path must not be a symbolic link or junction")
            destination.parent.mkdir(parents=True, exist_ok=True)
            encoded = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            fd, temporary = tempfile.mkstemp(prefix=".sdm-pool-", dir=str(destination.parent))
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, destination)
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
            report["write_path"] = str(destination.resolve())
    return report
