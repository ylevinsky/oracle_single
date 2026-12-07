from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


_PROJECT_RE=re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,127}\Z")
_CASE_ID_RE=re.compile(r"\d{1,24}\Z")
_SECRET_RE=re.compile(r"(?i)(?:Bearer\s+[A-Za-z0-9._~+/=-]{12,}|AIza[0-9A-Za-z_-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)")


def _access_token() -> tuple[str|None,str|None]:
    token=os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN","").strip()
    if token:
        if len(token)>8192 or any(ch.isspace() for ch in token):
            return None,"GOOGLE_OAUTH_ACCESS_TOKEN has an invalid format"
        return token,None
    gcloud=shutil.which("gcloud")
    if not gcloud:
        return None,"Set GOOGLE_OAUTH_ACCESS_TOKEN or install and authenticate gcloud"
    try:
        result=subprocess.run([gcloud,"auth","print-access-token"],stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,
                              shell=False,check=False)
    except subprocess.TimeoutExpired:
        return None,"gcloud token request timed out"
    except OSError as exc:
        return None,f"gcloud token request failed ({type(exc).__name__})"
    if result.returncode!=0:
        return None,"gcloud could not obtain an access token; diagnostics suppressed"
    token=result.stdout.decode("utf-8",errors="replace").strip()
    if not token or len(token)>8192 or any(ch.isspace() for ch in token):
        return None,"gcloud returned an invalid access token"
    return token,None


def _get(path: str, token: str, query: dict[str,str]|None=None) -> dict[str,Any]:
    url="https://cloudsupport.googleapis.com/v2/"+path.lstrip("/")
    if query:
        url+="?"+urlencode(query)
    request=Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json"})
    try:
        with urlopen(request,timeout=30) as response:
            raw=response.read(1_000_001)
    except HTTPError as exc:
        raise RuntimeError(f"Google Cloud Support API request failed (HTTP {exc.code})") from None
    except (URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Google Cloud Support API request failed ({type(exc).__name__})") from None
    if len(raw)>1_000_000:
        raise RuntimeError("Google Cloud Support API response exceeded the 1 MB limit")
    try:
        value=json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):
        raise RuntimeError("Google Cloud Support API returned invalid JSON") from None
    if not isinstance(value,dict):
        raise RuntimeError("Google Cloud Support API returned an unexpected response")
    return value


def _post(path: str, token: str, payload: dict[str,Any]) -> dict[str,Any]:
    url="https://cloudsupport.googleapis.com/v2/"+path.lstrip("/")
    request=Request(url,data=json.dumps(payload,separators=(",",":" )).encode("utf-8"),
                    headers={"Authorization":"Bearer "+token,"Accept":"application/json",
                             "Content-Type":"application/json"},method="POST")
    try:
        with urlopen(request,timeout=45) as response:
            raw=response.read(1_000_001)
    except HTTPError as exc:
        raise RuntimeError(f"Google Cloud Support API request failed (HTTP {exc.code})") from None
    except (URLError,TimeoutError,OSError) as exc:
        raise RuntimeError(f"Google Cloud Support API request failed ({type(exc).__name__})") from None
    if len(raw)>1_000_000:
        raise RuntimeError("Google Cloud Support API response exceeded the 1 MB limit")
    try:
        value=json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):
        raise RuntimeError("Google Cloud Support API returned invalid JSON") from None
    if not isinstance(value,dict):
        raise RuntimeError("Google Cloud Support API returned an unexpected response")
    return value


