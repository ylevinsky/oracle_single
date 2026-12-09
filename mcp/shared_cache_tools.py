from __future__ import annotations

import os
import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


_ENVIRONMENTS = {"staging", "production", "development"}


def verify_shared_cache_params(args: dict[str, Any]) -> dict[str, Any]:
    region = str(args.get("region") or "").strip()
    environment = str(args.get("environment") or "production").strip().casefold()
    tls_mode = str(args.get("tls_verification_mode") or "none").strip().casefold()
    profile = str(args.get("aws_profile") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple AWS region identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tls_mode):
        raise ValueError("tls_verification_mode must be a simple mode identifier")
    if profile and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", profile):
        raise ValueError("aws_profile must be a simple AWS profile name")
    aws = shutil.which("aws")
    if not aws:
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS CLI was not found"}
    command = [aws, "ssm", "get-parameter", "--name", "shared_cache_params", "--with-decryption",
               "--region", region, "--query", "Parameter.Value", "--output", "text"]
    if profile:
        command.extend(["--profile", profile])
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=45, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS Systems Manager parameter lookup timed out"}
    except OSError as exc:
        return {"available": False, "region": region, "environment": environment,
                "reason": f"AWS CLI could not start ({type(exc).__name__})"}
    if result.returncode:
        from database_registry_tools import _redact

        error = _redact(result.stderr[:4096].decode("utf-8", errors="replace"))
        return {"available": False, "region": region, "environment": environment,
                "reason": "AWS Systems Manager parameter lookup failed", "detail": error}
    try:
        value = json.loads(result.stdout.decode("utf-8", errors="strict").strip())
    except (UnicodeError, json.JSONDecodeError):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params is not valid JSON"}
    if not isinstance(value, dict):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params must contain a JSON object"}
    settings = value.get("params", value.get("parameters", value))
    if not isinstance(settings, dict):
        return {"available": False, "region": region, "environment": environment,
                "reason": "shared_cache_params has no parameter object"}
    actual_region = settings.get("region", settings.get("aws_region"))
    actual_environment = settings.get("environment", settings.get("env"))
    actual_tls = settings.get("tls_verification_mode", settings.get("tlsVerificationMode"))
    checks = {
        "region": {"expected": region, "actual": actual_region, "matches": str(actual_region or "").casefold() == region.casefold()},
        "environment": {"expected": environment, "actual": actual_environment,
                        "matches": str(actual_environment or "").casefold() == environment},
        "tls_verification_mode": {"expected": tls_mode, "actual": actual_tls,
                                  "matches": str(actual_tls or "").casefold() == tls_mode},
    }
    complete = all(item["actual"] is not None for item in checks.values())
    return {"available": True, "region": region, "environment": environment,
            "parameter": "shared_cache_params", "checks": checks,
            "valid": complete and all(item["matches"] for item in checks.values()),
            "missing_fields": [key for key, item in checks.items() if item["actual"] is None]}


