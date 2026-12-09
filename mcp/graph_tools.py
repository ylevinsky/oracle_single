from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any, Callable

import psycopg2
from psycopg2 import sql

from postgres_tools import _readonly, _rows, _without_literals_and_comments


_MUTATION = re.compile(r"\b(create|merge|set|remove|delete|detach|drop|call|load|foreach)\b", re.IGNORECASE)
_COLUMN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s+agtype$")


def _checked_query(query: str, columns: str | None) -> tuple[str, str]:
    query = query.strip()
    if not query or ";" in _without_literals_and_comments(query):
        raise ValueError("provide one Cypher query without statement separators")
    visible = _without_literals_and_comments(query)
    first = re.match(r"\s*(optional\s+match|match)\b", visible, re.IGNORECASE)
    if not first or not re.search(r"\breturn\b", visible, re.IGNORECASE):
        raise ValueError("read-only graph queries must start with MATCH or OPTIONAL MATCH and include RETURN")
    if _MUTATION.search(visible):
        raise ValueError("graph mutations and procedure calls are not allowed in read-only graph tools")
    definitions = (columns or "result agtype").split(",")
    if not definitions or any(not _COLUMN.fullmatch(item.strip()) for item in definitions):
        raise ValueError("columns must be comma-separated aliases with the AGE type agtype")
    return query, ", ".join(item.strip() for item in definitions)


def _scope_query(query: str, property_name: str, parameter_name: str, value: str) -> str:
    visible = _without_literals_and_comments(query)
    if re.search(r"\bor\b", visible, re.IGNORECASE):
        raise ValueError("OR is not allowed in scoped graph queries; it could bypass the tenant/session filter")
    if re.search(r"\(\s*(?:[:{]|\))", visible):
        raise ValueError("scoped graph queries must name and label every vertex")
    variables = list(dict.fromkeys(re.findall(r"\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", visible)))
    if not variables:
        raise ValueError("scoped graph queries must use labeled, named vertices")
    clauses = re.findall(r"\bwhere\b(.*?)(?=\breturn\b|\bwith\b|\border\s+by\b|\blimit\b|\bskip\b|\bunion\b|$)", visible, re.IGNORECASE | re.DOTALL)
    terms: set[str] = set()
    for clause in clauses:
        start = 0
        depth = 0
        index = 0
        while index < len(clause):
            if clause[index] == "(":
                depth += 1
            elif clause[index] == ")":
                depth -= 1
            elif depth == 0 and clause[index:index + 3].lower() == "and" \
                    and (index == 0 or not clause[index - 1].isalnum()) \
                    and (index + 3 == len(clause) or not clause[index + 3].isalnum()):
                terms.add(clause[start:index].strip())
                start = index + 3
                index += 2
            index += 1
        terms.add(clause[start:].strip())
    def normalize(term: str) -> str:
        term = re.sub(r"\s+", "", term).lower()
        while term.startswith("(") and term.endswith(")"):
            depth = 0
            wraps = True
            for i, char in enumerate(term):
                depth += (char == "(") - (char == ")")
                if depth == 0 and i != len(term) - 1:
                    wraps = False
                    break
            if not wraps:
                break
            term = term[1:-1]
        return term
    normalized_terms = {normalize(term) for term in terms}
    for variable in variables:
        condition = f"{variable.lower()}.{property_name.lower()}=${parameter_name.lower()}"
        if condition not in normalized_terms:
            raise ValueError(f"missing mandatory filter {variable}.{property_name}=${parameter_name}")
    if property_name == "tenant_id":
        value = str(uuid.UUID(value))
    elif not re.fullmatch(r"[A-Za-z0-9._:@/-]{1,200}", value):
        raise ValueError("configured session ID contains unsupported characters")
    return re.sub(rf"\$\s*{parameter_name}\b", "'" + value + "'", query)