def create_gcp_support_case(args: dict[str,Any]) -> dict[str,Any]:
    project_id=str(args.get("project_id") or "").strip()
    if not _PROJECT_RE.fullmatch(project_id):
        raise ValueError("project_id contains unsupported characters")
    display_name=str(args.get("display_name") or args.get("title") or "").strip()
    description=str(args.get("description") or "")
    classification_id=str(args.get("classification_id") or "").strip()
    if not display_name or len(display_name)>160:
        raise ValueError("display_name (or title) must contain 1 to 160 characters")
    if not description.strip() or len(description)>32000:
        raise ValueError("description must contain 1 to 32000 characters")
    if not classification_id or len(classification_id)>512 or any(ord(ch)<32 for ch in classification_id):
        raise ValueError("classification_id must contain 1 to 512 printable characters")
    if args.get("quota_request"):
        raise ValueError("quota_request is not supported by Google Cloud Support cases.create; use the quota adjustment workflow")
    priority_choice=str(args.get("priority") or "private-choice-3")
    priorities={"private-choice-1":"P1","private-choice-2":"P2",
                "private-choice-3":"P3","private-choice-4":"P4"}
    if priority_choice not in priorities:
        raise ValueError("priority must be one of private-choice-1 through private-choice-4")
    time_zone=str(args.get("time_zone") or "").strip()
    if len(time_zone)>128 or any(ord(ch)<32 for ch in time_zone):
        raise ValueError("time_zone is invalid or too long")
    subscribers=args.get("subscriber_email_addresses") or []
    if not isinstance(subscribers,list) or len(subscribers)>20:
        raise ValueError("subscriber_email_addresses must contain at most 20 addresses")
    normalized=[]
    for item in subscribers:
        email=str(item).strip()
        if len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
            raise ValueError("subscriber_email_addresses contains an invalid address")
        if email.casefold() not in {x.casefold() for x in normalized}:
            normalized.append(email)
    contact_email=str(args.get("contact_email") or "").strip()
    if contact_email and (len(contact_email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",contact_email)):
        raise ValueError("contact_email is invalid")
    test_case=bool(args.get("test_case",False))
    if args.get("dry_run",True):
        return {"created":False,"dry_run":True,"project_id":project_id,
                "display_name":display_name,"classification_id":classification_id,
                "priority":priorities[priority_choice],"test_case":test_case,
                "subscriber_count":len(normalized),
                "include_default_subscriber":bool(args.get("include_default_subscriber",False)),
                "message":"Preview only; pass dry_run=false and confirm=true to create the case."}
    if not args.get("confirm",False):
        raise ValueError("confirm=true is required when dry_run=false")
    token,error=_access_token()
    if error:
        return {"created":False,"project_id":project_id,"reason":error}
    case_payload: dict[str,Any]={
        "displayName":display_name,
        "description":description,
        "classification":{"id":classification_id},
        "priority":priorities[priority_choice],
        "testCase":test_case,
    }
    if time_zone:
        case_payload["timeZone"]=time_zone
    if normalized:
        case_payload["subscriberEmailAddresses"]=normalized
    if contact_email:
        case_payload["contactEmail"]=contact_email
    created=_post(f"projects/{project_id}/cases",token,case_payload)
    name=str(created.get("name") or "")
    if not re.fullmatch(rf"projects/{re.escape(project_id)}/cases/\d+",name):
        raise RuntimeError("Google Cloud Support API returned a case with an invalid resource name")
    return {"created":True,"project_id":project_id,"case_name":name,
            "display_name":str(created.get("displayName") or display_name),
            "priority":str(created.get("priority") or priorities[priority_choice]),
            "state":created.get("state"),"create_time":created.get("createTime"),
            "test_case":bool(created.get("testCase",test_case))}


def get_gcp_support_case_comments(args: dict[str,Any]) -> dict[str,Any]:
    project_id=str(args.get("project_id") or "").strip()
    if not _PROJECT_RE.fullmatch(project_id):
        raise ValueError("project_id contains unsupported characters")
    case_number=str(args.get("case_number") or "").strip()
    case_name=str(args.get("case_name") or "").strip()
    if not case_number and not case_name:
        raise ValueError("provide case_number, case_name, or both")
    if case_number and not _CASE_ID_RE.fullmatch(case_number):
        raise ValueError("case_number must contain only digits")
    page_size=max(1,min(int(args.get("page_size",50)),100))
    page_token=str(args.get("page_token") or "").strip()
    if len(page_token)>4096 or any(ord(ch)<32 for ch in page_token):
        raise ValueError("page_token is invalid or too long")
    token,error=_access_token()
    if error:
        return {"available":False,"project_id":project_id,"reason":error}
    # Bind the access token during optional case-name resolution without making it global.
    try:
        if case_name and not case_name.startswith("projects/") and not case_number:
            parent="projects/"+project_id
            lookup_token=""
            selected=None
            for _ in range(5):
                query={"pageSize":"100"}
                if lookup_token:
                    query["pageToken"]=lookup_token
                response=_get(parent+"/cases",token,query)
                rows=response.get("cases")
                if not isinstance(rows,list):
                    raise RuntimeError("Google Cloud Support API returned an unexpected case list")
                matches=[row for row in rows if isinstance(row,dict) and
                         str(row.get("displayName") or "").casefold()==case_name.casefold()]
                if len(matches)>1:
                    raise ValueError("case_name matched multiple cases; provide case_number to disambiguate")
                if matches:
                    selected=matches[0]
                    break
                lookup_token=str(response.get("nextPageToken") or "")
                if not lookup_token:
                    break
            if not isinstance(selected,dict):
                raise ValueError("No matching support case was found in the project")
            case_resource=str(selected.get("name") or "")
            case_data=selected
        else:
            if case_name.startswith("projects/"):
                match=re.fullmatch(r"projects/([^/]+)/cases/(\d+)",case_name)
                if not match or match.group(1)!=project_id:
                    raise ValueError("case_name must be a case resource in the requested project")
                if case_number and case_number!=match.group(2):
                    raise ValueError("case_number does not match case_name")
                case_number=match.group(2)
            case_resource=f"projects/{project_id}/cases/{case_number}"
            case_data=None
        if not re.fullmatch(r"projects/[^/]+/cases/\d+",case_resource):
            raise RuntimeError("Google Cloud Support API returned an invalid case resource name")
        query={"pageSize":str(page_size)}
        if page_token:
            query["pageToken"]=page_token
        response=_get(case_resource+"/comments",token,query)
        comments=response.get("comments")
        if not isinstance(comments,list):
            raise RuntimeError("Google Cloud Support API returned an unexpected comments list")
        output_comments=[]
        for comment in comments[:page_size]:
            if not isinstance(comment,dict):
                continue
            creator=comment.get("creator") if isinstance(comment.get("creator"),dict) else {}
            body=str(comment.get("body") or comment.get("plainTextBody") or "")[:12800]
            body=_SECRET_RE.sub("[REDACTED]",body)
            output_comments.append({key:value for key,value in {
                "name":comment.get("name"),"create_time":comment.get("createTime"),
                "creator":{key:creator.get(key) for key in ("displayName","email") if creator.get(key)},
                "body":body}.items() if value is not None})
        result={"available":True,"project_id":project_id,"case_name":case_resource,
                "comment_count":len(output_comments),"comments":output_comments,
                "next_page_token":response.get("nextPageToken") or None}
        if args.get("include_case",False):
            case_data=case_data or _get(case_resource,token)
            result["case"]={key:case_data.get(key) for key in (
                "name","displayName","state","priority","createTime","updateTime","creator","classification")
                if key in case_data}
            if isinstance(case_data.get("description"),str):
                result["case"]["description"]=_SECRET_RE.sub("[REDACTED]",case_data["description"][:4000])
        return result
    except (RuntimeError,ValueError) as exc:
        return {"available":False,"project_id":project_id,"case_number":case_number or None,
                "case_name":case_name or None,"reason":str(exc)}
