from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen


_API = "https://www.googleapis.com/drive/v3"
_FOLDER = "application/vnd.google-apps.folder"
_NATIVE = "application/vnd.google-apps."


def _token() -> str:
    return next((os.environ[name].strip() for name in
                 ("GOOGLE_OAUTH_ACCESS_TOKEN", "GOOGLE_ACCESS_TOKEN")
                 if os.environ.get(name, "").strip()), "")


def _request(token: str, path: str, params: dict[str, Any] | None = None,
             limit: int = 2 * 1024 * 1024) -> tuple[bytes | None, str | None, int | None]:
    url = _API + path + (("?" + urlencode(params)) if params else "")
    request = Request(url, headers={"Authorization": f"Bearer {token}",
                                    "Accept": "application/json, application/octet-stream",
                                    "User-Agent": "postgres-common-mcp/1"})
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read(limit + 1)
            content_type = response.headers.get("Content-Type")
    except HTTPError as exc:
        return None, "Google Drive rejected the request", exc.code
    except (URLError, TimeoutError, OSError) as exc:
        return None, f"Google Drive request failed ({type(exc).__name__})", None
    if len(raw) > limit:
        return None, f"Google Drive response exceeded {limit} bytes", None
    return raw, content_type, None


def _json(token: str, path: str, params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str | None, int | None]:
    raw, content_type, status = _request(token, path, params)
    if raw is None:
        return None, str(content_type), status
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None, "Google Drive returned invalid JSON", None
    if not isinstance(result, dict):
        return None, "Google Drive returned an unexpected response", None
    return result, None, None


def _write_json(token: str, method: str, path: str, payload: dict[str, Any],
                params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str | None, int | None]:
    url = _API + path + (("?" + urlencode(params)) if params else "")
    request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                      headers={"Authorization": f"Bearer {token}",
                               "Accept": "application/json", "Content-Type": "application/json",
                               "User-Agent": "postgres-common-mcp/1"}, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
    except HTTPError as exc:
        return None, "Google Drive rejected the request", exc.code
    except (URLError, TimeoutError, OSError) as exc:
        return None, f"Google Drive request failed ({type(exc).__name__})", None
    if len(raw) > 2 * 1024 * 1024:
        return None, "Google Drive response exceeded 2 MiB", None
    if not raw:
        return {}, None, None
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None, "Google Drive returned invalid JSON", None
    return (result, None, None) if isinstance(result, dict) else (None, "Google Drive returned an unexpected response", None)


def _escaped_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _list_children(token: str, parent: str, name: str, folder_only: bool) -> tuple[list[dict[str, Any]] | None, str | None]:
    q = f"'{_escaped_query(parent)}' in parents and name = '{_escaped_query(name)}' and trashed = false"
    if folder_only:
        q += f" and mimeType = '{_FOLDER}'"
    result, error, _ = _json(token, "/files", {
        "q": q, "pageSize": 100,
        "fields": "files(id,name,mimeType,parents,webViewLink,modifiedTime,size),nextPageToken",
        "orderBy": "name",
    })
    if error:
        return None, error
    files = result.get("files") if isinstance(result, dict) else None
    return ([item for item in files if isinstance(item, dict)] if isinstance(files, list) else []), None


