from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def _run(op: str, *args: str, timeout: int = 15) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run([op, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout, shell=False, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError("1Password CLI request timed out") from None
    except OSError as exc:
        raise RuntimeError(f"1Password CLI could not be started ({type(exc).__name__})") from None


def _json_output(raw: bytes, label: str) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError(f"1Password CLI returned invalid {label} JSON") from None


def onepassword_status(_: dict[str, Any]) -> dict[str, Any]:
    op = shutil.which("op") or shutil.which("op.exe")
    if not op:
        return {"installed": False, "logged_in": False, "version": None,
                "account_url": None, "email": None, "vault_names": [],
                "reason": "1Password CLI (op) was not found on PATH"}
    version_result = _run(op, "--version")
    version = version_result.stdout.decode("utf-8", errors="replace").strip()[:100] if version_result.returncode == 0 else None
    whoami = _run(op, "whoami", "--format=json")
    if whoami.returncode != 0:
        return {"installed": True, "logged_in": False, "version": version,
                "account_url": None, "email": None, "vault_names": [],
                "reason": "1Password CLI has no active signed-in identity"}
    identity = _json_output(whoami.stdout, "identity")
    if isinstance(identity, list):
        identity = identity[0] if identity else {}
    if not isinstance(identity, dict):
        raise RuntimeError("1Password CLI returned an unexpected identity shape")
    account_url = identity.get("url") or identity.get("URL") or identity.get("accountUrl")
    email = identity.get("email") or identity.get("Email")
    vault_result = _run(op, "vault", "list", "--format=json", timeout=30)
    if vault_result.returncode != 0:
        vault_names: list[str] = []
        vault_reason = "Vault listing failed; CLI diagnostics were suppressed"
    else:
        vaults = _json_output(vault_result.stdout, "vault list")
        if not isinstance(vaults, list):
            raise RuntimeError("1Password CLI returned an unexpected vault list shape")
        vault_names = sorted({str(row.get("title") or row.get("name"))[:256]
                              for row in vaults if isinstance(row, dict) and
                              (row.get("title") or row.get("name"))}, key=str.casefold)[:200]
        vault_reason = None
    result = {"installed": True, "logged_in": True, "version": version,
              "account_url": str(account_url)[:512] if account_url else None,
              "email": str(email)[:254] if email else None,
              "vault_names": vault_names}
    if vault_reason:
        result["vault_reason"] = vault_reason
    return result


def _service_account_token(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).casefold() in {"token", "serviceaccounttoken", "service_account_token"}:
                if isinstance(item, str) and item.strip():
                    return item.strip()
        for item in value.values():
            found = _service_account_token(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _service_account_token(item)
            if found:
                return found
    return None


def _secure_service_account_dir(path: Path) -> str | None:
    if os.name == "nt":
        whoami = shutil.which("whoami.exe") or shutil.which("whoami")
        icacls = shutil.which("icacls.exe") or shutil.which("icacls")
        if not whoami or not icacls:
            return "whoami and icacls are required to secure the service-account token directory"
        try:
            identity = subprocess.run([whoami], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, timeout=5, shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return "Could not identify the current Windows account for token-file permissions"
        user = identity.stdout.decode("utf-8", errors="replace").strip() if identity.returncode == 0 else ""
        if not user or len(user) > 256 or any(ord(ch) < 32 for ch in user):
            return "Could not identify a safe Windows account name for token-file permissions"
        try:
            result = subprocess.run([icacls, str(path), "/inheritance:r", "/grant:r",
                                     f"{user}:(OI)(CI)F", "SYSTEM:(OI)(CI)F"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=15, shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return "Could not restrict the service-account token directory permissions"
        if result.returncode != 0:
            return "Could not restrict the service-account token directory permissions"
    else:
        try:
            path.chmod(0o700)
        except OSError:
            return "Could not restrict the service-account token directory permissions"
    return None


def onepassword_service_account(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}", name):
        raise ValueError("name must be 1 to 80 simple letters, numbers, spaces, dots, underscores, or hyphens")
    vaults = args.get("vaults") or []
    if not isinstance(vaults, list) or len(vaults) > 50:
        raise ValueError("vaults must contain at most 50 vault names")
    selected: list[str] = []
    for raw in vaults:
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 256 or "\x00" in raw:
            raise ValueError("vault names must be non-empty strings of at most 256 characters")
        value = raw.strip()
        if ":" in value:
            vault_name, permissions = value.rsplit(":", 1)
            allowed = {"read_items", "write_items", "share_items"}
            scopes = permissions.split(",")
            if not vault_name or not scopes or any(scope not in allowed for scope in scopes):
                raise ValueError("vault permissions may contain only read_items, write_items, and share_items")
            value = vault_name + ":" + ",".join(dict.fromkeys(scopes))
        else:
            value += ":read_items"
        if value not in selected:
            selected.append(value)

    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    replace = bool(args.get("replace", False))
    configured = os.environ.get("POSTGRES_COMMON_ONEPASSWORD_SERVICE_ACCOUNT_DIR", "").strip()
    if configured:
        directory = Path(configured).expanduser()
    elif os.name == "nt":
        directory = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "postgres-common" / "1password-service-accounts"
    else:
        directory = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "postgres-common" / "1password-service-accounts"
    target = directory / (re.sub(r"[^A-Za-z0-9._-]", "_", name) + ".token")
    if target.is_symlink() or (target.exists() and not target.is_file()):
        return {"available": False, "created": False, "reason": "The token destination must be a regular non-symlink file"}
    if target.exists() and not replace:
        return {"available": False, "created": False, "path": str(target),
                "reason": "A token file already exists; set replace=true to replace it"}
    op = shutil.which("op") or shutil.which("op.exe")
    if not op:
        return {"available": False, "created": False, "reason": "1Password CLI (op) was not found on PATH"}
    command = [op, "service-account", "create", name]
    for vault in selected:
        command.extend(["--vault", vault])
    command.extend(["--format", "json"])
    safe_command = ["op", *command[1:]]
    if dry_run or not confirm:
        return {"available": True, "created": False, "dry_run": dry_run, "confirm_required": True,
                "name": name, "vaults": [value.split(":", 1)[0] for value in selected],
                "path": str(target), "command": safe_command,
                "message": "Preview only; set dry_run=false and confirm=true to create and store the service account"}

    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"available": False, "created": False, "reason": f"Could not create token directory ({type(exc).__name__})"}
    if directory.is_symlink() or not directory.is_dir():
        return {"available": False, "created": False, "reason": "Token directory must be a regular non-symlink directory"}
    permission_error = _secure_service_account_dir(directory)
    if permission_error:
        return {"available": False, "created": False, "reason": permission_error}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=120, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "created": False, "timed_out": True,
                "reason": "1Password service-account creation timed out"}
    except OSError as exc:
        return {"available": False, "created": False,
                "reason": f"1Password CLI could not be started ({type(exc).__name__})"}
    if result.returncode != 0:
        return {"available": False, "created": False, "exit_code": result.returncode,
                "reason": "1Password CLI could not create the service account; diagnostics suppressed"}
    try:
        response = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "created": True, "stored": False,
                "reason": "1Password created a service account but returned invalid JSON; token was not stored"}
    token = _service_account_token(response)
    if not token:
        return {"available": False, "created": True, "stored": False,
                "reason": "1Password created a service account but no token was found in its response"}
    if target.exists() and not replace:
        return {"available": False, "created": True, "stored": False,
                "reason": "Token file appeared during creation; existing file was preserved"}
    temp_name = None
    try:
        descriptor, temp_name = tempfile.mkstemp(prefix=".service-account-", dir=str(directory))
        if os.name != "nt":
            os.chmod(temp_name, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(token + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except OSError as exc:
        if temp_name:
            try: os.unlink(temp_name)
            except OSError: pass
        return {"available": False, "created": True, "stored": False,
                "reason": f"Service account was created but token storage failed ({type(exc).__name__})"}
    return {"available": True, "created": True, "stored": True, "name": name,
            "vaults": [value.split(":", 1)[0] for value in selected], "path": str(target),
            "permissions": "owner-only file; Windows ACL restricted to the current user and SYSTEM"}
