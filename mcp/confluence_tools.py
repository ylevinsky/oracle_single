from __future__ import annotations

import base64
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


_ENV_NAMES = {
    "base_url": ("CONFLUENCE_BASE_URL", "ATLASSIAN_BASE_URL", "CONFLUENCE_URL"),
    "email": ("CONFLUENCE_EMAIL", "ATLASSIAN_EMAIL"),
    "username": ("CONFLUENCE_USERNAME", "ATLASSIAN_USERNAME"),
    "api_token": ("CONFLUENCE_API_TOKEN", "ATLASSIAN_API_TOKEN"),
    "bearer_token": ("CONFLUENCE_BEARER_TOKEN",),
    "api_version": ("CONFLUENCE_API_VERSION",),
}
_SECRET_KEYS = {"api_token", "token", "bearer_token", "password", "secret"}
_BLOCK_TAGS = {"address", "article", "blockquote", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3",
               "h4", "h5", "h6", "li", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
        elif not self._skip and tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
        elif not self._skip and tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _credentials(token_file: str | None) -> dict[str, str]:
    values = {key: next((os.environ[name].strip() for name in names if os.environ.get(name, "").strip()), "")
              for key, names in _ENV_NAMES.items()}
    if not token_file:
        return values
    path = Path(token_file).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("token_file must be a regular non-symlink file")
    if path.stat().st_size > 65536:
        raise ValueError("token_file exceeds 64 KB")
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        raise ValueError("token_file is empty")
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        if isinstance(parsed.get("confluence"), dict):
            parsed = parsed["confluence"]
        for key, aliases in {
            "base_url": ("base_url", "url", "confluence_url"),
            "email": ("email",), "username": ("username",),
            "api_token": ("api_token", "token"), "bearer_token": ("bearer_token",),
            "api_version": ("api_version",),
        }.items():
            found = next((parsed[name] for name in aliases if isinstance(parsed.get(name), str) and parsed[name].strip()), None)
            if found is not None:
                values[key] = found.strip()
    elif raw.startswith("{"):
        raise ValueError("token_file JSON must contain a Confluence credential object")
    elif "=" in raw and any(line.lstrip().startswith(("CONFLUENCE_", "ATLASSIAN_")) for line in raw.splitlines()):
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().upper()
            value = value.strip().strip("\"'")
            for dest, names in _ENV_NAMES.items():
                if key in names and value:
                    values[dest] = value
    else:
        values["bearer_token"] = raw
    return values


def _api_base(config: dict[str, str]) -> tuple[str, str]:
    value = config.get("base_url", "").strip().rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme.casefold() != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        raise ValueError("Confluence base_url must be credential-free HTTPS without a query or fragment")
    version = config.get("api_version", "").casefold()
    if not version:
        version = "v2" if parsed.hostname.casefold().endswith(".atlassian.net") else "v1"
    if version not in {"v1", "v2"}:
        raise ValueError("api_version must be v1 or v2")
    prefix = parsed.path.rstrip("/")
    if version == "v2":
        if not prefix.endswith("/wiki"):
            prefix += "/wiki"
        endpoint = f"{parsed.scheme}://{parsed.netloc}{prefix}/api/v2"
    else:
        endpoint = f"{parsed.scheme}://{parsed.netloc}{prefix}/rest/api"
    return endpoint, version


def _get_json(url: str, auth: str, limit: int = 2_000_000) -> tuple[dict[str, Any] | None, str | None]:
    request = Request(url, headers={"Accept": "application/json", "Authorization": auth,
                                    "User-Agent": "postgres-common-mcp/0.1"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=20) as response:
            if response.status != 200:
                return None, f"Confluence returned HTTP {response.status}"
            raw = response.read(limit + 1)
    except HTTPError as exc:
        return None, f"Confluence returned HTTP {exc.code}"
    except (URLError, TimeoutError, OSError) as exc:
        return None, type(exc).__name__
    if len(raw) > limit:
        return None, "Confluence response exceeded the configured size limit"
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None, "Confluence returned invalid JSON"
    if not isinstance(payload, dict):
        return None, "Confluence returned an unexpected JSON object"
    return payload, None


def _clean(value: str) -> str:
    from database_registry_tools import _redact
    from postgres_mcp import _sanitize_error

    return str(_redact(_sanitize_error(value)))


def confluence_read_page(args: dict[str, Any]) -> dict[str, Any]:
    page_id = str(args["page_id"]).strip()
    if not re.fullmatch(r"\d{1,32}", page_id):
        raise ValueError("page_id must contain 1 to 32 decimal digits")
    config = _credentials(str(args["token_file"]) if args.get("token_file") else None)
    bearer = config.get("bearer_token") or ""
    email = config.get("email") or config.get("username") or ""
    token = config.get("api_token") or ""
    if not config.get("base_url") or (not bearer and (not email or not token)):
        return {"available": False, "page_id": page_id,
                "reason": "Set CONFLUENCE_BASE_URL and bearer credentials or email/API token, or provide them in token_file"}
    if bearer:
        auth = "Bearer " + bearer
    else:
        auth = "Basic " + base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
    endpoint, version = _api_base(config)
    include_body = bool(args.get("include_body", True))
    include_children = bool(args.get("include_children", True))
    max_chars = max(1, min(int(args.get("max_chars", 20000)), 100000))
    if version == "v2":
        page_url = f"{endpoint}/pages/{page_id}"
        if include_body:
            page_url += "?body-format=storage"
        children_url = f"{endpoint}/pages/{page_id}/children?limit=100"
    else:
        expand = "version,space,_links" + (",body.storage" if include_body else "")
        page_url = f"{endpoint}/content/{page_id}?{urlencode({'expand': expand})}"
        children_url = f"{endpoint}/content/{page_id}/child/page?limit=100"
    page, error = _get_json(page_url, auth)
    if error:
        return {"available": False, "page_id": page_id, "reason": error}
    body_html = ""
    if include_body:
        body = page.get("body") or {}
        body_html = str(((body.get("storage") or {}).get("value")) or
                        ((body.get("view") or {}).get("value")) or "")
    parser = _Text()
    if body_html:
        parser.feed(body_html)
    body_text = re.sub(r"[ \t]+\n", "\n", "".join(parser.parts))
    body_text = re.sub(r"\n{3,}", "\n\n", body_text).strip()
    body_truncated = len(body_text) > max_chars
    body_text = _clean(body_text[:max_chars]) if include_body else None
    version_info = page.get("version") or {}
    space = page.get("space") or {}
    links = page.get("_links") or {}
    web_url = links.get("webui")
    base_parts = urlsplit(config["base_url"])
    link_parts = urlsplit(web_url) if isinstance(web_url, str) else None
    if (link_parts is None or link_parts.scheme.casefold() != "https"
            or link_parts.hostname != base_parts.hostname or link_parts.port != base_parts.port
            or link_parts.username or link_parts.password):
        web_url = None
    result: dict[str, Any] = {
        "available": True, "page_id": page_id, "title": _clean(str(page.get("title") or "")),
        "status": page.get("status"), "space": {"key": space.get("key"), "name": space.get("name")}
        if space else {"id": page.get("spaceId")},
        "version": version_info.get("number"), "updated_at": version_info.get("when") or version_info.get("createdAt"),
        "url": web_url, "body": body_text,
        "body_truncated": body_truncated, "api_version": version,
    }
    if include_children:
        children_payload, error = _get_json(children_url, auth, limit=1_000_000)
        if error:
            result["children"] = []
            result["children_error"] = error
        else:
            children = children_payload.get("results") or []
            result["children"] = [{"id": child.get("id"), "title": _clean(str(child.get("title") or "")),
                                   "type": child.get("type", "page"), "status": child.get("status")}
                                  for child in children[:100]]
            result["children_truncated"] = len(children) > 100 or bool(
                (children_payload.get("_links") or {}).get("next"))
    return result


def check_confluent_token(args: dict[str, Any]) -> dict[str, Any]:
    """Check Confluence credentials by reading the configured probe page."""
    page_id = next((os.environ[name].strip() for name in
                    ("CONFLUENCE_CHECK_PAGE_ID", "CONFLUENCE_PAGE_ID", "ATLASSIAN_PAGE_ID")
                    if os.environ.get(name, "").strip()), "")
    if not re.fullmatch(r"\d{1,32}", page_id):
        return {"available": False, "authenticated": False,
                "reason": "Set CONFLUENCE_CHECK_PAGE_ID to a readable page ID"}
    result = confluence_read_page({
        "page_id": page_id, "token_file": args.get("token_file"),
        "include_body": False, "include_children": False, "max_chars": 0,
    })
    if not result.get("available"):
        return {"available": False, "authenticated": False, "page_id": page_id,
                "reason": result.get("reason", "Confluence page read failed")}
    return {"available": True, "authenticated": True, "page_id": page_id,
            "title": result.get("title")}
