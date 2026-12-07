from __future__ import annotations

import json
import shutil
import subprocess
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
