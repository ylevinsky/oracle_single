from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from gcp_support_tools import _access_token


def _get_json(url: str, token: str) -> dict[str,Any]:
    request=Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
    try:
        with urlopen(request,timeout=35) as response:
            raw=response.read(2_000_001)
    except HTTPError as exc:
        raise RuntimeError(f"Google Cloud API request failed (HTTP {exc.code})") from None
    except (URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Google Cloud API request failed ({type(exc).__name__})") from None
    if len(raw)>2_000_000:
        raise RuntimeError("Google Cloud API response exceeded the 2 MB limit")
    try:
        value=json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):
        raise RuntimeError("Google Cloud API returned invalid JSON") from None
    if not isinstance(value,dict):
        raise RuntimeError("Google Cloud API returned an unexpected response")
    return value


def _paged(url: str, token: str, key: str) -> list[dict[str,Any]]:
    rows=[]
    for _ in range(10):
        value=_get_json(url,token)
        page=value.get(key)
        if isinstance(page,list):
            rows.extend(item for item in page if isinstance(item,dict))
        token_next=value.get("nextPageToken")
        if not token_next or len(rows)>=1000:
            break
        separator="&" if "?" in url else "?"
        url=url.split("&pageToken=",1)[0]+separator+urlencode({"pageToken":str(token_next)})
    return rows[:1000]


def check_gcp_connection_headroom(args: dict[str,Any]) -> dict[str,Any]:
    """Compare recent Cloud SQL PostgreSQL connection peaks with configured limits."""
    try:
        days=max(1,min(90,int(args.get("days",14))))
        threshold=float(args.get("threshold",0.5))
    except (TypeError,ValueError):
        raise ValueError("days and threshold must be numeric") from None
    if not 0<threshold<=1:
        raise ValueError("threshold must be greater than 0 and at most 1")
    projects=args.get("projects")
    if projects is None:
        project=os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("GCLOUD_PROJECT")
        projects=[project] if project else []
    if not isinstance(projects,list) or not projects or len(projects)>20:
        return {"available":False,"projects":[],"reason":"Provide 1 to 20 Google Cloud project IDs or set GOOGLE_CLOUD_PROJECT"}
    project_ids=[]
    for value in projects:
        project=str(value).strip()
        if not project or len(project)>128 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:._-" for ch in project):
            raise ValueError("projects contains an invalid Google Cloud project ID")
        if project not in project_ids:
            project_ids.append(project)
    token,error=_access_token()
    if error:
        return {"available":False,"projects":project_ids,"reason":error}
    end=datetime.now(timezone.utc)
    start=end-timedelta(days=days)
    results=[]
    try:
        for project in project_ids:
            base="https://sqladmin.googleapis.com/sql/v1beta4/projects/"+project+"/instances"
            instances=_paged(base+"?"+urlencode({"maxResults":500}),token,"items")
            monitoring_base="https://monitoring.googleapis.com/v3/projects/"+project+"/timeSeries"
            metric_filter='resource.type="cloudsql_database" AND metric.type="cloudsql.googleapis.com/database/postgresql/num_backends"'
            aggregation={"alignmentPeriod":"60s","perSeriesAligner":"ALIGN_MAX",
                         "crossSeriesReducer":"REDUCE_SUM","groupByFields":["resource.labels.database_id"]}
            query={"filter":metric_filter,"interval.startTime":start.isoformat().replace("+00:00","Z"),
                   "interval.endTime":end.isoformat().replace("+00:00","Z"),"aggregation":json.dumps(aggregation,separators=(",",":")),
                   "pageSize":1000}
            series=_paged(monitoring_base+"?"+urlencode(query),token,"timeSeries")
            peak_by_instance={}
            for item in series:
                resource=item.get("resource") if isinstance(item.get("resource"),dict) else {}
                labels=resource.get("labels") if isinstance(resource.get("labels"),dict) else {}
                database_id=str(labels.get("database_id") or "")
                instance_name=database_id.rsplit(":",1)[-1].rsplit("/",1)[-1]
                if not instance_name:
                    continue
                for point in item.get("points",[]) if isinstance(item.get("points"),list) else []:
                    value=point.get("value") if isinstance(point,dict) else {}
                    if not isinstance(value,dict):
                        continue
                    try:
                        count=int(value.get("int64Value",value.get("doubleValue",0)))
                    except (TypeError,ValueError):
                        continue
                    peak_by_instance[instance_name]=max(peak_by_instance.get(instance_name,0),count)
            for instance in instances:
                name=str(instance.get("name") or "")
                if not name:
                    continue
                settings=instance.get("settings") if isinstance(instance.get("settings"),dict) else {}
                flags=settings.get("databaseFlags") if isinstance(settings.get("databaseFlags"),list) else []
                configured=None
                for flag in flags:
                    if isinstance(flag,dict) and str(flag.get("name") or "").casefold()=="max_connections":
                        try: configured=int(flag.get("value"))
                        except (TypeError,ValueError): configured=None
                peak=peak_by_instance.get(name)
                ratio=peak/configured if peak is not None and configured and configured>0 else None
                results.append({"project_id":project,"instance":name,
                                "database_version":instance.get("databaseVersion"),
                                "state":instance.get("state"),"peak_connections":peak,
                                "configured_max_connections":configured,"peak_limit_ratio":ratio,
                                "near_limit":ratio is not None and ratio>=threshold,
                                "limit_source":"explicit max_connections database flag" if configured else None,
                                "note":None if configured else "No explicit max_connections flag found; effective server default is not inferred"})
        return {"available":True,"days":days,"threshold":threshold,"projects":project_ids,
                "instances":results[:1000],"truncated":len(results)>1000,
                "metric":"cloudsql.googleapis.com/database/postgresql/num_backends",
                "note":"Connection peaks are sampled from Cloud Monitoring; limits are reported only when max_connections is explicitly configured."}
    except RuntimeError as exc:
        return {"available":False,"projects":project_ids,"instances":[],"reason":str(exc)}
