from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _python_path(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def uv_venv_rebuild(args: dict[str, Any]) -> dict[str, Any]:
    project = Path(str(args["project"])).expanduser().resolve()
    if not project.is_dir():
        raise ValueError("project must be an existing directory")
    venv = Path(str(args.get("venv") or (project / ".venv"))).expanduser()
    if not venv.is_absolute():
        venv = project / venv
    venv = venv.resolve()
    if venv == project or not _inside(venv, project):
        raise ValueError("venv must be a child path inside project")
    action = str(args.get("action", "status"))
    python_path = _python_path(venv)
    if action == "status":
        return {"project": str(project), "venv": str(venv), "exists": venv.is_dir(),
                "python_available": python_path.is_file(), "python": str(python_path) if python_path.is_file() else None,
                "changed": False}
    if action not in {"start", "swap"}:
        raise ValueError("action must be status, start, or swap")
    if not args.get("confirm", False):
        return {"project": str(project), "venv": str(venv), "action": action,
                "exists": venv.exists(), "changed": False, "confirm_required": True}
    uv = shutil.which("uv")
    if not uv:
        return {"project": str(project), "venv": str(venv), "changed": False, "reason": "uv executable was not found"}
    backup = None
    if venv.exists():
        if action != "swap":
            return {"project": str(project), "venv": str(venv), "changed": False,
                    "reason": "environment already exists; use action=swap to replace it"}
        backup = venv.with_name(f"{venv.name}.backup-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}")
        if backup.exists():
            raise FileExistsError("backup path already exists")
        venv.rename(backup)
    command = [uv, "venv", str(venv)]
    if args.get("python"):
        command.extend(["--python", str(args["python"])])
    child_env = os.environ.copy()
    overrides = args.get("overrides") or {}
    if not isinstance(overrides, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in overrides.items()):
        if backup and backup.exists() and not venv.exists(): backup.rename(venv)
        raise ValueError("overrides must map environment variable names to string values")
    child_env.update(overrides)
    try:
        completed = subprocess.run(command, cwd=project, env=child_env, shell=False, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=180, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if backup and not venv.exists(): backup.rename(venv)
        return {"project": str(project), "venv": str(venv), "changed": False,
                "restored_backup": bool(backup), "error_type": type(exc).__name__}
    if completed.returncode:
        if backup and not venv.exists(): backup.rename(venv)
        return {"project": str(project), "venv": str(venv), "changed": False,
                "exit_code": completed.returncode, "restored_backup": bool(backup),
                "reason": "uv venv failed; command output suppressed"}
    extras = args.get("extras") or []
    if extras:
        if not isinstance(extras, list) or any(not isinstance(item, str) or not item.strip() for item in extras):
            return {"project": str(project), "venv": str(venv), "changed": True, "created": True,
                    "reason": "environment created; extras must be a list of non-empty strings"}
        package = str(project) + "[" + ",".join(extras) + "]"
        installed = subprocess.run([uv, "pip", "install", "--python", str(_python_path(venv)), package],
                                   cwd=project, env=child_env, shell=False, capture_output=True,
                                   timeout=900, check=False)
        if installed.returncode:
            return {"project": str(project), "venv": str(venv), "changed": True, "created": True,
                    "extras_installed": False, "backup": str(backup) if backup else None,
                    "reason": "environment created but extras installation failed; output suppressed"}
    verify_import = str(args.get("verify_import") or "").strip()
    if verify_import:
        verified = subprocess.run([str(_python_path(venv)), "-c",
                                    "import importlib,sys; importlib.import_module(sys.argv[1])", verify_import],
                                  cwd=project, env=child_env, shell=False, capture_output=True, timeout=30, check=False)
        if verified.returncode:
            return {"project": str(project), "venv": str(venv), "changed": True, "created": True,
                    "import_verified": False, "backup": str(backup) if backup else None,
                    "reason": "environment created but requested import failed"}
    return {"project": str(project), "venv": str(venv), "changed": True, "created": True,
            "extras_installed": bool(extras), "import_verified": bool(verify_import),
            "backup": str(backup) if backup else None}
