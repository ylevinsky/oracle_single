from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sys
from collections.abc import Sequence
from typing import Any

import psycopg2
from psycopg2 import sql
from mcp.server import Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from catalog import ToolSpec, load_catalog


SERVER_NAME = "postgres-common"
_CORE_TOOLS = {
    "cache_answer",
    "delete_document",
    "fetch_neighbors",
    "get_document",
    "get_prompt_template",
    "hybrid_search",
    "full_text_search",
    "fuzzy_search",
    "similarity_search",
    "graph_augmented_search",
    "generate_embedding",
    "evaluate_rag_answers",
    "batch_tools",
    "dedup_data",
    "run_os_command",
    "run_shell_script",
    "set_dotenv_variable",
    "remove_untracked_file",
    "remove_local_git_checkout",
    "git_review_diff",
    "git_commit_and_push",
    "pr_apply_status",
    "prune_claude_md",
    "ensure_developer_cli",
    "uv_venv_rebuild",
    "azure_flexible_server_get",
    "azure_flexible_server_restart",
    "azure_tenant_id",
    "azure_cli_login",
    "install_python_package_all",
    "probe_expert_package",
    "expert_package_config",
    "verify_postgres_param_caps",
    "verify_shared_cache_params",
    "infrastructure_local_worker_status",
    "infrastructure_local_worker_start",
    "infrastructure_local_worker_stop",
    "infrastructure_local_worker_submit",
    "infrastructure_local_pg_tests",
    "infrastructure_staging_e2e_status",
    "infrastructure_staging_e2e_api_status",
    "run_infrastructure_staging_e2e",
    "run_operations_job",
    "run_gcp_storage_headroom",
    "refresh_airflow_postgres_dag",
    "regenerate_pq_workbook",
    "build_e2e_teardown_branches",
    "verify_db_info_passwords",
    "validate_terraform_password_export",
    "export_terraform_password",
    "export_rds_password_from_remote_state",
    "queue_env0_cleanup_plan",
    "safe_redeploy_azure_db",
    "slack_desktop_post",
    "pin_db_live_primary_flags",
    "pin_db_replica_raise_flags",
    "repair_dev_bastion_sdm_ssh",
    "llm_gateway_sync_credentials",
    "run_support_workflow",
    "restart_e2e_from_teardown",
    "run_aws_staging_e2e_cleanup",
    "github_app_private_key",
    "set_db_info_hostname_password",
    "artifact_cli",
    "odp_slides",
    "fix_env0_snapshot_destroy_failure",
    "ssm_run_shell_on_instance",
    "whatsapp_desktop_post",
    "infrastructure_tier_b_admission",
    "list_sdm_connection_pool_hotspots",
    "test_valkey_auth",
    "bonsai_slack_last",
    "enable_aws_shared_cache_redis",
    "enable_aws_catalog_cache",
    "repair_hermes_skill_index",
    "sync_agent_model_catalogs",
    "scope_bot_config",
    "scope_bot_delegation",
    "sync_bot_config",
    "migrate_browser_profile",
    "sdm_login",
    "sdm_readonly_query",
    "encrypt_config_binary_from_file",
    "upload_config_service_config_binary",
    "plan_azure_e2e_destroy_sequence",
    "run_pr_unapproved",
    "run_pr_apply",
    "sync_tool_docs",
    "aws_knowledge_call",
    "aws_knowledge_get_regional_availability",
    "aws_knowledge_list_regions",
    "aws_knowledge_read_documentation",
    "aws_knowledge_retrieve_skill",
    "aws_knowledge_search_documentation",
    "tofu_stack_workspaces",
    "tofu_plan_consequences",
    "tofu_provider_schema_probe",
    "get_pull_request_diff",
    "get_github_actions_job_log",
    "create_pull_request",
    "direct_squash_merge_pr",
    "list_open_authored_prs",
    "post_pr_comment",
    "enable_pr_squash_auto_merge",
    "list_review_threads",
    "reply_to_review_thread",
    "resolve_review_thread",
    "probe_https_trust",
    "git_linearize_branch_onto_base",
    "list_open_prs_not_by_me",
    "lookup_ip_region",
    "confluence_read_page",
    "check_confluent_token",
    "delete_merged_pr_branch",
    "config_service_copy_param_to_yaml",
    "config_service_region_details",
    "config_service_region_param_compare",
    "config_service_secret_match",
    "list_aws_account_regions",
    "ec2_instance_connect_probe",
    "list_organization_ec2_instances",
    "check_aws_cost",
    "get_aws_support_case_communications",
    "capture_aws_rds_primary_flags",
    "check_rds_drift",
    "get_azure_support_ticket_communications",
    "get_gcp_support_case_comments",
    "capture_azure_flexible_primary_flags",
    "describe_rds_instances",
    "get_rds_endpoint",
    "describe_elasticache_endpoints",
    "rds_postgresql_log_auth_failures",
    "rds_endpoints_from_terraform_state",
    "cursor_agent_cli",
    "search_cursor_plugin_config",
    "enforce_cursor_permissions",
    "env0_my_running_deployments",
    "list_env0_environment_deployments",
    "describe_env0_db_drift",
    "describe_env0_deployment_failure",
    "describe_env0_environment_variables",
    "list_env0_db_drifted",
    "list_env0_db_not_approved",
    "check_env0_deployment_gates",
    "check_env0_environment_gates_and_apply",
    "check_gcp_connection_headroom",
    "check_iops_feasibility",
    "check_kms_key_usage",
    "check_pr_subregion_influence_and_apply",
    "claude_plugin_install",
    "cleanup_e2e_aws_staging_servers",
    "cleanup_e2e_azure_staging_servers",
    "align_azure_e2e_source_params",
    "comment_jira_issue",
    "configure_hermes_bots",
    "approve_other_authors_prs",
    "add_db_info_entry",
    "append_ec2_authorized_key_via_ssm",
    "approve_env0_named_destroys",
    "deploy_env0_environment_revision",
    "follow_infrastructure_job",
    "fail_infrastructure_job",
    "resume_infrastructure_job",
    "infrastructure_local_branch_test",
    "announce_pr_approval",
    "slack_bot_send_message",
    "report_not_approved_prs_to_slack",
    "slack_family_auth_check",
    "slack_family_post",
    "slack_family_read",
    "slack_request_and_wait",
    "sonar_pr_diagnostics",
    "run_shared_cache_script",
    "request_pr_approvals",
    "run_confluence_rag_sync",
    "google_slides_get",
    "google_slides_create",
    "google_slides_batch_update",
    "google_slides_fill_two_column",
    "google_drive_find",
    "google_drive_download",
    "google_drive_comments_list",
    "google_drive_delete",
    "google_drive_share",
    "google_drive_upload",
    "google_drive_comment_write",
    "list_azure_support_tickets",
    "create_azure_support_ticket",
    "create_aws_support_case",
    "create_gcp_support_case",
    "onepassword_status",
    "list_gcp_old_network_arch_instances",
    "open_macos_app",
    "request_aws_service_quota_increase",
    "list_e2e_staging_instances",
    "link_azure_support_case_to_jira",
    "open_slack_cli_login_terminal",
    "slack_cli_login",
    "llm_gateway_models",
    "llm_gateway_probe_model",
    "llm_gateway_usage",
    "list_merged_undeployed_prs",
    "list_approved_unmerged_or_unapplied_prs",
    "open_gcloud_login_terminal",
    "restart_launchd_service",
    "repack_table",
    "read_env0_deployment_output",
    "onepassword_service_account",
    "gmail_imap_search",
    "gmail_imap_accounts",
    "gmail_imap_read",
    "gmail_imap_delete_marketing",
    "gmail_imap_delete_old_mail",
    "gmail_imap_empty_spam",
    "gmail_imap_prune_sender",
    "gmail_imap_restore_to_label",
    "gmail_imap_prune_all_domains",
    "gmail_imap_unsubscribe",
    "gmail_imap_unsubscribe_batch",
    "gmail_imap_setup_terminal",
    "gmail_create_app_passwords",
    "get_env0_deployment_actor",
    "fix_brew_path_shadow",
    "inspect_mcp_processes",
    "kill_postgres_mcp",
    "current_local_date",
    "embed_service",
    "evaluation_score",
    "hermes_mem0_backend_check",
    "hermes_cli_run",
    "hermes_profile",
    "hermes_update",
    "hermes_desktop_rebuild",
    "inspect_tcc_prompts",
    "inspect_db_pull_request",
    "inspect_local_postgres_watchdog",
    "inspect_airflow_internet_gates",
    "inspect_airflow_postgres_gates",
    "install_local_postgres_watchdog",
    "mem0_add",
    "mem0_search",
    "check_metric_exists",
    "check_instance_consistency",
    "add_db_entry",
    "remove_db_entry",
    "remove_skill_links",
    "sync_global_skill",
    "sync_global_config",
    "prune_legacy_agent_legacy_symlinks",
    "set_gui_login_env",
    "upgrade_vscode",
    "add_global_hook_and_rule",
    "analyze_parallel_remote",
    "analyze_parallel_remote_status",
    "cursor_plugin_toggle",
    "start_jump_db",
    "bastion_psql",
    "bastion_psql_cancel",
    "bastion_psql_status",
    "update_environment_variables",
    "super_mcp_package",
    "connect_hermes_expert_mcp",
    "disconnect_hermes_default_mcp",
    "run_mcp_weekly_sync",
    "restart_own_super_mcp_router",
    "start_gcp_rdr_instances",
    "sync_profile_skills",
    "audit_global_config",
    "audit_agent_guardrails",
    "storage_plus_30",
    "run_postgres_mcp_smoke",
    "file_text_extract",
    "extract_pdf_text",
    "local_file_copy",
    "local_file_create",
    "local_file_delete",
    "local_file_rename",
    "open_local_file",
    "create_temp_links",
    "ensure_service_deployer_config_link",
    "backup_hermes_sqlite",
    "list_db_entries",
    "list_db_info_entries",
    "db_entry_schema",
    "check_db_info_registration",
    "find_db_instance_references",
    "check_rds_dr_replica_overrides",
    "stock_history",
    "stock_quote",
    "stock_search",
    "ingest_document",
    "list_documents",
    "lookup_qa_cache",
    "vector_search",
}
_SESSION_TOOLS = {
    "propose_mcp_improvements",
    "record_action",
    "record_failure",
    "record_turn",
    "resolve_failure",
    "review_failures",
    "session_retention_status",
    "start_session",
}
_POSTGRES_TOOLS = {
    "analyze_explain_plan",
    "analyze_bloat",
    "analyze_query_joins",
    "analyze_query_indexes",
    "analyze_view_hierarchy",
    "analyze_write_amplification",
    "analyze_join_cardinality",
    "analyze_workload_indexes",
    "diagnose_database_performance",
    "find_seq_scan_queries",
    "generate_schema_diagram",
    "get_schema_info",
    "identify_missing_indexes",
    "index_recommendations",
    "index_tuning_report",
    "analyze_index_usage",
    "analyze_parallel_waits",
    "analyze_performance",
    "audit_database",
    "bloat_check",
    "cache_hit_ratio",
    "capacity_planning",
    "analyze_db_health",
    "connection_stats",
    "connection_pool_optimize",
    "constraint_analysis",
    "pg_vector_performance",
    "cancel_query",
    "terminate_backend",
    "reset_query_stats",
    "pg_cluster_backup_status",
    "run_pg_dumpall",
    "run_pg_cluster_backup",
    "ensure_local_postgres",
    "check_pg_dumpall_url_file",
    "vacuum_parallel",
    "initialize_join_analysis_schema",
    "track_query_execution",
    "enable_extension",
    "ensure_perf_extensions",
    "run_maintenance",
    "fix_bloat",
    "fix_performance",
    "database_size",
    "debug_database",
    "detect_bloat_risk",
    "detect_connection_spike",
    "detect_n_plus_one",
    "detect_query_anomalies",
    "designated_db_readonly_query",
    "diff_designated_db_catalog",
    "copy_designated_db_roles",
    "copy_designated_db_indexes",
    "copy_designated_db_constraints",
    "copy_designated_db_constraints_status",
    "copy_designated_db_table_data",
    "copy_designated_db_database",
    "execute_sql",
    "explain_query",
    "execute_explain",
    "explain_view_flattened",
    "export_query",
    "export_table",
    "get_database_schema_info",
    "get_current_database_info",
    "get_database_conflicts_stats",
    "get_join_graph",
    "get_join_summary",
    "get_index_io_stats",
    "get_lock_monitoring",
    "get_running_vacuum_operations",
    "get_autovacuum_activity",
    "get_autovacuum_status",
    "get_vacuum_effectiveness_analysis",
    "get_table_interactions",
    "get_table_io_stats",
    "get_table_size_info",
    "get_table_schema_info",
    "find_duplicate_indexes",
    "find_unindexed_foreign_keys",
    "find_sensitive_columns",
    "find_unused_objects",
    "index_stats",
    "list_blockers",
    "list_locks",
    "list_connections",
    "list_databases",
    "list_schemas",
    "list_tables",
    "monitor_database",
    "migration_apply",
    "migration_history",
    "migration_init",
    "migration_record",
    "migration_risks",
    "migration_rollback",
    "migration_status",
    "parallel_query_snapshot",
    "parallel_query_history",
    "get_constraints",
    "get_async_io_status",
    "get_enums",
    "get_functions",
    "get_heavy_queries_by_cpu",
    "get_heavy_queries_by_io",
    "get_object_details",
    "get_per_backend_io_stats",
    "get_rls_policies",
    "get_comments",
    "get_top_queries",
    "get_triggers",
    "get_user_list",
    "get_wait_events",
    "get_wal_status",
    "recovery_status",
    "get_wal_summarizer_status",
    "check_replica_lag",
    "list_active_queries",
    "list_objects",
    "search_objects",
    "server_version",
    "show_settings",
    "get_pg_stat_monitor_recent_queries",
    "pg_partman_analyze_partition_health",
    "pg_partman_check_default",
    "pg_partman_show_partitions",
    "pg_partman_show_config",
    "pg_kcache_database_stats",
    "pg_kcache_query_stats",
    "pg_kcache_resource_analysis",
    "pg_kcache_top_cpu",
    "pg_kcache_top_io",
    "postgres_performance_advisor",
    "recommend_index_types",
    "dependency_graph",
    "cascade_simulator",
    "partition_strategy_suggest",
    "performance_baseline",
    "why_is_this_slow",
    "get_user_functions_stats",
    "k8s_find_namespace_contexts",
    "k8s_deployment_status",
    "k8s_pod_logs",
    "k8s_rollout_restart",
    "replication_status",
    "table_sizes",
    "table_stats",
    "unused_indexes",
    "vacuum_stats",
    "query",
    "query_plan_stats",
    "query_plan_compare",
    "recommend_indexes",
    "read_pg_stat_io",
    "seq_scan_tables",
    "summarize_table",
    "schema_snapshot",
    "system_health",
    "statement_scan_audit",
    "topological_sort",
    "uptime",
}
_GRAPH_TOOLS = {
    "backfill_graph",
    "entity_neighbors",
    "extract_chunk_graph",
    "graph_assertion_evidence",
    "graph_query",
    "graph_stats",
    "normalize_graph",
    "project_session_graph",
    "resolve_graph_fact",
    "session_graph_query",
}


