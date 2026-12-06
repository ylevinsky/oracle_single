from __future__ import annotations

import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from urllib.parse import urlsplit


_ACCOUNTS = ("prod", "private-choice-2", "private-choice-3", "private-choice-4")
_DURATION_TOKEN = re.compile(r"(\d+)(ms|s|m|h|d|w|y)")
_UNIT_SECONDS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000}


def _duration_seconds(text: str) -> int:
    raw = text.strip()
    tokens = list(_DURATION_TOKEN.finditer(raw))
    if not raw or not tokens or "".join(item.group(0) for item in tokens) != raw:
        raise ValueError("lookback must be a Prometheus duration such as 15m or 2h")
    seconds = sum(int(item.group(1)) * _UNIT_SECONDS[item.group(2)] for item in tokens)
    if seconds <= 0 or seconds > 90 * 86400:
        raise ValueError("lookback must be greater than zero and no longer than 90 days")
    return max(1, math.ceil(seconds))


def _account_config(account: str) -> tuple[str | None, str | None]:
    suffix = re.sub(r"[^A-Za-z0-9]+", "_", account).strip("_").upper()
    url = os.environ.get(f"CORALOGIX_{suffix}_METRICS_URL")
    key = os.environ.get(f"CORALOGIX_{suffix}_API_KEY")
    if account == "prod":
        url = url or os.environ.get("CORALOGIX_METRICS_URL")
        key = key or os.environ.get("CORALOGIX_API_KEY")
    return url, key


def _query_url(base_url: str) -> str:
    parsed = urlsplit(base_url.strip().rstrip("/"))
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Coralogix metrics URL must be an HTTPS URL without credentials, query, or fragment")
    path = parsed.path.rstrip("/")
    if path.endswith("/api/v1/query_range"):
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    if path.endswith("/metrics"):
        path += "/api/v1/query_range"
    else:
        path += "/metrics/api/v1/query_range"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _query(account: str, metric: str, lookback_seconds: int, base_url: str, api_key: str) -> dict[str, Any]:
    end = int(time.time())
    step = max(15, math.ceil(lookback_seconds / 100))
    params = urllib.parse.urlencode({
        "query": metric,
        "start": end - lookback_seconds,
        "end": end,
        "step": step,
    })
    request = urllib.request.Request(
        _query_url(base_url) + "?" + params,
        headers={"Accept": "application/json", "Authorization": "Bearer " + api_key},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read(1_000_001)
    except urllib.error.HTTPError as exc:
        return {"account": account, "ok": False, "http_status": exc.code, "error": "metrics query failed"}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"account": account, "ok": False, "error_type": type(exc).__name__, "error": "metrics query failed"}
    if len(body) > 1_000_000:
        return {"account": account, "ok": False, "error": "metrics response exceeded the 1 MiB limit"}
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {"account": account, "ok": False, "error": "metrics API returned invalid JSON"}
    if not isinstance(payload, dict) or payload.get("status") != "success":
        return {"account": account, "ok": False, "error": "metrics API returned an unsuccessful response"}
    data = payload.get("data")
    series = data.get("result") if isinstance(data, dict) else None
    if not isinstance(series, list):
        return {"account": account, "ok": False, "error": "metrics API response does not contain a result array"}
    return {"account": account, "ok": True, "exists": bool(series), "series_count": len(series)}


def check_metric_exists(args: dict[str, Any]) -> dict[str, Any]:
    metric = str(args["metric"]).strip()
    if not re.fullmatch(r"[A-Za-z_:][A-Za-z0-9_:]*", metric):
        raise ValueError("metric must be a Prometheus metric name")
    lookback = str(args.get("lookback") or "1h")
    duration = _duration_seconds(lookback)
    requested = args.get("accounts")
    if requested is None:
        requested = [name for name in _ACCOUNTS if all(_account_config(name))]
    if not requested:
        raise ValueError("Set Coralogix metrics URL and API key environment variables for at least one account")
    results = []
    for account in requested:
        if account not in _ACCOUNTS:
            raise ValueError("unsupported Coralogix account")
        url, api_key = _account_config(account)
        if not url or not api_key:
            results.append({"account": account, "ok": False, "error": "account metrics URL or API key is not configured"})
            continue
        results.append(_query(account, metric, duration, url, api_key))
    return {"metric": metric, "lookback": lookback, "results": results,
            "exists": any(bool(item.get("exists")) for item in results),
            "failed_accounts": sum(not item.get("ok", False) for item in results)}


def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "check_metric_exists":
        return check_metric_exists(args)
    raise NotImplementedError(name)
