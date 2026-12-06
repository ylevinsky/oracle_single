from __future__ import annotations

import configparser
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def _command(executable: str, args: list[str]) -> list[str]:
    if os.name == "nt" and Path(executable).suffix.casefold() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c",
                subprocess.list2cmdline([executable, *args])]
    return [executable, *args]


def _stack_path(args: dict[str, Any]) -> tuple[Path, Path]:
    repo_text = str(args.get("repo_path") or "").strip()
    repo = Path(repo_text).expanduser().resolve() if repo_text else None
    stack = Path(str(args["stack_dir"])).expanduser()
    if not stack.is_absolute():
        stack = (repo or Path.cwd()) / stack
    stack = stack.resolve()
    if not stack.is_dir():
        raise ValueError("stack_dir must be an existing directory")
    if repo:
        try:
            stack.relative_to(repo)
        except ValueError:
            raise ValueError("stack_dir must be inside repo_path") from None
    return stack, repo or stack


def _is_s3_backend(stack: Path) -> bool:
    scanned = 0
    for path in [*stack.glob("*.tf"), *stack.glob("*.tofu")]:
        try:
            if path.stat().st_size > 2_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r'\bbackend\s+"s3"', text):
            return True
        scanned += 1
        if scanned >= 200:
            break
    return False


def _sso_profile_configured(profile: str) -> bool:
    config_path = Path(os.environ.get("AWS_CONFIG_FILE", Path.home() / ".aws" / "config")).expanduser()
    if not config_path.is_file():
        return False
    parser = configparser.ConfigParser()
    try:
        parser.read(config_path, encoding="utf-8")
    except (OSError, configparser.Error):
        return False
    section = "default" if profile == "default" else f"profile {profile}"
    if not parser.has_section(section):
        return False
    return any(parser.has_option(section, key) for key in ("sso_session", "sso_start_url"))


def _maybe_sso_login(profile: str, timeout: int) -> tuple[bool, str | None]:
    aws = shutil.which("aws")
    if not aws:
        return False, "AWS CLI was not found for the selected S3 backend profile"
    try:
        check = subprocess.run(_command(aws, ["sts", "get-caller-identity", "--profile", profile,
                                              "--output", "json"]), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=20, shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired):
        check = None
    if check is not None and check.returncode == 0:
        return False, None
    if not _sso_profile_configured(profile):
        return False, "AWS profile is not configured for SSO; automatic login was not attempted"
    try:
        login = subprocess.run(_command(aws, ["sso", "login", "--profile", profile]),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=min(timeout, 300),
                               shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False, "AWS SSO login did not complete"
    if login.returncode:
        return False, "AWS SSO login failed; output suppressed"
    return True, None


def tofu_stack_workspaces(args: dict[str, Any]) -> dict[str, Any]:
    stack, repo = _stack_path(args)
    if not any(stack.glob("*.tf")) and not any(stack.glob("*.tofu")):
        return {"available": False, "stack_dir": str(stack), "reason": "No .tf or .tofu files found"}
    timeout = max(30, min(int(args.get("timeout_s", 600)), 3600))
    init = bool(args.get("init", False))
    upgrade = bool(args.get("upgrade", False))
    if upgrade and not init:
        raise ValueError("upgrade=true requires init=true")
    executable = shutil.which("tofu") or shutil.which("terraform")
    if not executable:
        return {"available": False, "stack_dir": str(stack), "reason": "OpenTofu/Terraform CLI was not found"}
    environment = os.environ.copy()
    environment.update({"TF_INPUT": "0", "TF_IN_AUTOMATION": "1"})
    backend_profile = str(args.get("backend_profile") or "").strip()
    auto_login_attempted = False
    if backend_profile:
        if not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}", backend_profile):
            raise ValueError("backend_profile contains unsupported characters")
        if _is_s3_backend(stack):
            environment.update({"AWS_PROFILE": backend_profile, "AWS_SDK_LOAD_CONFIG": "1"})
            if bool(args.get("auto_login", True)):
                logged_in, error = _maybe_sso_login(backend_profile, timeout)
                auto_login_attempted = logged_in
                if error:
                    return {"available": False, "stack_dir": str(stack), "error": error,
                            "backend_profile": backend_profile}
        else:
            return {"available": False, "stack_dir": str(stack),
                    "reason": "backend_profile is supported only for an S3 backend"}
    if init:
        command = [executable, "init", "-input=false", "-no-color"]
        if upgrade:
            command.append("-upgrade")
        try:
            initialized = subprocess.run(_command(executable, command[1:]), cwd=stack, env=environment,
                                         capture_output=True, timeout=timeout, shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "stack_dir": str(stack), "phase": "init",
                    "error_type": type(exc).__name__}
        if initialized.returncode:
            return {"available": False, "stack_dir": str(stack), "phase": "init",
                    "exit_code": initialized.returncode, "reason": "OpenTofu/Terraform init failed; output suppressed"}
    command = [executable, "workspace", "list", "-no-color"]
    try:
        listed = subprocess.run(_command(executable, command[1:]), cwd=stack, env=environment,
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=timeout, shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "stack_dir": str(stack), "phase": "workspace_list",
                "error_type": type(exc).__name__}
    if listed.returncode:
        return {"available": False, "stack_dir": str(stack), "phase": "workspace_list",
                "exit_code": listed.returncode, "reason": "Workspace listing failed; output suppressed",
                "init_attempted": init}
    workspaces=[]
    current=None
    for line in listed.stdout.splitlines():
        current_row=line.lstrip().startswith("*")
        name=line.strip().lstrip("* ").strip()
        if name:
            workspaces.append(name)
            if current_row:
                current=name
    return {"available": True, "stack_dir": str(stack), "repo_path": str(repo),
            "cli": Path(executable).name, "init_attempted": init, "upgrade": upgrade,
            "backend_profile": backend_profile or None, "auto_login_attempted": auto_login_attempted,
            "requested_workspace": args.get("workspace"),
            "requested_workspace_exists": args.get("workspace") in workspaces if args.get("workspace") else None,
            "workspaces": workspaces,
            "current_workspace": current, "workspace_count": len(workspaces)}


