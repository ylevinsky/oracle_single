from __future__ import annotations

import subprocess
import re
import os
import uuid
from pathlib import Path
from typing import Any


def _run_git(root: Path, *args: str, timeout: int = 20) -> bytes:
    try:
        result=subprocess.run(["git","-C",str(root),*args],shell=False,capture_output=True,
            timeout=timeout,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Git diff command could not be completed") from exc
    if result.returncode:
        raise ValueError("Git diff command failed; check the repository and revision arguments")
    return result.stdout


def _revision(value: str, root: Path) -> str:
    if not value or value.startswith("-") or any(char in value for char in "\0\r\n"):
        raise ValueError("revision must be a non-option Git commit reference")
    verified=_run_git(root,"rev-parse","--verify",f"{value}^{{commit}}",timeout=15)
    resolved=verified.decode("ascii",errors="replace").strip()
    if not resolved:
        raise ValueError("revision did not resolve to a commit")
    return resolved


def _range(value: str, root: Path) -> str:
    if "..." in value:
        parts=value.split("...")
        separator="..."
    else:
        parts=value.split("..")
        separator=".."
    if len(parts)!=2 or not all(parts):
        raise ValueError("range must contain exactly two commit references separated by .. or ...")
    left=_revision(parts[0],root); right=_revision(parts[1],root)
    return left+separator+right


def _git_result(root: Path, *args: str, timeout: int = 20, env: dict[str,str] | None = None) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git","-C",str(root),*args],shell=False,capture_output=True,
            timeout=timeout,check=False,env=env)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("Git operation could not be completed") from exc


def git_commit_and_push(args: dict[str,Any]) -> dict[str,Any]:
    requested=Path(str(args["cwd"])).expanduser()
    if not requested.is_absolute(): raise ValueError("cwd must be absolute")
    if not requested.is_dir(): raise ValueError("cwd must identify an existing directory")
    root=Path(_run_git(requested,"rev-parse","--show-toplevel").decode("utf-8",errors="replace").strip()).resolve()
    branch=_run_git(root,"branch","--show-current").decode("utf-8",errors="replace").strip()
    if not branch: raise ValueError("refusing to commit from a detached HEAD")
    message=args["message"]
    if not isinstance(message,str) or not message.strip() or "\0" in message:
        raise ValueError("message must be a non-empty commit message")
    paths=args.get("paths") or []
    if not isinstance(paths,list) or len(paths)>500 or any(not isinstance(item,str) or not item or Path(item).is_absolute() or Path(item).drive or ".." in Path(item).parts or any(c in item for c in "\0\r\n") for item in paths):
        raise ValueError("paths must be up to 500 safe repository-relative paths")
    staged_raw=_run_git(root,"diff","--cached","--name-only","-z")
    staged=[item.decode("utf-8",errors="replace") for item in staged_raw.split(b"\0") if item]
    if paths and staged:
        raise ValueError("unstage existing changes before selecting paths, to avoid committing unrelated staged files")
    if paths:
        candidates=paths
        for item in paths:
            target=root/item
            tracked=_git_result(root,"ls-files","--error-unmatch","--",item)
            if not target.exists() and tracked.returncode:
                raise ValueError("each selected path must exist or be tracked by Git")
    else:
        candidates=staged
    if not candidates:
        raise ValueError("no paths selected and no staged changes are available")

    push=bool(args.get("push",False))
    upstream=_git_result(root,"rev-parse","--abbrev-ref","--symbolic-full-name","@{upstream}")
    has_upstream=upstream.returncode==0
    remote=None
    if push and not has_upstream:
        if not args.get("set_upstream",True):
            raise ValueError("the branch has no upstream and set_upstream is false")
        remotes=[item for item in _run_git(root,"remote").decode("utf-8",errors="replace").splitlines() if item]
        remote="origin" if "origin" in remotes else remotes[0] if len(remotes)==1 else None
        if remote is None:
            raise ValueError("no unique push remote is available for setting the upstream")

    dry=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry or not confirm:
        return {"repository":str(root),"branch":branch,"paths":candidates,"path_count":len(candidates),
                "commit_created":False,"push_requested":push,"has_upstream":has_upstream,
                "remote_for_new_upstream":remote,"dry_run":dry,"requires_confirm":not confirm}

    if paths:
        staged_result=_git_result(root,"add","--",*paths,timeout=60)
        if staged_result.returncode:
            raise ValueError("Git could not stage the selected paths")
        staged_raw=_run_git(root,"diff","--cached","--name-only","-z")
        staged=[item.decode("utf-8",errors="replace") for item in staged_raw.split(b"\0") if item]
    if not staged:
        raise ValueError("there are no staged changes to commit")
    commit_result=_git_result(root,"commit","-m",message,timeout=120)
    if commit_result.returncode:
        raise RuntimeError("Git commit failed; staged changes were left in the index")
    commit=_run_git(root,"rev-parse","--short","HEAD").decode("ascii",errors="replace").strip()
    result={"repository":str(root),"branch":branch,"commit":commit,"paths":staged,
            "path_count":len(staged),"commit_created":True,"push_requested":push,"push_succeeded":None,
            "dry_run":False}
    if push:
        env=os.environ.copy(); env["GIT_TERMINAL_PROMPT"]="0"; env["GCM_INTERACTIVE"]="Never"
        push_args=["push"]
        if remote:
            push_args.extend(["--set-upstream",remote,branch])
        pushed=_git_result(root,*push_args,timeout=180,env=env)
        result["push_succeeded"]=pushed.returncode==0
        if pushed.returncode:
            result["push_error"]="Git push failed; the local commit remains created."
    return result


