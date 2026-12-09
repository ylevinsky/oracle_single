from __future__ import annotations

import json
import os
import re
import shutil
import socket
import ssl
import subprocess
from typing import Any


def _bulk(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return b"$" + str(len(encoded)).encode("ascii") + b"\r\n" + encoded + b"\r\n"


def _command(*parts: str) -> bytes:
    return b"*" + str(len(parts)).encode("ascii") + b"\r\n" + b"".join(_bulk(part) for part in parts)


def _read_resp_line(connection: socket.socket) -> bytes:
    data = bytearray()
    while len(data) <= 8192:
        chunk = connection.recv(1)
        if not chunk:
            raise ConnectionError("Valkey closed the connection before returning a protocol response")
        data.extend(chunk)
        if data.endswith(b"\r\n"):
            return bytes(data[:-2])
    raise ValueError("Valkey response line exceeded the 8 KiB limit")


def test_valkey_auth(args: dict[str, Any]) -> dict[str, Any]:
    host = str(args.get("host") or "").strip()
    if not host or len(host) > 253 or any(char.isspace() for char in host) or "/" in host:
        raise ValueError("host must be a hostname or IP address")
    port = args.get("port", 6379)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("port must be an integer from 1 to 65535")
    environment = str(args.get("environment") or "production").casefold()
    if environment not in {"production", "staging", "development"}:
        raise ValueError("environment must be production, staging, or development")
    parameter = str(args.get("param") or "")
    if parameter not in {"private-choice-1", "shared_cache_params"}:
        raise ValueError("param must be a supported Valkey credential parameter")
    executable = shutil.which("aws")
    if not executable:
        return {"available": False, "authenticated": False, "reason": "AWS CLI was not found"}
    region = str(args.get("blob_region") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", region):
        raise ValueError("blob_region must be a simple AWS region identifier")
    jump_region = str(args.get("jump_region") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", jump_region):
        raise ValueError("jump_region must be a simple AWS region identifier")
    kube_context = str(args.get("kube_context") or "").strip()
    if not kube_context or len(kube_context) > 256 or any(ord(char) < 32 for char in kube_context):
        raise ValueError("kube_context must be a non-empty context name of at most 256 characters")
    profile = str(args.get("profile") or "").strip()
    if profile and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", profile):
        raise ValueError("profile must be a simple AWS profile name")
    command = [executable, "ssm", "get-parameter", "--name", parameter,
               "--region", region, "--with-decryption", "--query", "Parameter.Value", "--output", "text"]
    if profile:
        command.extend(["--profile", profile])
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=30, shell=False, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"available": False, "authenticated": False,
                "reason": f"AWS parameter lookup failed ({type(exc).__name__})"}
    if result.returncode:
        return {"available": False, "authenticated": False,
                "reason": "AWS Systems Manager could not retrieve the configured credential parameter"}
    raw_secret = result.stdout.decode("utf-8", errors="replace").strip()
    if not raw_secret or len(raw_secret) > 65536:
        return {"available": False, "authenticated": False,
                "reason": "Credential parameter was empty or exceeded the 64 KiB limit"}
    try:
        config = json.loads(raw_secret)
    except json.JSONDecodeError:
        config = raw_secret
    if isinstance(config, dict):
        password = next((str(config[key]) for key in ("password", "token", "auth_token") if config.get(key)), "")
        username = str(config.get("username") or config.get("user") or "")
        tls = config.get("tls", environment != "development")
    elif isinstance(config, str):
        password, username, tls = config, "", environment != "development"
    else:
        return {"available": False, "authenticated": False,
                "reason": "Credential parameter must be a string or JSON object"}
    if not password:
        return {"available": False, "authenticated": False,
                "reason": "Credential parameter contains no password or token field"}
    if not isinstance(tls, bool):
        tls = environment != "development"
    connection: socket.socket | None = None
    try:
        connection = socket.create_connection((host, port), timeout=10)
        connection.settimeout(10)
        if tls:
            context = ssl.create_default_context()
            connection = context.wrap_socket(connection, server_hostname=host)
        auth_parts = ("AUTH", username, password) if username else ("AUTH", password)
        connection.sendall(_command(*auth_parts))
        auth_reply = _read_resp_line(connection)
        if not auth_reply.startswith(b"+"):
            return {"available": True, "authenticated": False,
                    "reason": "Valkey rejected the configured credentials"}
        connection.sendall(_command("PING"))
        ping_reply = _read_resp_line(connection)
        return {"available": True, "authenticated": ping_reply == b"+PONG",
                "tls": tls, "host": host, "port": port,
                "blob_region": region, "jump_region": jump_region,
                "kube_context": kube_context, "environment": environment,
                "reason": None if ping_reply == b"+PONG" else "Valkey authentication succeeded but PING returned an unexpected response"}
    except (OSError, ssl.SSLError, ConnectionError, ValueError) as exc:
        return {"available": False, "authenticated": False,
                "tls": tls, "host": host, "port": port,
                "blob_region": region, "jump_region": jump_region,
                "kube_context": kube_context, "environment": environment,
                "reason": f"Valkey authentication probe failed ({type(exc).__name__})"}
    finally:
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
