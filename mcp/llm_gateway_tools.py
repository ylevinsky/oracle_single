from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def llm_gateway_models(args: dict[str, Any]) -> dict[str, Any]:
    """List model metadata from the configured OpenAI-compatible gateway."""
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    if not base_url or len(base_url) > 2048 or any(ord(ch) < 32 for ch in base_url):
        raise ValueError("OPENAI_BASE_URL must be a valid gateway base URL")
    endpoint = base_url + "/models"
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    headers = {"Accept": "application/json", "User-Agent": "postgres-common-mcp/1"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = Request(endpoint, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
    except HTTPError as exc:
        return {"available": False, "status_code": exc.code,
                "reason": "Model gateway rejected the model-list request"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"available": False,
                "reason": f"Model gateway request failed ({type(exc).__name__})"}
    if len(raw) > 4 * 1024 * 1024:
        return {"available": False, "reason": "Model gateway response exceeded 4 MiB"}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {"available": False, "reason": "Model gateway returned invalid JSON"}
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return {"available": False, "reason": "Model gateway response did not contain a data list"}

    contains = args.get("contains")
    owned_by = args.get("owned_by")
    checks = args.get("check") or []
    if contains is not None and not isinstance(contains, str):
        raise ValueError("contains must be a string")
    if owned_by is not None and not isinstance(owned_by, str):
        raise ValueError("owned_by must be a string")
    if not isinstance(checks, list) or any(not isinstance(item, str) for item in checks):
        raise ValueError("check must be an array of model identifiers")

    models = []
    for item in payload["data"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        model_id = item["id"]
        owner = item.get("owned_by")
        if contains and contains.casefold() not in model_id.casefold():
            continue
        if owned_by and (not isinstance(owner, str) or owned_by.casefold() != owner.casefold()):
            continue
        row: dict[str, Any] = {"id": model_id}
        if isinstance(owner, str):
            row["owned_by"] = owner
        # Preserve only safe scalar gateway metadata; do not echo arbitrary objects.
        for key in ("created", "object"):
            value = item.get(key)
            if isinstance(value, (str, int, float, bool)):
                row[key] = value
        models.append(row)
    models.sort(key=lambda row: row["id"].casefold())
    checked = {name: any(row["id"] == name for row in models) for name in checks}
    return {"available": True, "base_url": base_url, "count": len(models),
            "models": models[:1000], "truncated": len(models) > 1000,
            "checked": checked,
            "pricing_included": False}
