from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable


_PROMPT_VERSION="evidence-triples-v1"
_MODEL_DEFAULT="gpt-4o-mini"


def _chat_extract(content:str)->tuple[dict[str,Any],str]:
    endpoint=os.environ.get("POSTGRES_COMMON_CHAT_COMPLETIONS_URL")
    if not endpoint:
        base=os.environ.get("OPENAI_BASE_URL","https://api.openai.com/v1").rstrip("/")
        endpoint=base if base.endswith("/chat/completions") else base+"/chat/completions"
    model=os.environ.get("POSTGRES_COMMON_GRAPH_MODEL",_MODEL_DEFAULT)
    api_key=os.environ.get("POSTGRES_COMMON_GRAPH_API_KEY") or os.environ.get("OPENAI_API_KEY","")
    payload={"model":model,"temperature":0,"response_format":{"type":"json_object"},"messages":[
        {"role":"system","content":"Extract only factual entity relationships directly supported by the supplied text. Return JSON with entities [{name,type,aliases}] and relations [{subject,predicate,object,polarity,temporal_scope,evidence}]. Evidence must be an exact contiguous quote from the text. Use polarity positive or negative. Do not infer unstated facts. Return empty arrays when there are no supported facts."},
        {"role":"user","content":content}]}
    data=json.dumps(payload,ensure_ascii=False).encode("utf-8")
    headers={"Content-Type":"application/json","Accept":"application/json"}
    if api_key: headers["Authorization"]="Bearer "+api_key
    request=urllib.request.Request(endpoint,data=data,headers=headers,method="POST")
    try:
        with urllib.request.urlopen(request,timeout=60) as response: body=json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError,TimeoutError,OSError,ValueError) as exc:
        raise RuntimeError(f"Graph extraction request failed ({type(exc).__name__})") from None
    try:
        answer=body["choices"][0]["message"]["content"]
        parsed=json.loads(answer)
    except (KeyError,IndexError,TypeError,json.JSONDecodeError):
        raise RuntimeError("Graph extraction service returned an invalid structured response") from None
    if not isinstance(parsed,dict): raise RuntimeError("Graph extraction response must be a JSON object")
    return parsed,model


def _normalize_predicate(value:Any)->str:
    return re.sub(r"_+","_",re.sub(r"[\s-]+","_",str(value).strip().lower()))[:100]