def google_drive_find(args: dict[str, Any]) -> dict[str, Any]:
    path = args.get("path")
    if not isinstance(path, str) or not path.strip() or len(path) > 2000:
        raise ValueError("path must be a non-empty Google Drive path")
    parts = [part for part in path.strip().replace("\\", "/").split("/") if part and part != "."]
    if not parts or any(part == ".." or len(part) > 255 for part in parts):
        raise ValueError("path must contain safe path segments")
    parent = args.get("folder_id") or "root"
    if not isinstance(parent, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", parent):
        raise ValueError("folder_id must be a Google Drive folder ID")
    token = _token()
    if not token:
        return {"available": False, "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to search Google Drive"}
    found: list[dict[str, Any]] = []
    for index, part in enumerate(parts):
        children, error = _list_children(token, parent, part, folder_only=index < len(parts) - 1)
        if error:
            return {"available": False, "path": path, "reason": error}
        if not children:
            return {"available": True, "found": False, "path": path,
                    "parent_id": parent, "missing_segment": part}
        if len(children) > 1 and index < len(parts) - 1:
            return {"available": True, "found": False, "ambiguous": True,
                    "path": path, "segment": part,
                    "matches": [{"id": row.get("id"), "name": row.get("name")} for row in children[:20]]}
        found = children
        if index < len(parts) - 1:
            parent = str(children[0].get("id") or "")
    return {"available": True, "found": bool(found), "path": path,
            "matches": found[:100], "match_count": len(found)}


def google_drive_download(args: dict[str, Any]) -> dict[str, Any]:
    file_id = args.get("file_id")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("file_id must be a Google Drive file ID")
    dest = Path(str(args.get("dest_dir") or Path.cwd())).expanduser()
    if dest.is_symlink():
        raise ValueError("dest_dir cannot be a symbolic link")
    token = _token()
    if not token:
        return {"available": False, "file_id": file_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to download Google Drive files"}
    metadata, error, status = _json(token, "/files/" + quote(file_id, safe=""),
                                    {"fields": "id,name,mimeType,size,webViewLink"})
    if error:
        return {"available": False, "file_id": file_id, "status_code": status, "reason": error}
    name = str(metadata.get("name") or file_id)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:200] or file_id
    mime = str(metadata.get("mimeType") or "application/octet-stream")
    if mime.startswith(_NATIVE):
        params = {"mimeType": "application/pdf"}
        endpoint = "/files/" + quote(file_id, safe="") + "/export"
        if not name.casefold().endswith(".pdf"):
            name += ".pdf"
    else:
        params = {"alt": "media"}
    raw, error, status = _request(token, endpoint if mime.startswith(_NATIVE) else "/files/" + quote(file_id, safe=""),
                                  params, limit=25 * 1024 * 1024)
    if raw is None:
        return {"available": False, "file_id": file_id, "status_code": status, "reason": error}
    try:
        dest.mkdir(parents=True, exist_ok=True)
        if not dest.is_dir() or dest.is_symlink():
            raise ValueError("dest_dir must resolve to a regular directory")
        target = dest.resolve() / name
        with target.open("xb") as output:
            output.write(raw)
    except FileExistsError:
        return {"available": False, "file_id": file_id,
                "reason": "A file with the selected name already exists; no file was overwritten"}
    except (OSError, ValueError) as exc:
        return {"available": False, "file_id": file_id,
                "reason": f"Download destination could not be written ({type(exc).__name__})"}
    return {"available": True, "file_id": file_id, "path": str(target),
            "size_bytes": len(raw), "mime_type": "application/pdf" if mime.startswith(_NATIVE) else mime,
            "web_view_link": metadata.get("webViewLink")}


def google_drive_comments_list(args: dict[str, Any]) -> dict[str, Any]:
    file_id = args.get("file_id")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("file_id must be a Google Drive file ID")
    page_size = args.get("page_size", 100)
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 100:
        raise ValueError("page_size must be an integer from 1 through 100")
    page_token = args.get("page_token")
    if page_token is not None and (not isinstance(page_token, str) or len(page_token) > 2048):
        raise ValueError("page_token must be a string no longer than 2048 characters")
    start_modified = args.get("start_modified_time")
    if start_modified is not None:
        if not isinstance(start_modified, str) or len(start_modified) > 64:
            raise ValueError("start_modified_time must be an RFC 3339 timestamp")
        from datetime import datetime
        try:
            datetime.fromisoformat(start_modified.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("start_modified_time must be an RFC 3339 timestamp") from None
    token = _token()
    if not token:
        return {"available": False, "file_id": file_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to read Google Drive comments"}
    params: dict[str, Any] = {
        "pageSize": page_size,
        "includeDeleted": bool(args.get("include_deleted", False)),
        "fields": "comments(id,content,author(displayName,emailAddress,photoLink),createdTime,modifiedTime,deleted,resolved,quotedFileContent),nextPageToken",
    }
    if page_token:
        params["pageToken"] = page_token
    if start_modified:
        params["startModifiedTime"] = start_modified
    result, error, status = _json(token, "/files/" + quote(file_id, safe="") + "/comments", params)
    if error:
        return {"available": False, "file_id": file_id,
                "status_code": status, "reason": error}
    comments = result.get("comments")
    if not isinstance(comments, list):
        comments = []
    normalized = []
    for item in comments[:page_size]:
        if not isinstance(item, dict):
            continue
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        normalized.append({"id": item.get("id"), "content": str(item.get("content") or "")[:5000],
                           "author": {key: author.get(key) for key in ("displayName", "emailAddress")
                                      if isinstance(author.get(key), str)},
                           "created_time": item.get("createdTime"),
                           "modified_time": item.get("modifiedTime"),
                           "deleted": bool(item.get("deleted", False)),
                           "resolved": bool(item.get("resolved", False)),
                           "quoted_file_content": str((item.get("quotedFileContent") or {}).get("value") or "")[:2000]
                           if isinstance(item.get("quotedFileContent"), dict) else ""})
    return {"available": True, "file_id": file_id, "comments": normalized,
            "next_page_token": result.get("nextPageToken"),
            "returned": len(normalized)}


def google_drive_delete(args: dict[str, Any]) -> dict[str, Any]:
    file_id = args.get("file_id")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("file_id must be a Google Drive file ID")
    if args.get("action") != "trash":
        raise ValueError("action must be trash")
    if not args.get("confirm", False):
        return {"available": True, "file_id": file_id, "trashed": False,
                "confirm_required": True, "message": "Set confirm=true to move the file to Drive trash."}
    token = _token()
    if not token:
        return {"available": False, "file_id": file_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to update Google Drive"}
    result, error, status = _write_json(token, "PATCH", "/files/" + quote(file_id, safe=""),
                                        {"trashed": True}, {"fields": "id,name,trashed"})
    if error:
        return {"available": False, "file_id": file_id, "status_code": status, "reason": error}
    return {"available": True, "file_id": file_id, "name": result.get("name"),
            "trashed": bool(result.get("trashed"))}


def google_drive_share(args: dict[str, Any]) -> dict[str, Any]:
    file_id = args.get("file_id")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("file_id must be a Google Drive file ID")
    permission_type = str(args.get("type") or "anyone").casefold()
    role = str(args.get("role") or "reader").casefold()
    if permission_type not in {"anyone", "user"} or role not in {"reader", "commenter", "writer"}:
        raise ValueError("type must be anyone or user; role must be reader, commenter, or writer")
    payload: dict[str, Any] = {"type": permission_type, "role": role}
    if permission_type == "user":
        email = args.get("email")
        if not isinstance(email, str) or not re.fullmatch(r"[^\s@<>]{1,128}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,63}", email):
            raise ValueError("email is required for user permissions")
        payload["emailAddress"] = email
    token = _token()
    if not token:
        return {"available": False, "file_id": file_id,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to update Google Drive permissions"}
    result, error, status = _write_json(token, "POST", "/files/" + quote(file_id, safe="") + "/permissions",
                                        payload, {"fields": "id,type,role,emailAddress,allowFileDiscovery"})
    if error:
        return {"available": False, "file_id": file_id, "status_code": status, "reason": error}
    return {"available": True, "file_id": file_id,
            "permission": {key: result.get(key) for key in
                           ("id", "type", "role", "emailAddress", "allowFileDiscovery") if key in result}}


def google_drive_upload(args: dict[str, Any]) -> dict[str, Any]:
    local_path = args.get("local_path")
    if not isinstance(local_path, str) or not local_path.strip():
        raise ValueError("local_path must identify a regular local file")
    source = Path(local_path).expanduser()
    if source.is_symlink() or not source.is_file():
        return {"available": False, "reason": "local_path must be a regular non-symlink file"}
    if source.stat().st_size > 25 * 1024 * 1024:
        return {"available": False, "reason": "Upload is limited to 25 MiB"}
    file_id = args.get("file_id")
    if file_id is not None and (not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id)):
        raise ValueError("file_id must be a Google Drive file ID")
    folder_id = args.get("folder_id")
    if folder_id is not None and (not isinstance(folder_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", folder_id)):
        raise ValueError("folder_id must be a Google Drive folder ID")
    name = str(args.get("name") or source.name).strip()
    if not name or len(name) > 255 or any(ch in name for ch in ("/", "\\", "\x00")):
        raise ValueError("name must be a safe file name of at most 255 characters")
    mime_type = str(args.get("mime_type") or mimetypes.guess_type(name)[0] or "application/octet-stream")
    if len(mime_type) > 255 or not re.fullmatch(r"[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+", mime_type):
        raise ValueError("mime_type must be a valid media type")
    if not args.get("confirm", False):
        return {"available": True, "uploaded": False, "confirm_required": True,
                "file_id": file_id, "name": name, "size_bytes": source.stat().st_size,
                "message": "Set confirm=true to upload the selected local file."}
    token = _token()
    if not token:
        return {"available": False, "uploaded": False,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to upload to Google Drive"}
    metadata: dict[str, Any] = {"name": name}
    if folder_id and file_id is None:
        metadata["parents"] = [folder_id]
    boundary = "mcp_" + secrets.token_hex(16)
    try:
        content = source.read_bytes()
    except OSError as exc:
        return {"available": False, "reason": f"Local file could not be read ({type(exc).__name__})"}
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + json.dumps(metadata, ensure_ascii=False).encode("utf-8")
            + f"\r\n--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n".encode()
            + content + f"\r\n--{boundary}--".encode())
    upload_path = ("/files/" + quote(file_id, safe="") if file_id else "/files")
    url = "https://www.googleapis.com/upload/drive/v3" + upload_path + "?" + urlencode(
        {"uploadType": "multipart", "fields": "id,name,mimeType,webViewLink"})
    request = Request(url, data=body,
                      headers={"Authorization": f"Bearer {token}",
                               "Content-Type": f"multipart/related; boundary={boundary}",
                               "Accept": "application/json"},
                      method="PATCH" if file_id else "POST")
    try:
        with urlopen(request, timeout=90) as response:
            raw = response.read(1024 * 1024 + 1)
    except HTTPError as exc:
        return {"available": False, "uploaded": False, "status_code": exc.code,
                "reason": "Google Drive rejected the upload"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"available": False, "uploaded": False,
                "reason": f"Google Drive upload failed ({type(exc).__name__})"}
    if len(raw) > 1024 * 1024:
        return {"available": False, "uploaded": True,
                "reason": "Upload completed but metadata response exceeded 1 MiB"}
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"available": False, "uploaded": True,
                "reason": "Upload completed but Google Drive returned invalid metadata"}
    if not isinstance(result, dict):
        return {"available": False, "uploaded": True,
                "reason": "Upload completed but Google Drive returned unexpected metadata"}
    return {"available": True, "uploaded": True, "file_id": result.get("id"),
            "name": result.get("name"), "mime_type": result.get("mimeType"),
            "web_view_link": result.get("webViewLink"), "size_bytes": len(content)}


def google_drive_comment_write(args: dict[str, Any]) -> dict[str, Any]:
    file_id = args.get("file_id")
    action = str(args.get("action") or "").casefold()
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("file_id must be a Google Drive file ID")
    if action not in {"create", "reply", "resolve", "reopen", "update_comment", "update_reply"}:
        raise ValueError("unsupported Google Drive comment action")
    comment_id = args.get("comment_id")
    reply_id = args.get("reply_id")
    if action != "create" and (not isinstance(comment_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", comment_id)):
        raise ValueError("comment_id is required for this action")
    if action == "update_reply" and (not isinstance(reply_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", reply_id)):
        raise ValueError("reply_id is required for update_reply")
    content = args.get("content")
    if action in {"create", "reply", "update_comment", "update_reply"}:
        if not isinstance(content, str) or not content.strip() or len(content) > 20000:
            raise ValueError("content must contain 1 to 20000 characters for this action")
    anchor = args.get("anchor")
    if anchor is not None and (not isinstance(anchor, str) or len(anchor) > 10000):
        raise ValueError("anchor must be a string no longer than 10000 characters")
    if not args.get("confirm", False):
        return {"available": True, "changed": False, "action": action,
                "file_id": file_id, "comment_id": comment_id, "reply_id": reply_id,
                "confirm_required": True,
                "preview": {"content_length": len(content) if isinstance(content, str) else 0,
                            "anchored": bool(anchor)},
                "message": "Set confirm=true to write the Google Drive comment."}
    token = _token()
    if not token:
        return {"available": False, "changed": False, "action": action,
                "reason": "Set GOOGLE_OAUTH_ACCESS_TOKEN to write Google Drive comments"}
    if action == "create":
        endpoint = "/files/" + quote(file_id, safe="") + "/comments"
        method = "POST"
        payload = {"content": content}
        if anchor:
            payload["anchor"] = anchor
    elif action == "reply":
        endpoint = "/files/" + quote(file_id, safe="") + "/comments/" + quote(comment_id, safe="") + "/replies"
        method = "POST"
        payload = {"content": content}
    elif action in {"resolve", "reopen"}:
        endpoint = "/files/" + quote(file_id, safe="") + "/comments/" + quote(comment_id, safe="")
        method = "PATCH"
        payload = {"resolved": action == "resolve"}
    elif action == "update_comment":
        endpoint = "/files/" + quote(file_id, safe="") + "/comments/" + quote(comment_id, safe="")
        method = "PATCH"
        payload = {"content": content}
    else:
        endpoint = ("/files/" + quote(file_id, safe="") + "/comments/" + quote(comment_id, safe="")
                    + "/replies/" + quote(reply_id, safe=""))
        method = "PATCH"
        payload = {"content": content}
    result, error, status = _write_json(token, method, endpoint, payload,
                                        {"fields": "id,content,resolved,createdTime,modifiedTime"})
    if error:
        return {"available": False, "changed": False, "action": action,
                "file_id": file_id, "status_code": status, "reason": error}
    return {"available": True, "changed": True, "action": action,
            "file_id": file_id, "comment": {key: result.get(key) for key in
                                             ("id", "content", "resolved", "createdTime", "modifiedTime")
                                             if key in result}}
