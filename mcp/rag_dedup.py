from __future__ import annotations

from typing import Any, Callable

def _exact_groups(cursor, table: str, tenant: str, limit: int) -> list[dict[str, Any]]:
    if table == "documents":
        text_column="content"
    elif table == "chunks":
        text_column="content"
    else:
        raise ValueError("unsupported RAG relation")
    cursor.execute(f"""WITH normalized AS (
                   SELECT id,created_at,encode(digest(lower(regexp_replace(btrim({text_column}), E'\\\\s+', ' ', 'g')),'sha256'),'hex') AS signature
                   FROM public.{table} WHERE tenant_id=%s::uuid AND status='active'
               ), ranked AS (
                   SELECT id,created_at,signature,row_number() OVER (PARTITION BY signature ORDER BY created_at,id) AS ordinal,
                          count(*) OVER (PARTITION BY signature) AS duplicate_count
                   FROM normalized
               )
               SELECT signature,array_agg(id::text ORDER BY created_at,id) AS ids,
                      array_agg(created_at ORDER BY created_at,id) AS created_at,max(duplicate_count) AS duplicate_count
               FROM ranked WHERE duplicate_count>1 GROUP BY signature ORDER BY duplicate_count DESC,signature LIMIT %s""",
                   (tenant,limit))
    return [{"signature":row[0],"ids":row[1],"created_at":row[2],"duplicate_count":row[3]} for row in cursor.fetchall()]


def _near_pairs(cursor, table: str, tenant: str, threshold: float, limit: int) -> list[dict[str, Any]]:
    if table not in {"documents","chunks"}:
        return []
    cursor.execute(f"""WITH sample AS MATERIALIZED (
                   SELECT id,embedding,created_at FROM public.{table}
                   WHERE tenant_id=%s::uuid AND status='active' AND embedding IS NOT NULL
                   ORDER BY created_at,id LIMIT 2000
               ), pairs AS (
                   SELECT a.id AS a_id,a.created_at AS a_created,b.id AS b_id,b.created_at AS b_created,
                          (1-(a.embedding <=> b.embedding))::double precision AS similarity
                   FROM sample a CROSS JOIN LATERAL (
                       SELECT id,embedding,created_at FROM public.{table} b
                       WHERE b.tenant_id=%s::uuid AND b.status='active' AND b.embedding IS NOT NULL AND b.id<>a.id
                       ORDER BY b.embedding <=> a.embedding LIMIT 1
                   ) b
               )
               SELECT DISTINCT ON (least(a_id,b_id),greatest(a_id,b_id))
                      CASE WHEN (a_created,a_id)<=(b_created,b_id) THEN a_id::text ELSE b_id::text END AS keep_id,
                      CASE WHEN (a_created,a_id)<=(b_created,b_id) THEN b_id::text ELSE a_id::text END AS duplicate_id,
                      CASE WHEN (a_created,a_id)<=(b_created,b_id) THEN a_created ELSE b_created END AS keep_created,
                      CASE WHEN (a_created,a_id)<=(b_created,b_id) THEN b_created ELSE a_created END AS duplicate_created,
                      similarity
               FROM pairs WHERE similarity>=%s
               ORDER BY least(a_id,b_id),greatest(a_id,b_id),similarity DESC LIMIT %s""",
                   (tenant,tenant,threshold,limit))
    return [{"keep_id":row[0],"duplicate_id":row[1],"keep_created":row[2],
             "duplicate_created":row[3],"similarity":float(row[4])} for row in cursor.fetchall()]


def _archive_candidates(exact: list[dict[str, Any]], near: list[dict[str, Any]]) -> set[str]:
    parents:dict[str,str]={}; created:dict[str,Any]={}
    def find(item:str)->str:
        parents.setdefault(item,item)
        if parents[item]!=item: parents[item]=find(parents[item])
        return parents[item]
    def union(left:str,right:str)->None:
        a=find(left); b=find(right)
        if a!=b: parents[b]=a
    for group in exact:
        ids=group.get("ids") or []; times=group.get("created_at") or []
        for item,stamp in zip(ids,times): created[item]=stamp
        for item in ids[1:]: union(ids[0],item)
    for pair in near:
        created[pair["keep_id"]]=pair["keep_created"]
        created[pair["duplicate_id"]]=pair["duplicate_created"]
        union(pair["keep_id"],pair["duplicate_id"])
    components:dict[str,list[str]]={}
    for item in parents: components.setdefault(find(item),[]).append(item)
    archive=set()
    for members in components.values():
        winner=min(members,key=lambda item:(created.get(item),item))
        archive.update(item for item in members if item!=winner)
    return archive


def run(args: dict[str, Any], connect: Callable[[], Any], tenant: str) -> dict[str, Any]:
    scope=str(args.get("scope","both"))
    if scope not in {"documents","chunks","both"}: raise ValueError("scope must be documents, chunks, or both")
    threshold=float(args.get("threshold",0.95))
    if not 0.0 < threshold <= 1.0: raise ValueError("threshold must be greater than 0 and at most 1")
    limit=max(1,min(int(args.get("limit_pairs",100)),1000))
    include_near=bool(args.get("include_near",False))
    dry_run=bool(args.get("dry_run",True))
    delete_requested=bool(args.get("delete_duplicates",False))
    confirmed=bool(args.get("confirm",False))
    tables=["documents","chunks"] if scope=="both" else [scope]
    reports:dict[str,Any]={}; archive_ids:dict[str,set[str]]={table:set() for table in tables}
    with connect() as connection:
        with connection.cursor() as cursor:
            apply=delete_requested and not dry_run and confirmed
            if not apply: cursor.execute("SET TRANSACTION READ ONLY")
            for table in tables:
                exact=_exact_groups(cursor,table,tenant,limit)
                near=_near_pairs(cursor,table,tenant,threshold,limit) if include_near else []
                archive_ids[table].update(_archive_candidates(exact,near))
                exact_public=[{k:v for k,v in group.items() if k!="created_at"} for group in exact]
                near_public=[{k:v for k,v in pair.items() if not k.endswith("_created")} for pair in near]
                reports[table]={"exact_duplicate_groups":exact_public,"near_duplicate_pairs":near_public,
                                "exact_duplicate_count":sum(max(0,len(group["ids"])-1) for group in exact),"near_pair_count":len(near),
                                "near_scan_candidate_limit":2000 if include_near else None}
            if delete_requested and not dry_run and not confirmed:
                raise ValueError("confirm=true is required when delete_duplicates=true and dry_run=false")
            archived={}
            if apply:
                for table,ids in archive_ids.items():
                    if not ids: archived[table]=0; continue
                    cursor.execute(f"UPDATE public.{table} SET status='archived' WHERE tenant_id=%s::uuid AND status='active' AND id=ANY(%s::uuid[])",(tenant,list(ids)))
                    archived[table]=cursor.rowcount
            else:
                archived={table:0 for table in tables}
    return {"tenant_id":tenant,"scope":scope,"results":reports,"dry_run":dry_run,
            "delete_requested":delete_requested,"confirmed":confirmed,"archived_counts":archived,
            "action":"archived" if any(archived.values()) else "none",
            "note":"Duplicates are soft-archived, never hard-deleted. Exact matches use normalized text; near matches compare each of up to 2,000 recent embedded rows to its nearest vector neighbor. Similarity is cosine similarity and row counts are bounded."}
