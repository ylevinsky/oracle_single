from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any


_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_MAX_FILE = 2 * 1024 * 1024
_MAX_VARS = 200
_SECRET_NAMES = re.compile(r"(?i)(token|secret|password|passwd|api.?key|credential|private.?key)")


def _read_text(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("configuration path must be a regular non-symlink file")
    if path.stat().st_size > _MAX_FILE:
        raise ValueError("configuration file exceeds the 2 MiB limit")
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"could not read configuration file ({type(exc).__name__})") from exc


def _dotenv(path: Path) -> dict[str, str]:
    text = _read_text(path)
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            continue
        name, raw = stripped.split("=", 1)
        name = name.strip()
        if not _NAME.fullmatch(name):
            continue
        raw = raw.strip()
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
            quote = raw[0]
            raw = raw[1:-1]
            if quote == "'":
                raw = raw.replace("'\"'\"'", "'")
            else:
                raw = raw.replace('\\"', '"').replace("\\\\", "\\")
        values[name] = raw
    if len(values) > _MAX_VARS:
        raise ValueError("dotenv contains more than 200 variables")
    return values


def _atomic_write(path: Path, data: bytes) -> None:
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("destination must not be a symbolic link or junction")
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = None
    if path.exists():
        if not path.is_file():
            raise ValueError("destination exists and is not a regular file")
        mode = stat.S_IMODE(path.stat().st_mode)
    fd, temp_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temp_name, mode)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _write_batch(changes: dict[Path, bytes]) -> list[str]:
    originals: dict[Path, bytes | None] = {}
    completed: list[Path] = []
    try:
        for path, data in changes.items():
            if len(data) > _MAX_FILE:
                raise ValueError("updated configuration file would exceed the 2 MiB limit")
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise ValueError("destination must not be a symbolic link or junction")
            originals[path] = path.read_bytes() if path.exists() else None
            _atomic_write(path, data)
            completed.append(path)
    except Exception:
        for path in reversed(completed):
            try:
                original = originals[path]
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, original)
            except OSError:
                pass
        raise
    return [str(path) for path in completed]


def _set_dotenv(path: Path, values: dict[str, str]) -> bytes:
    old = _read_text(path) if path.exists() else ""
    lines = old.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in old else "\n"
    for name, value in values.items():
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        replacement = f'{name}="{escaped}"'
        pattern = re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=.*(?:\r?\n)?$")
        matches = [index for index, line in enumerate(lines) if pattern.match(line)]
        if len(matches) > 1:
            raise ValueError(f"dotenv contains duplicate assignments for {name}")
        if matches:
            index = matches[0]
            has_newline = lines[index].endswith(("\n", "\r"))
            lines[index] = replacement + (newline if has_newline else "")
        else:
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += newline
            lines.append(replacement + newline)
    return "".join(lines).encode("utf-8")


def _shell_update(path: Path, values: dict[str, str]) -> bytes:
    old = _read_text(path) if path.exists() else ""
    lines = old.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in old else "\n"
    for name, value in values.items():
        quoted = "'" + value.replace("'", "'\"'\"'") + "'"
        replacement = f"export {name}={quoted}"
        pattern = re.compile(r"^\s*export\s+" + re.escape(name) + r"=.*(?:\r?\n)?$")
        matches = [index for index, line in enumerate(lines) if pattern.match(line)]
        if len(matches) > 1:
            raise ValueError(f"shell file contains duplicate exports for {name}")
        if matches:
            index = matches[0]
            has_newline = lines[index].endswith(("\n", "\r"))
            lines[index] = replacement + (newline if has_newline else "")
        else:
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += newline
            lines.append(replacement + newline)
    return "".join(lines).encode("utf-8")


def _package_env(path: Path, package_id: str) -> dict[str, str]:
    document = json.loads(_read_text(path))
    candidates: list[dict[str, Any]] = []
    def walk(value: Any) -> None:
        if isinstance(value, dict):
            identifier = value.get("package_id", value.get("packageId", value.get("id")))
            env = value.get("env", value.get("environment"))
            if str(identifier) == package_id and isinstance(env, dict):
                candidates.append(env)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(document)
    if len(candidates) != 1:
        raise ValueError("Super-MCP config must contain exactly one matching package with an env object")
    values = candidates[0]
    if len(values) > _MAX_VARS or any(not isinstance(k, str) or not _NAME.fullmatch(k) or not isinstance(v, str) for k, v in values.items()):
        raise ValueError("package environment must contain at most 200 named string values")
    return dict(values)


