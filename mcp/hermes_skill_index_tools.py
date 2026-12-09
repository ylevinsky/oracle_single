from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any


def _frontmatter(path: Path) -> tuple[str, str]:
    text=path.read_text(encoding="utf-8")
    if len(text.encode("utf-8"))>1024*1024:
        raise ValueError("A Hermes SKILL.md exceeds the 1 MiB limit")
    name=path.parent.name
    description=""
    lines=text.splitlines()
    if lines and lines[0].strip()=="---":
        for line in lines[1:200]:
            if line.strip()=="---": break
            match=re.match(r"^\s*(name|description)\s*:\s*(.*?)\s*$",line,re.I)
            if match:
                value=match.group(2).strip().strip("\"'")
                if match.group(1).casefold()=="name" and value: name=value
                if match.group(1).casefold()=="description": description=value
    return name[:200],description[:2000]


def repair_hermes_skill_index(args: dict[str,Any]) -> dict[str,Any]:
    skills_root=Path(os.environ.get("POSTGRES_COMMON_HERMES_SKILLS_DIR") or Path.home()/".hermes"/"skills").expanduser()
    index_path=Path(os.environ.get("POSTGRES_COMMON_HERMES_SKILL_INDEX") or skills_root/"index.json").expanduser()
    if skills_root.is_symlink() or getattr(skills_root,"is_junction",lambda:False)() or not skills_root.is_dir():
        return {"available":False,"changed":False,"reason":"Hermes skills root is not a regular directory"}
    if index_path.is_symlink() or getattr(index_path,"is_junction",lambda:False)():
        return {"available":False,"changed":False,"reason":"Hermes skill index must not be a symbolic link or junction"}
    entries=[]
    for child in sorted(skills_root.iterdir(),key=lambda item:item.name.casefold()):
        if child.name==index_path.name or child.name.startswith(".") or not child.is_dir(): continue
        if child.is_symlink() or getattr(child,"is_junction",lambda:False)(): continue
        skill_file=child/"SKILL.md"
        if skill_file.is_symlink() or not skill_file.is_file(): continue
        name,description=_frontmatter(skill_file)
        entries.append({"name":name,"description":description,"path":str(child.resolve())})
        if len(entries)>2000:
            return {"available":False,"changed":False,"reason":"Hermes skills root exceeds the 2000-skill limit"}
    expected={"version":1,"skills":entries}
    current=None
    if index_path.exists():
        if not index_path.is_file() or index_path.stat().st_size>4*1024*1024:
            return {"available":False,"changed":False,"reason":"Existing Hermes skill index is not a bounded regular file"}
        try: current=json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError,UnicodeError,json.JSONDecodeError): current=None
    changed=current!=expected
    preview={"available":True,"changed":False,"dry_run":bool(args.get("dry_run",True)),
             "index_path":str(index_path),"skill_count":len(entries),
             "index_present":index_path.is_file(),"repair_needed":changed}
    if not changed: return preview
    if bool(args.get("dry_run",True)) or not bool(args.get("confirm",False)):
        return {**preview,"confirm_required":not bool(args.get("confirm",False))}
    index_path.parent.mkdir(parents=True,exist_ok=True)
    encoded=(json.dumps(expected,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    fd,temporary=tempfile.mkstemp(prefix=".hermes-skill-index-",dir=str(index_path.parent))
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(encoded); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary,index_path)
    except BaseException:
        try: os.unlink(temporary)
        except OSError: pass
        raise
    return {**preview,"changed":True,"dry_run":False}