def _run_cypher(graph: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    query, columns = _checked_query(str(args.get("query", "")), args.get("columns"))
    if graph == "rag_knowledge_graph":
        tenant = str(args.get("tenant_id") or os.environ.get("POSTGRES_COMMON_TENANT_ID", ""))
        if not tenant:
            raise ValueError("Set POSTGRES_COMMON_TENANT_ID or pass tenant_id for graph_query")
        query = _scope_query(query, "tenant_id", "tenant_id", tenant)
    else:
        session_id = str(args.get("session_id") or os.environ.get("POSTGRES_COMMON_SESSION_ID", ""))
        if not session_id:
            raise ValueError("Set POSTGRES_COMMON_SESSION_ID or pass session_id for session_graph_query")
        query = _scope_query(query, "session_id", "session_id", session_id)
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute("LOAD 'age'")
        with connection.cursor() as cursor:
            cursor.execute('SET LOCAL search_path = ag_catalog, "$user", public')
            cursor.execute(
                sql.SQL("SELECT * FROM ag_catalog.cypher(%s, %s, NULL) AS ({})").format(sql.SQL(columns)),
                (graph, query),
            )
            rows, truncated = _rows(cursor, 500)
    return {"graph": graph, "columns": [field.strip().split()[0] for field in columns.split(",")], "rows": rows, "truncated": truncated}


def _entity_names(name: str, tenant: str, connect: Callable[[], Any]) -> list[str]:
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
            "SELECT DISTINCT canonical_name FROM public.graph_entity_aliases "
            "WHERE tenant_id=%s::uuid AND (lower(alias)=lower(%s) OR lower(canonical_name)=lower(%s))",
            (tenant, name, name),
            )
            canonical = [row[0] for row in cursor.fetchall()]
            if not canonical:
                return [name]
            cursor.execute(
            "SELECT DISTINCT alias FROM public.graph_entity_aliases WHERE tenant_id=%s::uuid "
            "AND canonical_name=ANY(%s::text[])", (tenant, canonical),
            )
            aliases = [row[0] for row in cursor.fetchall()]
    return list(dict.fromkeys([*canonical, *aliases, name]))


def _valid_evidence_filter(where_suffix: str = "") -> str:
    return (
        "a.validation_status='span_validated' AND c.status='active' AND d.status='active' "
        "AND a.content_hash=encode(digest(c.content,'sha256'),'hex') "
        "AND a.evidence_start < length(c.content) AND a.evidence_end <= length(c.content) "
        "AND substring(c.content FROM a.evidence_start+1 FOR a.evidence_end-a.evidence_start)=a.evidence "
        + where_suffix
    )


