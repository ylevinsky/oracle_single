from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from database_registry_tools import _KINDS, _load, _redact


_KEY_RE = re.compile(r"[A-Za-z0-9_.-]{1,160}\Z")
_SECTION_RE = re.compile(r"[A-Za-z0-9_-]+\Z")


def _key(value: Any, name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not _KEY_RE.fullmatch(value):
        raise ValueError(f"{name} must be a simple identifier of at most 160 characters")
    return value


def _target(document: dict[str, Any], kind: str, map_var: str | None,
            parent: str | None, create: bool) -> dict[str, Any]:
    target: Any = document
    if map_var:
        if map_var not in document:
            if not create:
                raise KeyError("map_var was not found in the file")
            document[map_var] = {}
        target = document[map_var]
    elif kind in document:
        target = document[kind]
    elif create:
        document[kind] = {}
        target = document[kind]
    else:
        raise KeyError("kind map was not found in the file")
    if not isinstance(target, dict):
        raise ValueError("selected map is not an object")
    if parent:
        if parent not in target:
            if not create:
                raise KeyError("parent was not found in the selected map")
            target[parent] = {}
        target = target[parent]
        if not isinstance(target, dict):
            raise ValueError("parent entry is not an object")
    return target


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_key(value: str) -> str:
    return value if _SECTION_RE.fullmatch(value) else _toml_string(value)


def _toml_value(value: Any) -> str:
    if isinstance(value, str):
        return _toml_string(value)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items()) + " }"
    if value is None:
        raise ValueError("TOML does not support null values")
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise ValueError(f"unsupported TOML value type: {type(value).__name__}")


def _toml_dump(document: dict[str, Any]) -> str:
    lines: list[str] = []

    def render(table: dict[str, Any], prefix: tuple[str, ...], emit_header: bool) -> None:
        if emit_header:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("[" + ".".join(_toml_key(item) for item in prefix) + "]")
        nested: list[tuple[str, Any]] = []
        for key, value in table.items():
            if isinstance(value, dict):
                nested.append((str(key), value))
            elif isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
                nested.append((str(key), value))
            else:
                lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
        for key, value in nested:
            if isinstance(value, list):
                for item in value:
                    if lines and lines[-1] != "":
                        lines.append("")
                    child = (*prefix, key)
                    lines.append("[[" + ".".join(_toml_key(part) for part in child) + "]]")
                    for child_key, child_value in item.items():
                        if isinstance(child_value, dict):
                            lines.append(f"{_toml_key(str(child_key))} = {_toml_value(child_value)}")
                        else:
                            lines.append(f"{_toml_key(str(child_key))} = {_toml_value(child_value)}")
            else:
                render(value, (*prefix, key), True)

    render(document, (), False)
    return "\n".join(lines).rstrip() + "\n"


def _serialize(path: Path, document: dict[str, Any]) -> str:
    suffix = path.suffix.casefold()
    if suffix == ".json":
        return json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    if suffix == ".toml":
        return _toml_dump(document)
    if suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError:
            raise RuntimeError("YAML registry writes require PyYAML") from None
        return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    if suffix == ".jsonc":
        raise ValueError("JSONC edits are not supported because rewriting would discard comments")
    raise ValueError("file must use JSON, TOML, YAML, or YML format")


