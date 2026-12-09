from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any


def _file(path_value: Any, field: str, *, required: bool=False) -> Path | None:
    value=str(path_value or "").strip()
    if not value:
        if required: raise ValueError(f"{field} is required")
        return None
    path=Path(value).expanduser()
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or not path.is_file():
        raise ValueError(f"{field} must name a regular non-link file")
    if path.stat().st_size>10*1024*1024:
        raise ValueError(f"{field} exceeds the 10 MiB limit")
    return path.resolve()


def _execute(variable: str, payload: dict[str,Any], *, dry_run: bool, confirm: bool) -> dict[str,Any]:
    if dry_run or not confirm:
        return {"available":True,"completed":False,"dry_run":True,
                "confirm_required":not confirm,"plan":payload}
    configured=os.environ.get(variable,"").strip()
    if not configured:
        return {"available":False,"completed":False,"dry_run":False,"plan":payload,
                "reason":f"Set {variable} to the configured config-service command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result=subprocess.run([*command,"--json-stdin"],input=json.dumps(payload).encode("utf-8"),
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,
                              shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"completed":False,"dry_run":False,"timed_out":True,
                "output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"completed":False,"dry_run":False,
                "reason":f"Config-service command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available":True,"completed":result.returncode==0,
            "changed":result.returncode==0,"dry_run":False,"exit_code":result.returncode,
            "output":_redact(result.stdout[:65536].decode("utf-8",errors="replace")),
            "output_truncated":len(result.stdout)>65536}


def encrypt_config_binary_from_file(args: dict[str,Any]) -> dict[str,Any]:
    source=_file(args.get("source_path"),"source_path",required=True)
    yaml_path=_file(args.get("yaml_path"),"yaml_path")
    cmk_alias=str(args.get("cmk_alias") or "").strip()
    profile=str(args.get("aws_profile") or "").strip()
    yaml_key=str(args.get("yaml_key") or "").strip()
    hostname=str(args.get("hostname") or "").strip()
    if cmk_alias and not re.fullmatch(r"(?:alias/)?[A-Za-z0-9/_-]{1,256}",cmk_alias):
        raise ValueError("cmk_alias must be a simple KMS key alias")
    if profile and not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}",profile):
        raise ValueError("aws_profile contains unsupported characters")
    if yaml_key and (len(yaml_key)>256 or any(ord(ch)<32 for ch in yaml_key)):
        raise ValueError("yaml_key must be at most 256 characters without controls")
    if hostname and (len(hostname)>253 or any(ch.isspace() for ch in hostname)):
        raise ValueError("hostname must be a simple host name")
    payload={"source_path":str(source),"source_size":source.stat().st_size,
             "cmk_alias":cmk_alias or None,"aws_profile":profile or None,
             "yaml_path":str(yaml_path) if yaml_path else None,"yaml_key":yaml_key or None,
             "replace_all":bool(args.get("replace_all",False)),"hostname":hostname or None}
    return _execute("POSTGRES_COMMON_CONFIG_BINARY_ENCRYPT_COMMAND",payload,
                    dry_run=bool(args.get("dry_run",True)),confirm=bool(args.get("confirm",False)))


def upload_config_service_config_binary(args: dict[str,Any]) -> dict[str,Any]:
    region=str(args.get("region") or "").strip()
    environment=str(args.get("environment") or "production").strip().casefold()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",region):
        raise ValueError("region must be a simple regional identifier")
    if environment not in {"staging","production","development"}:
        raise ValueError("environment must be staging, production, or development")
    yaml_path=_file(args.get("yaml_path"),"yaml_path")
    service_path=_file(args.get("service_configuration_path"),"service_configuration_path")
    if yaml_path is None and service_path is None:
        raise ValueError("yaml_path or service_configuration_path is required")
    config_name=str(args.get("config_name") or "").strip()
    if config_name and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",config_name):
        raise ValueError("config_name must be a simple identifier")
    selected=yaml_path or service_path
    payload={"region":region,"environment":environment,"yaml_path":str(yaml_path) if yaml_path else None,
             "service_configuration_path":str(service_path) if service_path else None,
             "config_name":config_name or None,"source_size":selected.stat().st_size}
    return _execute("POSTGRES_COMMON_CONFIG_BINARY_UPLOAD_COMMAND",payload,
                    dry_run=bool(args.get("dry_run",True)),confirm=bool(args.get("confirm",False)))
