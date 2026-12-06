from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Callable
from uuid import UUID


GRAPH_NAME = "session_graph"


def _dict_rows(cursor) -> list[dict[str, Any]]:
    columns = [field.name for field in cursor.description]
    return [
        {key: value.isoformat() if hasattr(value, "isoformat") else str(value) if isinstance(value, UUID) else value
         for key, value in zip(columns, row)}
        for row in cursor.fetchall()
    ]


def project(args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    session_id = args.get("session_id")
    if session_id is not None and not str(session_id).strip():
        raise ValueError("session_id must not be empty")
    rebuild = bool(args.get("rebuild", False))
    filter_sql = " WHERE session_id=%s" if session_id is not None else ""
    filter_args = (session_id,) if session_id is not None else ()
    counts: dict[str, int] = {}
    relationships: dict[str, int] = {}

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("LOAD 'age'")
        cursor.execute('SET LOCAL search_path = ag_catalog, "$user", public')

        def cypher(statement: str) -> None:
            cursor.execute(
                "SELECT * FROM ag_catalog.cypher(%s, %s, NULL) AS (result agtype)",
                (GRAPH_NAME, statement),
            )
            cursor.fetchall()

        if rebuild:
            if session_id is None:
                cypher("MATCH (n) DETACH DELETE n")
            else:
                literal = json.dumps(str(session_id), ensure_ascii=False)
                cypher(f"MATCH (n) WHERE n.session_id={literal} DETACH DELETE n")

        data: dict[str, list[dict[str, Any]]] = {}
        statements = {
            "Session": "SELECT session_id, agent, cwd, git_branch, started_at, ended_at, expires_at, pinned_reason, metadata FROM session_memory.sessions",
            "Turn": "SELECT turn_id, session_id, turn_index, ts, intent, outcome, metadata FROM session_memory.turns",
            "Action": "SELECT action_id, session_id, turn_id, tool, target, ok, duration_ms, metadata FROM session_memory.actions",
            "Failure": "SELECT failure_id, session_id, turn_id, action_id, ts, kind, tool, raw_error, signature, signature_hash, reviewed_at, root_cause, fix_kind, fix_ref, promoted_document_id, metadata FROM session_memory.failures",
        }
        for label, statement in statements.items():
            cursor.execute(statement + filter_sql, filter_args)
            data[label] = _dict_rows(cursor)

        document_ids = list(dict.fromkeys(
            str(row["promoted_document_id"])
            for row in data["Failure"] if row.get("promoted_document_id") is not None
        ))
        if document_ids:
            cursor.execute(
                "SELECT id AS document_id, source, title, metadata FROM public.documents WHERE id=ANY(%s::uuid[])",
                (document_ids,),
            )
            document_rows = _dict_rows(cursor)
        else:
            document_rows = []
        docs_by_id = {str(row["document_id"]): row for row in document_rows}

        nodes: dict[str, list[dict[str, Any]]] = {key: rows for key, rows in data.items()}
        nodes["Improvement"] = []
        nodes["RagDocument"] = []
        for failure in data["Failure"]:
            if failure.get("fix_kind"):
                nodes["Improvement"].append({
                    "key": f"improvement:{failure['failure_id']}",
                    "session_id": failure["session_id"],
                    "failure_id": failure["failure_id"],
                    "fix_kind": failure["fix_kind"],
                    "root_cause": failure.get("root_cause"),
                    "fix_ref": failure.get("fix_ref"),
                })
            document_id = failure.get("promoted_document_id")
            if document_id and str(document_id) in docs_by_id:
                doc = docs_by_id[str(document_id)]
                nodes["RagDocument"].append({
                    "document_id": str(document_id),
                    "session_id": failure["session_id"],
                    "failure_id": failure["failure_id"],
                    "source": doc.get("source"),
                    "title": doc.get("title"),
                })

        node_keys = {
            "Session": "session_id", "Turn": "turn_id", "Action": "action_id",
            "Failure": "failure_id", "Improvement": "key", "RagDocument": "document_id",
        }
        property_names = {
            "Session": ["session_id", "agent", "cwd", "git_branch", "started_at", "ended_at", "expires_at", "pinned_reason", "metadata"],
            "Turn": ["turn_id", "session_id", "turn_index", "ts", "intent", "outcome", "metadata"],
            "Action": ["action_id", "session_id", "turn_id", "tool", "target", "ok", "duration_ms", "metadata"],
            "Failure": ["failure_id", "session_id", "turn_id", "action_id", "ts", "kind", "tool", "raw_error", "signature", "signature_hash", "reviewed_at", "root_cause", "fix_kind", "fix_ref", "promoted_document_id", "metadata"],
            "Improvement": ["key", "session_id", "failure_id", "fix_kind", "root_cause", "fix_ref"],
            "RagDocument": ["document_id", "session_id", "failure_id", "source", "title"],
        }
        for label, rows in nodes.items():
            counts[label] = len(rows)
            for offset in range(0, len(rows), 200):
                batch = [{key: row.get(key) for key in property_names[label]} for row in rows[offset:offset + 200]]
                if not batch:
                    continue
                payload = json.dumps(batch, ensure_ascii=False, default=str, separators=(",", ":"))
                set_properties = ", ".join(f"v.{key}=row.{key}" for key in property_names[label] if key != node_keys[label])
                cypher(
                    f"UNWIND {payload} AS row MERGE (v:{label} {{{node_keys[label]}: row.{node_keys[label]}}}) "
                    f"SET {set_properties} RETURN count(v) AS count"
                )

        turn_ids = {row["turn_id"] for row in data["Turn"]}
        failure_ids = {row["failure_id"] for row in data["Failure"]}
        turns_by_id = {row["turn_id"]: row for row in data["Turn"]}
        relationships_data: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for turn in data["Turn"]:
            relationships_data["HAS_TURN"].append({"key": f"ht:{turn['session_id']}:{turn['turn_id']}", "session_id": turn["session_id"], "source": turn["session_id"], "target": turn["turn_id"]})
        for action in data["Action"]:
            if action.get("turn_id") in turns_by_id and turns_by_id[action["turn_id"]]["session_id"] == action["session_id"]:
                relationships_data["INVOKED"].append({"key": f"iv:{action['turn_id']}:{action['action_id']}", "session_id": action["session_id"], "source": action["turn_id"], "target": action["action_id"]})
        for failure in data["Failure"]:
            if failure.get("turn_id") in turns_by_id and turns_by_id[failure["turn_id"]]["session_id"] == failure["session_id"]:
                relationships_data["PRODUCED"].append({"key": f"pr:{failure['turn_id']}:{failure['failure_id']}", "session_id": failure["session_id"], "source": failure["turn_id"], "target": failure["failure_id"]})
            if failure.get("fix_kind"):
                relationships_data["FIXED_BY"].append({"key": f"fb:{failure['failure_id']}", "session_id": failure["session_id"], "source": failure["failure_id"], "target": f"improvement:{failure['failure_id']}"})
            if failure.get("promoted_document_id") and str(failure["promoted_document_id"]) in docs_by_id:
                relationships_data["LESSON_IN"].append({"key": f"li:{failure['failure_id']}", "session_id": failure["session_id"], "source": failure["failure_id"], "target": str(failure["promoted_document_id"])})

        failures_by_signature: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for failure in data["Failure"]:
            failures_by_signature[str(failure["signature_hash"])].append(failure)
        for matches in failures_by_signature.values():
            for index, left in enumerate(matches):
                for right in matches[index + 1:]:
                    if left["session_id"] != right["session_id"] and left["failure_id"] in failure_ids and right["failure_id"] in failure_ids:
                        relationships_data["SAME_SIGNATURE"].append({"key": f"ss:{left['failure_id']}:{right['failure_id']}", "session_id": left["session_id"], "source": left["failure_id"], "target": right["failure_id"]})

        rel_types = {
            "HAS_TURN": ("Session", "session_id", "Turn", "turn_id"),
            "INVOKED": ("Turn", "turn_id", "Action", "action_id"),
            "PRODUCED": ("Turn", "turn_id", "Failure", "failure_id"),
            "FIXED_BY": ("Failure", "failure_id", "Improvement", "key"),
            "LESSON_IN": ("Failure", "failure_id", "RagDocument", "document_id"),
            "SAME_SIGNATURE": ("Failure", "failure_id", "Failure", "failure_id"),
        }
        for rel, rows in relationships_data.items():
            relationships[rel] = len(rows)
            source_label, source_key, target_label, target_key = rel_types[rel]
            for offset in range(0, len(rows), 200):
                payload = json.dumps(rows[offset:offset + 200], ensure_ascii=False, separators=(",", ":"))
                cypher(
                    f"UNWIND {payload} AS row MATCH (a:{source_label} {{{source_key}: row.source}}) "
                    f"MATCH (b:{target_label} {{{target_key}: row.target}}) "
                    f"MERGE (a)-[r:{rel} {{key: row.key}}]->(b) SET r.session_id=row.session_id RETURN count(r) AS count"
                )

    return {"status": "rebuilt" if rebuild else "projected", "session_id": session_id,
            "vertices": counts, "relationships": relationships}
