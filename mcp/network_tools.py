from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


_TLS_PROBE = r'''
import json, socket, ssl, sys
host, port = sys.argv[1], int(sys.argv[2])
try:
    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=10) as raw:
        with context.wrap_socket(raw, server_hostname=host) as conn:
            cert = conn.getpeercert()
            def pairs(items):
                return {str(k): str(v) for group in (items or ()) for pair in group for k, v in [pair]}
            print(json.dumps({"trusted": True, "tls_version": conn.version(),
                              "cipher": (conn.cipher() or [None])[0],
                              "subject": pairs(cert.get("subject")),
                              "issuer": pairs(cert.get("issuer")),
                              "not_after": cert.get("notAfter")}))
except Exception as exc:
    print(json.dumps({"trusted": False, "error_type": type(exc).__name__}))
'''


def probe_https_trust(args: dict[str, Any]) -> dict[str, Any]:
    raw_url = str(args["url"]).strip()
    python_value = str(args["python"]).strip()
    if len(raw_url) > 8192 or not python_value:
        raise ValueError("url must be at most 8192 characters and python must be non-empty")
    if any(ord(char) < 32 for char in raw_url) or "\0" in python_value:
        raise ValueError("url and python must not contain control characters")
    parsed = urlsplit(raw_url)
    if (parsed.scheme.casefold() != "https" or not parsed.hostname or parsed.username or parsed.password):
        raise ValueError("url must be a credential-free HTTPS URL with a hostname")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise ValueError("url contains an invalid port") from exc
    if not 1 <= port <= 65535:
        raise ValueError("url contains an invalid port")

    hermes_root_text = str(args.get("hermes_root") or "").strip()
    hermes_root: Path | None = None
    if hermes_root_text:
        hermes_root = Path(hermes_root_text).expanduser()
        if not hermes_root.is_dir():
            return {"available": False, "trusted": False, "host": parsed.hostname,
                    "reason": "hermes_root is not an existing directory"}

    candidate = Path(python_value).expanduser()
    if not candidate.is_absolute() and hermes_root:
        rooted = hermes_root / candidate
        if rooted.is_file():
            candidate = rooted
    executable = str(candidate.resolve()) if candidate.is_file() else shutil.which(python_value)
    if not executable:
        return {"available": False, "trusted": False, "host": parsed.hostname,
                "reason": "The selected Python executable was not found"}

    if args.get("clean_env", False):
        env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "SYSTEMROOT", "WINDIR",
                                                 "TEMP", "TMP", "ProgramData") if os.environ.get(key)}
    else:
        env = os.environ.copy()
    if hermes_root:
        env["HERMES_ROOT"] = str(hermes_root.resolve())
    try:
        result = subprocess.run([executable, "-c", _TLS_PROBE, parsed.hostname, str(port)],
                                shell=False, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=15, check=False, env=env)
    except subprocess.TimeoutExpired:
        return {"available": False, "trusted": False, "host": parsed.hostname, "port": port,
                "reason": "TLS trust probe timed out"}
    except OSError as exc:
        return {"available": False, "trusted": False, "host": parsed.hostname, "port": port,
                "reason": type(exc).__name__}
    try:
        details = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"available": False, "trusted": False, "host": parsed.hostname, "port": port,
                "reason": "The selected Python did not return a valid TLS probe result"}
    return {"available": True, "host": parsed.hostname, "port": port,
            "trusted": bool(details.get("trusted")), "tls_version": details.get("tls_version"),
            "cipher": details.get("cipher"), "subject": details.get("subject"),
            "issuer": details.get("issuer"), "not_after": details.get("not_after"),
            "error_type": details.get("error_type"), "python": Path(executable).name,
            "clean_env": bool(args.get("clean_env", False)), "hermes_root_used": hermes_root is not None,
            "application_health_checked": False}
