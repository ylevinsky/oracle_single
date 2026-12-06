from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


_ENVIRONMENTS = {"staging", "production", "development"}
_SECRET = re.compile(r"password|passwd|secret|token|api.?key|private.?key|credential|authorization|access.?key", re.I)
_META_KEYS = {"region", "environment", "env", "name", "description", "parameters"}


def _root() -> Path | None:
    value=next((os.environ[name].strip() for name in
                ("POSTGRES_COMMON_CONFIG_SERVICE_DIR","CONFIG_SERVICE_DIR","SERVICE_CONFIGURATION_PATH")
                if os.environ.get(name,"").strip()),"")
    if not value: return None
    path=Path(value).expanduser()
    if path.is_symlink() or not path.is_dir(): return None
    return path.resolve()


def _redact(value: Any, key: str = "") -> Any:
    if _SECRET.search(key): return "[REDACTED]"
    if isinstance(value,dict): return {str(k):_redact(v,str(k)) for k,v in value.items()}
    if isinstance(value,list): return [_redact(item,key) for item in value]
    if isinstance(value,str):
        return re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",value)
    return value


def _files(root: Path) -> list[Path]:
    result=[]
    for current,dirs,names in os.walk(root,followlinks=False):
        dirs[:]=[name for name in dirs if name.casefold() not in {".git","node_modules",".terraform"}
                 and not (Path(current)/name).is_symlink()]
        for name in names:
            path=Path(current)/name
            if path.suffix.casefold() in {".yaml",".yml"} and not path.is_symlink():
                result.append(path)
        if len(result)>=1000: break
    return sorted(result)[:1000]


def _candidate(data: Any, region: str, environment: str | None, path: Path) -> dict[str,Any] | None:
    region_key=region.casefold()
    candidates=[]
    def visit(value: Any, key_path: tuple[str,...]=()) -> None:
        if isinstance(value,dict):
            normalized={str(key).casefold():item for key,item in value.items()}
            value_region=normalized.get("region")
            value_env=normalized.get("environment",normalized.get("env"))
            if isinstance(value_region,str) and value_region.casefold()==region_key:
                if not environment or not isinstance(value_env,str) or value_env.casefold()==environment:
                    candidates.append(value)
            for key,item in value.items():
                if str(key).casefold()==region_key and isinstance(item,dict):
                    if not environment:
                        candidates.append(item)
                    else:
                        env_item=next((child for name,child in item.items()
                                       if str(name).casefold()==environment and isinstance(child,dict)),None)
                        if env_item is not None: candidates.append(env_item)
                        elif not any(str(name).casefold() in _ENVIRONMENTS for name in item):
                            candidates.append(item)
                visit(item,key_path+(str(key),))
        elif isinstance(value,list):
            for item in value: visit(item,key_path)
    visit(data)
    if not candidates:
        path_parts={part.casefold() for part in path.parts}
        if region_key in path_parts and (not environment or environment in path_parts) and isinstance(data,dict):
            candidates.append(data)
    unique=[]
    for item in candidates:
        if item not in unique: unique.append(item)
    if len(unique)!=1: return None
    value=unique[0]
    parameters=value.get("parameters") if isinstance(value.get("parameters"),dict) else value
    return {str(key):item for key,item in parameters.items() if str(key).casefold() not in _META_KEYS}


def _load_region(root: Path, region: str, environment: str | None) -> tuple[dict[str,Any] | None,list[str]]:
    try:
        import yaml
    except ImportError:
        return None,["PyYAML is unavailable"]
    matches=[]; errors=[]
    for path in _files(root):
        try:
            if path.stat().st_size>2_000_000: continue
            value=yaml.safe_load(path.read_text(encoding="utf-8"))
            candidate=_candidate(value,region,environment,path)
            if candidate is not None: matches.append((path,candidate))
        except Exception as exc:
            if len(errors)<50: errors.append(f"{path.name}:{type(exc).__name__}")
    if len(matches)!=1: return None,errors+[f"Expected one configuration for region {region}; found {len(matches)}"]
    return matches[0][1],errors


