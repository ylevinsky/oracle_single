from __future__ import annotations

import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any


_HOMES={
    "hermes":Path.home()/".hermes"/"skills",
    "cursor":Path.home()/".cursor"/"skills",
    "claude":Path.home()/".claude"/"skills",
    "vscode":Path.home()/".agents"/"skills",
    "codex":Path.home()/".codex"/"skills",
}


def _home_path(home:str)->Path:
    env_key="POSTGRES_COMMON_SKILL_HOME_"+re.sub(r"[^A-Za-z0-9]+","_",home).strip("_").upper()
    configured=os.environ.get(env_key)
    if configured:
        return Path(configured).expanduser().resolve()
    if home=="private-choice-6":
        raise ValueError(f"Set {env_key} to configure this skill home")
    return _HOMES[home].expanduser().resolve()


def _is_junction(path:Path)->bool:
    checker=getattr(path,"is_junction",None)
    try: return bool(checker and checker())
    except OSError: return False


def _remove_link(path:Path)->None:
    if _is_junction(path):
        os.rmdir(path)
    else:
        path.unlink()


def remove_skill_links(args:dict[str,Any])->dict[str,Any]:
    name=str(args["name"]).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",name) or name in {".",".."}:
        raise ValueError("name must be a simple skill directory name")
    homes=args["homes"]
    if not isinstance(homes,list) or not homes:
        raise ValueError("homes must contain at least one configured skill home")
    if len(set(homes))!=len(homes):
        raise ValueError("homes must not contain duplicates")

    actions=[]
    for home in homes:
        root=_home_path(home)
        path=root/name
        if path.parent!=root:
            raise ValueError("skill path escaped its configured home")
        if path.is_symlink() or _is_junction(path):
            actions.append({"home":home,"path":str(path),"action":"remove_link","status":"planned"})
        elif path.is_dir():
            if args.get("include_real_dirs",False):
                actions.append({"home":home,"path":str(path),"action":"remove_directory","status":"planned"})
            else:
                actions.append({"home":home,"path":str(path),"action":"skip_real_directory","status":"protected"})
        elif path.exists():
            actions.append({"home":home,"path":str(path),"action":"skip_non_directory","status":"protected"})
        else:
            actions.append({"home":home,"path":str(path),"action":"none","status":"missing"})

    if args.get("remove_canonical",False):
        canonical_root=os.environ.get("POSTGRES_COMMON_SKILL_STORE")
        if not canonical_root:
            raise ValueError("Set POSTGRES_COMMON_SKILL_STORE before requesting canonical skill removal")
        root=Path(canonical_root).expanduser().resolve()
        path=root/name
        if path.parent!=root:
            raise ValueError("canonical skill path escaped its configured store")
        if path.is_symlink() or _is_junction(path):
            actions.append({"home":"canonical","path":str(path),"action":"skip_link","status":"protected"})
        elif path.is_dir():
            actions.append({"home":"canonical","path":str(path),"action":"remove_canonical_directory","status":"planned"})
        elif path.exists():
            actions.append({"home":"canonical","path":str(path),"action":"skip_non_directory","status":"protected"})
        else:
            actions.append({"home":"canonical","path":str(path),"action":"none","status":"missing"})

    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    if dry_run or not confirm:
        return {"name":name,"dry_run":dry_run,"requires_confirm":not confirm,
                "changed":False,"actions":actions,
                "note":"Only selected links or explicitly enabled directories are eligible for removal."}

    changed=0
    for item in actions:
        if item["status"]!="planned": continue
        path=Path(item["path"])
        try:
            if item["action"]=="remove_link":
                if not (path.is_symlink() or _is_junction(path)):
                    item["status"]="skipped_changed"
                    continue
                _remove_link(path)
            elif item["action"] in {"remove_directory","remove_canonical_directory"}:
                if path.is_symlink() or _is_junction(path) or not path.is_dir():
                    item["status"]="skipped_changed"
                    continue
                shutil.rmtree(path)
            else:
                item["status"]="skipped_unknown_action"
                continue
            item["status"]="removed"
            changed+=1
        except OSError as exc:
            item["status"]="failed"
            item["error_type"]=type(exc).__name__
    return {"name":name,"dry_run":False,"requires_confirm":False,"changed":changed>0,
            "changed_count":changed,"actions":actions}


