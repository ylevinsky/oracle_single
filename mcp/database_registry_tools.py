from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any, Iterator


_KINDS={"rds","rds_replica","rds_local_replica","aurora_cluster","aurora_instance","aurora_global"}
_SUFFIXES={".json",".jsonc",".toml",".yaml",".yml"}
_SECRET_KEY=re.compile(r"(?:password|passwd|secret|token|api.?key|private.?key|credential|authorization|access.?key)",re.I)
_SECRET_VALUE=re.compile(r"(?i)(?:bearer\s+[a-z0-9._~+/=-]{12,}|\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,})|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def _redact(value:Any,key:str="")->Any:
    if _SECRET_KEY.search(key): return "[REDACTED]"
    if isinstance(value,dict): return {str(k):_redact(v,str(k)) for k,v in value.items()}
    if isinstance(value,list): return [_redact(v,key) for v in value]
    if isinstance(value,str):
        text=re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+@",r"\1[REDACTED]@",value)
        return _SECRET_VALUE.sub("[REDACTED]",text)
    if value is None or isinstance(value,(bool,int,float)): return value
    return str(value)


def _files(explicit:list[str]|None,env_name:str)->list[Path]:
    if explicit:
        roots=[Path(item).expanduser() for item in explicit]
    else:
        configured=os.environ.get(env_name) or os.environ.get("POSTGRES_COMMON_DB_REGISTRY_FILES")
        if configured:
            roots=[Path(item).expanduser() for item in configured.split(os.pathsep) if item.strip()]
        else:
            repo_root=Path(__file__).resolve().parent.parent
            roots=[repo_root/".db"/"connections.json"]
    result=[]; seen=set()
    for root in roots:
        if root.is_symlink(): continue
        if root.is_file() and root.suffix.casefold() in _SUFFIXES:
            candidates=[root]
        elif root.is_dir():
            candidates=[]
            for current,dirs,names in os.walk(root,followlinks=False):
                dirs[:]=[d for d in dirs if d.casefold() not in {".git","node_modules","cache"}
                         and not (Path(current)/d).is_symlink()]
                candidates.extend(Path(current)/name for name in names
                                  if Path(name).suffix.casefold() in _SUFFIXES and not (Path(current)/name).is_symlink())
                if len(candidates)>=500: break
        else:
            continue
        for path in candidates:
            try:
                resolved=path.resolve()
                if resolved.stat().st_size>10*1024*1024: continue
                key=str(resolved).casefold() if os.name=="nt" else str(resolved)
                if key not in seen:
                    seen.add(key); result.append(resolved)
                if len(result)>=500: return result
            except OSError:
                continue
    return result


def _parse(path:Path,text:str)->Any:
    suffix=path.suffix.casefold()
    if suffix==".toml": return tomllib.loads(text)
    if suffix in {".json",".jsonc"}:
        try: return json.loads(text)
        except json.JSONDecodeError:
            if suffix!=".jsonc": raise
            cleaned=[]; index=0; in_string=False; escaped=False
            while index<len(text):
                char=text[index]
                if in_string:
                    cleaned.append(char)
                    if escaped: escaped=False
                    elif char=="\\": escaped=True
                    elif char=='"': in_string=False
                    index+=1; continue
                if char=='"':
                    in_string=True; cleaned.append(char); index+=1; continue
                if text.startswith("//",index):
                    newline=text.find("\n",index+2)
                    if newline<0: break
                    cleaned.append("\n"); index=newline+1; continue
                if text.startswith("/*",index):
                    close=text.find("*/",index+2)
                    if close<0: raise ValueError("unterminated JSONC block comment")
                    cleaned.append("\n"*(text[index:close+2].count("\n")))
                    index=close+2; continue
                cleaned.append(char); index+=1
            text="".join(cleaned)
            cleaned=[]; index=0; in_string=False; escaped=False
            while index<len(text):
                char=text[index]
                if in_string:
                    cleaned.append(char)
                    if escaped: escaped=False
                    elif char=="\\": escaped=True
                    elif char=='"': in_string=False
                    index+=1; continue
                if char=='"':
                    in_string=True; cleaned.append(char); index+=1; continue
                if char==",":
                    lookahead=index+1
                    while lookahead<len(text) and text[lookahead].isspace(): lookahead+=1
                    if lookahead<len(text) and text[lookahead] in "}]":
                        index+=1; continue
                cleaned.append(char); index+=1
            return json.loads("".join(cleaned))
    try:
        import yaml
    except ImportError:
        raise RuntimeError("YAML registry files require PyYAML; install mcp/requirements.txt dependencies.") from None
    return yaml.safe_load(text)


def _load(path:Path)->Any:
    return _parse(path,path.read_text(encoding="utf-8"))


def _load_from_git(path_text:str,git_ref:str)->list[tuple[str,Any]]:
    repo=Path(__file__).resolve().parent.parent
    path=Path(path_text).expanduser()
    if not path.is_absolute(): path=repo/path
    try: relative=path.resolve(strict=False).relative_to(repo.resolve()).as_posix()
    except ValueError: raise ValueError("git_ref paths must be inside this repository") from None
    if not relative or ".." in Path(relative).parts: raise ValueError("invalid repository path")
    if not re.fullmatch(r"[A-Za-z0-9._/-]+",git_ref) or git_ref.startswith("-"):
        raise ValueError("git_ref must be a branch, tag, or commit identifier")
    git=shutil.which("git") or "git"
    verified=subprocess.run([git,"rev-parse","--verify",f"{git_ref}^{{commit}}"],cwd=repo,capture_output=True,timeout=15,check=False)
    if verified.returncode: raise ValueError("git_ref does not resolve to a commit")
    commit=verified.stdout.decode("ascii",errors="replace").strip()
    listed=subprocess.run([git,"ls-tree","-r","--name-only","-z",commit,"--",relative],cwd=repo,
                          capture_output=True,timeout=15,check=False)
    if listed.returncode: raise RuntimeError("could not list repository files at git_ref")
    names=[item.decode("utf-8",errors="replace") for item in listed.stdout.split(b"\0") if item]
    if not names and Path(relative).suffix.casefold() in _SUFFIXES:
        names=[relative]
    result=[]
    for name in names[:500]:
        suffix=Path(name).suffix.casefold()
        if suffix not in _SUFFIXES: continue
        content=subprocess.run([git,"cat-file","blob",f"{commit}:{name}"],cwd=repo,capture_output=True,timeout=15,check=False)
        if content.returncode: continue
        try: data=_parse(Path(name),content.stdout.decode("utf-8"))
        except Exception: continue
        result.append((name,data))
    return result


def _walk_records(value:Any,path:str="",kind_context:str|None=None)->Iterator[tuple[str,dict[str,Any]]]:
    if isinstance(value,dict):
        fields={str(k).casefold() for k in value}
        if kind_context or _kind(value) or fields & {"cloud_resource_name","host","hostname","endpoint",
                                                       "db_instance_identifier","cluster_identifier","dbinstanceidentifier",
                                                       "dbclusteridentifier","identifier","resource_name"}:
            yield path or "$",value
        for key,item in value.items():
            if isinstance(item,(dict,list)):
                child=f"{path}.{key}" if path else str(key)
                child_kind=str(key).casefold() if str(key).casefold() in _KINDS else None
                yield from _walk_records(item,child,child_kind)
    elif isinstance(value,list):
        for index,item in enumerate(value):
            if isinstance(item,(dict,list)):
                yield from _walk_records(item,f"{path}[{index}]",kind_context)


def _kind(record:dict[str,Any])->str|None:
    for key in ("kind","resource_kind","resource_type","type"):
        value=record.get(key)
        if isinstance(value,str) and value.casefold() in _KINDS: return value.casefold()
    return None


def list_db_entries(args:dict[str,Any])->dict[str,Any]:
    requested=args.get("kind")
    if requested is not None and requested not in _KINDS: raise ValueError("unsupported database entry kind")
    paths=_files(args.get("files"),"POSTGRES_COMMON_DB_REGISTRY_FILES")
    entries=[]; errors=[]
    for path in paths:
        try: data=_load(path)
        except Exception as exc:
            if len(errors)<50: errors.append({"file":str(path),"error_type":type(exc).__name__})
            continue
        for location,record in _walk_records(data):
            actual_kind=_kind(record)
            if requested and actual_kind!=requested: continue
            entries.append({"file":str(path),"location":location,"kind":actual_kind,"entry":_redact(record)})
            if len(entries)>=2000: break
        if len(entries)>=2000: break
    return {"files_scanned":len(paths),"entry_count":len(entries),"entries":entries,"errors":errors,
            "note":"Credential-like values are redacted. This tool reads registry files and does not connect to databases."}


def list_db_info_entries(args:dict[str,Any])->dict[str,Any]:
    filters={name:str(args[name]).casefold() for name in ("environment","region","cloud_resource_name") if args.get(name) is not None}
    paths=_files(None,"POSTGRES_COMMON_DB_INFO_REGISTRY_FILES")
    entries=[]; errors=[]
    for path in paths:
        try: data=_load(path)
        except Exception as exc:
            if len(errors)<50: errors.append({"file":str(path),"error_type":type(exc).__name__})
            continue
        for location,record in _walk_records(data):
            if not any(name in record for name in ("environment","region","cloud_resource_name")): continue
            if any(str(record.get(name,"" )).casefold()!=expected for name,expected in filters.items()): continue
            entries.append({"file":str(path),"location":location,"entry":_redact(record)})
            if len(entries)>=2000: break
        if len(entries)>=2000: break
    return {"filters":filters,"files_scanned":len(paths),"entry_count":len(entries),"entries":entries,"errors":errors,
            "note":"Credential-like values are redacted. This tool reads registry files and does not connect to databases."}


def check_instance_consistency(args:dict[str,Any])->dict[str,Any]:
    requested=args.get("clouds") or ["aws","azure","gcp"]
    if not isinstance(requested,list) or any(cloud not in {"aws","azure","gcp"} for cloud in requested):
        raise ValueError("clouds must contain only aws, azure, or gcp")
    explicit=args.get("files")
    configured=os.environ.get("POSTGRES_COMMON_INSTANCE_CONFIG_FILES")
    if explicit:
        paths=_files([str(item) for item in explicit],"POSTGRES_COMMON_INSTANCE_CONFIG_FILES")
    elif configured:
        paths=_files([item for item in configured.split(os.pathsep) if item.strip()],"POSTGRES_COMMON_INSTANCE_CONFIG_FILES")
    else:
        return {"files_scanned":0,"groups":[],"inconsistent_groups":0,"errors":[],
                "reason":"Pass files or set POSTGRES_COMMON_INSTANCE_CONFIG_FILES to scan database instance configuration files."}
    excluded={"id","name","identifier","resource_name","resource_id","cloud_resource_name","hostname","host",
              "endpoint","address","arn","url","region","environment","cloud","provider","cloud_provider",
              "kind","resource_kind","resource_type","type","tags","labels","metadata","description"}
    excluded.update(str(value).casefold() for value in args.get("extra_exclude_fields",[]))
    clouds=set(requested); records=[]; errors=[]
    for path in paths:
        try: data=_load(path)
        except Exception as exc:
            if len(errors)<50: errors.append({"file":str(path),"error_type":type(exc).__name__})
            continue
        for location,record in _walk_records(data):
            raw_cloud=next((record.get(key) for key in ("cloud","cloud_provider","provider") if record.get(key) is not None),None)
            cloud=str(raw_cloud or "").casefold()
            kind=_kind(record)
            if cloud in {"amazon","amazon web services"}: cloud="aws"
            elif cloud in {"microsoft azure"}: cloud="azure"
            elif cloud in {"google","google cloud","google cloud platform"}: cloud="gcp"
            if cloud not in {"aws","azure","gcp"}:
                if kind and (kind.startswith("rds") or kind.startswith("aurora")): cloud="aws"
                elif any(key in record for key in ("flexible_server_name","azure_resource_id")): cloud="azure"
                elif any(key in record for key in ("cloudsql_instance","gcp_project")): cloud="gcp"
                else: cloud="unknown"
            if cloud not in clouds: continue
            environment=str(record.get("environment",record.get("env","unknown"))).casefold()
            region=str(record.get("region",record.get("location","unknown"))).casefold()
            family=str(kind or record.get("engine",record.get("database_engine","unknown"))).casefold()
            identity=str(next((record[key] for key in ("cloud_resource_name","identifier","resource_name","name","hostname","host") if record.get(key) not in (None,"")),location))
            records.append({"file":str(path),"location":location,"cloud":cloud,"environment":environment,
                            "region":region,"family":family,"identity":identity,"record":record})
    grouped:dict[tuple[str,str,str,str],list[dict[str,Any]]]={}
    for record in records:
        grouped.setdefault((record["cloud"],record["environment"],record["region"],record["family"]),[]).append(record)
    groups=[]
    for key,items in sorted(grouped.items()):
        if len(items)<2: continue
        fields=sorted({str(field) for item in items for field in item["record"]
                       if str(field).casefold() not in excluded and not _SECRET_KEY.search(str(field))})
        differences=[]
        for field in fields:
            values=[]
            for item in items:
                present=field in item["record"]
                value=item["record"].get(field)
                canonical=json.dumps(value,sort_keys=True,ensure_ascii=False,default=str) if present else "<missing>"
                values.append((canonical,{"identity":item["identity"],"file":item["file"],"location":item["location"],
                                           "value":_redact(value,field) if present else "<missing>"}))
            if len({value[0] for value in values})>1:
                differences.append({"field":field,"values":[value[1] for value in values]})
        if differences or not args.get("only_flag_inconsistent",True):
            groups.append({"cloud":key[0],"environment":key[1],"region":key[2],"family":key[3],
                           "instance_count":len(items),"inconsistent":bool(differences),"differences":differences})
    return {"files_scanned":len(paths),"records_scanned":len(records),"groups":groups,
            "inconsistent_groups":sum(bool(group["inconsistent"]) for group in groups),"errors":errors,
            "excluded_fields":sorted(excluded),
            "note":"Differences are reported as consistency signals for peer records grouped by cloud, environment, region, and family; they do not establish that differing values are invalid."}


def check_db_info_registration(args:dict[str,Any])->dict[str,Any]:
    git_ref=args.get("git_ref")
    collections=[]; errors=[]
    for label,key in (("infrastructure","infrastructure_path"),("service_configuration","service_configuration_path")):
        source=str(args[key])
        try:
            if git_ref:
                loaded=_load_from_git(source,str(git_ref))
            else:
                loaded=[]
                source_paths=_files([source],"POSTGRES_COMMON_DB_REGISTRY_FILES")
                if not source_paths: errors.append({"source":label,"error_type":"NoSupportedFiles"})
                for path in source_paths:
                    try: loaded.append((str(path),_load(path)))
                    except Exception as exc:
                        errors.append({"source":label,"file":str(path),"error_type":type(exc).__name__})
            if not loaded: errors.append({"source":label,"error_type":"NoRegistryContent"})
            records=[]
            for file_name,data in loaded:
                records.extend((file_name,location,record) for location,record in _walk_records(data))
            collections.append((label,records))
        except Exception as exc:
            errors.append({"source":label,"error_type":type(exc).__name__})
            collections.append((label,[]))

    def resource_names(records: list[tuple[str,str,dict[str,Any]]])->dict[str,list[dict[str,str]]]:
        found:dict[str,list[dict[str,str]]]={}
        keys=("cloud_resource_name","dbinstanceidentifier","dbclusteridentifier","resource_name","identifier","resource_id")
        for file_name,location,record in records:
            normalized={str(k).casefold():v for k,v in record.items()}
            name=next((str(normalized[k]).strip() for k in keys if normalized.get(k) not in (None,"")),"")
            if name: found.setdefault(name.casefold(),[]).append({"name":name,"file":file_name,"location":location})
        return found

    infrastructure=resource_names(collections[0][1])
    registry=resource_names(collections[1][1])
    missing=sorted(set(infrastructure)-set(registry))
    orphaned=sorted(set(registry)-set(infrastructure))
    return {"git_ref":git_ref,"infrastructure_count":sum(map(len,infrastructure.values())),
            "registered_count":sum(map(len,registry.values())),
            "registered_resources_missing_from_registry":[row for name in missing for row in infrastructure[name]],
            "registry_resources_missing_from_infrastructure":[row for name in orphaned for row in registry[name]],
            "matched_resource_names":sorted(set(infrastructure)&set(registry)),"errors":errors,
            "note":"Resource matching uses identifier and cloud_resource_name fields; this is a static file comparison and does not connect to database services."}


def find_db_instance_references(args:dict[str,Any])->dict[str,Any]:
    instance=str(args["instance"]).strip()
    if not instance or len(instance)>512: raise ValueError("instance must contain between 1 and 512 characters")
    limit=max(1,min(int(args.get("max_matches",100)),500))
    sources=[]
    for label,key in (("infrastructure","infrastructure_path"),("service_configuration","service_configuration_path")):
        if args.get(key): sources.append((label,str(args[key])))
    if not sources: sources=[("registry","")]
    git_ref=args.get("git_ref")
    if args.get("fetch"):
        if not git_ref: raise ValueError("git_ref is required when fetch=true")
        if not re.fullmatch(r"[A-Za-z0-9._/-]+",str(git_ref)) or str(git_ref).startswith("-"):
            raise ValueError("git_ref must be a branch, tag, or commit identifier")
        repo=Path(__file__).resolve().parent.parent
        git=shutil.which("git") or "git"
        fetched=subprocess.run([git,"fetch","--no-tags","origin",str(git_ref)],cwd=repo,capture_output=True,timeout=120,check=False)
        if fetched.returncode: raise RuntimeError("git fetch for git_ref failed")

    needle=instance.casefold(); matches=[]; errors=[]; files_scanned=0; truncated=False

    def visit(value:Any,file_name:str,path:str,key_name:str="")->None:
        nonlocal truncated
        if truncated: return
        if _SECRET_KEY.search(key_name): return
        if isinstance(value,dict):
            for key,item in value.items():
                child=f"{path}.{key}" if path else str(key)
                visit(item,file_name,child,str(key))
        elif isinstance(value,list):
            for index,item in enumerate(value): visit(item,file_name,f"{path}[{index}]",key_name)
        elif value is not None:
            text=str(value)
            position=text.casefold().find(needle)
            if position<0: return
            start=max(0,position-100); end=min(len(text),position+len(instance)+100)
            matches.append({"source":file_name,"location":path or "$","context":_redact(text[start:end],key_name)})
            if len(matches)>=limit: truncated=True

    for label,source in sources:
        try:
            if git_ref:
                loaded=_load_from_git(source or str(Path(__file__).resolve().parent.parent/".db"/"connections.json"),str(git_ref))
            else:
                paths=_files([source] if source else None,"POSTGRES_COMMON_DB_REGISTRY_FILES")
                loaded=[]
                for path in paths:
                    try: loaded.append((str(path),_load(path)))
                    except Exception as exc: errors.append({"source":label,"file":str(path),"error_type":type(exc).__name__})
            files_scanned+=len(loaded)
            for file_name,data in loaded:
                visit(data,str(file_name),"")
                if truncated: break
        except Exception as exc:
            errors.append({"source":label,"error_type":type(exc).__name__})
        if truncated: break
    return {"instance":instance,"git_ref":git_ref,"files_scanned":files_scanned,"match_count":len(matches),
            "matches":matches,"truncated":truncated,"errors":errors,
            "note":"Credential-like fields are skipped; matching context redacts common token formats and URL passwords."}


def check_rds_dr_replica_overrides(args:dict[str,Any])->dict[str,Any]:
    root=str(args.get("infrastructure_path") or "").strip()
    explicit=args.get("files") or []
    if not isinstance(explicit,list) or len(explicit)>500 or any(not isinstance(x,str) or not x.strip() for x in explicit):
        raise ValueError("files must contain at most 500 non-empty paths")
    if not root and not explicit:
        root=os.environ.get("POSTGRES_COMMON_INFRASTRUCTURE_PATH","").strip()
    if not root and not explicit:
        return {"available":False,"reason":"Provide infrastructure_path or files"}
    base=Path(root).expanduser() if root else Path(__file__).resolve().parent.parent
    sources=[str((base/Path(item)).resolve(strict=False) if not Path(item).is_absolute()
                 else Path(item).resolve(strict=False)) for item in explicit] if explicit else [root]
    git_ref=args.get("git_ref"); loaded=[]; errors=[]
    try:
        if git_ref:
            for source in sources: loaded.extend(_load_from_git(source,str(git_ref)))
        else:
            for path in _files(sources,"POSTGRES_COMMON_DB_REGISTRY_FILES"):
                try: loaded.append((str(path),_load(path)))
                except Exception as exc:
                    if len(errors)<50: errors.append({"file":str(path),"error_type":type(exc).__name__})
    except Exception as exc:
        return {"available":False,"git_ref":git_ref,"reason":type(exc).__name__,"errors":errors}
    keys=args.get("keys") or ["instance_class","db_instance_class","allocated_storage","storage_type","multi_az",
        "backup_retention_period","backup_window","maintenance_window","parameter_group_name",
        "db_parameter_group_name","engine_version","storage_encrypted","iops","max_allocated_storage"]
    if not isinstance(keys,list) or len(keys)>100 or any(not isinstance(k,str) or not k.strip() or _SECRET_KEY.search(k) for k in keys):
        raise ValueError("keys must contain at most 100 non-secret field names")
    keys=list(dict.fromkeys(k.strip() for k in keys)); records=[]
    identity_keys=("cloud_resource_name","db_instance_identifier","dbinstanceidentifier","identifier","resource_name","name")
    marker=re.compile(r"(?:^|[^a-z0-9])(?:dr|replica|secondary|recovery)(?:$|[^a-z0-9])",re.I)
    for file_name,data in loaded:
        for location,record in _walk_records(data):
            normalized={str(k).casefold():v for k,v in record.items()}
            kind=_kind(record) or ""; engine=str(normalized.get("engine",normalized.get("database_engine",""))).casefold()
            if not (kind.startswith("rds") or kind.startswith("aurora") or "postgres" in engine): continue
            identity=next((str(normalized[k]).strip() for k in identity_keys if normalized.get(k) not in (None,"")),location)
            context=" ".join([file_name,location,identity]+[str(normalized.get(k,"")) for k in ("role","environment","env","kind")])
            source=next((str(normalized[k]).strip() for k in ("replica_source_db","replicate_source_db","source_db","source_instance") if normalized.get(k) not in (None,"")),"")
            is_replica=bool(source or marker.search(context)); base_key=source.casefold() if source else marker.sub("",identity.casefold()).strip("-_ .")
            records.append({"file":file_name,"location":location,"identity":identity,"base":base_key or identity.casefold(),
                "region":str(normalized.get("region","")).casefold(),"replica":is_replica,"values":normalized})
    groups={}
    for record in records: groups.setdefault((record["region"],record["base"]),[]).append(record)
    include=bool(args.get("include_existing",False)); comparisons=[]
    for (region,_),items in sorted(groups.items()):
        primaries=[x for x in items if not x["replica"]]; replicas=[x for x in items if x["replica"]]
        if not primaries or not replicas: continue
        primary=min(primaries,key=lambda x:(x["file"],x["location"]))
        for replica in replicas:
            overrides=[]
            for key in keys:
                before=primary["values"].get(key.casefold(),"<missing>"); after=replica["values"].get(key.casefold(),"<missing>")
                if before!=after or include:
                    overrides.append({"key":key,"primary_value":_redact(before,key),"replica_value":_redact(after,key),"overridden":before!=after})
            if overrides: comparisons.append({"region":region,"primary":{"identity":primary["identity"],"file":primary["file"],"location":primary["location"]},
                "replica":{"identity":replica["identity"],"file":replica["file"],"location":replica["location"]},"overrides":overrides})
    return {"available":True,"git_ref":git_ref,"files_scanned":len(loaded),"rds_records_scanned":len(records),
        "comparison_count":len(comparisons),"comparisons":comparisons,"keys_compared":keys,"errors":errors,
        "note":"Static comparison only; differences are reported as configured DR overrides, not judged for correctness."}


def db_entry_schema(args:dict[str,Any])->dict[str,Any]:
    requested=args.get("kind")
    if requested is not None and requested not in _KINDS: raise ValueError("unsupported database entry kind")
    paths=_files(None,"POSTGRES_COMMON_DB_REGISTRY_FILES")
    samples:dict[str,list[dict[str,Any]]]={}
    errors=[]
    for path in paths:
        try: data=_load(path)
        except Exception as exc:
            if len(errors)<50: errors.append({"file":str(path),"error_type":type(exc).__name__})
            continue
        for _,record in _walk_records(data):
            kind=_kind(record) or "unknown"
            if requested and kind!=requested: continue
            samples.setdefault(kind,[]).append(record)
    schemas={}
    for kind,records in sorted(samples.items()):
        fields=sorted({str(key) for record in records for key in record})
        properties={}
        for field in fields:
            values=[record[field] for record in records if field in record]
            types=set()
            for value in values:
                if value is None: types.add("null")
                elif isinstance(value,bool): types.add("boolean")
                elif isinstance(value,int): types.add("integer")
                elif isinstance(value,float): types.add("number")
                elif isinstance(value,dict): types.add("object")
                elif isinstance(value,list): types.add("array")
                else: types.add("string")
            properties[field]={"types":sorted(types),"required_in_all_samples":len(values)==len(records),
                               "sensitive":bool(_SECRET_KEY.search(field))}
        schemas[kind]={"record_count":len(records),"fields":properties}
    return {"requested_kind":requested,"supported_kinds":sorted(_KINDS),"schemas":schemas,
            "files_scanned":len(paths),"errors":errors,
            "basis":"Observed local registry entries; these fields may not cover every field accepted by the cloud provider."}