def _assertions(args: dict[str, Any], connect: Callable[[], Any], *, fact: bool) -> dict[str, Any]:
    tenant = str(args.get("tenant_id", ""))
    if not tenant:
        raise ValueError("tenant_id is required")
    name = str(args.get("subject" if fact else "name", "")).strip()
    if not name:
        raise ValueError("subject/name must not be empty")
    names = _entity_names(name, tenant, connect)
    if fact:
        predicate = str(args["predicate"])
        temporal = args.get("temporal_scope")
        environment = str(args.get("environment") or "").strip() or None
        sources = args.get("sources") or []
        limit = max(1, min(int(args.get("max_assertions", 200)), 1000))
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                "SELECT a.id, a.subject, a.predicate, a.object, a.polarity, a.temporal_scope, a.source_uri, "
                "a.source_revision, a.evidence, a.evidence_start, a.evidence_end, a.model, a.prompt_version, "
                "a.created_at, d.source, c.id AS chunk_id FROM public.graph_assertions a "
                "JOIN public.chunks c ON c.id=a.chunk_id JOIN public.documents d ON d.id=a.document_id "
                f"WHERE {_valid_evidence_filter()} AND a.tenant_id=%s::uuid AND a.subject=ANY(%s::text[]) "
                "AND a.predicate=%s AND (%s IS NULL OR a.temporal_scope=%s) "
                "AND (%s IS NULL OR lower(coalesce(d.metadata->>'environment',d.metadata->>'env',d.metadata->>'stage',''))=lower(%s)) "
                "AND (cardinality(%s::text[])=0 OR a.source_uri=ANY(%s::text[])) "
                "ORDER BY a.created_at DESC, a.id LIMIT %s",
                (tenant, names, predicate, temporal, temporal, environment, environment, sources, sources, limit),
                )
                columns = [field.name for field in cursor.description]
                rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        for row in rows:
            row["id"] = str(row["id"])
            row["chunk_id"] = str(row["chunk_id"])
            row["created_at"] = row["created_at"].isoformat()
        polarities = {row["polarity"] for row in rows}
        result_status = "unknown" if not rows else "contradictory" if len(polarities) > 1 else "supported" if "positive" in polarities else "refuted"
        return {"status": result_status, "subject": name, "predicate": predicate, "assertions": rows}

    limit = max(1, min(int(args.get("limit", 50)), 200))
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
            "SELECT a.id, a.subject, a.predicate, a.object, a.polarity, a.temporal_scope, a.source_uri, "
            "a.source_revision, a.evidence, a.evidence_start, a.evidence_end, a.model, a.prompt_version, "
            "a.created_at, d.source, c.id AS chunk_id FROM public.graph_assertions a "
            "JOIN public.chunks c ON c.id=a.chunk_id JOIN public.documents d ON d.id=a.document_id "
            f"WHERE {_valid_evidence_filter()} AND a.tenant_id=%s::uuid "
            "AND (a.subject=ANY(%s::text[]) OR a.object=ANY(%s::text[])) "
            "ORDER BY a.created_at DESC, a.id LIMIT %s",
            (tenant, names, names, limit),
            )
            columns = [field.name for field in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    for row in rows:
        row["id"] = str(row["id"])
        row["chunk_id"] = str(row["chunk_id"])
        row["created_at"] = row["created_at"].isoformat()
    return {"entity": name, "aliases": names, "evidence": rows}


def _entity_neighbors(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    tenant = str(args.get("tenant_id", ""))
    if not tenant:
        raise ValueError("tenant_id must be supplied or configured")
    requested = str(args["name"]).strip()
    if not requested:
        raise ValueError("name must not be empty")
    depth = max(1, min(int(args.get("depth", 1)), 2))
    names = _entity_names(requested, tenant, connect)
    with connect() as connection:
        _readonly(connection)
        with connection.cursor() as cursor:
            cursor.execute(
            "SELECT a.subject, a.predicate, a.object, a.polarity, a.evidence, a.source_uri, a.chunk_id "
            "FROM public.graph_assertions a JOIN public.chunks c ON c.id=a.chunk_id "
            "JOIN public.documents d ON d.id=a.document_id "
            f"WHERE {_valid_evidence_filter()} AND a.tenant_id=%s::uuid ORDER BY a.created_at DESC LIMIT 2000",
            (tenant,),
            )
            assertions = cursor.fetchall()
            cursor.execute(
            "SELECT c.id, c.document_id, c.chunk_index, c.content, d.title, d.source "
            "FROM public.graph_entity_aliases x JOIN public.chunks c ON c.id=x.chunk_id "
            "JOIN public.documents d ON d.id=c.document_id WHERE x.tenant_id=%s::uuid "
            "AND lower(x.canonical_name)=ANY(%s::text[]) AND c.status='active' AND d.status='active' "
            "AND EXISTS (SELECT 1 FROM public.graph_assertions a WHERE a.chunk_id=c.id "
            "AND a.tenant_id=x.tenant_id AND a.validation_status='span_validated' "
            "AND a.content_hash=encode(digest(c.content,'sha256'),'hex') "
            "AND a.evidence_start < length(c.content) AND a.evidence_end <= length(c.content) "
            "AND substring(c.content FROM a.evidence_start+1 FOR a.evidence_end-a.evidence_start)=a.evidence) "
            "ORDER BY c.document_id,c.chunk_index LIMIT 200",
            (tenant, [value.lower() for value in names]),
            )
            chunks = cursor.fetchall()
    adjacency: dict[str, set[str]] = {}
    relevant = []
    for subject, predicate, obj, polarity, evidence, source_uri, chunk_id in assertions:
        if polarity != "positive":
            continue
        adjacency.setdefault(subject.lower(), set()).add(obj.lower())
        adjacency.setdefault(obj.lower(), set()).add(subject.lower())
        if subject.lower() in {value.lower() for value in names} or obj.lower() in {value.lower() for value in names}:
            relevant.append({"subject": subject, "predicate": predicate, "object": obj, "evidence": evidence, "source_uri": source_uri, "chunk_id": str(chunk_id)})
    frontier = {value.lower() for value in names}
    visited = set(frontier)
    for _ in range(depth):
        frontier = {next_name for current in frontier for next_name in adjacency.get(current, set()) if next_name not in visited}
        visited.update(frontier)
    neighbors = sorted(visited - {value.lower() for value in names})
    return {
        "entity": requested,
        "depth": depth,
        "neighbors": neighbors,
        "relationships": relevant[:200],
        "chunks": [{"chunk_id": str(row[0]), "document_id": str(row[1]), "chunk_index": row[2], "content": row[3], "title": row[4], "source": row[5]} for row in chunks],
    }


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    if name in {"backfill_graph","extract_chunk_graph"}:
        from graph_extraction import run as run_graph_extraction

        tenant=str(args.get("tenant_id") or os.environ.get("POSTGRES_COMMON_TENANT_ID",""))
        return run_graph_extraction(name,args,connect,tenant)
    if name=="normalize_graph":
        from graph_normalization import run as run_graph_normalization

        return run_graph_normalization(args,connect)
    if name == "graph_query":
        return _run_cypher("rag_knowledge_graph", args, connect)
    if name == "session_graph_query":
        return _run_cypher("session_graph", args, connect)
    if name == "graph_assertion_evidence":
        return _assertions(args, connect, fact=False)
    if name == "resolve_graph_fact":
        return _assertions(args, connect, fact=True)
    if name == "entity_neighbors":
        return _entity_neighbors(args, connect)
    if name == "graph_stats":
        with connect() as connection:
            _readonly(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT (SELECT count(*) FROM public.graph_assertions) AS assertions, "
                           "(SELECT count(*) FROM public.graph_entity_aliases) AS aliases, "
                           "(SELECT count(*) FROM public.graph_extractions) AS extracted_chunks")
                row = cursor.fetchone()
        return {"assertions": row[0], "entity_aliases": row[1], "extracted_chunks": row[2]}
    raise NotImplementedError(f"{name} is not implemented")