def _connection() -> dict[str, Any]:
    """Resolve the saved PostgreSQL record without printing credentials."""
    root = os.environ.get("ORACLE_SINGLE_ROOT")
    if root:
        root_path = os.path.abspath(root)
    else:
        root_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config_path = os.path.join(root_path, ".db", "connections.json")
    try:
        with open(config_path, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot load saved database connections: {exc}") from exc
    connections = document.get("connections")
    if not isinstance(connections, dict):
        raise RuntimeError("connections.json must contain a connections object")
    name = os.environ.get("POSTGRES_COMMON_CONNECTION", "local_rag")
    record = connections.get(name)
    if not isinstance(record, dict):
        raise RuntimeError(f"Saved PostgreSQL connection '{name}' is not configured")
    required = ("engine", "host", "port", "database", "username", "password")
    missing = [field for field in required if record.get(field) in (None, "")]
    if missing:
        raise RuntimeError(f"Saved PostgreSQL connection '{name}' is incomplete: {', '.join(missing)}")
    if str(record["engine"]).lower() != "postgresql":
        raise RuntimeError(f"Saved connection '{name}' is not PostgreSQL")
    return record


def _connect():
    record = _connection()
    return psycopg2.connect(
        host=record["host"], port=record["port"], dbname=record["database"],
        user=record["username"], password=record["password"],
        sslmode=record.get("sslmode", "prefer"), connect_timeout=10,
    )


def _tenant(args: dict[str, Any]) -> str:
    value = args.get("tenant_id") or os.environ.get("POSTGRES_COMMON_TENANT_ID")
    if not value:
        raise ValueError("Set POSTGRES_COMMON_TENANT_ID or pass tenant_id")
    return str(value)


def _embed(texts: Sequence[str]) -> list[list[float]]:
    """Call a configured OpenAI-compatible embedding endpoint."""
    import urllib.request

    endpoint = os.environ.get("POSTGRES_COMMON_EMBEDDING_URL", "").strip()
    if not endpoint:
        raise RuntimeError("POSTGRES_COMMON_EMBEDDING_URL is not configured")
    model = os.environ.get("POSTGRES_COMMON_EMBEDDING_MODEL", "Qwen3-Embedding-0.6B")
    payload = json.dumps({"model": model, "input": list(texts)}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    api_key = os.environ.get("POSTGRES_COMMON_EMBEDDING_API_KEY", "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    vectors = [item["embedding"] for item in sorted(data["data"], key=lambda row: row.get("index", 0))]
    if len(vectors) != len(texts) or any(len(vector) != 1536 for vector in vectors):
        raise RuntimeError("Embedding service must return one 1536-dimensional vector per input")
    return vectors


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(format(float(value), ".9g") for value in vector) + "]"


def _sanitize_error(value: str) -> str:
    value = re.sub(r"(?i)[\"']?\b(password|passwd|token|api[_-]?key|secret|authorization)\b[\"']?\s*[:=]\s*[\"']?([^\s,;\"']+)", r"\1=[REDACTED]", value)
    value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", value)
    return re.sub(r"(://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", value)


def _chunks(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("chunk_size must be positive and overlap must be smaller than chunk_size")
    result: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            boundary = text.rfind("\n", start, end)
            if boundary > start + size // 2:
                end = boundary
        result.append(text[start:end])
        if end == len(text):
            break
        start = max(start + 1, end - overlap)
    return result or [""]


def _rerank_by_bm25(query: str, rows: list[tuple[Any, ...]], limit: int) -> list[tuple[Any, ...]]:
    """Rerank retrieved chunks with a bounded, dependency-free BM25 pass."""
    token_pattern = re.compile(r"[\w]+", re.UNICODE)
    query_terms = token_pattern.findall(query.casefold())
    if not query_terms or not rows:
        return rows[:limit]
    documents = [token_pattern.findall(str(row[3]).casefold()) for row in rows]
    doc_freq: dict[str, int] = {}
    for tokens in documents:
        for term in set(tokens):
            doc_freq[term] = doc_freq.get(term, 0) + 1
    average_length = sum(map(len, documents)) / max(1, len(documents))
    total = len(documents)
    scored: list[tuple[float, int, tuple[Any, ...]]] = []
    for index, (row, tokens) in enumerate(zip(rows, documents, strict=True)):
        frequencies: dict[str, int] = {}
        for term in tokens:
            frequencies[term] = frequencies.get(term, 0) + 1
        score = 0.0
        for term in query_terms:
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            inverse_frequency = math.log1p(
                (total - doc_freq.get(term, 0) + 0.5) / (doc_freq.get(term, 0) + 0.5)
            )
            denominator = frequency + 1.2 * (
                1.0 - 0.75 + 0.75 * len(tokens) / max(1.0, average_length)
            )
            score += inverse_frequency * frequency * 2.2 / denominator
        scored.append((score, -index, row))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [row for _score, _index, row in scored[:limit]]


def _run_core(spec: ToolSpec, args: dict[str, Any]) -> dict[str, Any]:
    if spec.name == "get_prompt_template":
        from pg_ops_template_tools import get_prompt_template

        return get_prompt_template(args)
    if spec.name in _SESSION_TOOLS:
        return _run_session(spec.name, args)
    if spec.name in _POSTGRES_TOOLS:
        from postgres_tools import run

        return run(spec.name, args, _connect)
    if spec.name in _GRAPH_TOOLS:
        if spec.name in {"backfill_graph", "extract_chunk_graph"}:
            from graph_extraction import run as run_graph_extraction

            return run_graph_extraction(spec.name,args,_connect,_tenant(args))
        if spec.name == "normalize_graph":
            from graph_normalization import run as run_graph_normalization

            return run_graph_normalization(args,_connect)
        if spec.name == "project_session_graph":
            from session_projection import project

            return project(args, _connect)
        from graph_tools import run

        return run(spec.name, args, _connect)
    if spec.name == "ensure_service_deployer_config_link":
        from local_link_tools import ensure_service_deployer_config_link

        return ensure_service_deployer_config_link(args)
    if spec.name == "env0_my_running_deployments":
        from env0_tools import env0_my_running_deployments

        return env0_my_running_deployments(args)
    if spec.name == "get_env0_deployment_actor":
        from env0_tools import get_env0_deployment_actor

        return get_env0_deployment_actor(args)
    if spec.name == "list_env0_environment_deployments":
        from env0_tools import list_env0_environment_deployments

        return list_env0_environment_deployments(args)
    if spec.name in {"describe_env0_db_drift", "describe_env0_deployment_failure", "read_env0_deployment_output"}:
        from env0_tools import describe_env0_db_drift, describe_env0_deployment_failure, read_env0_deployment_output

        return {"describe_env0_db_drift": describe_env0_db_drift,
                "describe_env0_deployment_failure": describe_env0_deployment_failure,
                "read_env0_deployment_output": read_env0_deployment_output}[spec.name](args)
    if spec.name == "describe_env0_environment_variables":
        from env0_tools import describe_env0_environment_variables

        return describe_env0_environment_variables(args)
    if spec.name == "list_env0_db_drifted":
        from env0_tools import list_env0_db_drifted

        return list_env0_db_drifted(args)
    if spec.name == "list_env0_db_not_approved":
        from env0_tools import list_env0_db_not_approved

        return list_env0_db_not_approved(args)
    if spec.name == "check_env0_deployment_gates":
        from env0_tools import check_env0_deployment_gates

        return check_env0_deployment_gates(args)
    if spec.name == "check_env0_environment_gates_and_apply":
        from env0_tools import check_env0_environment_gates_and_apply

        return check_env0_environment_gates_and_apply(args)
    if spec.name == "approve_env0_named_destroys":
        from env0_tools import approve_env0_named_destroys

        return approve_env0_named_destroys(args)
    if spec.name == "deploy_env0_environment_revision":
        from env0_tools import deploy_env0_environment_revision

        return deploy_env0_environment_revision(args)
    if spec.name in {"follow_infrastructure_job", "fail_infrastructure_job", "resume_infrastructure_job"}:
        from infrastructure_jobs_tools import (fail_infrastructure_job, follow_infrastructure_job,
                                                resume_infrastructure_job)

        handlers={"follow_infrastructure_job":follow_infrastructure_job,
                  "fail_infrastructure_job":fail_infrastructure_job,
                  "resume_infrastructure_job":resume_infrastructure_job}
        return handlers[spec.name](args)
    if spec.name == "run_infrastructure_staging_e2e":
        from infrastructure_staging_e2e_tools import run_infrastructure_staging_e2e

        return run_infrastructure_staging_e2e(args)
    if spec.name == "run_operations_job":
        from operations_job_tools import run_operations_job

        return run_operations_job(args)
    if spec.name == "run_gcp_storage_headroom":
        from gcp_storage_headroom_tools import run_gcp_storage_headroom

        return run_gcp_storage_headroom(args)
    if spec.name == "check_gcp_connection_headroom":
        from gcp_connection_tools import check_gcp_connection_headroom

        return check_gcp_connection_headroom(args)
    if spec.name == "check_iops_feasibility":
        from iops_feasibility_tools import check_iops_feasibility

        return check_iops_feasibility(args)
    if spec.name == "check_kms_key_usage":
        from aws_kms_tools import check_kms_key_usage

        return check_kms_key_usage(args)
    if spec.name == "append_ec2_authorized_key_via_ssm":
        from ec2_authorized_key_tools import append_ec2_authorized_key_via_ssm

        return append_ec2_authorized_key_via_ssm(args)
    if spec.name == "check_pr_subregion_influence_and_apply":
        from pr_subregion_tools import check_pr_subregion_influence_and_apply

        return check_pr_subregion_influence_and_apply(args)
    if spec.name == "claude_plugin_install":
        from claude_plugin_tools import claude_plugin_install

        return claude_plugin_install(args)
    if spec.name == "cleanup_e2e_aws_staging_servers":
        from aws_staging_cleanup_tools import cleanup_e2e_aws_staging_servers

        return cleanup_e2e_aws_staging_servers(args)
    if spec.name == "run_aws_staging_e2e_cleanup":
        from aws_staging_cleanup_tools import run_aws_staging_e2e_cleanup

        return run_aws_staging_e2e_cleanup(args)
    if spec.name == "github_app_private_key":
        from github_app_key_tools import github_app_private_key

        return github_app_private_key(args)
    if spec.name == "set_db_info_hostname_password":
        from db_info_hostname_password_tools import set_db_info_hostname_password

        return set_db_info_hostname_password(args)
    if spec.name == "artifact_cli":
        from artifact_cli_tools import artifact_cli

        return artifact_cli(args)
    if spec.name == "odp_slides":
        from odp_slides_tools import odp_slides

        return odp_slides(args)
    if spec.name == "fix_env0_snapshot_destroy_failure":
        from env0_snapshot_repair_tools import fix_env0_snapshot_destroy_failure

        return fix_env0_snapshot_destroy_failure(args)
    if spec.name == "ssm_run_shell_on_instance":
        from ssm_shell_tools import ssm_run_shell_on_instance

        return ssm_run_shell_on_instance(args)
    if spec.name == "whatsapp_desktop_post":
        from whatsapp_desktop_tools import whatsapp_desktop_post

        return whatsapp_desktop_post(args)
    if spec.name == "cleanup_e2e_azure_staging_servers":
        from azure_staging_tools import cleanup_e2e_azure_staging_servers

        return cleanup_e2e_azure_staging_servers(args)
    if spec.name == "plan_azure_e2e_destroy_sequence":
        from azure_staging_tools import plan_azure_e2e_destroy_sequence

        return plan_azure_e2e_destroy_sequence(args)
    if spec.name == "run_pr_unapproved":
        from pr_automation_tools import run_pr_unapproved

        return run_pr_unapproved(args)
    if spec.name == "run_pr_apply":
        from pr_automation_tools import run_pr_apply

        return run_pr_apply(args)
    if spec.name == "align_azure_e2e_source_params":
        from azure_staging_tools import align_azure_e2e_source_params

        return align_azure_e2e_source_params(args)
    if spec.name == "comment_jira_issue":
        from jira_tools import comment_jira_issue

        return comment_jira_issue(args)
    if spec.name == "configure_hermes_bots":
        from hermes_profile_tools import configure_hermes_bots

        return configure_hermes_bots(args)
    if spec.name == "fix_brew_path_shadow":
        from brew_tools import fix_brew_path_shadow

        return fix_brew_path_shadow(args)
    if spec.name == "backup_hermes_sqlite":
        from hermes_backup_tools import run as run_hermes_backup

        return run_hermes_backup(args)
    if spec.name == "hermes_profile":
        from hermes_profile_tools import hermes_profile

        return hermes_profile(args)
    if spec.name == "hermes_update":
        from hermes_update_tools import hermes_update

        return hermes_update(args)
    if spec.name == "hermes_cli_run":
        from hermes_cli_tools import hermes_cli_run

        return hermes_cli_run(args)
    if spec.name == "hermes_desktop_rebuild":
        from hermes_desktop_tools import hermes_desktop_rebuild

        return hermes_desktop_rebuild(args)
    if spec.name == "inspect_tcc_prompts":
        from macos_tcc_tools import inspect_tcc_prompts

        return inspect_tcc_prompts(args)
    if spec.name == "inspect_local_postgres_watchdog":
        from macos_watchdog_tools import inspect_local_postgres_watchdog

        return inspect_local_postgres_watchdog(args)
    if spec.name == "install_local_postgres_watchdog":
        from macos_watchdog_tools import install_local_postgres_watchdog

        return install_local_postgres_watchdog(args)
    if spec.name == "restart_launchd_service":
        from macos_watchdog_tools import restart_launchd_service

        return restart_launchd_service(args)
    if spec.name == "repack_table":
        from pg_repack_tools import repack_table

        return repack_table(args)
    if spec.name in {"inspect_airflow_internet_gates", "inspect_airflow_postgres_gates"}:
        from airflow_gate_tools import inspect_airflow_internet_gates, inspect_airflow_postgres_gates

        return {"inspect_airflow_internet_gates": inspect_airflow_internet_gates,
                "inspect_airflow_postgres_gates": inspect_airflow_postgres_gates}[spec.name](args)
    if spec.name == "refresh_airflow_postgres_dag":
        from airflow_dag_tools import refresh_airflow_postgres_dag

        return refresh_airflow_postgres_dag(args)
    if spec.name == "regenerate_pq_workbook":
        from pq_workbook_tools import regenerate_pq_workbook

        return regenerate_pq_workbook(args)
    if spec.name == "build_e2e_teardown_branches":
        from e2e_teardown_branch_tools import build_e2e_teardown_branches

        return build_e2e_teardown_branches(args)
    if spec.name == "verify_db_info_passwords":
        from db_info_password_tools import verify_db_info_passwords

        return verify_db_info_passwords(args)
    if spec.name in {"validate_terraform_password_export", "export_terraform_password", "export_rds_password_from_remote_state"}:
        from terraform_password_export_tools import export_rds_password_from_remote_state, export_terraform_password, validate_terraform_password_export

        return {"validate_terraform_password_export": validate_terraform_password_export,
                "export_terraform_password": export_terraform_password,
                "export_rds_password_from_remote_state": export_rds_password_from_remote_state}[spec.name](args)
    if spec.name == "queue_env0_cleanup_plan":
        from env0_cleanup_plan_tools import queue_env0_cleanup_plan

        return queue_env0_cleanup_plan(args)
    if spec.name == "safe_redeploy_azure_db":
        from azure_safe_redeploy_tools import safe_redeploy_azure_db

        return safe_redeploy_azure_db(args)
    if spec.name == "slack_desktop_post":
        from slack_desktop_tools import slack_desktop_post

        return slack_desktop_post(args)
    if spec.name in {"pin_db_live_primary_flags", "pin_db_replica_raise_flags"}:
        from pinned_db_flags_tools import pin_db_live_primary_flags, pin_db_replica_raise_flags

        return {"pin_db_live_primary_flags": pin_db_live_primary_flags,
                "pin_db_replica_raise_flags": pin_db_replica_raise_flags}[spec.name](args)
    if spec.name == "repair_dev_bastion_sdm_ssh":
        from dev_bastion_sdm_tools import repair_dev_bastion_sdm_ssh

        return repair_dev_bastion_sdm_ssh(args)
    if spec.name == "llm_gateway_sync_credentials":
        from llm_gateway_sync_tools import llm_gateway_sync_credentials

        return llm_gateway_sync_credentials(args)
    if spec.name == "run_support_workflow":
        from support_workflow_tools import run_support_workflow

        return run_support_workflow(args)
    if spec.name == "restart_e2e_from_teardown":
        from restart_e2e_teardown_tools import restart_e2e_from_teardown

        return restart_e2e_from_teardown(args)
    if spec.name in {"list_db_entries", "list_db_info_entries", "db_entry_schema", "check_db_info_registration", "find_db_instance_references", "check_instance_consistency", "check_rds_dr_replica_overrides"}:
        from database_registry_tools import check_db_info_registration, check_instance_consistency, check_rds_dr_replica_overrides, db_entry_schema, find_db_instance_references, list_db_entries, list_db_info_entries

        handler={"list_db_entries":list_db_entries,"list_db_info_entries":list_db_info_entries,
                 "db_entry_schema":db_entry_schema,"check_db_info_registration":check_db_info_registration,
                 "find_db_instance_references":find_db_instance_references,"check_rds_dr_replica_overrides":check_rds_dr_replica_overrides,
                 "check_instance_consistency":check_instance_consistency}[spec.name]
        return handler(args)
    if spec.name in {"add_db_entry", "remove_db_entry", "add_db_info_entry"}:
        from database_registry_write_tools import add_db_entry, add_db_info_entry, remove_db_entry

        return {"add_db_entry": add_db_entry, "remove_db_entry": remove_db_entry,
                "add_db_info_entry": add_db_info_entry}[spec.name](args)
    if spec.name in {"mem0_add", "mem0_search"}:
        from mem0_tools import run as run_mem0

        return run_mem0(spec.name, args)
    if spec.name == "check_metric_exists":
        from coralogix_tools import check_metric_exists

        return check_metric_exists(args)
    if spec.name == "remove_skill_links":
        from skill_tools import remove_skill_links

        return remove_skill_links(args)
    if spec.name == "sync_global_skill":
        from skill_tools import sync_global_skill

        return sync_global_skill(args)
    if spec.name == "sync_global_config":
        from global_config_sync import sync_global_config

        return sync_global_config(args)
    if spec.name == "prune_legacy_agent_legacy_symlinks":
        from skill_tools import prune_legacy_agent_legacy_symlinks

        return prune_legacy_agent_legacy_symlinks(args)
    if spec.name == "set_gui_login_env":
        from windows_environment_tools import set_gui_login_env

        return set_gui_login_env(args)
    if spec.name == "upgrade_vscode":
        from vscode_tools import upgrade_vscode

        return upgrade_vscode(args)
    if spec.name == "add_global_hook_and_rule":
        from global_hook_rule_tools import add_global_hook_and_rule

        return add_global_hook_and_rule(args)
    if spec.name in {"analyze_parallel_remote", "analyze_parallel_remote_status"}:
        from analyze_parallel_remote_tools import analyze_parallel_remote, analyze_parallel_remote_status

        return {"analyze_parallel_remote": analyze_parallel_remote,
                "analyze_parallel_remote_status": analyze_parallel_remote_status}[spec.name](args)
    if spec.name == "cursor_plugin_toggle":
        from cursor_plugin_tools import cursor_plugin_toggle

        return cursor_plugin_toggle(args)
    if spec.name == "start_jump_db":
        from start_jump_db_tools import start_jump_db

        return start_jump_db(args)
    if spec.name in {"bastion_psql", "bastion_psql_cancel", "bastion_psql_status"}:
        from bastion_psql_tools import bastion_psql, bastion_psql_cancel, bastion_psql_status

        return {"bastion_psql": bastion_psql,
                "bastion_psql_cancel": bastion_psql_cancel,
                "bastion_psql_status": bastion_psql_status}[spec.name](args)
    if spec.name == "update_environment_variables":
        from environment_sync_tools import update_environment_variables

        return update_environment_variables(args)
    if spec.name == "super_mcp_package":
        from super_mcp_package_tools import super_mcp_package

        return super_mcp_package(args)
    if spec.name == "connect_hermes_expert_mcp":
        from hermes_mcp_profile_tools import connect_hermes_expert_mcp

        return connect_hermes_expert_mcp(args)
    if spec.name == "disconnect_hermes_default_mcp":
        from hermes_mcp_profile_tools import disconnect_hermes_default_mcp

        return disconnect_hermes_default_mcp(args)
    if spec.name == "run_mcp_weekly_sync":
        from mcp_weekly_sync_tools import run_mcp_weekly_sync

        return run_mcp_weekly_sync(args)
    if spec.name == "restart_own_super_mcp_router":
        from router_restart_tools import restart_own_super_mcp_router

        return restart_own_super_mcp_router(args)
    if spec.name == "start_gcp_rdr_instances":
        from gcp_rdr_tools import start_gcp_rdr_instances

        return start_gcp_rdr_instances(args)
    if spec.name == "sync_profile_skills":
        from skill_tools import sync_profile_skills

        return sync_profile_skills(args)
    if spec.name == "audit_global_config":
        from agent_config_tools import audit_global_config

        return audit_global_config(args)
    if spec.name == "audit_agent_guardrails":
        from agent_config_tools import audit_agent_guardrails

        return audit_agent_guardrails(args)
    if spec.name in {"stock_history", "stock_quote", "stock_search"}:
        from market_tools import run as run_market_tool

        return run_market_tool(spec.name,args)
    if spec.name == "create_temp_links":
        from local_link_tools import run as run_local_links

        return run_local_links(args)
    if spec.name == "remove_local_git_checkout":
        from checkout_tools import remove_local_git_checkout

        return remove_local_git_checkout(args)
    if spec.name in {"git_review_diff", "git_commit_and_push"}:
        from git_tools import git_commit_and_push, git_review_diff

        return git_review_diff(args) if spec.name == "git_review_diff" else git_commit_and_push(args)
    if spec.name == "pr_apply_status":
        from pr_tools import pr_apply_status

        return pr_apply_status(args)
    if spec.name == "prune_claude_md":
        from markdown_tools import prune_claude_md

        return prune_claude_md(args)
    if spec.name == "ensure_developer_cli":
        from developer_tools import ensure_developer_cli

        return ensure_developer_cli(args)
    if spec.name == "uv_venv_rebuild":
        from environment_tools import uv_venv_rebuild

        return uv_venv_rebuild(args)
    if spec.name in {"azure_flexible_server_get", "azure_flexible_server_restart", "azure_tenant_id", "azure_cli_login"}:
        from azure_tools import azure_cli_login, azure_flexible_server_get, azure_flexible_server_restart, azure_tenant_id

        handler = {"azure_flexible_server_get": azure_flexible_server_get,
                   "azure_flexible_server_restart": azure_flexible_server_restart,
                   "azure_tenant_id": azure_tenant_id,
                   "azure_cli_login": azure_cli_login}[spec.name]
        return handler(args)
    if spec.name == "install_python_package_all":
        from python_package_tools import install_python_package_all

        return install_python_package_all(args)
    if spec.name == "probe_expert_package":
        from python_package_tools import probe_expert_package

        return probe_expert_package(args)
    if spec.name == "expert_package_config":
        from expert_package_config_tools import expert_package_config

        return expert_package_config(args)
    if spec.name == "verify_postgres_param_caps":
        from postgres_param_caps_tools import verify_postgres_param_caps

        return verify_postgres_param_caps(args)
    if spec.name == "verify_shared_cache_params":
        from shared_cache_tools import verify_shared_cache_params

        return verify_shared_cache_params(args)
    if spec.name == "infrastructure_local_worker_status":
        from infrastructure_worker_tools import infrastructure_local_worker_status

        return infrastructure_local_worker_status(args)
    if spec.name == "infrastructure_local_worker_start":
        from infrastructure_worker_tools import infrastructure_local_worker_start

        return infrastructure_local_worker_start(args)
    if spec.name == "infrastructure_local_worker_stop":
        from infrastructure_worker_tools import infrastructure_local_worker_stop

        return infrastructure_local_worker_stop(args)
    if spec.name == "infrastructure_local_worker_submit":
        from infrastructure_worker_tools import infrastructure_local_worker_submit

        return infrastructure_local_worker_submit(args)
    if spec.name == "infrastructure_local_pg_tests":
        from infrastructure_local_test_tools import infrastructure_local_pg_tests

        return infrastructure_local_pg_tests(args)
    if spec.name == "infrastructure_local_branch_test":
        from infrastructure_local_test_tools import infrastructure_local_branch_test

        return infrastructure_local_branch_test(args)
    if spec.name in {"infrastructure_staging_e2e_status", "infrastructure_staging_e2e_api_status"}:
        from staging_e2e_status_tools import infrastructure_staging_e2e_api_status, infrastructure_staging_e2e_status

        handlers = {"infrastructure_staging_e2e_status": infrastructure_staging_e2e_status,
                    "infrastructure_staging_e2e_api_status": infrastructure_staging_e2e_api_status}
        return handlers[spec.name](args)
    if spec.name == "infrastructure_tier_b_admission":
        from infrastructure_tier_b_tools import infrastructure_tier_b_admission

        return infrastructure_tier_b_admission(args)
    if spec.name == "list_sdm_connection_pool_hotspots":
        from sdm_pool_hotspots_tools import list_sdm_connection_pool_hotspots

        return list_sdm_connection_pool_hotspots(args)
    if spec.name == "test_valkey_auth":
        from valkey_auth_tools import test_valkey_auth

        return test_valkey_auth(args)
    if spec.name == "enable_aws_shared_cache_redis":
        from shared_cache_tools import enable_aws_shared_cache_redis

        return enable_aws_shared_cache_redis(args)
    if spec.name == "enable_aws_catalog_cache":
        from shared_cache_tools import enable_aws_catalog_cache

        return enable_aws_catalog_cache(args)
    if spec.name == "repair_hermes_skill_index":
        from hermes_skill_index_tools import repair_hermes_skill_index

        return repair_hermes_skill_index(args)
    if spec.name == "sync_agent_model_catalogs":
        from model_catalog_tools import sync_agent_model_catalogs

        return sync_agent_model_catalogs(args)
    if spec.name in {"scope_bot_config", "scope_bot_delegation", "sync_bot_config"}:
        from bot_config_tools import scope_bot_config, scope_bot_delegation, sync_bot_config

        handlers={"scope_bot_config":scope_bot_config,
                  "scope_bot_delegation":scope_bot_delegation,
                  "sync_bot_config":sync_bot_config}
        return handlers[spec.name](args)
    if spec.name == "migrate_browser_profile":
        from browser_profile_tools import migrate_browser_profile

        return migrate_browser_profile(args)
    if spec.name == "sdm_login":
        from strongdm_tools import sdm_login

        return sdm_login(args)
    if spec.name == "sdm_readonly_query":
        from sdm_readonly_tools import sdm_readonly_query

        return sdm_readonly_query(args)
    if spec.name in {"encrypt_config_binary_from_file", "upload_config_service_config_binary"}:
        from config_binary_tools import encrypt_config_binary_from_file, upload_config_service_config_binary

        handlers={"encrypt_config_binary_from_file":encrypt_config_binary_from_file,
                  "upload_config_service_config_binary":upload_config_service_config_binary}
        return handlers[spec.name](args)
    if spec.name == "sync_tool_docs":
        from tool_docs_sync import sync_tool_docs

        return sync_tool_docs(args)
    if spec.name.startswith("aws_knowledge_"):
        from aws_knowledge_tools import run as run_aws_knowledge

        return run_aws_knowledge(spec.name, args)
    if spec.name == "tofu_stack_workspaces":
        from tofu_tools import tofu_stack_workspaces

        return tofu_stack_workspaces(args)
    if spec.name == "tofu_plan_consequences":
        from tofu_tools import tofu_plan_consequences

        return tofu_plan_consequences(args)
    if spec.name == "tofu_provider_schema_probe":
        from tofu_tools import tofu_provider_schema_probe

        return tofu_provider_schema_probe(args)
    if spec.name in {"get_pull_request_diff", "get_github_actions_job_log", "create_pull_request", "direct_squash_merge_pr", "list_open_authored_prs", "post_pr_comment", "enable_pr_squash_auto_merge", "list_open_prs_not_by_me", "approve_other_authors_prs", "list_merged_undeployed_prs", "list_approved_unmerged_or_unapplied_prs", "request_pr_approvals"}:
        from github_cli_tools import approve_other_authors_prs, create_pull_request, direct_squash_merge_pr, enable_pr_squash_auto_merge, get_github_actions_job_log, get_pull_request_diff, list_approved_unmerged_or_unapplied_prs, list_merged_undeployed_prs, list_open_authored_prs, list_open_prs_not_by_me, post_pr_comment, request_pr_approvals

        handler={"get_pull_request_diff":get_pull_request_diff,
                 "get_github_actions_job_log":get_github_actions_job_log,
                 "create_pull_request":create_pull_request,
                 "direct_squash_merge_pr":direct_squash_merge_pr,
                 "list_open_authored_prs":list_open_authored_prs,
                 "list_merged_undeployed_prs":list_merged_undeployed_prs,
                 "list_approved_unmerged_or_unapplied_prs":list_approved_unmerged_or_unapplied_prs,
                 "list_open_prs_not_by_me":list_open_prs_not_by_me,
                 "approve_other_authors_prs":approve_other_authors_prs,
                 "post_pr_comment":post_pr_comment,
                 "request_pr_approvals":request_pr_approvals,
                 "enable_pr_squash_auto_merge":enable_pr_squash_auto_merge}[spec.name]
        return handler(args)
    if spec.name in {"announce_pr_approval", "slack_bot_send_message", "report_not_approved_prs_to_slack", "slack_family_auth_check", "slack_family_post", "slack_family_read", "slack_request_and_wait", "bonsai_slack_last"}:
        from slack_tools import (announce_pr_approval, report_not_approved_prs_to_slack,
                                 slack_bot_send_message, slack_family_auth_check,
                                 slack_family_post, slack_family_read, slack_request_and_wait,
                                 bonsai_slack_last)

        return {"announce_pr_approval": announce_pr_approval,
                "slack_bot_send_message": slack_bot_send_message,
                "report_not_approved_prs_to_slack": report_not_approved_prs_to_slack,
                "slack_family_auth_check": slack_family_auth_check,
                "slack_family_post": slack_family_post,
                "slack_family_read": slack_family_read,
                "slack_request_and_wait": slack_request_and_wait,
                "bonsai_slack_last": bonsai_slack_last}[spec.name](args)
    if spec.name == "sonar_pr_diagnostics":
        from sonar_tools import sonar_pr_diagnostics

        return sonar_pr_diagnostics(args)
    if spec.name == "run_shared_cache_script":
        from shared_cache_tools import run_shared_cache_script

        return run_shared_cache_script(args)
    if spec.name == "inspect_db_pull_request":
        from pr_db_inspection import inspect_db_pull_request

        return inspect_db_pull_request(args)
    if spec.name in {"list_review_threads", "reply_to_review_thread", "resolve_review_thread"}:
        from github_review_tools import list_review_threads, reply_to_review_thread, resolve_review_thread

        return {"list_review_threads":list_review_threads,
                "reply_to_review_thread":reply_to_review_thread,
                "resolve_review_thread":resolve_review_thread}[spec.name](args)
    if spec.name == "git_linearize_branch_onto_base":
        from git_tools import git_linearize_branch_onto_base

        return git_linearize_branch_onto_base(args)
    if spec.name == "delete_merged_pr_branch":
        from github_cli_tools import delete_merged_pr_branch

        return delete_merged_pr_branch(args)
    if spec.name in {"probe_https_trust", "lookup_ip_region"}:
        from network_tools import lookup_ip_region, probe_https_trust

        return {"probe_https_trust":probe_https_trust,
                "lookup_ip_region":lookup_ip_region}[spec.name](args)
    if spec.name in {"confluence_read_page", "check_confluent_token"}:
        from confluence_tools import check_confluent_token, confluence_read_page

        return {"confluence_read_page": confluence_read_page,
                "check_confluent_token": check_confluent_token}[spec.name](args)
    if spec.name == "run_confluence_rag_sync":
        from confluence_rag_sync import run_confluence_rag_sync

        catalog = load_catalog()
        ingest_spec = next(item for item in catalog if item.name == "ingest_document")
        return run_confluence_rag_sync(args, _connect, _tenant(args),
                                       lambda ingest_args: _run_core(ingest_spec, ingest_args))
    if spec.name in {"google_slides_get", "google_slides_create", "google_slides_batch_update", "google_slides_fill_two_column"}:
        from google_slides_tools import (google_slides_batch_update, google_slides_create,
                                         google_slides_fill_two_column, google_slides_get)

        return {"google_slides_get": google_slides_get,
                "google_slides_create": google_slides_create,
                "google_slides_batch_update": google_slides_batch_update,
                "google_slides_fill_two_column": google_slides_fill_two_column}[spec.name](args)
    if spec.name in {"google_drive_find", "google_drive_download", "google_drive_comments_list", "google_drive_delete", "google_drive_share", "google_drive_upload", "google_drive_comment_write"}:
        from google_drive_tools import (google_drive_comment_write, google_drive_comments_list, google_drive_delete,
                                        google_drive_download, google_drive_find,
                                        google_drive_share, google_drive_upload)

        return {"google_drive_find": google_drive_find,
                "google_drive_download": google_drive_download,
                "google_drive_comments_list": google_drive_comments_list,
                "google_drive_delete": google_drive_delete,
                "google_drive_share": google_drive_share,
                "google_drive_upload": google_drive_upload,
                "google_drive_comment_write": google_drive_comment_write}[spec.name](args)
    if spec.name in {"config_service_copy_param_to_yaml", "config_service_region_details",
                     "config_service_region_param_compare", "config_service_secret_match"}:
        from config_service_tools import (config_service_copy_param_to_yaml,
                                          config_service_region_details,
                                          config_service_region_param_compare,
                                          config_service_secret_match)

        return {"config_service_copy_param_to_yaml": config_service_copy_param_to_yaml,
                "config_service_region_details": config_service_region_details,
                "config_service_region_param_compare": config_service_region_param_compare,
                "config_service_secret_match": config_service_secret_match}[spec.name](args)
    if spec.name in {"ec2_instance_connect_probe", "list_aws_account_regions", "list_organization_ec2_instances", "check_aws_cost",
                     "get_aws_support_case_communications", "capture_aws_rds_primary_flags", "check_rds_drift"}:
        from aws_account_tools import (capture_aws_rds_primary_flags, check_aws_cost, check_rds_drift, ec2_instance_connect_probe, list_aws_account_regions,
                                       get_aws_support_case_communications,
                                       list_organization_ec2_instances)

        return {"ec2_instance_connect_probe": ec2_instance_connect_probe,
                "list_aws_account_regions": list_aws_account_regions,
                "list_organization_ec2_instances": list_organization_ec2_instances,
                "check_aws_cost": check_aws_cost,
                "get_aws_support_case_communications": get_aws_support_case_communications,
                "capture_aws_rds_primary_flags": capture_aws_rds_primary_flags,
                "check_rds_drift": check_rds_drift}[spec.name](args)
    if spec.name == "get_azure_support_ticket_communications":
        from azure_tools import get_azure_support_ticket_communications

        return get_azure_support_ticket_communications(args)
    if spec.name == "list_azure_support_tickets":
        from azure_support_list_tools import list_azure_support_tickets

        return list_azure_support_tickets(args)
    if spec.name == "create_azure_support_ticket":
        from azure_support_create_tools import create_azure_support_ticket

        return create_azure_support_ticket(args)
    if spec.name == "create_aws_support_case":
        from aws_support_create_tools import create_aws_support_case

        return create_aws_support_case(args)
    if spec.name == "get_gcp_support_case_comments":
        from gcp_support_tools import get_gcp_support_case_comments

        return get_gcp_support_case_comments(args)
    if spec.name == "create_gcp_support_case":
        from gcp_support_tools import create_gcp_support_case

        return create_gcp_support_case(args)
    if spec.name in {"onepassword_status", "onepassword_service_account"}:
        from onepassword_tools import onepassword_service_account, onepassword_status

        return {"onepassword_status": onepassword_status,
                "onepassword_service_account": onepassword_service_account}[spec.name](args)
    if spec.name in {"gmail_imap_search", "gmail_imap_accounts", "gmail_imap_read", "gmail_imap_delete_marketing", "gmail_imap_delete_old_mail", "gmail_imap_empty_spam", "gmail_imap_prune_sender", "gmail_imap_restore_to_label", "gmail_imap_prune_all_domains", "gmail_imap_unsubscribe", "gmail_imap_unsubscribe_batch", "gmail_imap_setup_terminal", "gmail_create_app_passwords"}:
        from gmail_imap_tools import (gmail_imap_accounts, gmail_imap_delete_marketing,
                                      gmail_imap_delete_old_mail, gmail_imap_empty_spam,
                                      gmail_imap_prune_sender, gmail_imap_restore_to_label,
                                      gmail_imap_prune_all_domains,
                                      gmail_imap_read, gmail_imap_search, gmail_imap_unsubscribe,
                                      gmail_imap_unsubscribe_batch, gmail_imap_setup_terminal,
                                      gmail_create_app_passwords)

        return {"gmail_imap_search": gmail_imap_search,
                "gmail_imap_accounts": gmail_imap_accounts,
                "gmail_imap_read": gmail_imap_read,
                "gmail_imap_delete_marketing": gmail_imap_delete_marketing,
                "gmail_imap_delete_old_mail": gmail_imap_delete_old_mail,
                "gmail_imap_empty_spam": gmail_imap_empty_spam,
                "gmail_imap_prune_sender": gmail_imap_prune_sender,
                "gmail_imap_restore_to_label": gmail_imap_restore_to_label,
                "gmail_imap_prune_all_domains": gmail_imap_prune_all_domains,
                "gmail_imap_unsubscribe": gmail_imap_unsubscribe,
                "gmail_imap_unsubscribe_batch": gmail_imap_unsubscribe_batch,
                "gmail_imap_setup_terminal": gmail_imap_setup_terminal,
                "gmail_create_app_passwords": gmail_create_app_passwords}[spec.name](args)
    if spec.name == "list_gcp_old_network_arch_instances":
        from gcp_sql_tools import list_gcp_old_network_arch_instances

        return list_gcp_old_network_arch_instances(args)
    if spec.name == "open_macos_app":
        from macos_app_tools import open_macos_app

        return open_macos_app(args)
    if spec.name == "request_aws_service_quota_increase":
        from aws_account_tools import request_aws_service_quota_increase

        return request_aws_service_quota_increase(args)
    if spec.name == "list_e2e_staging_instances":
        from staging_inventory_tools import list_e2e_staging_instances

        return list_e2e_staging_instances(args)
    if spec.name == "link_azure_support_case_to_jira":
        from jira_tools import link_azure_support_case_to_jira

        return link_azure_support_case_to_jira(args)
    if spec.name == "open_slack_cli_login_terminal":
        from slack_cli_terminal_tools import open_slack_cli_login_terminal

        return open_slack_cli_login_terminal(args)
    if spec.name == "slack_cli_login":
        from slack_cli_login_tools import slack_cli_login

        return slack_cli_login(args)
    if spec.name in {"llm_gateway_models", "llm_gateway_probe_model", "llm_gateway_usage"}:
        from llm_gateway_tools import llm_gateway_models, llm_gateway_probe_model, llm_gateway_usage

        return {"llm_gateway_models": llm_gateway_models,
                "llm_gateway_probe_model": llm_gateway_probe_model,
                "llm_gateway_usage": llm_gateway_usage}[spec.name](args)
    if spec.name == "open_gcloud_login_terminal":
        from gcloud_terminal_tools import open_gcloud_login_terminal

        return open_gcloud_login_terminal(args)
    if spec.name == "capture_azure_flexible_primary_flags":
        from azure_tools import capture_azure_flexible_primary_flags

        return capture_azure_flexible_primary_flags(args)
    if spec.name in {"describe_rds_instances", "get_rds_endpoint", "describe_elasticache_endpoints",
                     "rds_postgresql_log_auth_failures"}:
        from aws_account_tools import (describe_elasticache_endpoints, describe_rds_instances,
                                       get_rds_endpoint, rds_postgresql_log_auth_failures)

        return {"describe_rds_instances": describe_rds_instances,
                "get_rds_endpoint": get_rds_endpoint,
                "describe_elasticache_endpoints": describe_elasticache_endpoints,
                "rds_postgresql_log_auth_failures": rds_postgresql_log_auth_failures}[spec.name](args)
    if spec.name == "rds_endpoints_from_terraform_state":
        from terraform_state_tools import rds_endpoints_from_terraform_state

        return rds_endpoints_from_terraform_state(args)
    if spec.name in {"current_local_date", "file_text_extract", "extract_pdf_text", "local_file_copy", "local_file_create", "set_dotenv_variable", "remove_untracked_file",
                     "local_file_delete", "local_file_rename", "open_local_file"}:
        from local_tools import run as run_local

        return run_local(spec.name,args)
    if spec.name in {"embed_service", "evaluation_score", "hermes_mem0_backend_check", "storage_plus_30", "run_postgres_mcp_smoke", "run_os_command", "run_shell_script", "cursor_agent_cli"}:
        from local_tools import run as run_local

        return run_local(spec.name, args)
    if spec.name in {"search_cursor_plugin_config", "enforce_cursor_permissions"}:
        from cursor_config_tools import enforce_cursor_permissions, search

        return {"search_cursor_plugin_config": search,
                "enforce_cursor_permissions": enforce_cursor_permissions}[spec.name](args)
    if spec.name == "inspect_mcp_processes":
        from windows_process_tools import inspect_mcp_processes

        return inspect_mcp_processes(args)
    if spec.name == "kill_postgres_mcp":
        from windows_process_tools import kill_postgres_mcp

        return kill_postgres_mcp(args)
    if spec.name in {"k8s_find_namespace_contexts","k8s_deployment_status","k8s_pod_logs","k8s_rollout_restart"}:
        from kubernetes_tools import run as run_kubernetes

        return run_kubernetes(spec.name,args)
    if spec.name == "dedup_data":
        from rag_dedup import run as run_dedup

        return run_dedup(args, _connect, _tenant(args))
    if spec.name == "evaluate_rag_answers":
        from rag_evaluation import evaluate

        return evaluate(args)
    if spec.name == "generate_embedding":
        text = str(args.get("text", ""))
        if not text.strip():
            raise ValueError("text must not be empty")
        vector = _embed([text])[0]
        return {"embedding": vector, "dimensions": len(vector), "model": os.environ.get("POSTGRES_COMMON_EMBEDDING_MODEL", "Qwen3-Embedding-0.6B")}
    if spec.name == "batch_tools":
        known={item.name:item for item in load_catalog()}
        results=[]
        for index,call in enumerate(args["calls"]):
            tool_name=str(call.get("tool","")); call_args=call.get("args") or {}
            try:
                if tool_name=="batch_tools": raise ValueError("nested batch_tools calls are not allowed")
                nested=known.get(tool_name)
                if nested is None: raise ValueError(f"unknown tool {tool_name!r}")
                if tool_name not in _CORE_TOOLS|_SESSION_TOOLS|_POSTGRES_TOOLS|_GRAPH_TOOLS:
                    raise NotImplementedError(f"{tool_name} has no local handler")
                _validate(nested.input_schema,call_args)
                result=_run_core(nested,call_args)
                results.append({"index":index,"tool":tool_name,"ok":True,"result":result})
            except Exception as exc:
                results.append({"index":index,"tool":tool_name,"ok":False,"error":_sanitize_error(f"{type(exc).__name__}: {exc}")})
        return {"results":results,"succeeded":sum(bool(row["ok"]) for row in results),"failed":sum(not row["ok"] for row in results)}
    tenant = _tenant(args)
    if spec.name == "ingest_document":
        content = args.get("content")
        path = args.get("path")
        if content is None and path:
            with open(os.path.abspath(path), encoding="utf-8") as handle:
                content = handle.read()
        source = args.get("source") or path
        if not isinstance(content, str) or not content.strip():
            raise ValueError("provide non-empty content or a readable UTF-8 path")
        chunk_words = max(1, min(int(args.get("chunk_words", 220)), 2000))
        word_overlap = max(0, min(int(args.get("chunk_overlap", 30)), chunk_words - 1))
        words = content.split()
        parts: list[str] = []
        start = 0
        while start < len(words):
            end = min(len(words), start + chunk_words)
            parts.append(" ".join(words[start:end]))
            if end == len(words):
                break
            start = end - word_overlap
        parts = parts or [content]
        embeddings = _embed(parts)
        metadata = json.dumps(args.get("metadata") or {}, ensure_ascii=False)
        chunk_ids: list[str] = []
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO public.documents (tenant_id, source, title, content, metadata) "
                "VALUES (%s, %s, %s, %s, %s::jsonb) RETURNING id",
                (tenant, source, args.get("title"), content, metadata),
            )
            document_id = str(cursor.fetchone()[0])
            for index, (part, embedding) in enumerate(zip(parts, embeddings, strict=True)):
                cursor.execute(
                    "INSERT INTO public.chunks (document_id, tenant_id, chunk_index, content, metadata, embedding) "
                    "VALUES (%s, %s, %s, %s, %s::jsonb, %s::vector) RETURNING id",
                    (document_id, tenant, index, part, metadata, _vector_literal(embedding)),
                )
                chunk_ids.append(str(cursor.fetchone()[0]))
        result = {"document_id": document_id, "chunks_created": len(parts)}
        if args.get("extract_graph"):
            from graph_extraction import run as run_graph_extraction

            graph_results = []
            for chunk_id in chunk_ids:
                try:
                    graph_results.append({"ok": True, **run_graph_extraction(
                        "extract_chunk_graph", {"chunk_id": chunk_id}, _connect, tenant
                    )})
                except Exception as exc:
                    graph_results.append({"ok": False, "chunk_id": chunk_id,
                                          "error": _sanitize_error(f"{type(exc).__name__}: {exc}")})
            result["graph_extraction"] = {
                "selected": len(graph_results),
                "succeeded": sum(bool(item["ok"]) for item in graph_results),
                "failed": sum(not item["ok"] for item in graph_results),
                "results": graph_results,
            }
        return result
    if spec.name in {"vector_search", "hybrid_search", "similarity_search", "graph_augmented_search"}:
        query = str(args.get("query_text", "")).strip()
        if not query:
            raise ValueError("query_text must not be empty")
        vector = _vector_literal(_embed([query])[0])
        apply_reranker = bool(args.get("apply_reranker", False))
        limit = max(1, min(int(args.get("top_n", 10)), 100))
        candidate_limit = max(limit, min(int(args.get("candidate_limit", limit * 4)), 500))
        rerank_limit = max(limit, min(int(args.get("rerank_limit", candidate_limit)), candidate_limit))
        status = args.get("status", "active")
        source = args.get("source")
        max_chars = max(100, min(int(args.get("max_context_chars", 12000)), 100000))
        fts_sql = """
            SELECT c.id, ts_rank_cd(c.search_vector, plainto_tsquery('english', %s)) AS score
            FROM public.chunks c JOIN public.documents d ON d.id=c.document_id
            WHERE c.tenant_id=%s::uuid AND c.status=%s AND d.status=%s
              AND (%s IS NULL OR d.source=%s)
              AND (%s::jsonb IS NULL OR d.metadata @> %s::jsonb)
              AND c.search_vector @@ plainto_tsquery('english', %s)
            ORDER BY score DESC LIMIT %s
        """
        filters = (tenant, status, status, source, source,
                   json.dumps(args.get("metadata")) if args.get("metadata") is not None else None,
                   json.dumps(args.get("metadata")) if args.get("metadata") is not None else None)
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.id FROM public.chunks c JOIN public.documents d ON d.id=c.document_id "
                "WHERE c.tenant_id=%s::uuid AND c.status=%s AND d.status=%s "
                "AND (%s IS NULL OR d.source=%s) AND (%s::jsonb IS NULL OR d.metadata @> %s::jsonb) "
                "ORDER BY c.embedding <=> %s::vector LIMIT %s",
                (*filters, vector, candidate_limit),
            )
            vector_ids = [row[0] for row in cursor.fetchall()]
            fts_ids: list[Any] = []
            include_lexical = (spec.name == "hybrid_search" and args.get("include_fts", True)) or (spec.name == "graph_augmented_search" and args.get("include_lexical", True))
            if include_lexical:
                cursor.execute(fts_sql, (query, *filters, query, candidate_limit))
                fts_ids = [row[0] for row in cursor.fetchall()]
            graph_ids: list[Any] = []
            include_graph = spec.name == "graph_augmented_search" or (spec.name == "hybrid_search" and args.get("include_graph", False))
            if include_graph:
                graph_depth = max(1, min(int(args.get("graph_depth", 1)), 2))
                entity_names = [str(value).strip().casefold() for value in args.get("entity_names", [])
                                if str(value).strip()][:100]
                max_entities = max(1, min(int(args.get("max_entities", 20)), 500))
                cursor.execute(
                    "WITH RECURSIVE seeds(name) AS ("
                    " SELECT canonical_name FROM public.graph_entity_aliases "
                    " WHERE tenant_id=%s::uuid AND (to_tsvector('english',alias) @@ websearch_to_tsquery('english',%s) "
                    " OR to_tsvector('english',canonical_name) @@ websearch_to_tsquery('english',%s) "
                    " OR lower(alias)=ANY(%s::text[]) OR lower(canonical_name)=ANY(%s::text[])) "
                    " GROUP BY canonical_name "
                    " ORDER BY min(CASE WHEN lower(alias)=ANY(%s::text[]) OR lower(canonical_name)=ANY(%s::text[]) "
                    " THEN 0 ELSE 1 END),canonical_name LIMIT %s"
                    "), entities(name,depth) AS ("
                    " SELECT name,0 FROM seeds UNION "
                    " SELECT CASE WHEN a.subject=e.name THEN a.object ELSE a.subject END,e.depth+1 "
                    " FROM public.graph_assertions a JOIN entities e ON a.subject=e.name OR a.object=e.name "
                    " WHERE a.tenant_id=%s::uuid AND a.polarity='positive' AND e.depth < %s"
                    ") SELECT DISTINCT a.chunk_id FROM public.graph_assertions a "
                    "JOIN public.chunks c ON c.id=a.chunk_id JOIN public.documents d ON d.id=a.document_id "
                    "WHERE a.tenant_id=%s::uuid AND (a.subject IN (SELECT name FROM entities) OR a.object IN (SELECT name FROM entities)) "
                    "AND a.validation_status='span_validated' AND c.status=%s AND d.status=%s "
                    "AND a.content_hash=encode(digest(c.content,'sha256'),'hex') "
                    "AND a.evidence_start < length(c.content) AND a.evidence_end <= length(c.content) "
                    "AND substring(c.content FROM a.evidence_start+1 FOR a.evidence_end-a.evidence_start)=a.evidence "
                    "AND (%s IS NULL OR d.source=%s) AND (%s::jsonb IS NULL OR d.metadata @> %s::jsonb) LIMIT %s",
                    (tenant, query, query, entity_names, entity_names, entity_names, entity_names, max_entities,
                     tenant, graph_depth, tenant, status, status, source, source,
                     json.dumps(args.get("metadata")) if args.get("metadata") is not None else None,
                     json.dumps(args.get("metadata")) if args.get("metadata") is not None else None,
                     candidate_limit),
                )
                graph_ids = [row[0] for row in cursor.fetchall()]
            fused_scores: dict[Any, float] = {}
            for ranking in (vector_ids, fts_ids, graph_ids):
                for rank, chunk_uuid in enumerate(ranking, start=1):
                    fused_scores[chunk_uuid] = fused_scores.get(chunk_uuid, 0.0) + 1.0 / (60 + rank)
            ordered_ids = sorted(fused_scores, key=fused_scores.get, reverse=True)
            if not ordered_ids:
                return {"results": []}
            cursor.execute(
                "SELECT c.id, c.document_id, c.chunk_index, c.content, d.title, d.source, "
                "(c.embedding <=> %s::vector) AS distance FROM public.chunks c "
                "JOIN public.documents d ON d.id=c.document_id WHERE c.id=ANY(%s::uuid[]) "
                "AND c.tenant_id=%s::uuid AND c.status=%s AND d.status=%s "
                "ORDER BY array_position(%s::uuid[], c.id)",
                (vector, ordered_ids, tenant, status, status, ordered_ids),
            )
            rows = cursor.fetchall()
        if apply_reranker:
            rows = _rerank_by_bm25(query, rows[:rerank_limit], rerank_limit)
        results = []
        consumed = 0
        for row in rows[:limit]:
            content = row[3]
            remaining = max_chars - consumed
            if remaining <= 0:
                break
            content = content[:remaining]
            consumed += len(content)
            results.append({"chunk_id": str(row[0]), "document_id": str(row[1]), "chunk_index": row[2],
                            "content": content, "title": row[4], "source": row[5], "distance": float(row[6]),
                            "hybrid_score": fused_scores[row[0]]})
        result={"results": results}
        if apply_reranker:
            result["reranker"] = "bm25"
        if spec.name=="graph_augmented_search":
            result["sources"]={"vector":len(vector_ids),"lexical":len(fts_ids),"graph":len(graph_ids),
                               "entity_names_requested":len(entity_names),"max_entities":max_entities}
        return result
    if spec.name in {"full_text_search", "fuzzy_search"}:
        query=str(args.get("query", "")).strip()
        if not query: raise ValueError("query must not be empty")
        schema=str(args.get("schema", "public")); table=str(args.get("table", "chunks")); column=str(args.get("column", "content"))
        ident=re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,62}$")
        if any(not ident.fullmatch(part) for part in (schema,table,column)):
            raise ValueError("schema, table, and column must be simple PostgreSQL identifiers")
        limit=max(1,min(int(args.get("top_n",10)),100))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT bool_or(attname='tenant_id'),bool_or(attname='status'),bool_or(attname='id'),bool_or(attname=%s) FROM pg_attribute WHERE attrelid=to_regclass(format('%I.%I',%s,%s)) AND attnum>0 AND NOT attisdropped",(column,schema,table))
            row=cursor.fetchone()
            if not row or not row[0]: raise ValueError("search relation must have a tenant_id column to enforce tenant isolation")
            has_status=bool(row[1])
            has_id=bool(row[2]); has_column=bool(row[3])
            if not has_column: raise ValueError(f"column {column!r} does not exist in the search relation")
            relation=sql.Identifier(schema,table); col=sql.Identifier("c",column)
            id_expr=sql.SQL("c.id::text") if has_id else sql.SQL("c.ctid::text")
            condition=sql.SQL("c.tenant_id::text=%s")
            params:list[Any]=[tenant]
            if has_status:
                condition+=sql.SQL(" AND c.status='active'")
            if spec.name=="full_text_search":
                vector=sql.SQL("to_tsvector('english',coalesce({}::text,''))").format(col)
                tsquery=sql.SQL("websearch_to_tsquery('english',%s)")
                statement=sql.SQL("SELECT {} AS id,left(c.{}::text,2000) AS text,ts_rank_cd({}, {}) AS score FROM {} c WHERE {} AND {} @@ {} ORDER BY score DESC LIMIT %s").format(
                    id_expr,sql.Identifier(column),vector,tsquery,relation,condition,vector,tsquery)
                params.extend([query,query,limit])
            else:
                cursor.execute("SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace WHERE e.extname='pg_trgm'")
                extension=cursor.fetchone()
                if extension:
                    score=sql.SQL("{}.similarity({}::text,%s)").format(sql.Identifier(extension[0]),col)
                    statement=sql.SQL("SELECT {} AS id,left(c.{}::text,2000) AS text,{} AS score FROM {} c WHERE {} ORDER BY score DESC LIMIT %s").format(id_expr,sql.Identifier(column),score,relation,condition)
                    params.extend([query,limit])
                else:
                    statement=sql.SQL("SELECT {} AS id,left(c.{}::text,2000) AS text,0::real AS score FROM {} c WHERE {} AND c.{}::text ILIKE %s ORDER BY {} LIMIT %s").format(id_expr,sql.Identifier(column),relation,condition,sql.Identifier(column),id_expr)
                    params.extend([f"%{query}%",limit])
            cursor.execute(statement,params)
            columns=[field.name for field in cursor.description]
            rows=[dict(zip(columns,row)) for row in cursor.fetchall()]
        return {"results":rows,"tenant_id":tenant,"search_type":spec.name,"fallback":"ILIKE" if spec.name=="fuzzy_search" and not extension else None}
    if spec.name == "fetch_neighbors":
        chunk_id = args.get("chunk_id")
        document_id = args.get("document_id")
        chunk_index = args.get("chunk_index")
        if not chunk_id and (not document_id or chunk_index is None):
            raise ValueError("provide chunk_id or both document_id and chunk_index")
        radius = max(0, min(int(args.get("radius", args.get("n", 1))), 20))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.id, n.document_id, n.chunk_index, n.content FROM public.chunks n "
                "JOIN public.documents d ON d.id=n.document_id "
                "WHERE n.document_id=COALESCE(%s::uuid, (SELECT document_id FROM public.chunks WHERE id=%s::uuid AND tenant_id=%s::uuid)) "
                "AND n.tenant_id=%s::uuid AND n.status='active' AND d.status='active' "
                "AND n.chunk_index BETWEEN COALESCE(%s, (SELECT chunk_index FROM public.chunks WHERE id=%s::uuid AND tenant_id=%s::uuid))-%s "
                "AND COALESCE(%s, (SELECT chunk_index FROM public.chunks WHERE id=%s::uuid AND tenant_id=%s::uuid))+%s ORDER BY n.chunk_index",
                (document_id, chunk_id, tenant, tenant, chunk_index, chunk_id, tenant, radius,
                 chunk_index, chunk_id, tenant, radius),
            )
            rows = cursor.fetchall()
        return {"neighbors": [{"chunk_id": str(row[0]), "document_id": str(row[1]), "chunk_index": row[2], "content": row[3]} for row in rows]}
    if spec.name == "list_documents":
        limit = max(1, min(int(args.get("limit", 50)), 500))
        status = args.get("status", "active")
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, source, title, created_at FROM public.documents "
                "WHERE tenant_id=%s::uuid AND status=%s AND (%s IS NULL OR source=%s) "
                "ORDER BY created_at DESC, id DESC LIMIT %s",
                (tenant, status, args.get("source"), args.get("source"), limit),
            )
            rows = cursor.fetchall()
        return {"documents": [{"document_id": str(row[0]), "source": row[1], "title": row[2], "created_at": row[3].isoformat()} for row in rows]}
    if spec.name == "get_document":
        document_id = args.get("document_id", args.get("id"))
        if not document_id:
            raise ValueError("document_id is required")
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT id, source, title, content, metadata, created_at FROM public.documents WHERE id=%s::uuid AND tenant_id=%s::uuid AND status='active'", (document_id, tenant))
            row = cursor.fetchone()
        if not row:
            return {"document": None}
        content = row[3]
        if not args.get("full_content", False):
            content = content[:max(1, min(int(args.get("summary_chars", 2000)), 20000))]
        return {"document": {"document_id": str(row[0]), "source": row[1], "title": row[2], "content": content, "metadata": row[4], "created_at": row[5].isoformat()}}
    if spec.name == "delete_document":
        document_id = args.get("document_id", args.get("id"))
        source = args.get("source")
        if bool(document_id) == bool(source):
            raise ValueError("provide exactly one of document_id/id or source")
        if not args.get("confirm", False):
            return {"status": "preview", "document_id": str(document_id) if document_id else None,
                    "source": source, "message": "Set confirm=true to archive matching tenant-scoped document(s)."}
        with _connect() as connection, connection.cursor() as cursor:
            if document_id:
                cursor.execute("UPDATE public.documents SET status='archived' WHERE id=%s::uuid AND tenant_id=%s::uuid AND status='active' RETURNING id", (document_id, tenant))
            else:
                cursor.execute("UPDATE public.documents SET status='archived' WHERE source=%s AND tenant_id=%s::uuid AND status='active' RETURNING id", (source, tenant))
            changed = [str(row[0]) for row in cursor.fetchall()]
        return {"status": "archived" if changed else "not_found", "document_ids": changed}
    if spec.name in {"lookup_qa_cache", "cache_answer"}:
        question = str(args.get("question", "")).strip()
        if not question:
            raise ValueError("question must not be empty")
        vector = _vector_literal(_embed([question])[0])
        status = args.get("status", "active")
        if spec.name == "lookup_qa_cache":
            limit = max(1, min(int(args.get("top_n", 3)), 50))
            max_distance = float(args.get("max_distance", 0.25))
            with _connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id, question, answer, question_embedding <=> %s::vector AS distance "
                    "FROM public.qa_cache WHERE tenant_id=%s::uuid AND status=%s "
                    "AND question_embedding <=> %s::vector <= %s ORDER BY distance LIMIT %s",
                    (vector, tenant, status, vector, max_distance, limit),
                )
                rows = cursor.fetchall()
            return {"matches": [{"cache_id": str(row[0]), "question": row[1], "answer": row[2], "distance": float(row[3])} for row in rows]}
        answer = args.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("answer must be a non-empty string")
        replace = bool(args.get("replace", False))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM public.qa_cache WHERE tenant_id=%s::uuid AND status='active' "
                "AND question=%s ORDER BY created_at DESC LIMIT 1",
                (tenant, question),
            )
            existing = cursor.fetchone()
            if existing and replace:
                cursor.execute(
                    "UPDATE public.qa_cache SET answer=%s, question_embedding=%s::vector, status=%s "
                    "WHERE id=%s::uuid RETURNING id",
                    (answer, vector, status, existing[0]),
                )
                cache_id = str(cursor.fetchone()[0])
                action = "updated"
            elif existing:
                cache_id = str(existing[0])
                action = "unchanged"
            else:
                cursor.execute(
                    "INSERT INTO public.qa_cache (tenant_id, question, question_embedding, answer, status) "
                    "VALUES (%s::uuid, %s, %s::vector, %s, %s) RETURNING id",
                    (tenant, question, vector, answer, status),
                )
                cache_id = str(cursor.fetchone()[0])
                action = "created"
        return {"cache_id": cache_id, "status": action}
    raise NotImplementedError(f"{spec.name} is not implemented")