def _extract_one(chunk_id:str,tenant:str,connect:Callable[[],Any])->dict[str,Any]:
    chunk_uuid=str(uuid.UUID(chunk_id))
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT c.content,c.document_id,d.source,d.metadata FROM public.chunks c JOIN public.documents d ON d.id=c.document_id WHERE c.id=%s::uuid AND c.tenant_id=%s::uuid AND d.tenant_id=%s::uuid AND c.status='active' AND d.status='active'",(chunk_uuid,tenant,tenant))
            row=cursor.fetchone()
            if not row: raise ValueError("active chunk was not found for the configured tenant")
            content,document_id,source,metadata=row
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest()
            cursor.execute("SELECT content_hash,state,attempts FROM public.graph_extractions WHERE chunk_id=%s::uuid",(chunk_uuid,))
            previous=cursor.fetchone()
            if previous and previous[0]==content_hash and previous[1] in {"succeeded","empty"}:
                return {"chunk_id":chunk_uuid,"state":previous[1],"skipped":True,"attempts":previous[2]}
            cursor.execute("INSERT INTO public.graph_extractions(chunk_id,content_hash,state,attempts,model,prompt_version,error) VALUES(%s::uuid,%s,'pending',1,%s,%s,NULL) ON CONFLICT(chunk_id) DO UPDATE SET content_hash=EXCLUDED.content_hash,state='pending',attempts=CASE WHEN public.graph_extractions.content_hash IS DISTINCT FROM EXCLUDED.content_hash THEN 1 ELSE public.graph_extractions.attempts+1 END,model=EXCLUDED.model,prompt_version=EXCLUDED.prompt_version,error=NULL,updated_at=now() RETURNING attempts",(chunk_uuid,content_hash,os.environ.get("POSTGRES_COMMON_GRAPH_MODEL",_MODEL_DEFAULT),_PROMPT_VERSION))
            attempts=int(cursor.fetchone()[0])
    try:
        if len(content)>100000: raise ValueError("chunk content exceeds the graph extraction limit")
        extracted,model=_chat_extract(content)
        entities=extracted.get("entities",[]); relations=extracted.get("relations",[])
        if not isinstance(entities,list) or not isinstance(relations,list): raise ValueError("entities and relations must be arrays")
        entity_map:dict[str,dict[str,str]]={}; ambiguous_aliases:set[str]=set()
        for entity in entities[:500]:
            if not isinstance(entity,dict): continue
            name=str(entity.get("name","")).strip()
            if not name or name.casefold() not in content.casefold(): continue
            entity_type=re.sub(r"[\s-]+","_",str(entity.get("type","entity")).strip().lower())[:100] or "entity"
            alias_values=entity.get("aliases",[])
            if isinstance(alias_values,str): alias_values=[alias_values]
            if not isinstance(alias_values,list): alias_values=[]
            for alias in [name,*alias_values[:30]]:
                alias=str(alias).strip()
                normalized=alias.casefold()
                if alias and normalized in content.casefold() and normalized not in ambiguous_aliases:
                    prior=entity_map.get(normalized)
                    if prior and prior["canonical"].casefold()!=name.casefold():
                        entity_map.pop(normalized,None); ambiguous_aliases.add(normalized)
                    else:
                        entity_map[normalized]={"canonical":name,"type":entity_type,"alias":alias}
        accepted=[]; rejected=0
        for relation in relations[:500]:
            if not isinstance(relation,dict): rejected+=1; continue
            subject=str(relation.get("subject","")).strip(); obj=str(relation.get("object","")).strip()
            predicate=_normalize_predicate(relation.get("predicate","")); evidence=str(relation.get("evidence","")).strip()
            polarity=str(relation.get("polarity","positive")).strip().lower()
            start=content.find(evidence) if evidence else -1
            if not subject or not obj or not predicate or polarity not in {"positive","negative"} or start<0 or subject.casefold() not in evidence.casefold() or obj.casefold() not in evidence.casefold():
                rejected+=1; continue
            subject=entity_map.get(subject.casefold(),{}).get("canonical",subject)
            obj=entity_map.get(obj.casefold(),{}).get("canonical",obj)
            accepted.append({"subject":subject,"predicate":predicate,"object":obj,"polarity":polarity,
                             "temporal_scope":str(relation.get("temporal_scope","")).strip()[:300],
                             "evidence":evidence,"start":start,"end":start+len(evidence)})
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM public.graph_assertions WHERE chunk_id=%s::uuid",(chunk_uuid,))
                cursor.execute("DELETE FROM public.graph_entity_aliases WHERE chunk_id=%s::uuid",(chunk_uuid,))
                source_uri=str(source or "")
                revision=str((metadata or {}).get("revision") or content_hash) if isinstance(metadata,dict) else content_hash
                for fact in accepted:
                    cursor.execute("INSERT INTO public.graph_assertions(chunk_id,document_id,tenant_id,subject,predicate,object,polarity,temporal_scope,source_uri,source_revision,content_hash,evidence,evidence_start,evidence_end,model,prompt_version,validation_status) VALUES(%s::uuid,%s::uuid,%s::uuid,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'span_validated')",(chunk_uuid,document_id,tenant,fact["subject"],fact["predicate"],fact["object"],fact["polarity"],fact["temporal_scope"],source_uri,revision,content_hash,fact["evidence"],fact["start"],fact["end"],model,_PROMPT_VERSION))
                for alias,data in entity_map.items():
                    display_alias=data["alias"]
                    cursor.execute("INSERT INTO public.graph_entity_aliases(chunk_id,tenant_id,alias,canonical_name,entity_type) VALUES(%s::uuid,%s::uuid,%s,%s,%s) ON CONFLICT(chunk_id,alias) DO UPDATE SET canonical_name=EXCLUDED.canonical_name,entity_type=EXCLUDED.entity_type",(chunk_uuid,tenant,display_alias,data["canonical"],data["type"]))
                state="succeeded" if accepted or entity_map else "empty"
                cursor.execute("INSERT INTO public.graph_extractions(chunk_id,content_hash,state,attempts,model,prompt_version,error) VALUES(%s::uuid,%s,%s,%s,%s,%s,NULL) ON CONFLICT(chunk_id) DO UPDATE SET content_hash=EXCLUDED.content_hash,state=EXCLUDED.state,attempts=EXCLUDED.attempts,model=EXCLUDED.model,prompt_version=EXCLUDED.prompt_version,error=NULL,updated_at=now()",(chunk_uuid,content_hash,state,attempts,model,_PROMPT_VERSION))
        return {"chunk_id":chunk_uuid,"state":state,"skipped":False,"attempts":attempts,
                "entities":len(entity_map),"assertions":len(accepted),"rejected_relations":rejected,
                "model":model,"content_hash":content_hash}
    except Exception as exc:
        from postgres_mcp import _sanitize_error
        message=_sanitize_error(f"{type(exc).__name__}: {exc}")[:500]
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("UPDATE public.graph_extractions SET state='failed',error=%s,updated_at=now() WHERE chunk_id=%s::uuid",(message,chunk_uuid))
        raise RuntimeError(message) from None


