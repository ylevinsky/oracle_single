from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Callable
from uuid import UUID


DATASET_VIEWS = {
    "instance_info": "collector.instance_info",
    "databases": "collector.databases",
    "schemas": "collector.schemas",
    "tables": "collector.tables",
    "columns": "collector.columns",
    "views": "collector.views",
    "procedures": "collector.procedures",
    "parameters": "collector.parameters",
    "indexes": "collector.indexes",
    "index_columns": "collector.index_columns",
    "foreign_keys": "collector.foreign_keys",
    "key_constraints": "collector.key_constraints",
    "check_constraints": "collector.check_constraints",
    "default_constraints": "collector.default_constraints",
    "triggers": "collector.triggers",
    "sequences": "collector.sequences",
    "synonyms": "collector.synonyms",
    "user_types": "collector.user_types",
    "extended_properties": "collector.extended_properties",
    "security_principals": "collector.security_principals",
    "role_members": "collector.role_members",
    "permissions": "collector.permissions",
    "database_files": "collector.database_files",
    "partitions": "collector.partitions",
    "dependencies": "collector.dependencies",
    "query_store_settings": "collector.query_store_settings",
    "query_store_queries": "collector.query_store_queries",
    "active_requests": "collector.active_requests",
    "wait_stats": "collector.wait_stats",
    "index_usage": "collector.index_usage",
}

_FILTER_COLUMNS = {
    "tables": ("schema_name", "table_name"),
    "columns": ("schema_name", "object_name"),
    "views": ("schema_name", "view_name"),
    "procedures": ("schema_name", "procedure_name"),
    "parameters": ("schema_name", "object_name"),
    "indexes": ("schema_name", "object_name"),
    "index_columns": ("schema_name", "object_name"),
    "foreign_keys": ("schema_name", "table_name"),
    "key_constraints": ("schema_name", "table_name"),
    "check_constraints": ("schema_name", "table_name"),
    "default_constraints": ("schema_name", "table_name"),
    "triggers": ("schema_name", "parent_object_name"),
    "sequences": ("schema_name", "sequence_name"),
    "synonyms": ("schema_name", "synonym_name"),
    "user_types": ("schema_name", "type_name"),
    "extended_properties": ("schema_name", "object_name"),
    "partitions": ("schema_name", "object_name"),
    "dependencies": ("referencing_schema", "referencing_entity"),
    "query_store_queries": ("schema_name", "object_name"),
}

_ORDER_COLUMNS = {
    "instance_info": "server_name",
    "databases": "database_name",
    "schemas": "schema_name",
    "tables": "schema_name, table_name",
    "columns": "schema_name, object_name, column_id",
    "views": "schema_name, view_name",
    "procedures": "schema_name, procedure_name",
    "parameters": "schema_name, object_name, parameter_id",
    "indexes": "schema_name, object_name, index_id",
    "index_columns": "schema_name, object_name, index_name, key_ordinal",
    "foreign_keys": "schema_name, table_name, foreign_key_name",
    "key_constraints": "schema_name, table_name, constraint_name",
    "check_constraints": "schema_name, table_name, constraint_name",
    "default_constraints": "schema_name, table_name, constraint_name",
    "triggers": "schema_name, parent_object_name, trigger_name",
    "sequences": "schema_name, sequence_name",
    "synonyms": "schema_name, synonym_name",
    "user_types": "schema_name, type_name",
    "extended_properties": "schema_name, object_name, property_name",
    "security_principals": "principal_type, principal_name",
    "role_members": "role_name, member_name",
    "permissions": "grantee_name, permission_name",
    "database_files": "file_id",
    "partitions": "schema_name, object_name, index_id, partition_number",
    "dependencies": "referencing_schema, referencing_entity, referenced_schema, referenced_entity",
    "query_store_settings": "database_name",
    "query_store_queries": "total_cpu_ms DESC, total_executions DESC, query_id",
    "active_requests": "elapsed_time_ms DESC, session_id",
    "wait_stats": "wait_time_ms DESC, wait_type",
    "index_usage": "user_seeks DESC, user_scans DESC, schema_name, object_name",
}


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return value


def _column_names(description: Any) -> list[str]:
    names: list[str] = []
    for column in description or ():
        name = getattr(column, "name", None)
        names.append(str(name if name is not None else column[0]))
    return names


def run(name: str, args: dict[str, Any], connect: Callable[[], Any]) -> dict[str, Any]:
    """Collect one fixed, read-only dataset through the installed collector views."""
    if name not in DATASET_VIEWS:
        raise ValueError(f"unsupported dataset: {name}")
    if not isinstance(args, dict):
        raise ValueError("args must be an object")

    limit = max(1, min(int(args.get("limit", 100)), 1000))
    schema = args.get("schema")
    object_name = args.get("object_name")
    for label, value in (("schema", schema), ("object_name", object_name)):
        if value is not None and (not isinstance(value, str) or len(value) > 128):
            raise ValueError(f"{label} must be a string of at most 128 characters")

    dataset = DATASET_VIEWS[name]
    query = f"SELECT TOP (%s) * FROM {dataset}"
    params: list[Any] = [limit]
    filter_columns = _FILTER_COLUMNS.get(name)
    if filter_columns:
        schema_column, object_column = filter_columns
        query += f" WHERE (%s IS NULL OR {schema_column} = %s) AND (%s IS NULL OR {object_column} = %s)"
        params.extend((schema, schema, object_name, object_name))
    query += f" ORDER BY {_ORDER_COLUMNS[name]}"

    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, tuple(params))
            columns = _column_names(cursor.description)
            rows = cursor.fetchmany(limit + 1)

    truncated = len(rows) > limit
    output = [
        {column: _json_value(value) for column, value in zip(columns, row, strict=True)}
        for row in rows[:limit]
    ]
    return {"dataset": name, "rows": output, "truncated": truncated}