def _run_session(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute the documented session-memory workflow against session_memory."""
    if name == "start_session":
        session_id = str(args["session_id"]).strip()
        if not session_id:
            raise ValueError("session_id must not be empty")
        retention_days = max(1, min(int(args.get("retention_days", 14)), 3650))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO session_memory.sessions (session_id, agent, cwd, git_branch, expires_at, metadata) "
                "VALUES (%s, %s, %s, %s, now() + (%s * interval '1 day'), %s::jsonb) "
                "ON CONFLICT (session_id) DO UPDATE SET agent=EXCLUDED.agent, cwd=EXCLUDED.cwd, "
                "git_branch=EXCLUDED.git_branch, ended_at=NULL, expires_at=EXCLUDED.expires_at, "
                "metadata=EXCLUDED.metadata RETURNING started_at, expires_at",
                (session_id, args.get("agent", "claude"), args.get("cwd"), args.get("git_branch"),
                 retention_days, json.dumps(args.get("metadata") or {}, ensure_ascii=False)),
            )
            started_at, expires_at = cursor.fetchone()
        return {"session_id": session_id, "started_at": started_at.isoformat(), "expires_at": expires_at.isoformat()}

    if name == "record_turn":
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT session_id FROM session_memory.sessions WHERE session_id=%s FOR UPDATE", (args["session_id"],))
            if cursor.fetchone() is None:
                raise ValueError("session_id is not registered; call start_session first")
            turn_index = args.get("turn_index")
            if turn_index is None:
                cursor.execute("SELECT COALESCE(MAX(turn_index), 0) + 1 FROM session_memory.turns WHERE session_id=%s", (args["session_id"],))
                turn_index = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO session_memory.turns (session_id, turn_index, intent, outcome, metadata) "
                "VALUES (%s, %s, %s, %s, %s::jsonb) RETURNING turn_id, ts",
                (args["session_id"], turn_index, args.get("intent"), args.get("outcome", "unknown"),
                 json.dumps(args.get("metadata") or {}, ensure_ascii=False)),
            )
            turn_id, ts = cursor.fetchone()
        return {"turn_id": turn_id, "session_id": args["session_id"], "turn_index": turn_index, "ts": ts.isoformat()}

    if name == "record_action":
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO session_memory.actions (session_id, turn_id, tool, target, ok, duration_ms, metadata) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb) RETURNING action_id, ts",
                (args["session_id"], args.get("turn_id"), args["tool"], args.get("target"),
                 args.get("ok", True), args.get("duration_ms"),
                 json.dumps(args.get("metadata") or {}, ensure_ascii=False)),
            )
            action_id, ts = cursor.fetchone()
        return {"action_id": action_id, "session_id": args["session_id"], "ts": ts.isoformat()}

    if name == "record_failure":
        original_error = str(args.get("raw_error", ""))
        raw_error = _sanitize_error(original_error)[:20000]
        signature = _sanitize_error(str(args.get("signature") or " ".join(filter(None, [args.get("kind"), args.get("tool"), raw_error])))).strip()
        if not signature:
            raise ValueError("signature or a non-empty error description is required")
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO session_memory.failures (session_id, turn_id, action_id, kind, tool, raw_error, signature, metadata) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                "ON CONFLICT (signature_hash, session_id) DO UPDATE SET ts=now(), "
                "raw_error=COALESCE(EXCLUDED.raw_error, session_memory.failures.raw_error), "
                "metadata=session_memory.failures.metadata || EXCLUDED.metadata "
                "RETURNING failure_id, signature_hash, ts",
                (args["session_id"], args.get("turn_id"), args.get("action_id"), args["kind"],
                 args.get("tool"), raw_error or None, signature,
                 json.dumps(args.get("metadata") or {}, ensure_ascii=False)),
            )
            failure_id, signature_hash, ts = cursor.fetchone()
        return {
            "failure_id": failure_id,
            "signature_hash": signature_hash,
            "ts": ts.isoformat(),
            "raw_error_redacted": _sanitize_error(original_error[:20000]) != original_error[:20000],
            "raw_error_truncated": len(original_error) > 20000,
        }

    if name == "resolve_failure":
        lesson = _sanitize_error(str(args.get("lesson", ""))).strip()
        promote = bool(args.get("promote", False))
        if promote and not lesson:
            raise ValueError("lesson is required when promote=true")
        tenant = _tenant(args) if promote else None
        embedding = _vector_literal(_embed([lesson])[0]) if promote else None
        chunk_id = None
        if promote:
            part = lesson
            with _connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO public.documents (tenant_id, source, title, content, metadata) "
                    "VALUES (%s::uuid, %s, %s, %s, %s::jsonb) RETURNING id",
                    (tenant, f"session-memory:failure:{args['failure_id']}", "Resolved MCP failure lesson", lesson,
                     json.dumps({"kind": "failure_lesson", "failure_id": args["failure_id"]})),
                )
                document_id = cursor.fetchone()[0]
                cursor.execute(
                    "INSERT INTO public.chunks (document_id, tenant_id, chunk_index, content, metadata, embedding) "
                    "VALUES (%s, %s::uuid, 0, %s, %s::jsonb, %s::vector) RETURNING id",
                    (document_id, tenant, part, json.dumps({"kind": "failure_lesson"}), embedding),
                )
                chunk_id = cursor.fetchone()[0]
                cursor.execute(
                    "UPDATE session_memory.failures SET reviewed_at=now(), root_cause=%s, fix_kind=%s, fix_ref=%s, promoted_document_id=%s "
                    "WHERE failure_id=%s AND reviewed_at IS NULL RETURNING failure_id",
                    (args.get("root_cause"), args["fix_kind"], args.get("fix_ref"), document_id, args["failure_id"]),
                )
                updated = cursor.fetchone()
                if updated is None:
                    raise ValueError("failure was not found or has already been reviewed")
            return {"failure_id": args["failure_id"], "status": "resolved_and_promoted", "document_id": str(document_id), "chunk_id": str(chunk_id)}
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE session_memory.failures SET reviewed_at=now(), root_cause=%s, fix_kind=%s, fix_ref=%s, "
                "metadata=metadata || %s::jsonb WHERE failure_id=%s AND reviewed_at IS NULL RETURNING failure_id",
                (args.get("root_cause"), args["fix_kind"], args.get("fix_ref"),
                 json.dumps({"lesson": lesson} if lesson else {}, ensure_ascii=False), args["failure_id"]),
            )
            if cursor.fetchone() is None:
                raise ValueError("failure was not found or has already been reviewed")
        return {"failure_id": args["failure_id"], "status": "resolved"}

    if name == "review_failures":
        limit = max(1, min(int(args.get("limit", 50)), 500))
        recurring = bool(args.get("only_recurring", False))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT failure_id, session_id, expires_at, ts, kind, tool, signature, raw_error, "
                "recurring_across_sessions, expiring_soon FROM session_memory.v_review_queue "
                "WHERE (%s = false OR recurring_across_sessions > 1) "
                "ORDER BY expiring_soon DESC, recurring_across_sessions DESC, ts LIMIT %s",
                (recurring, limit),
            )
            columns = [item[0] for item in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return {"failures": rows}

    if name == "session_retention_status":
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT sessions_expired, sessions_pinned, blocked_unreviewed, reviewed_but_unpromoted FROM session_memory.v_gc_preview")
            summary = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM session_memory.sessions WHERE expires_at <= now() + interval '7 days' AND pinned_reason IS NULL")
            expiring_soon = cursor.fetchone()[0]
        fields = ("sessions_expired", "sessions_pinned", "blocked_unreviewed", "reviewed_but_unpromoted")
        return {"retention": dict(zip(fields, summary)), "sessions_expiring_in_7_days": expiring_soon}

    if name == "propose_mcp_improvements":
        min_sessions = max(1, min(int(args.get("min_sessions", 2)), 1000))
        limit = max(1, min(int(args.get("limit", 20)), 200))
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT signature_hash, signature, occurrences, sessions, tools, kinds, first_seen, last_seen, open_count, lesson_captured "
                "FROM session_memory.v_recurring_failures WHERE sessions >= %s "
                "ORDER BY open_count DESC, sessions DESC, occurrences DESC LIMIT %s",
                (min_sessions, limit),
            )
            columns = [item[0] for item in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return {"recurring_failures": rows}

    raise NotImplementedError(f"{name} is not implemented")


def _validate(schema: dict[str, Any], args: dict[str, Any]) -> None:
    try:
        import jsonschema
    except ImportError as exc:
        raise RuntimeError("Install project dependencies to validate tool inputs") from exc
    jsonschema.validate(args, schema)


def create_server(catalog: list[ToolSpec] | None = None) -> Server:
    tools = catalog if catalog is not None else load_catalog()
    by_name = {spec.name: spec for spec in tools}
    server = Server(SERVER_NAME)

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [Tool(name=spec.name, description=spec.description, inputSchema=spec.input_schema) for spec in tools]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> Sequence[TextContent] | CallToolResult:
        spec = by_name.get(name)
        if spec is None:
            return CallToolResult(content=[TextContent(type="text", text=f"Unknown tool: {name}")], isError=True)
        try:
            _validate(spec.input_schema, arguments)
            if name not in _CORE_TOOLS | _SESSION_TOOLS | _POSTGRES_TOOLS | _GRAPH_TOOLS:
                raise NotImplementedError(f"{name} has a documented contract but no local handler is implemented")
            result = _run_core(spec, arguments)
            return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, default=str))]
        except Exception as exc:
            return CallToolResult(content=[TextContent(type="text", text=f"{type(exc).__name__}: {exc}")], isError=True)

    return server


async def main() -> None:
    server = create_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name=SERVER_NAME,
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=None,
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())