def git_review_diff(args: dict[str,Any]) -> dict[str,Any]:
    requested=Path(str(args.get("repo") or Path.cwd())).expanduser()
    if not requested.is_absolute(): requested=(Path.cwd()/requested)
    if not requested.is_dir(): raise ValueError("repo must identify an existing directory")
    try:
        root=Path(_run_git(requested,"rev-parse","--show-toplevel").decode("utf-8",errors="replace").strip()).resolve()
    except ValueError as exc:
        raise ValueError("repo must be inside a Git working tree") from exc
    if args.get("commit") and args.get("range"):
        raise ValueError("provide commit or range, not both")
    commit=str(args["commit"]) if args.get("commit") is not None else None
    revision_range=str(args["range"]) if args.get("range") is not None else None
    if commit is not None:
        commit=_revision(commit,root)
        file_command=["diff-tree","--root","--no-commit-id","--name-only","-r","-z",commit]
        diff_command=["show","--format=","--no-ext-diff","--no-textconv","--no-renames"]
        source={"kind":"commit","commit":commit}
    elif revision_range is not None:
        revision_range=_range(revision_range,root)
        file_command=["diff","--no-ext-diff","--no-textconv","--no-renames","--name-only","-z",revision_range]
        diff_command=["diff","--no-ext-diff","--no-textconv","--no-renames"]
        source={"kind":"range","range":revision_range}
    else:
        _revision("HEAD",root)
        file_command=["diff","--no-ext-diff","--no-textconv","--no-renames","--name-only","-z","HEAD"]
        diff_command=["diff","--no-ext-diff","--no-textconv","--no-renames"]
        source={"kind":"working_tree","base":"HEAD"}
    paths=args.get("paths") or []
    if not isinstance(paths,list) or len(paths)>500 or any(not isinstance(item,str) or not item or Path(item).is_absolute() or Path(item).drive or ".." in Path(item).parts or any(c in item for c in "\0\r\n") for item in paths):
        raise ValueError("paths must be up to 500 safe repository-relative paths")
    if paths:
        file_command.extend(["--",*paths])
    file_values=_run_git(root,*file_command,timeout=30).split(b"\0")
    files=[item.decode("utf-8",errors="replace") for item in file_values if item]
    max_files=max(1,min(int(args.get("max_files",50)),200))
    selected=files[:max_files]
    files_truncated=len(files)>len(selected)
    if selected:
        if args.get("stat_only",False):
            command=diff_command+["--stat"]
        else:
            context=max(0,min(int(args.get("context_lines",3)),20))
            command=diff_command+[f"--unified={context}"]
        if commit is not None:
            command.append(commit)
        elif revision_range is not None:
            command.append(revision_range)
        else:
            command.append("HEAD")
        command.extend(["--",*selected])
        output=_run_git(root,*command,timeout=45)
    else:
        output=b""
    max_bytes=max(1024,min(int(args.get("max_bytes",200000)),1_000_000))
    truncated=len(output)>max_bytes
    displayed=output[:max_bytes].decode("utf-8",errors="replace")
    displayed=re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
                     "[REDACTED PRIVATE KEY]",displayed)
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error
    displayed=_redact(_sanitize_error(displayed))
    return {"repository":str(root),"source":source,"files":selected,"file_count":len(files),
            "files_truncated":files_truncated,"stat_only":bool(args.get("stat_only",False)),
            "diff":displayed,"bytes_returned":len(output[:max_bytes]),"output_truncated":truncated}