def _action_kind(actions: list[str]) -> str:
    if "create" in actions and "delete" in actions:
        return "replace"
    if len(actions) == 1:
        return actions[0]
    if not actions:
        return "unknown"
    return "+".join(actions)


def _plan_summary(data: Any, source: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("plan JSON must contain an object")
    resource_changes=[]
    counts: dict[str,int]={}
    for item in data.get("resource_changes") or []:
        if not isinstance(item,dict):
            continue
        actions=item.get("change",{}).get("actions",[]) if isinstance(item.get("change"),dict) else []
        kind=_action_kind(actions if isinstance(actions,list) else [])
        counts[kind]=counts.get(kind,0)+1
        resource_changes.append({key:item[key] for key in ("address","type","mode","provider_name","previous_address") if key in item} |
                                {"actions":actions,"action_kind":kind})
    drift=[]
    drift_counts:dict[str,int]={}
    for item in data.get("resource_drift") or []:
        if not isinstance(item,dict):
            continue
        actions=item.get("change",{}).get("actions",[]) if isinstance(item.get("change"),dict) else []
        kind=_action_kind(actions if isinstance(actions,list) else [])
        drift_counts[kind]=drift_counts.get(kind,0)+1
        drift.append({key:item[key] for key in ("address","type","mode","provider_name") if key in item} |
                     {"actions":actions,"action_kind":kind})
    outputs=[]
    for name,change in (data.get("output_changes") or {}).items():
        actions=change.get("actions",[]) if isinstance(change,dict) else []
        outputs.append({"name":str(name),"actions":actions,"action_kind":_action_kind(actions)})
    checks=data.get("checks") or []
    check_counts:dict[str,int]={}
    for check in checks:
        if not isinstance(check,dict):
            continue
        status=str(check.get("status","unknown"))
        check_counts[status]=check_counts.get(status,0)+1
    return {"available":True,"source":source,"format_version":data.get("format_version"),
            "terraform_version":data.get("terraform_version"),"errored":bool(data.get("errored",False)),
            "applyable":data.get("applyable"),"complete":data.get("complete"),
            "resource_change_counts":counts,"resource_changes":resource_changes,
            "drift_counts":drift_counts,"resource_drift":drift,
            "output_changes":outputs,"check_counts":check_counts,
            "note":"Planned values, prior values, sensitive values, and output values are omitted."}


def tofu_plan_consequences(args: dict[str, Any]) -> dict[str, Any]:
    timeout=max(30,min(int(args.get("timeout_s",7200)),7200))
    override_caps=args.get("override_caps") or []
    if not isinstance(override_caps,list) or any(not isinstance(item,dict) for item in override_caps):
        raise ValueError("override_caps must be a list of objects")
    plan_path_text=str(args.get("plan_json_path") or "").strip()
    if plan_path_text:
        plan_path=Path(plan_path_text).expanduser().resolve()
        if not plan_path.is_file() or plan_path.stat().st_size>50_000_000:
            raise ValueError("plan_json_path must be an existing JSON file no larger than 50 MB")
        try:
            data=json.loads(plan_path.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError):
            raise ValueError("plan_json_path is not readable JSON") from None
        return _plan_summary(data,str(plan_path))
    stack,repo=_stack_path(args)
    if not any(stack.glob("*.tf")) and not any(stack.glob("*.tofu")):
        return {"available":False,"stack_dir":str(stack),"reason":"No .tf or .tofu files found"}
    executable=shutil.which("tofu") or shutil.which("terraform")
    if not executable:
        return {"available":False,"stack_dir":str(stack),"reason":"OpenTofu/Terraform CLI was not found"}
    workspace=str(args.get("workspace") or "").strip()
    if workspace and (workspace.startswith("-") or any(ord(char)<32 for char in workspace)):
        raise ValueError("workspace cannot start with '-' or contain control characters")
    var_files=args.get("var_files") or []
    if not isinstance(var_files,list) or len(var_files)>50:
        raise ValueError("var_files must contain at most 50 paths")
    resolved_vars=[]
    for item in var_files:
        path=Path(str(item)).expanduser()
        if not path.is_absolute(): path=stack/path
        path=path.resolve()
        if not path.is_file(): raise ValueError("every var_file must be an existing file")
        resolved_vars.append(path)
    environment=os.environ.copy()
    environment.update({"TF_INPUT":"0","TF_IN_AUTOMATION":"1"})
    if workspace: environment["TF_WORKSPACE"]=workspace
    if args.get("init",False):
        try:
            initialized=subprocess.run(_command(executable,["init","-input=false","-no-color"]),cwd=stack,
                                       env=environment,capture_output=True,timeout=timeout,shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"stack_dir":str(stack),"phase":"init","error_type":type(exc).__name__}
        if initialized.returncode:
            return {"available":False,"stack_dir":str(stack),"phase":"init","exit_code":initialized.returncode,
                    "reason":"OpenTofu/Terraform init failed; output suppressed"}
    with tempfile.TemporaryDirectory(prefix="postgres_common_tofu_plan_") as temp_dir:
        binary_plan=Path(temp_dir)/"plan.out"
        command=["plan","-input=false","-no-color","-detailed-exitcode",f"-out={binary_plan}"]
        if not bool(args.get("compare_live",True)): command.append("-refresh=false")
        command.extend(f"-var-file={path}" for path in resolved_vars)
        try:
            planned=subprocess.run(_command(executable,command),cwd=stack,env=environment,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout,
                                   shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"stack_dir":str(stack),"phase":"plan","error_type":type(exc).__name__}
        if planned.returncode not in {0,2}:
            return {"available":False,"stack_dir":str(stack),"phase":"plan","exit_code":planned.returncode,
                    "reason":"OpenTofu/Terraform plan failed; output suppressed","live_comparison":bool(args.get("compare_live",True))}
        try:
            shown=subprocess.run(_command(executable,["show","-json",str(binary_plan)]),cwd=stack,env=environment,
                                 capture_output=True,timeout=timeout,shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"stack_dir":str(stack),"phase":"show","error_type":type(exc).__name__}
        if shown.returncode:
            return {"available":False,"stack_dir":str(stack),"phase":"show","exit_code":shown.returncode,
                    "reason":"Plan JSON generation failed; output suppressed"}
        try:
            data=json.loads(shown.stdout)
        except (json.JSONDecodeError,UnicodeDecodeError):
            return {"available":False,"stack_dir":str(stack),"phase":"show","reason":"Plan JSON was invalid"}
    result=_plan_summary(data,"generated")
    result.update({"stack_dir":str(stack),"repo_path":str(repo),"workspace":workspace or None,
                   "live_comparison":bool(args.get("compare_live",True)),"variable_file_count":len(resolved_vars),
                   "init_attempted":bool(args.get("init",False)),"override_caps_received":len(override_caps)})
    if override_caps:
        result["warning"]="override_caps were not applied because the contract does not define their object fields"
    return result


def tofu_provider_schema_probe(args: dict[str, Any]) -> dict[str, Any]:
    providers=args.get("providers") or []
    if not isinstance(providers,list) or not providers or len(providers)>30:
        raise ValueError("providers must contain between 1 and 30 provider definitions")
    normalized=[]
    for item in providers:
        if not isinstance(item,dict): raise ValueError("each provider must be an object")
        source=str(item.get("source","")).strip()
        version=str(item.get("version","")).strip()
        if not re.fullmatch(r"(?:[A-Za-z0-9.-]+/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",source):
            raise ValueError("provider source must be a valid namespace/type or hostname/namespace/type address")
        if not version or len(version)>128 or any(char in version for char in ('"',"'","\\","\n","\r")):
            raise ValueError("provider version must be a non-empty constraint without quotes or control characters")
        normalized.append({"source":source,"version":version})
    timeout=max(30,min(int(args.get("timeout_s",600)),3600))
    executable=shutil.which("tofu") or shutil.which("terraform")
    if not executable:
        return {"available":False,"reason":"OpenTofu/Terraform CLI was not found"}
    checks=args.get("checks") or []
    if not isinstance(checks,list) or any(not isinstance(item,dict) for item in checks):
        raise ValueError("checks must be a list of objects")
    environment=os.environ.copy()
    environment.update({"TF_INPUT":"0","TF_IN_AUTOMATION":"1"})
    with tempfile.TemporaryDirectory(prefix="postgres_common_provider_probe_") as directory:
        root=Path(directory)
        required=[]
        aliases=[]
        for index,provider in enumerate(normalized):
            alias=f"probe_{index}"
            aliases.append(alias)
            required.append(f"    {alias} = {{ source = {json.dumps(provider['source'])}, version = {json.dumps(provider['version'])} }}")
        config="terraform {\n  required_providers {\n"+"\n".join(required)+"\n  }\n}\n"
        (root/"main.tf").write_text(config,encoding="utf-8")
        try:
            initialized=subprocess.run(_command(executable,["init","-backend=false","-input=false","-no-color"]),
                                       cwd=root,env=environment,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                       timeout=timeout,shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"phase":"init","error_type":type(exc).__name__}
        if initialized.returncode:
            return {"available":False,"phase":"init","exit_code":initialized.returncode,
                    "reason":"Provider installation failed; output suppressed"}
        try:
            probed=subprocess.run(_command(executable,["providers","schema","-json"]),cwd=root,env=environment,
                                  capture_output=True,timeout=timeout,shell=False,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            return {"available":False,"phase":"schema","error_type":type(exc).__name__}
        if probed.returncode:
            return {"available":False,"phase":"schema","exit_code":probed.returncode,
                    "reason":"Provider schema probe failed; output suppressed"}
        try:
            data=json.loads(probed.stdout)
        except (json.JSONDecodeError,UnicodeDecodeError):
            return {"available":False,"phase":"schema","reason":"Provider schema output was invalid JSON"}
    schemas=data.get("provider_schemas",{}) if isinstance(data,dict) else {}
    results=[]
    for provider,alias in zip(normalized,aliases):
        full_address=provider["source"]
        candidates=[full_address]
        if "/" not in full_address.split("/",1)[0]:
            candidates.append("registry.opentofu.org/"+full_address)
        schema_key=next((key for key in candidates if key in schemas),None)
        schema=schemas.get(schema_key,{}) if schema_key else {}
        resource_schemas=schema.get("resource_schemas",{}) if isinstance(schema,dict) else {}
        data_schemas=schema.get("data_source_schemas",{}) if isinstance(schema,dict) else {}
        results.append({"source":provider["source"],"version_constraint":provider["version"],
                        "schema_found":bool(schema_key),"schema_key":schema_key,"configuration_alias":alias,
                        "resource_types":sorted(resource_schemas) if isinstance(resource_schemas,dict) else [],
                        "data_source_types":sorted(data_schemas) if isinstance(data_schemas,dict) else [],
                        "provider_attributes":sorted((schema.get("provider") or {}).get("block",{}).get("attributes",{}))
                        if isinstance(schema,dict) else []})
    result={"available":True,"providers":results,"provider_count":len(results),
            "checks_requested":len(checks),
            "note":"Provider schemas were downloaded in a temporary backend-free directory; no managed infrastructure was queried."}
    if checks:
        result["warning"]="checks were not evaluated because the contract does not define their object fields"
    return result
