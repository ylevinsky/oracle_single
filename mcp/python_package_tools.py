from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


_PACKAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9_,.-]+\])?$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+!_-]{0,127}$")
_PYTHON_EXE = re.compile(r"([A-Za-z]:\\.*?pythonw?\.exe)\s*$", re.IGNORECASE)
_STATUS_CODE = (
    "import importlib.util, importlib.metadata, json, sys; "
    "pkg=sys.argv[1]; module=sys.argv[2]; "
    "module_available=None; "
    "exec(\"if module:\\n try: module_available=importlib.util.find_spec(module) is not None\\n except (ImportError,ModuleNotFoundError,ValueError): module_available=False\"); "
    "exec(\"try: version=importlib.metadata.version(pkg)\\nexcept importlib.metadata.PackageNotFoundError: version=None\"); "
    "print(json.dumps({'version':version,'module_available':module_available}))"
)


def _interpreter_list() -> list[str]:
    candidates: list[str] = []
    launcher = shutil.which("py") if os.name == "nt" else None
    if launcher:
        try:
            result = subprocess.run([launcher, "-0p"], capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=10, check=False)
            if result.returncode == 0:
                candidates.extend(match.group(1) for line in result.stdout.splitlines()
                                  if (match := _PYTHON_EXE.search(line)))
        except (OSError, subprocess.TimeoutExpired):
            pass
    for name in (("python", "python3", "pythonw") if os.name == "nt" else ("python3", "python")):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates.append(sys.executable)
    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        path = Path(candidate).expanduser()
        try:
            normalized = str(path.resolve())
        except OSError:
            continue
        key = normalized.casefold() if os.name == "nt" else normalized
        if path.is_file() and key not in seen:
            seen.add(key)
            result.append(normalized)
    return result[:50]


def _inspect(interpreter: str, package: str, module: str) -> dict[str, Any]:
    try:
        result = subprocess.run([interpreter, "-c", _STATUS_CODE, package, module],
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"interpreter": interpreter, "available": False, "error_type": type(exc).__name__}
    if result.returncode:
        return {"interpreter": interpreter, "available": False, "reason": "Python inspection failed"}
    try:
        status = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"interpreter": interpreter, "available": False, "reason": "Python inspection returned invalid data"}
    return {"interpreter": interpreter, "available": True, **status}


def install_python_package_all(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "sync_status")
    if action not in {"install", "sync", "sync_status"}:
        raise ValueError("action must be install, sync, or sync_status")
    package = str(args.get("package") or "").strip()
    version = str(args.get("version") or "").strip()
    module = str(args.get("module") or "").strip()
    if package and not _PACKAGE.fullmatch(package):
        raise ValueError("package must be a single package name with optional extras")
    if version and not _VERSION.fullmatch(version):
        raise ValueError("version must be a simple package version")
    if module and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", module):
        raise ValueError("module must be a dotted Python module name")
    if action != "sync_status" and not package:
        raise ValueError("package is required for install and sync")
    exclusions = args.get("exclude") or []
    if not isinstance(exclusions, list) or any(not isinstance(item, str) or not item for item in exclusions):
        raise ValueError("exclude must be a list of interpreter path fragments")
    paths = _interpreter_list()
    selected = [path for path in paths if not any(item.casefold() in path.casefold() for item in exclusions)]
    requirement = f"{package}=={version}" if version else package
    dry_run = bool(args.get("dry_run", False))
    results: list[dict[str, Any]] = []
    for interpreter in selected:
        state = _inspect(interpreter, package, module) if package else {"available": True, "version": None}
        row = {"interpreter": interpreter, "installed_version": state.get("version"),
               "module_available": state.get("module_available"), "available": state.get("available", False)}
        if not state.get("available"):
            row["status"] = "inspection_failed"
        elif action == "sync_status":
            row["status"] = "installed" if state.get("version") else "missing" if package else "interpreter_found"
        elif action == "sync" and (state.get("version") == version if version else bool(state.get("version"))):
            row["status"] = "already_synchronized"
        elif dry_run:
            row.update({"status": "install_planned", "requirement": requirement})
        else:
            try:
                installed = subprocess.run([interpreter, "-m", "pip", "install", requirement],
                                           capture_output=True, timeout=300, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                row.update({"status": "install_failed", "error_type": type(exc).__name__})
            else:
                row["status"] = "installed" if installed.returncode == 0 else "install_failed"
                if installed.returncode:
                    row["exit_code"] = installed.returncode
                else:
                    verification = _inspect(interpreter, package, module)
                    row["installed_version"] = verification.get("version")
                    row["module_available"] = verification.get("module_available")
                    row["verified"] = bool(verification.get("available")) and (
                        not version or verification.get("version") == version)
        results.append(row)
    return {"action": action, "package": package or None, "requested_version": version or None,
            "dry_run": dry_run if action != "sync_status" else True,
            "interpreters_found": len(paths), "interpreters_selected": len(selected),
            "excluded": len(paths) - len(selected), "results": results}


def probe_expert_package(args: dict[str, Any]) -> dict[str, Any]:
    raw_packages = args.get("packages", [])
    if not isinstance(raw_packages, list) or len(raw_packages) > 20:
        raise ValueError("packages must be a list of at most 20 package names")
    packages: list[str] = []
    for item in raw_packages:
        if not isinstance(item, str) or not _PACKAGE.fullmatch(item.strip()) or "[" in item:
            raise ValueError("packages must contain plain Python distribution names")
        if item.strip() not in packages:
            packages.append(item.strip())
    timeout = args.get("timeout", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 600:
        raise ValueError("timeout must be an integer from 1 to 600 seconds")
    deadline = time.monotonic() + timeout
    interpreters = _interpreter_list()[:20]
    results: list[dict[str, Any]] = []
    for package in packages:
        module = re.sub(r"[-.]", "_", package)
        checks: list[dict[str, Any]] = []
        for interpreter in interpreters:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                checks.append({"interpreter": interpreter, "available": False, "reason": "Probe deadline reached"})
                continue
            code = (
                "import importlib.util,importlib.metadata,json,sys; "
                "pkg=sys.argv[1]; mod=sys.argv[2]; "
                "spec=importlib.util.find_spec(mod); "
                "exec(\"try: version=importlib.metadata.version(pkg)\\nexcept importlib.metadata.PackageNotFoundError: version=None\"); "
                "print(json.dumps({'importable':spec is not None,'version':version}))"
            )
            try:
                process = subprocess.run([interpreter, "-c", code, package, module],
                                         capture_output=True, text=True, encoding="utf-8",
                                         errors="replace", timeout=min(10, remaining), check=False)
            except subprocess.TimeoutExpired:
                checks.append({"interpreter": interpreter, "available": False, "reason": "Timed out"})
                continue
            except OSError:
                checks.append({"interpreter": interpreter, "available": False, "reason": "Interpreter could not be started"})
                continue
            if process.returncode != 0:
                checks.append({"interpreter": interpreter, "available": False,
                               "reason": "Package probe failed"})
                continue
            try:
                state = json.loads(process.stdout)
            except json.JSONDecodeError:
                checks.append({"interpreter": interpreter, "available": False,
                               "reason": "Package probe returned invalid data"})
                continue
            checks.append({"interpreter": interpreter,
                           "available": bool(state.get("importable")),
                           "version": state.get("version")})
        results.append({"package": package,
                        "available": any(item.get("available") for item in checks),
                        "checks": checks})
    return {"timeout_seconds": timeout, "interpreters_checked": len(interpreters),
            "results": results}