def run_shared_cache_script(args: dict[str, Any]) -> dict[str, Any]:
    region = str(args.get("region") or "").strip()
    environment = str(args.get("environment") or "production").strip().casefold()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", region):
        raise ValueError("region must be a simple region identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    configured = os.environ.get("POSTGRES_COMMON_SHARED_CACHE_SCRIPT", "").strip()
    if not configured:
        return {"available": False, "region": region, "environment": environment,
                "reason": "Set POSTGRES_COMMON_SHARED_CACHE_SCRIPT to the configured setup script"}
    path = Path(configured).expanduser()
    if path.is_symlink() or not path.is_file():
        return {"available": False, "region": region, "environment": environment,
                "reason": "Configured shared-cache script must be a regular non-symlink file"}
    script = str(path.resolve())
    if os.name == "nt" and Path(script).suffix.casefold() in {".ps1", ".cmd", ".bat"}:
        if Path(script).suffix.casefold() == ".ps1":
            executable = shutil.which("pwsh") or shutil.which("powershell")
            command = [executable, "-NoProfile", "-NonInteractive", "-File", script,
                       "-Region", region, "-Environment", environment] if executable else None
        else:
            command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", script,
                       "--region", region, "--environment", environment]
    else:
        command = [script, "--region", region, "--environment", environment]
    if command is None:
        return {"available": False, "region": region, "environment": environment,
                "reason": "PowerShell executable was not found"}
    plan = {"script": script, "region": region, "environment": environment}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "started": False, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=3600, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "started": True, "timed_out": True,
                "plan": plan, "reason": "Shared-cache setup exceeded the 3600 second limit"}
    except OSError as exc:
        return {"available": False, "started": False, "plan": plan,
                "reason": f"Shared-cache setup could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error

    output = result.stdout[:65536].decode("utf-8", errors="replace")
    output = _redact(_sanitize_error(output))
    return {"available": True, "started": True, "completed": result.returncode == 0,
            "exit_code": result.returncode, "plan": plan,
            "output": output, "output_truncated": len(result.stdout) > 65536}


def enable_aws_shared_cache_redis(args: dict[str, Any]) -> dict[str, Any]:
    region=str(args.get("region") or "").strip()
    environment=str(args.get("environment") or "production").strip().casefold()
    tls_mode=str(args.get("tls_verification_mode") or "none").strip()
    profile=str(args.get("aws_profile") or "").strip()
    cmk_alias=str(args.get("cmk_alias") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",region):
        raise ValueError("region must be a simple regional cache identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}",tls_mode):
        raise ValueError("tls_verification_mode must be a simple mode identifier")
    if profile and not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}",profile):
        raise ValueError("aws_profile contains unsupported characters")
    if cmk_alias and not re.fullmatch(r"(?:alias/)?[A-Za-z0-9/_-]{1,256}",cmk_alias):
        raise ValueError("cmk_alias must be a simple KMS key alias")
    seed=args.get("seed_cell1_redis_yaml")
    if seed is not None and (not isinstance(seed,str) or len(seed.encode("utf-8"))>1024*1024):
        raise ValueError("seed_cell1_redis_yaml must be text no larger than 1 MiB")
    service_path=str(args.get("service_configuration_path") or "").strip()
    if service_path:
        path=Path(service_path).expanduser()
        if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or (path.exists() and not path.is_file()):
            raise ValueError("service_configuration_path must be a regular non-link file path")
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    plan={"region":region,"environment":environment,"tls_verification_mode":tls_mode,
          "cmk_alias":cmk_alias or None,"aws_profile":profile or None,
          "service_configuration_path":service_path or None,"seed_config_supplied":bool(seed),
          "skip_configs_sync":bool(args.get("skip_configs_sync",False)),
          "auto_login":bool(args.get("auto_login",True))}
    if dry_run or not confirm:
        return {"available":True,"configured":False,"dry_run":True,"plan":plan,
                "confirm_required":not confirm}
    configured=os.environ.get("POSTGRES_COMMON_SHARED_CACHE_REDIS_COMMAND","").strip()
    if not configured:
        return {"available":False,"configured":False,"dry_run":False,"plan":plan,
                "reason":"Set POSTGRES_COMMON_SHARED_CACHE_REDIS_COMMAND to the configured cache setup command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_SHARED_CACHE_REDIS_COMMAND must be a command string or JSON string array")
    argv=[*command,"--region",region,"--environment",environment,"--tls-verification-mode",tls_mode]
    if cmk_alias: argv.extend(["--cmk-alias",cmk_alias])
    if profile: argv.extend(["--profile",profile])
    if service_path: argv.extend(["--service-configuration-path",str(Path(service_path).expanduser())])
    if bool(args.get("skip_configs_sync",False)): argv.append("--skip-configs-sync")
    if bool(args.get("auto_login",True)): argv.append("--auto-login")
    try:
        result=subprocess.run(argv,input=(seed or "").encode("utf-8"),stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,timeout=1800,shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"configured":False,"timed_out":True,"dry_run":False,
                "plan":plan,"output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"configured":False,"dry_run":False,"plan":plan,
                "reason":f"Cache setup command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"configured":result.returncode==0,"dry_run":False,
            "exit_code":result.returncode,"plan":plan,"output":output,
            "output_truncated":len(result.stdout)>65536}


def enable_aws_catalog_cache(args: dict[str, Any]) -> dict[str, Any]:
    region=str(args.get("region") or "").strip()
    environment=str(args.get("environment") or "production").strip().casefold()
    aws_region=str(args.get("aws_region") or region).strip()
    profile=str(args.get("aws_profile") or "").strip()
    project=str(args.get("project_name") or "").strip()
    replication_group=str(args.get("replication_group_id") or "").strip()
    cache_url=str(args.get("catalog_cache_url") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",region):
        raise ValueError("region must be a simple application region identifier")
    if environment not in _ENVIRONMENTS:
        raise ValueError("environment must be staging, production, or development")
    if not re.fullmatch(r"[A-Za-z0-9-]{3,64}",aws_region):
        raise ValueError("aws_region must be a simple AWS region identifier")
    if profile and not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}",profile):
        raise ValueError("aws_profile contains unsupported characters")
    if replication_group and not re.fullmatch(r"[A-Za-z0-9-]{1,40}",replication_group):
        raise ValueError("replication_group_id contains unsupported characters")
    if project and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",project):
        raise ValueError("project_name contains unsupported characters")
    if cache_url:
        parsed=urlsplit(cache_url)
        if (parsed.scheme not in {"redis","rediss"} or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or len(cache_url)>2048):
            raise ValueError("catalog_cache_url must be a Redis URL without embedded credentials, query, or fragment")
    if cache_url and replication_group:
        raise ValueError("provide catalog_cache_url or replication_group_id, not both")
    if not cache_url and not replication_group:
        raise ValueError("catalog_cache_url or replication_group_id is required")
    yaml_text=args.get("service_configuration_yaml")
    if yaml_text is not None and (not isinstance(yaml_text,str) or len(yaml_text.encode("utf-8"))>1024*1024):
        raise ValueError("service_configuration_yaml must be text no larger than 1 MiB")
    service_path=str(args.get("service_configuration_path") or "").strip()
    if service_path:
        path=Path(service_path).expanduser()
        if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or (path.exists() and not path.is_file()):
            raise ValueError("service_configuration_path must be a regular non-link file path")
    push=bool(args.get("push_config_service",False))
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    plan={"region":region,"environment":environment,"aws_region":aws_region,
          "aws_profile":profile or None,"project_name":project or None,
          "replication_group_id":replication_group or None,
          "catalog_cache_url_supplied":bool(cache_url),"service_configuration_path":service_path or None,
          "service_configuration_yaml_supplied":bool(yaml_text),"push_config_service":push,
          "auto_login":bool(args.get("auto_login",True))}
    if dry_run or not confirm:
        return {"available":True,"configured":False,"dry_run":True,"plan":plan,
                "confirm_required":not confirm}
    configured=os.environ.get("POSTGRES_COMMON_CATALOG_CACHE_COMMAND","").strip()
    if not configured:
        return {"available":False,"configured":False,"dry_run":False,"plan":plan,
                "reason":"Set POSTGRES_COMMON_CATALOG_CACHE_COMMAND to the configured catalog cache setup command"}
    try: command=json.loads(configured)
    except json.JSONDecodeError: command=shlex.split(configured,posix=os.name!="nt")
    if not isinstance(command,list) or not command or any(not isinstance(item,str) or not item for item in command):
        raise ValueError("POSTGRES_COMMON_CATALOG_CACHE_COMMAND must be a command string or JSON string array")
    payload={"region":region,"environment":environment,"aws_region":aws_region,
             "aws_profile":profile or None,"project_name":project or None,
             "replication_group_id":replication_group or None,"catalog_cache_url":cache_url or None,
             "service_configuration_path":service_path or None,"service_configuration_yaml":yaml_text,
             "push_config_service":push,"auto_login":bool(args.get("auto_login",True))}
    try:
        result=subprocess.run([*command,"--json-stdin"],input=json.dumps(payload).encode("utf-8"),
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=1800,
                              shell=False,check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        raw=exc.stdout or b""
        if isinstance(raw,str): raw=raw.encode("utf-8",errors="replace")
        return {"available":True,"configured":False,"timed_out":True,"dry_run":False,
                "plan":plan,"output":_redact(raw[:65536].decode("utf-8",errors="replace")),
                "output_truncated":len(raw)>65536}
    except OSError as exc:
        return {"available":False,"configured":False,"dry_run":False,"plan":plan,
                "reason":f"Catalog cache command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output=_redact(result.stdout[:65536].decode("utf-8",errors="replace"))
    return {"available":True,"configured":result.returncode==0,"dry_run":False,
            "exit_code":result.returncode,"plan":plan,"output":output,
            "output_truncated":len(result.stdout)>65536}