def config_service_region_details(args: dict[str,Any]) -> dict[str,Any]:
    region=str(args.get("region") or "").strip()
    if not region or len(region)>128: raise ValueError("region must be a non-empty name")
    environment=str(args.get("environment") or "").strip().casefold() or None
    if environment and environment not in _ENVIRONMENTS: raise ValueError("unsupported environment")
    root=_root()
    if root is None: return {"available":False,"reason":"Set POSTGRES_COMMON_CONFIG_SERVICE_DIR to the config-service checkout"}
    values,errors=_load_region(root,region,environment)
    if values is None: return {"available":False,"region":region,"environment":environment,"errors":errors}
    selected={key:value for key,value in values.items()
              if (not args.get("param") or key.casefold()==str(args["param"]).casefold())}
    if args.get("contains"):
        needle=str(args["contains"]).casefold()
        selected={key:value for key,value in selected.items()
                  if needle in key.casefold() or needle in json.dumps(_redact(value,key),ensure_ascii=False,default=str).casefold()}
    if args.get("param") and not selected:
        return {"available":True,"region":region,"environment":environment,"found":False,"parameters":{}}
    return {"available":True,"region":region,"environment":environment,"found":True,
            "parameter_count":len(selected),"parameters":_redact(selected)}


def config_service_region_param_compare(args: dict[str,Any]) -> dict[str,Any]:
    regions=args.get("regions")
    if not isinstance(regions,list) or not 1<=len(regions)<=100 or any(not isinstance(x,str) or not x.strip() for x in regions):
        raise ValueError("regions must contain 1 to 100 non-empty names")
    params=args.get("params") or []
    if not isinstance(params,list) or len(params)>200 or any(not isinstance(x,str) or not x.strip() for x in params):
        raise ValueError("params must contain at most 200 non-empty names")
    environment=str(args.get("environment") or "").strip().casefold() or None
    if environment and environment not in _ENVIRONMENTS: raise ValueError("unsupported environment")
    root=_root()
    if root is None: return {"available":False,"reason":"Set POSTGRES_COMMON_CONFIG_SERVICE_DIR to the config-service checkout"}
    results=[]; all_keys=set(params); errors=[]
    for region in dict.fromkeys(regions):
        values,error=_load_region(root,region,environment)
        if values is None:
            results.append({"region":region,"available":False,"errors":error}); errors.extend(error); continue
        selected=params or list(values)
        all_keys.update(selected)
        results.append({"region":region,"available":True,"parameters":{
            key:_redact(values.get(key,"<missing>"),key) for key in selected}})
    differences=[]
    for key in sorted(all_keys):
        observed=[row.get("parameters",{}).get(key,"<unavailable>") for row in results]
        canonical=[json.dumps(item,sort_keys=True,ensure_ascii=False,default=str) for item in observed]
        if len(set(canonical))>1: differences.append({"parameter":key,"values":observed})
    return {"available":any(row.get("available") for row in results),"environment":environment,
            "region_count":len(results),"results":results,"difference_count":len(differences),
            "differences":differences,"errors":errors}


def config_service_copy_param_to_yaml(args: dict[str,Any]) -> dict[str,Any]:
    region=str(args["region"]).strip(); param=str(args["param"]).strip(); target=Path(str(args["path"])).expanduser()
    environment=str(args.get("environment") or "production").strip().casefold()
    if environment not in _ENVIRONMENTS: raise ValueError("unsupported environment")
    if not param or len(param)>256: raise ValueError("param must be a non-empty parameter name")
    root=_root()
    if root is None: return {"available":False,"reason":"Set POSTGRES_COMMON_CONFIG_SERVICE_DIR to the config-service checkout"}
    values,errors=_load_region(root,region,environment)
    if values is None: return {"available":False,"region":region,"environment":environment,"errors":errors}
    key=next((name for name in values if name.casefold()==param.casefold()),None)
    if key is None: return {"available":False,"region":region,"param":param,"reason":"Parameter was not found"}
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_symlink(): raise ValueError("target path cannot be a symbolic link")
    try:
        import yaml
    except ImportError:
        return {"available":False,"reason":"PyYAML is unavailable"}
    content={}
    if target.exists():
        if not target.is_file() or target.stat().st_size>2_000_000: raise ValueError("target must be a regular YAML file under 2 MB")
        parsed=yaml.safe_load(target.read_text(encoding="utf-8"))
        if parsed is not None and not isinstance(parsed,dict): raise ValueError("target YAML root must be a mapping")
        content=parsed or {}
    parameters=content.get("parameters")
    if not isinstance(parameters,dict): parameters={}
    parameters[key]=values[key]; content.update({"region":region,"environment":environment,"parameters":parameters})
    serialized=yaml.safe_dump(content,sort_keys=False,allow_unicode=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="",delete=False,
                                     dir=str(target.parent),prefix=".config-copy-") as stream:
        temp=stream.name; stream.write(serialized)
    os.replace(temp,target)
    return {"available":True,"region":region,"environment":environment,"param":key,
            "path":str(target.resolve()),"written":True}