def git_linearize_branch_onto_base(args: dict[str,Any]) -> dict[str,Any]:
    requested=Path(str(args["cwd"])).expanduser()
    if not requested.is_absolute() or not requested.is_dir():
        raise ValueError("cwd must be an absolute path to an existing directory")
    root=Path(_run_git(requested,"rev-parse","--show-toplevel").decode("utf-8",errors="replace").strip()).resolve()
    current=_run_git(root,"branch","--show-current").decode("utf-8",errors="replace").strip()
    if not current:
        raise ValueError("refusing to linearize from a detached HEAD")
    branch=str(args.get("branch") or current).strip()
    if branch.startswith("-") or any(char in branch for char in "\0\r\n"):
        raise ValueError("branch must be a valid local branch name")
    checked=_git_result(root,"check-ref-format","--branch",branch)
    if checked.returncode:
        raise ValueError("branch must be a valid local branch name")
    if branch!=current:
        raise ValueError("branch must be the currently checked out branch")
    base_text=str(args.get("base_ref") or "").strip()
    if not base_text:
        raise ValueError("base_ref is required to identify the history boundary")
    base=_revision(base_text,root)
    head=_revision("HEAD",root)
    status=_run_git(root,"status","--porcelain","-z","--untracked-files=all",timeout=30)
    if status:
        raise ValueError("refusing to rewrite a branch with staged, unstaged, or untracked changes")
    ancestry=_git_result(root,"merge-base","--is-ancestor",base,head)
    if ancestry.returncode==1:
        raise ValueError("base_ref must be an ancestor of the branch head")
    if ancestry.returncode:
        raise ValueError("Git could not verify the base_ref ancestry")
    count_text=_run_git(root,"rev-list","--count",f"{base}..{head}").decode("ascii",errors="replace").strip()
    commit_count=int(count_text or "0")
    if commit_count==0:
        return {"repository":str(root),"branch":branch,"base":base,"original_head":head,
                "commit_count":0,"changed":False,"reason":"branch already points at base_ref"}
    files=[item.decode("utf-8",errors="replace") for item in _run_git(root,"diff","--name-only","-z",base,head).split(b"\0") if item]
    message=args["message"]
    if not isinstance(message,str) or not message.strip() or len(message)>20000 or "\0" in message:
        raise ValueError("message must contain 1 to 20000 characters and no NUL bytes")
    dry_run=bool(args.get("dry_run",True)); confirm=bool(args.get("confirm",False))
    if dry_run or not confirm:
        return {"repository":str(root),"branch":branch,"base":base,"original_head":head,
                "commit_count":commit_count,"files":files,"file_count":len(files),"changed":False,
                "dry_run":dry_run,"confirm_required":not confirm,
                "note":"Applying will replace the branch history with one commit and retain the old head under a backup ref."}

    backup=f"refs/codex/backups/linearize/{branch}/{head[:12]}-{uuid.uuid4().hex[:12]}"
    saved=_git_result(root,"update-ref",backup,head,timeout=20)
    if saved.returncode:
        raise ValueError("could not create the recovery ref; branch history was not changed")
    reset=_git_result(root,"reset","--soft",base,timeout=60)
    if reset.returncode:
        return {"repository":str(root),"branch":branch,"changed":False,"backup_ref":backup,
                "reason":"Git could not move the branch to base_ref; the recovery ref was retained"}
    committed=_git_result(root,"commit","-m",message,timeout=120)
    if committed.returncode:
        restored=_git_result(root,"reset","--soft",head,timeout=60)
        return {"repository":str(root),"branch":branch,"changed":False,"backup_ref":backup,
                "rollback_succeeded":restored.returncode==0,
                "reason":"Commit failed; the original head is retained under the recovery ref"}
    new_head=_run_git(root,"rev-parse","HEAD").decode("ascii",errors="replace").strip()
    old_tree=_run_git(root,"rev-parse",f"{head}^{{tree}}").decode("ascii",errors="replace").strip()
    new_tree=_run_git(root,"rev-parse",f"{new_head}^{{tree}}").decode("ascii",errors="replace").strip()
    if old_tree!=new_tree:
        restored=_git_result(root,"reset","--soft",head,timeout=60)
        return {"repository":str(root),"branch":branch,"changed":False,"backup_ref":backup,
                "rollback_succeeded":restored.returncode==0,
                "reason":"The new commit tree differed from the original; the recovery ref was retained"}
    return {"repository":str(root),"branch":branch,"base":base,"original_head":head,
            "commit":new_head,"commit_count_replaced":commit_count,"files":files,
            "file_count":len(files),"backup_ref":backup,"changed":True,"dry_run":False}