def _validate_skill_source(source:Path)->None:
    if source.is_symlink() or _is_junction(source) or not source.is_dir():
        raise ValueError("configured skill source must be a regular directory")
    if not (source/"SKILL.md").is_file():
        raise ValueError("source skill directory must contain SKILL.md")
    for current,dirs,files in os.walk(source,followlinks=False):
        base=Path(current)
        for entry in [*dirs,*files]:
            path=base/entry
            if path.is_symlink() or _is_junction(path):
                raise ValueError("source skill contains a symbolic link or junction")


def _configured_homes(create_home:bool)->list[str]:
    configured=os.environ.get("POSTGRES_COMMON_SKILL_HOMES")
    if configured is not None:
        homes=[item.strip() for item in configured.split(",") if item.strip()]
    elif create_home:
        raise ValueError("Set POSTGRES_COMMON_SKILL_HOMES before enabling create_home")
    else:
        homes=[name for name,root in _HOMES.items() if root.expanduser().is_dir()]
        private=os.environ.get("POSTGRES_COMMON_SKILL_HOME_PRIVATE_CHOICE_6")
        if private and Path(private).expanduser().is_dir(): homes.append("private-choice-6")
    allowed=set(_HOMES)|{"private-choice-6"}
    if not homes or any(home not in allowed for home in homes):
        raise ValueError("Configure POSTGRES_COMMON_SKILL_HOMES with known client names or install a client skills directory")
    if len(set(homes))!=len(homes): raise ValueError("configured skill homes must not contain duplicates")
    return homes


def _sync_copy(source:Path,destination:Path,replace_dir:bool,create_home:bool)->str:
    root=destination.parent
    if not root.exists():
        if not create_home: return "home_missing"
        root.mkdir(parents=True,exist_ok=True)
    if not root.is_dir(): return "home_not_directory"
    if destination.is_symlink() or _is_junction(destination): return "protected_link"
    exists=destination.exists()
    if exists and not destination.is_dir(): return "protected_non_directory"
    if exists and not replace_dir: return "skipped_exists"

    stage_root=Path(tempfile.mkdtemp(prefix=f".{destination.name}.stage-",dir=str(root)))
    stage=stage_root/destination.name
    backup=root/f".{destination.name}.backup-{uuid.uuid4().hex}"
    moved_old=False
    try:
        shutil.copytree(source,stage,symlinks=True)
        _validate_skill_source(stage)
        if exists:
            if destination.is_symlink() or _is_junction(destination) or not destination.is_dir():
                return "skipped_changed"
            destination.rename(backup)
            moved_old=True
        try:
            stage.rename(destination)
        except OSError:
            if moved_old and backup.exists():
                try: backup.rename(destination)
                except OSError: return "failed_restore_required"
            raise
        if moved_old:
            try: shutil.rmtree(backup)
            except OSError: return "synced_backup_cleanup_failed"
        return "synced_replaced" if moved_old else "synced"
    except OSError as exc:
        if moved_old and not destination.exists() and backup.exists():
            try: backup.rename(destination)
            except OSError: return "failed_restore_required"
        return "failed_"+type(exc).__name__
    finally:
        if stage_root.exists(): shutil.rmtree(stage_root,ignore_errors=True)


def sync_global_skill(args:dict[str,Any])->dict[str,Any]:
    name=str(args["name"]).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",name) or name in {".",".."}:
        raise ValueError("name must be a simple skill directory name")
    source_root=os.environ.get("POSTGRES_COMMON_SKILL_SOURCE") or os.environ.get("POSTGRES_COMMON_SKILL_STORE")
    if not source_root: raise ValueError("Set POSTGRES_COMMON_SKILL_SOURCE or POSTGRES_COMMON_SKILL_STORE")
    source=Path(source_root).expanduser().resolve()/name
    _validate_skill_source(source)
    create_home=bool(args.get("create_home",False))
    replace_dir=bool(args.get("replace_dir",False))
    skip_store=bool(args.get("skip_store",False))
    homes=_configured_homes(create_home)
    targets=[]
    for home in homes:
        root=_home_path(home)
        targets.append((home,root/name))
    store=os.environ.get("POSTGRES_COMMON_SKILL_STORE")
    if not skip_store:
        if not store: raise ValueError("Set POSTGRES_COMMON_SKILL_STORE or pass skip_store=true")
        store_path=Path(store).expanduser().resolve()/name
        if store_path!=source:
            targets.append(("canonical",store_path))

    plan=[]; seen=set()
    for home,destination in targets:
        identity=str(destination.absolute()).casefold() if os.name=="nt" else str(destination.absolute())
        if identity in seen: continue
        seen.add(identity)
        if destination==source:
            status="source"
        elif destination.is_symlink() or _is_junction(destination):
            status="protected_link"
        elif destination.exists() and not destination.is_dir():
            status="protected_non_directory"
        elif destination.is_dir() and not replace_dir:
            status="skipped_exists"
        elif not destination.parent.exists() and not create_home:
            status="home_missing"
        else:
            status="planned"
        plan.append({"home":home,"path":str(destination),"status":status,
                     "replace":bool(destination.is_dir() and replace_dir)})

    if args.get("dry_run",True):
        return {"name":name,"source":str(source),"dry_run":True,"synced":0,"targets":plan,
                "note":"Set dry_run=false to copy the validated source into planned destinations."}
    changed=0
    for item in plan:
        if item["status"]!="planned": continue
        item["status"]=_sync_copy(source,Path(item["path"]),replace_dir,create_home)
        if item["status"] in {"synced","synced_replaced","synced_backup_cleanup_failed"}: changed+=1
    return {"name":name,"source":str(source),"dry_run":False,"synced":changed,"targets":plan}