def run(name:str,args:dict[str,Any],connect:Callable[[],Any],tenant:str)->dict[str,Any]:
    if not tenant: raise ValueError("Set POSTGRES_COMMON_TENANT_ID before graph extraction")
    if name=="extract_chunk_graph": return _extract_one(str(args["chunk_id"]),tenant,connect)
    if name!="backfill_graph": raise NotImplementedError(name)
    limit=max(1,min(int(args.get("limit",10)),100)); max_attempts=max(1,min(int(args.get("max_attempts",3)),10))
    requested=args.get("chunk_ids")
    if requested:
        if len(requested)>100: raise ValueError("chunk_ids is limited to 100 entries")
        ids=list(dict.fromkeys(str(uuid.UUID(value)) for value in requested))
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT c.id::text FROM public.chunks c JOIN public.documents d ON d.id=c.document_id LEFT JOIN public.graph_extractions x ON x.chunk_id=c.id WHERE c.id=ANY(%s::uuid[]) AND c.tenant_id=%s::uuid AND d.tenant_id=%s::uuid AND c.status='active' AND d.status='active' AND coalesce(x.attempts,0)<%s ORDER BY c.created_at LIMIT %s",(ids,tenant,tenant,max_attempts,limit))
                chunk_ids=[row[0] for row in cursor.fetchall()]
    else:
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT c.id::text FROM public.chunks c JOIN public.documents d ON d.id=c.document_id LEFT JOIN public.graph_extractions x ON x.chunk_id=c.id WHERE c.tenant_id=%s::uuid AND d.tenant_id=%s::uuid AND c.status='active' AND d.status='active' AND (x.chunk_id IS NULL OR x.content_hash<>encode(digest(c.content,'sha256'),'hex') OR (x.state='failed' AND x.attempts<%s)) ORDER BY c.created_at,c.id LIMIT %s",(tenant,tenant,max_attempts,limit))
                chunk_ids=[row[0] for row in cursor.fetchall()]
    results=[]
    for chunk_id in chunk_ids:
        try: results.append({"ok":True,**_extract_one(chunk_id,tenant,connect)})
        except Exception as exc: results.append({"ok":False,"chunk_id":chunk_id,"error":str(exc)[:500]})
    return {"selected":len(chunk_ids),"succeeded":sum(bool(row["ok"]) for row in results),
            "failed":sum(not row["ok"] for row in results),"results":results}