def _write_atomic(path: Path, content: str) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _edit(args: dict[str, Any], remove: bool) -> dict[str, Any]:
    kind = args.get("kind")
    if kind not in _KINDS:
        raise ValueError("kind must be one of the supported database resource kinds")
    path_text = args.get("file")
    if not isinstance(path_text, str) or not path_text.strip():
        raise ValueError("file is required")
    path = Path(path_text).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("file must be an existing regular non-symlink file")
    path = path.resolve()
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("file exceeds the 10 MB limit")
    if path.suffix.casefold() not in {".json", ".jsonc", ".toml", ".yaml", ".yml"}:
        raise ValueError("file must use JSON, TOML, YAML, or YML format")
    key = _key(args.get("key"), "key", optional=True)
    map_var = _key(args.get("map_var"), "map_var", optional=True)
    parent = _key(args.get("parent"), "parent", optional=True)
    primary = _key(args.get("primary"), "primary", optional=True)
    if not remove:
        values = args.get("values") or {}
        if not isinstance(values, dict) or len(values) > 300:
            raise ValueError("values must be an object with at most 300 fields")
        try:
            encoded = json.dumps(values, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("values must contain only finite JSON values") from None
        if len(encoded) > 1_000_000:
            raise ValueError("values exceeds the 1 MB limit")
        if key is None:
            candidate = next((values.get(name) for name in ("key", "name", "identifier", "cloud_resource_name")
                              if isinstance(values.get(name), str)), None)
            key = _key(candidate, "key")
        entry = dict(values)
        if primary:
            entry.setdefault("primary", primary)
    else:
        values = {}
        entry = None
        if key is None:
            raise ValueError("key is required when removing a database entry")
    document = _load(path)
    if not isinstance(document, dict):
        raise ValueError("file root must be an object")
    target = _target(document, kind, map_var, parent, create=not remove)
    exists = key in target
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    action = "remove" if remove else "add"
    result: dict[str, Any] = {"available": True, "action": action, "file": str(path), "kind": kind,
                              "map_var": map_var, "parent": parent, "key": key,
                              "exists": exists, "dry_run": dry_run, "confirmed": confirm,
                              "entry": _redact(target.get(key) if remove else entry)}
    if remove and not exists:
        result.update(changed=False, reason="The selected key does not exist")
        return result
    if not remove and exists:
        result.update(changed=False, reason="The selected key already exists; existing data was preserved")
        return result
    if dry_run or not confirm:
        result.update(changed=False, reason="Set dry_run=false and confirm=true to write the configuration")
        return result
    suffix = path.suffix.casefold()
    if suffix == ".jsonc":
        result.update(changed=False, reason="JSONC edits are not supported because rewriting would discard comments")
        return result
    if remove:
        del target[key]
    else:
        target[key] = entry
    content = _serialize(path, document)
    _write_atomic(path, content)
    result.update(changed=True, dry_run=False)
    return result


def add_db_entry(args: dict[str, Any]) -> dict[str, Any]:
    return _edit(args, remove=False)


def remove_db_entry(args: dict[str, Any]) -> dict[str, Any]:
    return _edit(args, remove=True)


def add_db_info_entry(args: dict[str, Any]) -> dict[str, Any]:
    environment = args.get("environment")
    if environment not in {"production", "staging", "development"}:
        raise ValueError("environment must be production, staging, or development")
    region = _key(args.get("region"), "region")
    resource = _key(args.get("cloud_resource_name"), "cloud_resource_name")
    record: dict[str, Any] = {
        "environment": environment,
        "region": region,
        "cloud_resource_name": resource,
        "port": args.get("port", 5432),
        "type": args.get("type", "postgresql"),
    }
    allowed = (
        "hostname", "password_from", "username", "port", "type", "cloud_service_name",
        "ssl_enabled", "pgbouncer_enabled", "pgbouncer_endpoint", "dr_hostname", "rdr_hostname",
    )
    for name in allowed:
        if name not in args or args[name] is None:
            continue
        value = args[name]
        if name in {"hostname", "password_from", "username", "type", "cloud_service_name",
                    "pgbouncer_endpoint", "dr_hostname", "rdr_hostname"}:
            if not isinstance(value, str) or not value.strip() or len(value) > 2048 or "\x00" in value:
                raise ValueError(f"{name} must be a non-empty string of at most 2048 characters")
            value = value.strip()
        elif name == "port":
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
                raise ValueError("port must be an integer from 1 to 65535")
        elif not isinstance(value, bool):
            raise ValueError(f"{name} must be a boolean")
        record[name] = value
    if record.get("type", "postgresql") not in {"postgresql", "mysql"}:
        raise ValueError("type must be postgresql or mysql")

    configured = os.environ.get("POSTGRES_COMMON_DB_INFO_REGISTRY_FILES", "")
    paths = [Path(item.strip()).expanduser() for item in configured.split(os.pathsep) if item.strip()]
    if len(paths) != 1:
        return {"available": False, "changed": False,
                "reason": "Set POSTGRES_COMMON_DB_INFO_REGISTRY_FILES to exactly one registry file."}
    path = paths[0]
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
        return {"available": False, "changed": False,
                "reason": "The configured DB info registry must be an existing regular file."}
    path = path.resolve()
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("DB info registry exceeds the 10 MB limit")
    if path.suffix.casefold() not in {".json", ".toml", ".yaml", ".yml"}:
        return {"available": False, "changed": False,
                "reason": "DB info registry writes support JSON, TOML, YAML, and YML files."}
    document = _load(path)
    if not isinstance(document, dict):
        raise ValueError("DB info registry root must be an object")
    from database_registry_tools import _walk_records

    duplicate = next((existing for _, existing in _walk_records(document)
                      if str(existing.get("environment", "")).casefold() == environment
                      and str(existing.get("region", "")).casefold() == region.casefold()
                      and str(existing.get("cloud_resource_name", "")).casefold() == resource.casefold()), None)
    result: dict[str, Any] = {"available": True, "changed": False, "dry_run": bool(args.get("dry_run", True)),
                              "confirmed": bool(args.get("confirm", False)), "file": str(path),
                              "identity": {"environment": environment, "region": region,
                                           "cloud_resource_name": resource},
                              "duplicate": duplicate is not None}
    if duplicate is not None:
        result["reason"] = "An entry with the same environment, region, and resource name already exists."
        return result
    result["entry"] = _redact(record)
    if result["dry_run"] or not result["confirmed"]:
        result["reason"] = "Set dry_run=false and confirm=true to write the entry."
        return result
    entries = document.get("db_info_entries")
    if entries is None:
        document["db_info_entries"] = [record]
    elif isinstance(entries, list):
        entries.append(record)
    else:
        raise ValueError("db_info_entries must be a list when present")
    _write_atomic(path, _serialize(path, document))
    result.update(changed=True, dry_run=False)
    return result