def sync_profile_skills(args:dict[str,Any])->dict[str,Any]:
    profile_root=Path(os.environ.get("POSTGRES_COMMON_HERMES_PROFILE_ROOT") or
                      (Path.home()/".hermes"/"profiles")).expanduser().resolve()
    store=os.environ.get("POSTGRES_COMMON_SKILL_STORE")
    if not store:
        raise ValueError("Set POSTGRES_COMMON_SKILL_STORE to the shared skill source")
    source_root=Path(store).expanduser().resolve()
    if source_root.is_symlink() or _is_junction(source_root) or not source_root.is_dir():
        raise ValueError("configured shared skill store must be an existing regular directory")
    if profile_root.is_symlink() or _is_junction(profile_root):
        raise ValueError("Hermes profile root must not be a symbolic link or junction")
    requested=args.get("profiles")
    if requested is not None and (not isinstance(requested,list) or any(not isinstance(p,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",p) or p in {".",".."} for p in requested)):
        raise ValueError("profiles must contain only simple profile directory names")
    if requested is not None and len(set(requested))!=len(requested):
        raise ValueError("profiles must not contain duplicates")
    if not profile_root.is_dir():
        return {"available":False,"profiles_scanned":0,"changed":0,
                "reason":"Hermes profile root is not configured or does not exist."}
    selected=requested if requested is not None else sorted(
        p.name for p in profile_root.iterdir() if not p.name.startswith(".") and p.is_dir() and not (p.is_symlink() or _is_junction(p)))
    backup_root=Path(str(args.get("backup_dir") or (profile_root/".skill-link-backups"))).expanduser()
    if not backup_root.is_absolute(): backup_root=profile_root/backup_root
    backup_root=backup_root.absolute()
    plan=[]
    for profile in selected:
        profile_dir=profile_root/profile
        if profile_dir.parent!=profile_root or profile_dir.is_symlink() or _is_junction(profile_dir) or not profile_dir.is_dir():
            plan.append({"profile":profile,"status":"profile_missing_or_protected"})
            continue
        skills_dir=profile_dir/"skills"
        if skills_dir.is_symlink() or _is_junction(skills_dir) or not skills_dir.is_dir():
            plan.append({"profile":profile,"status":"skills_directory_missing_or_protected"})
            continue
        for destination in sorted(skills_dir.iterdir(),key=lambda p:p.name.casefold()):
            name=destination.name
            source=source_root/name
            if source.is_symlink() or _is_junction(source) or not source.is_dir():
                plan.append({"profile":profile,"skill":name,"path":str(destination),"status":"shared_source_missing_or_protected"})
                continue
            if destination.is_symlink() or _is_junction(destination):
                status="already_linked" if destination.resolve(strict=False)==source.resolve() else "protected_link"
                plan.append({"profile":profile,"skill":name,"path":str(destination),"source":str(source),"status":status})
                continue
            if not destination.is_dir():
                plan.append({"profile":profile,"skill":name,"path":str(destination),"status":"protected_non_directory"})
                continue
            _validate_skill_source(source)
            try:
                backup_root.relative_to(destination)
                raise ValueError("backup_dir must not be inside a profile skill directory")
            except ValueError as exc:
                if str(exc).startswith("backup_dir"):
                    raise
            try:
                backup_root.relative_to(source_root)
                raise ValueError("backup_dir must not be inside the shared skill store")
            except ValueError as exc:
                if str(exc).startswith("backup_dir"):
                    raise
            backup=backup_root/profile/f"{name}-{uuid.uuid4().hex[:10]}"
            if backup.exists() or backup.is_symlink() or _is_junction(backup):
                raise FileExistsError("generated backup path already exists")
            plan.append({"profile":profile,"skill":name,"path":str(destination),"source":str(source),
                         "backup":str(backup),"status":"planned"})

    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    summary_only=bool(args.get("summary_only",False))
    if dry or not confirm:
        summary={"available":True,"profiles_scanned":len(selected),"planned":sum(p["status"]=="planned" for p in plan),
                 "already_linked":sum(p["status"]=="already_linked" for p in plan),
                 "protected":sum(p["status"] not in {"planned","already_linked"} for p in plan),
                 "changed":0,"dry_run":dry,"requires_confirm":not confirm}
        if not summary_only: summary["items"]=plan
        return summary

    changed=0; planned_count=sum(p["status"]=="planned" for p in plan)
    for item in plan:
        if item["status"]!="planned": continue
        destination=Path(item["path"]); source=Path(item["source"]); backup=Path(item["backup"])
        try:
            if destination.is_symlink() or _is_junction(destination) or not destination.is_dir():
                item["status"]="skipped_changed"; continue
            _validate_skill_source(source)
            backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copytree(destination,backup,symlinks=True)
            swap=destination.with_name(f".{destination.name}.skill-link-swap-{uuid.uuid4().hex[:10]}")
            try:
                destination.rename(swap)
                destination.symlink_to(source,target_is_directory=True)
            except OSError:
                if destination.is_symlink() or _is_junction(destination):
                    _remove_link(destination)
                if swap.exists() and not destination.exists(): swap.rename(destination)
                raise
            try:
                shutil.rmtree(swap)
                item["status"]="linked"
            except OSError as exc:
                item["status"]="linked_backup_cleanup_failed"
                item["error_type"]=type(exc).__name__
            changed+=1
        except OSError as exc:
            item["status"]="failed"
            item["error_type"]=type(exc).__name__
    result={"available":True,"profiles_scanned":len(selected),"planned":planned_count,
            "already_linked":sum(p["status"]=="already_linked" for p in plan),"changed":changed,"dry_run":False}
    if not summary_only: result["items"]=plan
    return result


def prune_legacy_agent_legacy_symlinks(args:dict[str,Any])->dict[str,Any]:
    dry_run=bool(args.get("dry_run",True))
    confirm=bool(args.get("confirm",False))
    try:
        homes=_configured_homes(False)
    except ValueError as exc:
        return {"available":False,"changed":False,"reason":str(exc)}
    candidates=[]
    for home in homes:
        root=_home_path(home)
        if root.is_symlink() or _is_junction(root) or not root.is_dir():
            continue
        try:
            entries=list(root.iterdir())
        except OSError:
            continue
        for path in entries:
            if not (path.is_symlink() or _is_junction(path)):
                continue
            try:
                target=path.resolve(strict=False)
                broken=not path.exists()
            except OSError:
                target=Path("")
                broken=True
            legacy=any(part.casefold() in {"legacy","deprecated"} for part in target.parts)
            if broken or legacy:
                candidates.append({"home":home,"path":str(path),"target":str(target),
                                  "reason":"broken_link" if broken else "legacy_target",
                                  "status":"planned"})
    result={"available":True,"dry_run":dry_run,"confirm_required":bool(candidates) and not confirm,
            "candidate_count":len(candidates),"actions":candidates,"changed":False}
    if dry_run or not confirm:
        return result
    removed=0
    for item in candidates:
        path=Path(item["path"])
        if not (path.is_symlink() or _is_junction(path)):
            item["status"]="skipped_changed"
            continue
        try:
            current_target=path.resolve(strict=False)
            currently_broken=not path.exists()
            currently_legacy=any(part.casefold() in {"legacy","deprecated"} for part in current_target.parts)
            if not (currently_broken or currently_legacy):
                item["status"]="skipped_changed"
                continue
            _remove_link(path)
            item["status"]="removed"
            removed+=1
        except OSError as exc:
            item["status"]="failed"
            item["error_type"]=type(exc).__name__
    return {**result,"dry_run":False,"confirm_required":False,
            "changed":removed>0,"removed_count":removed}
