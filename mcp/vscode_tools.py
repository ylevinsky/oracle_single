from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


_PHASES = {"status", "upgrade_app", "update_extensions", "install_shell_command",
           "reinstall_app", "reset_app", "install_extensions", "all"}


def _code_executable(variant: str) -> str | None:
    name = "code-insiders" if variant == "insiders" else "code"
    return shutil.which(name) or shutil.which(name + ".cmd")


def _command(executable: str, args: list[str]) -> list[str]:
    if os.name == "nt" and Path(executable).suffix.casefold() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline([executable, *args])]
    return [executable, *args]


def _run(command: list[str], timeout: int, max_output: int = 4000) -> tuple[bool, int | None, str]:
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=timeout, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return False, None, "Command timed out"
    except OSError as exc:
        return False, None, f"Command could not start ({type(exc).__name__})"
    output = result.stdout.decode("utf-8", errors="replace")[:max_output]
    output = re.sub(r"(?i)(token|password|secret|api[_-]?key)\s*[:=]\s*([^\s,;]+)", r"\1=[REDACTED]", output)
    return result.returncode == 0, result.returncode, output


def _profile_path(variant: str) -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        return base / ("Code - Insiders" if variant == "insiders" else "Code")
    return Path.home() / (".vscode-insiders" if variant == "insiders" else ".vscode")