def config_service_secret_match(args: dict[str,Any]) -> dict[str,Any]:
    """Compare protected regional parameters with local YAML values without returning either."""
    regions=args.get("regions"); params=args.get("params")
    if not isinstance(regions,list) or not 1<=len(regions)<=100 or any(not isinstance(x,str) or not x.strip() for x in regions):
        raise ValueError("regions must contain 1 to 100 non-empty names")
    if not isinstance(params,list) or not 1<=len(params)<=200 or any(not isinstance(x,str) or not x.strip() for x in params):
        raise ValueError("params must contain 1 to 200 non-empty names")
    environment=str(args.get("environment") or "").strip().casefold() or None
    if environment and environment not in _ENVIRONMENTS: raise ValueError("unsupported environment")
    local_yaml=str(args.get("local_yaml") or "").strip()
    if not local_yaml: return {"available":False,"reason":"Provide local_yaml as the reference configuration"}
    local_path=Path(local_yaml).expanduser()
    if local_path.is_symlink() or not local_path.is_file() or local_path.stat().st_size>2_000_000:
        return {"available":False,"reason":"local_yaml must be a regular non-symlink YAML file under 2 MB"}
    try:
        import yaml
        local_data=yaml.safe_load(local_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"available":False,"reason":type(exc).__name__}
    if not isinstance(local_data,dict):
        return {"available":False,"reason":"local_yaml root must be a mapping"}
    label=str(args.get("local_label") or "").strip()
    def lookup(source: Any,path: str) -> tuple[bool,Any]:
        current=source
        for part in path.split("."):
            if not isinstance(current,dict) or part not in current: return False,None
            current=current[part]
        return True,current
    root=_root()
    if root is None: return {"available":False,"reason":"Set POSTGRES_COMMON_CONFIG_SERVICE_DIR to the config-service checkout"}
    profile=str(args.get("profile") or "default").strip()
    if not re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}",profile): raise ValueError("profile contains unsupported characters")
    aws=shutil.which("aws")
    def resolve_secret(value: Any) -> tuple[Any,str | None]:
        secret_id=""; json_key=""
        if isinstance(value,dict):
            secret_id=str(value.get("secret_id") or value.get("secret_arn") or "").strip()
            json_key=str(value.get("json_key") or value.get("key") or "").strip()
        elif isinstance(value,str) and value.startswith("aws-secretsmanager://"):
            secret_id=value[len("aws-secretsmanager://"):].strip()
        if not secret_id: return value,None
        if not aws: return None,"aws_cli_unavailable"
        try:
            process=subprocess.run([aws,"secretsmanager","get-secret-value","--secret-id",secret_id,
                                    "--profile",profile,"--output","json","--no-cli-pager"],
                                   stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   timeout=30,shell=False,check=False)
        except subprocess.TimeoutExpired: return None,"secret_read_timeout"
        except OSError: return None,"secret_read_unavailable"
        if process.returncode or len(process.stdout)>1_000_000: return None,"secret_read_failed"
        try: response=json.loads(process.stdout.decode("utf-8"))
        except (UnicodeError,ValueError): return None,"secret_response_invalid"
        secret=response.get("SecretString") if isinstance(response,dict) else None
        if not isinstance(secret,str): return None,"secret_string_unavailable"
        if json_key:
            try: parsed=json.loads(secret)
            except ValueError: return None,"secret_json_invalid"
            if not isinstance(parsed,dict) or json_key not in parsed: return None,"secret_key_missing"
            secret=parsed[json_key]
        return secret,None
    results=[]; errors=[]
    for region in dict.fromkeys(regions):
        source,error=_load_region(root,region,environment)
        if source is None:
            results.append({"region":region,"available":False,"errors":error}); errors.extend(error); continue
        comparisons=[]
        for param in dict.fromkeys(params):
            if param not in source:
                comparisons.append({"param":param,"matched":False,"reason":"source_parameter_missing"}); continue
            local_key=label or param
            found,local_value=lookup(local_data,local_key)
            if found and isinstance(local_value,dict) and param in local_value:
                local_value=local_value[param]
            remote_value,secret_error=resolve_secret(source[param])
            if secret_error:
                comparisons.append({"param":param,"matched":False,"reason":secret_error}); continue
            matched=found and json.dumps(remote_value,sort_keys=True,ensure_ascii=False,default=str)==json.dumps(
                local_value,sort_keys=True,ensure_ascii=False,default=str)
            comparisons.append({"param":param,"matched":bool(matched),
                                "reason":None if found else "local_reference_missing"})
        results.append({"region":region,"available":True,"comparisons":comparisons,
                        "match_count":sum(item["matched"] for item in comparisons),
                        "mismatch_count":sum(not item["matched"] for item in comparisons)})
    return {"available":any(item.get("available") for item in results),"environment":environment,
            "region_count":len(results),"parameter_count":len(set(params)),"results":results,"errors":errors,
            "profile":profile,"values_disclosed":False}
