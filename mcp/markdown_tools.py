from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any


_MAX_MARKDOWN_BYTES=4*1024*1024
_ARCHIVE_HEADINGS={"notes","findings","conclusions","lessons learned","historical notes","historical findings","decision history"}
_HEADING=re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE=re.compile(r"^\s*(`{3,}|~{3,})")


def _headings(lines:list[str])->list[tuple[int,int,str]]:
    found=[]; fence_char=None; fence_size=0
    for index,line in enumerate(lines):
        marker=_FENCE.match(line)
        if marker:
            token=marker.group(1)
            if fence_char is None:
                fence_char=token[0]; fence_size=len(token)
            elif token[0]==fence_char and len(token)>=fence_size:
                fence_char=None; fence_size=0
            continue
        if fence_char is not None: continue
        match=_HEADING.match(line.rstrip("\r\n"))
        if match: found.append((index,len(match.group(1)),match.group(2).strip()))
    return found


def prune_claude_md(args:dict[str,Any])->dict[str,Any]:
    raw_path=Path(str(args.get("path") or (Path.cwd()/"CLAUDE.md"))).expanduser()
    if not raw_path.is_absolute(): raw_path=Path.cwd()/raw_path
    if raw_path.is_symlink() or getattr(raw_path,"is_junction",lambda:False)():
        raise ValueError("instruction file must not be a symbolic link or junction")
    if not raw_path.is_file() or raw_path.suffix.casefold()!=".md":
        raise ValueError("path must identify an existing Markdown instruction file")
    if raw_path.stat().st_size>_MAX_MARKDOWN_BYTES: raise ValueError("instruction file exceeds the 4 MiB limit")
    raw=raw_path.read_bytes(); bom=b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    try: text=raw[len(bom):].decode("utf-8")
    except UnicodeDecodeError as exc: raise ValueError("instruction file must be UTF-8 text") from exc
    newline="\r\n" if "\r\n" in text else "\n"
    lines=text.splitlines(keepends=True)
    headings=_headings(lines)
    min_words=max(50,min(int(args.get("min_words",300)),10000))
    candidates=[]
    covered_until=-1
    for index,(start,level,title) in enumerate(headings):
        if start<covered_until: continue
        normalized=re.sub(r"[^a-z0-9 ]+"," ",title.casefold()).strip()
        if normalized not in _ARCHIVE_HEADINGS: continue
        end=len(lines)
        for next_start,next_level,_ in headings[index+1:]:
            if next_level<=level:
                end=next_start; break
        section="".join(lines[start:end])
        words=len(re.findall(r"\b[\w'-]+\b",section))
        if words<min_words: continue
        digest=hashlib.sha256(section.encode("utf-8")).hexdigest()[:10]
        slug=re.sub(r"[^a-z0-9]+","-",normalized).strip("-") or "notes"
        notes_base=Path(str(args.get("notes_dir") or (raw_path.parent/"notes"))).expanduser()
        if not notes_base.is_absolute(): notes_base=raw_path.parent/notes_base
        note_path=notes_base/f"{slug}-{digest}.md"
        try: link=Path(os.path.relpath(note_path,raw_path.parent)).as_posix()
        except ValueError: link=str(note_path).replace("\\","/")
        heading_line=lines[start].rstrip("\r\n")
        replacement=[heading_line+newline+newline,
                     f"Moved to the detailed note: [Read archived {normalized}](<{link}>).{newline}{newline}"]
        candidates.append({"start":start,"end":end,"section":section,"words":words,
                           "note_path":note_path,"replacement":replacement})
        covered_until=end
    if not candidates:
        return {"path":str(raw_path.resolve()),"pruned":0,"changed":False,
                "reason":"no long sections with recognized archival headings were found"}
    new_lines=[]; cursor=0
    for item in candidates:
        new_lines.extend(lines[cursor:item["start"]]); new_lines.extend(item["replacement"]); cursor=item["end"]
    new_lines.extend(lines[cursor:])
    new_raw=bom+"".join(new_lines).encode("utf-8")
    plan=[{"heading":lines[item["start"]].strip(),"word_count":item["words"],"note_path":str(item["note_path"])} for item in candidates]
    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry or not confirm:
        return {"path":str(raw_path.resolve()),"pruned":0,"changed":False,"dry_run":dry,
                "requires_confirm":not confirm,"plan":plan}

    notes_dirs={item["note_path"].parent for item in candidates}
    for directory in notes_dirs:
        if directory.exists() and (directory.is_symlink() or getattr(directory,"is_junction",lambda:False)() or not directory.is_dir()):
            raise ValueError("notes_dir must be a regular directory")
    for directory in notes_dirs: directory.mkdir(parents=True,exist_ok=True)
    created=[]
    try:
        for item in candidates:
            note_path=item["note_path"]
            note_text=item["section"]
            if note_path.exists():
                if note_path.is_symlink() or getattr(note_path,"is_junction",lambda:False)() or note_path.read_bytes().decode("utf-8")!=note_text:
                    raise FileExistsError("an archive note path already exists with different content")
                continue
            with note_path.open("x",encoding="utf-8",newline="") as handle:
                handle.write(note_text); handle.flush(); os.fsync(handle.fileno())
            created.append(note_path)
        with tempfile.NamedTemporaryFile(dir=raw_path.parent,prefix=raw_path.name+".",suffix=".tmp",delete=False) as handle:
            temp=Path(handle.name); handle.write(new_raw); handle.flush(); os.fsync(handle.fileno())
        try:
            shutil.copystat(raw_path,temp)
            os.replace(temp,raw_path)
        finally:
            temp.unlink(missing_ok=True)
    except BaseException:
        for note_path in created: note_path.unlink(missing_ok=True)
        raise
    return {"path":str(raw_path.resolve()),"pruned":len(candidates),"changed":True,"dry_run":False,
            "notes_created":len(created),"plan":plan}