def _resolve_values(args: dict[str, Any], action: str, home: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if action == "sync_shell_from_package":
        package_id = str(args.get("package_id") or "").strip()
        if not package_id or len(package_id) > 200:
            raise ValueError("package_id is required for sync_shell_from_package")
        config = Path(args.get("super_mcp_config_path") or home / ".super-mcp" / "config.json").expanduser()
        values.update(_package_env(config, package_id))
    if action in {"sync_shell_from_dotenv", "copy_profile_dotenv", "verify", "update"}:
        source = Path(args.get("source_dotenv") or args.get("dotenv_path") or home / ".hermes" / ".env").expanduser()
        if source.exists():
            values.update(_dotenv(source))
    explicit = args.get("variables") or {}
    if not isinstance(explicit, dict) or len(explicit) > _MAX_VARS:
        raise ValueError("variables must be an object with at most 200 entries")
    for name, value in explicit.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(value, str) or any(ch in value for ch in "\r\n\0"):
            raise ValueError("variables must map valid names to single-line strings")
        values[name] = value
    special = ((args.get("key_id_name"), args.get("api_key_id")),
               (args.get("secret_name"), args.get("api_key_secret")),
               (args.get("token_name"), args.get("token")))
    for name, value in special:
        if value is None:
            continue
        if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(value, str) or any(ch in value for ch in "\r\n\0"):
            raise ValueError("credential names must be valid environment identifiers and values single-line strings")
        values[name] = value
    names = args.get("names")
    if names is not None:
        if not isinstance(names, list) or len(names) > _MAX_VARS or any(not isinstance(name, str) or not _NAME.fullmatch(name) for name in names):
            raise ValueError("names must be a list of at most 200 valid environment names")
        selected = set(names)
        values = {name: value for name, value in values.items() if name in selected}
    for name in list(values):
        if len(values[name].encode("utf-8")) > 65536:
            raise ValueError(f"value for {name} exceeds 64 KiB")
    return values


def update_environment_variables(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "update").casefold()
    allowed = {"update", "verify", "dotenv_status", "copy_profile_dotenv",
               "sync_shell_from_package", "sync_shell_from_dotenv"}
    if action not in allowed:
        raise ValueError("unsupported environment synchronization action")
    home = Path.home()
    hermes_root = Path(args.get("hermes_root") or home / ".hermes").expanduser()
    dotenv_path = Path(args.get("dotenv_path") or hermes_root / ".env").expanduser()
    dry_run = bool(args.get("dry_run", False))
    confirm = bool(args.get("confirm", False))
    if action == "dotenv_status":
        if not dotenv_path.exists():
            return {"available": True, "action": action, "path": str(dotenv_path), "exists": False, "names": []}
        values = _dotenv(dotenv_path)
        return {"available": True, "action": action, "path": str(dotenv_path),
                "exists": True, "names": sorted(values),
                "secret_name_count": sum(bool(_SECRET_NAMES.search(name)) for name in values)}
    if action == "copy_profile_dotenv":
        source = Path(args.get("source_dotenv") or dotenv_path).expanduser()
        _read_text(source)
        profiles = args.get("profiles") or []
        if not isinstance(profiles, list) or not profiles or len(profiles) > 100 or any(not isinstance(p, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", p) for p in profiles):
            raise ValueError("profiles must contain 1-100 simple Hermes profile names")
        profile_root = hermes_root / "profiles"
        targets = [profile_root / profile / ".env" for profile in dict.fromkeys(profiles)]
        plan = [{"path": str(path), "exists": path.exists()} for path in targets]
        if dry_run or not confirm:
            return {"available": True, "action": action, "dry_run": True,
                    "confirm_required": not confirm, "source": str(source), "targets": plan}
        payload = source.read_bytes()
        for path in targets:
            _atomic_write(path, payload)
        return {"available": True, "action": action, "dry_run": False,
                "changed": len(targets), "targets": [str(path) for path in targets]}

    values = _resolve_values(args, action, home)
    if action in {"update", "verify"} and not values:
        raise ValueError("provide variables, names resolvable from a configured source, or a dotenv file")
    if action in {"sync_shell_from_dotenv", "sync_shell_from_package"} and not values:
        raise ValueError("no environment variables were selected from the requested source")
    names = sorted(values)
    shell_paths = args.get("shell_paths") or []
    if not isinstance(shell_paths, list) or len(shell_paths) > 20 or any(not isinstance(p, str) for p in shell_paths):
        raise ValueError("shell_paths must be a list of at most 20 path strings")
    selected_shell_paths = [Path(p).expanduser() for p in shell_paths]
    if args.get("write_zshrc", True):
        selected_shell_paths.append(Path(args.get("zshrc_path") or home / ".zshrc").expanduser())
    if args.get("zprofile_path"):
        selected_shell_paths.append(Path(args["zprofile_path"]).expanduser())
    selected_shell_paths = list(dict.fromkeys(selected_shell_paths))
    super_path = Path(args.get("super_mcp_config_path") or home / ".super-mcp" / "config.json").expanduser()
    write_super = bool(args.get("write_super_mcp", True)) and action == "update"
    package_id = str(args.get("package_id") or "").strip()
    if write_super and not package_id:
        write_super = False
    plan = {"action": action, "variable_names": names,
            "dotenv_path": str(dotenv_path),
            "shell_paths": [str(path) for path in selected_shell_paths],
            "super_mcp_config_path": str(super_path) if write_super else None,
            "super_mcp_skipped": "package_id_required" if action == "update" and args.get("write_super_mcp", True) and not package_id else None,
            "apply_to_process": bool(args.get("apply_to_process", True))}
    if action == "verify":
        checks: dict[str, Any] = {}
        sources = [dotenv_path, *selected_shell_paths]
        for path in sources:
            if path.exists():
                parsed = _dotenv(path) if path.suffix == ".env" or path == dotenv_path else _dotenv(path)
                checks[str(path)] = {"present": sorted(name for name in names if name in parsed),
                                     "missing": sorted(name for name in names if name not in parsed),
                                     "matching": sorted(name for name in names if name in parsed and parsed[name] == values[name]),
                                     "mismatched": sorted(name for name in names if name in parsed and parsed[name] != values[name])}
            else:
                checks[str(path)] = {"missing_file": True, "missing": names}
        return {"available": True, "action": action,
                "all_values_match": all(not row.get("missing") and not row.get("mismatched") for row in checks.values()),
                "checks": checks, "values_returned": False}

    mutation = action in {"update", "sync_shell_from_dotenv", "sync_shell_from_package"}
    if not mutation:
        raise ValueError("unsupported action")
    if dry_run or not confirm:
        return {"available": True, "action": action, "dry_run": True,
                "confirm_required": not confirm, "plan": plan,
                "message": "Values are hidden; set dry_run=false and confirm=true to write destinations."}
    changes: dict[Path, bytes] = {}
    if action == "update":
        changes[dotenv_path] = _set_dotenv(dotenv_path, values)
    for path in selected_shell_paths:
        changes[path] = _shell_update(path, values)
    if write_super:
        if not package_id:
            raise ValueError("package_id is required when write_super_mcp is enabled")
        document = json.loads(_read_text(super_path))
        matches: list[dict[str, Any]] = []
        def find_package(value: Any) -> None:
            if isinstance(value, dict):
                ident = value.get("package_id", value.get("packageId", value.get("id")))
                env = value.get("env", value.get("environment"))
                if str(ident) == package_id and isinstance(env, dict):
                    matches.append(value)
                for child in value.values():
                    find_package(child)
            elif isinstance(value, list):
                for child in value:
                    find_package(child)
        find_package(document)
        if len(matches) != 1:
            raise ValueError("Super-MCP config must contain exactly one matching package with an env object")
        env_object = matches[0].get("env", matches[0].get("environment"))
        if not isinstance(env_object, dict):
            raise ValueError("matching package environment is not an object")
        env_object.update(values)
        changes[super_path] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    changed_paths = _write_batch(changes)
    if args.get("apply_to_process", True):
        os.environ.update(values)
    return {"available": True, "action": action, "dry_run": False,
            "changed": bool(changed_paths) or bool(args.get("apply_to_process", True)),
            "changed_paths": changed_paths, "updated_names": names, "values_returned": False}