def upgrade_vscode(args: dict[str, Any]) -> dict[str, Any]:
    phase = str(args.get("phase") or "all").strip().casefold()
    variant = str(args.get("variant") or "stable").strip().casefold()
    if phase not in _PHASES:
        raise ValueError("phase must be a supported VS Code upgrade phase")
    if variant not in {"stable", "insiders"}:
        raise ValueError("variant must be stable or insiders")
    extensions = args.get("extensions", [])
    if not isinstance(extensions, list) or len(extensions) > 100:
        raise ValueError("extensions must be a list of at most 100 extension identifiers")
    if any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{1,127}", item.strip()) or "." not in item for item in extensions):
        raise ValueError("extensions must contain publisher.extension identifiers")
    extensions = list(dict.fromkeys(item.strip() for item in extensions))
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    phases = ["upgrade_app", "update_extensions", "install_shell_command",
              "reinstall_app", "reset_app", "install_extensions"] if phase == "all" else [phase]
    executable = _code_executable(variant)
    app_id = "Microsoft.VisualStudioCode.Insiders" if variant == "insiders" else "Microsoft.VisualStudioCode"
    winget = shutil.which("winget") if os.name == "nt" else None
    profile = _profile_path(variant)
    plan: list[dict[str, Any]] = []
    for item in phases:
        if item == "status":
            plan.append({"phase": item, "action": "read_version"})
        elif item == "upgrade_app":
            plan.append({"phase": item, "action": "winget_upgrade", "package_id": app_id})
        elif item == "update_extensions":
            plan.append({"phase": item, "action": "update_installed_extensions"})
        elif item == "install_shell_command":
            plan.append({"phase": item, "action": "shell_command_status_or_install"})
        elif item == "reinstall_app":
            plan.append({"phase": item, "action": "winget_reinstall", "package_id": app_id})
        elif item == "reset_app":
            plan.append({"phase": item, "action": "backup_and_reset_profile", "profile_path": str(profile)})
        elif item == "install_extensions":
            plan.append({"phase": item, "action": "install_extensions", "extensions": extensions})
    mutating = any(item["phase"] != "status" for item in plan)
    result: dict[str, Any] = {"available": True, "phase": phase, "variant": variant,
                              "dry_run": dry_run, "plan": plan, "changed": False}
    if phase == "status":
        if not executable:
            return {**result, "available": False, "reason": "VS Code executable was not found on PATH"}
        ok, code, output = _run(_command(executable, ["--version"]), 20)
        return {**result, "available": ok, "exit_code": code,
                "version_output": output, "executable": executable}
    if dry_run or (mutating and not confirm):
        result["confirm_required"] = mutating and not confirm
        result["message"] = "Preview only; set dry_run=false and confirm=true to apply the selected upgrade phases"
        return result
    if os.name != "nt" and any(item in phases for item in {"upgrade_app", "reinstall_app", "reset_app"}):
        return {**result, "available": False,
                "reason": "App upgrade, reinstall, and profile reset are implemented for Windows only"}
    if any(item in phases for item in {"upgrade_app", "reinstall_app"}) and not winget:
        return {**result, "available": False, "reason": "winget is required for VS Code package upgrade operations"}
    completed: list[dict[str, Any]] = []
    for item in phases:
        if item == "install_shell_command":
            completed.append({"phase": item, "available": bool(executable),
                              "changed": False,
                              "message": "The Windows code command is installed when a VS Code executable is on PATH" if executable
                              else "Install the VS Code shell command from the application"})
            if not executable:
                return {**result, "available": False, "completed": completed,
                        "reason": "VS Code executable was not found on PATH"}
            continue
        if item == "update_extensions":
            if not executable:
                return {**result, "available": False, "completed": completed,
                        "reason": "VS Code executable was not found on PATH"}
            ok, code, listing = _run(_command(executable, ["--list-extensions"]), 60, 1_000_000)
            if not ok:
                return {**result, "available": False, "completed": completed,
                        "reason": "Could not list installed VS Code extensions", "exit_code": code}
            installed = sorted({line.strip() for line in listing.splitlines()
                                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{1,127}", line.strip()) and "." in line})
            extension_results = []
            for extension in installed:
                ok, code, output = _run(_command(executable, ["--install-extension", extension, "--force"]), 180)
                extension_results.append({"extension": extension, "updated": ok,
                                          "exit_code": code, "output": output[:1000]})
                if not ok:
                    return {**result, "available": False, "completed": completed,
                            "extension_results": extension_results,
                            "reason": "An extension update failed; remaining extensions were not attempted"}
            completed.append({"phase": item, "updated_count": len(extension_results),
                              "results": extension_results, "changed": bool(extension_results)})
            continue
        if item == "install_extensions":
            if not executable:
                return {**result, "available": False, "completed": completed,
                        "reason": "VS Code executable was not found on PATH"}
            extension_results = []
            for extension in extensions:
                ok, code, output = _run(_command(executable, ["--install-extension", extension]), 180)
                extension_results.append({"extension": extension, "installed": ok,
                                          "exit_code": code, "output": output[:1000]})
                if not ok:
                    return {**result, "available": False, "completed": completed,
                            "extension_results": extension_results,
                            "reason": "An extension installation failed; remaining extensions were not attempted"}
            completed.append({"phase": item, "installed_count": len(extension_results),
                              "results": extension_results, "changed": bool(extension_results)})
            continue
        if item in {"upgrade_app", "reinstall_app"}:
            action = "upgrade" if item == "upgrade_app" else "install"
            command = [winget, action, "--id", app_id, "--exact", "--silent",
                       "--accept-source-agreements", "--accept-package-agreements"]
            if item == "reinstall_app":
                command.append("--force")
            ok, code, output = _run(command, 900)
            completed.append({"phase": item, "succeeded": ok, "exit_code": code,
                              "output": output[:2000], "changed": ok})
            if not ok:
                return {**result, "available": False, "completed": completed,
                        "reason": f"VS Code {action} operation failed"}
            continue
        if item == "reset_app":
            if not profile.exists():
                completed.append({"phase": item, "changed": False, "status": "profile_missing"})
                continue
            if profile.is_symlink() or not profile.is_dir():
                return {**result, "available": False, "completed": completed,
                        "reason": "VS Code profile path is not a regular directory"}
            backup = profile.with_name(profile.name + ".backup-" + time.strftime("%Y%m%d-%H%M%S"))
            try:
                profile.rename(backup)
            except OSError as exc:
                return {**result, "available": False, "completed": completed,
                        "reason": f"Could not move the VS Code profile to its backup ({type(exc).__name__})"}
            completed.append({"phase": item, "changed": True, "backup_path": str(backup)})
            continue
    return {**result, "dry_run": False, "completed": completed,
            "changed": any(bool(item.get("changed")) for item in completed), "confirm_required": False}
