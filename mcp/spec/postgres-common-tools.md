# Сервер `postgres-common`: каталог інструментів

[Посібник із відтворення](postgres-common-recipe.md) | [Довідник сховища RAG](postgres-common-tables.md)

Кожен рядок відповідає одному інструменту з `tools/list` базового сервера. За посиланням наведено призначення та повну схему вхідних даних. У стовпцях перелічено ключі верхнього рівня; для окремих комбінацій аргументів і режимів обробника можливі додаткові вимоги. Імена для виклику, закриті варіанти вибору та пропущені типові значення уточнюйте через `tools/list`.

За першою літерою: [A](#a) | [B](#b) | [C](#c) | [D](#d) | [E](#e) | [F](#f) | [G](#g) | [H](#h) | [I](#i) | [K](#k) | [L](#l) | [M](#m) | [N](#n) | [O](#o) | [P](#p) | [Q](#q) | [R](#r) | [S](#s) | [T](#t) | [U](#u) | [V](#v) | [W](#w)

## A

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-add_db_entry`](postgres-common-contracts/a.md#exp-add_db_entry) | `file: string`, `kind: string` | `confirm: boolean`, `dry_run: boolean`, `key: string`, `map_var: string`, `parent: string`, `primary: string`, `values: object` |
| [`exp-add_db_info_entry`](postgres-common-contracts/a.md#exp-add_db_info_entry) | `cloud_resource_name: string`, `environment: string`, `region: string` | `cloud_service_name: string`, `confirm: boolean`, `dr_hostname: string`, `dry_run: boolean`, `hostname: string`, `password_from: string`, `pgbouncer_enabled: boolean`, `pgbouncer_endpoint: string`, `port: integer`, `rdr_hostname: string`, `ssl_enabled: boolean`, `type: string`, `username: string` |
| [`exp-add_global_hook_and_rule`](postgres-common-contracts/a.md#exp-add_global_hook_and_rule) |  | `cancellation_only: boolean`, `confirm: boolean`, `dry_run: boolean`, `hook_text: string`, `interactive: boolean`, `remove_hook_command: string`, `request_id: string`, `rule_description: string`, `rule_name: string`, `rule_text: string`, `timeout_seconds: integer` |
| [`exp-align_azure_e2e_source_params`](postgres-common-contracts/a.md#exp-align_azure_e2e_source_params) | `customer: string`, `name: string`, `resource_group: string`, `subscription: string` | `confirm: boolean`, `dry_run: boolean`, `params: string[]`, `replica_resource_group: string` |
| [`exp-analyze_bloat`](postgres-common-contracts/a.md#exp-analyze_bloat) |  | `max_detail_bytes: integer`, `min_dead_pct: number`, `schema: string`, `table: string`, `use_pgstattuple: boolean` |
| [`exp-analyze_db_health`](postgres-common-contracts/a.md#exp-analyze_db_health) |  | `health_type: string` |
| [`exp-analyze_explain_plan`](postgres-common-contracts/a.md#exp-analyze_explain_plan) | `plan_json: string`, `query: string` | `store_in_db: boolean` |
| [`exp-analyze_index_usage`](postgres-common-contracts/a.md#exp-analyze_index_usage) |  | `minSizeBytes: integer`, `schema: string`, `showDuplicates: boolean`, `showUnused: boolean`, `table: string`, `tableName: string` |
| [`exp-analyze_join_cardinality`](postgres-common-contracts/a.md#exp-analyze_join_cardinality) |  | `threshold_rows: integer` |
| [`exp-analyze_parallel_remote`](postgres-common-contracts/a.md#exp-analyze_parallel_remote) | `source: string` | `confirm: boolean`, `connect: boolean`, `dbname: string`, `dry_run: boolean`, `expected_port: integer`, `jobs: integer`, `resource: string`, `timeout_seconds: integer`, `wait: boolean` |
| [`exp-analyze_parallel_remote_status`](postgres-common-contracts/a.md#exp-analyze_parallel_remote_status) | `job_id: string` |  |
| [`exp-analyze_parallel_waits`](postgres-common-contracts/a.md#exp-analyze_parallel_waits) |  | `interval_seconds: number`, `min_elapsed_seconds: number`, `query_pattern: string`, `samples: integer` |
| [`exp-analyze_performance`](postgres-common-contracts/a.md#exp-analyze_performance) |  | `limit: integer`, `long_running_seconds: number` |
| [`exp-analyze_query_indexes`](postgres-common-contracts/a.md#exp-analyze_query_indexes) | `queries: any` | `fallback_heuristic: boolean`, `max_index_size_mb: integer`, `max_runtime_seconds: integer`, `method: string` |
| [`exp-analyze_query_joins`](postgres-common-contracts/a.md#exp-analyze_query_joins) | `query: string` | `store_in_db: boolean` |
| [`exp-analyze_view_hierarchy`](postgres-common-contracts/a.md#exp-analyze_view_hierarchy) | `view: string` | `max_depth: integer` |
| [`exp-analyze_workload_indexes`](postgres-common-contracts/a.md#exp-analyze_workload_indexes) |  | `limit: integer`, `max_index_size_mb: integer`, `max_runtime_seconds: integer`, `method: string`, `sort_by: string` |
| [`exp-analyze_write_amplification`](postgres-common-contracts/a.md#exp-analyze_write_amplification) |  | `min_dml: integer`, `schema: string` |
| [`exp-announce_pr_approval`](postgres-common-contracts/a.md#exp-announce_pr_approval) | `number: integer`, `repo: string` | `channel: string`, `dry_run: boolean` |
| [`exp-append_ec2_authorized_key_via_ssm`](postgres-common-contracts/a.md#exp-append_ec2_authorized_key_via_ssm) | `instance_id: string`, `public_key_line: string` | `confirm: boolean`, `dry_run: boolean`, `profile: string`, `project_name: string`, `region: string`, `ssh_user: string` |
| [`exp-approve_env0_named_destroys`](postgres-common-contracts/a.md#exp-approve_env0_named_destroys) | `deployment_id: string`, `environment_id: string`, `expected_destroy_addresses: string[]`, `revision: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-approve_other_authors_prs`](postgres-common-contracts/a.md#exp-approve_other_authors_prs) |  | `comment: string`, `confirm: boolean`, `db_only: boolean`, `dry_run: boolean`, `exclude_already_approved: boolean`, `exclude_already_approved_by_me: boolean`, `limit: integer`, `owner: string`, `repos: string[]`, `requested_reviewer_only: boolean` |
| [`exp-artifact_cli`](postgres-common-contracts/a.md#exp-artifact_cli) |  | `action: string`, `confirm: boolean`, `mode: string`, `model_slug: string`, `name: string`, `node: string`, `npm_cli: string`, `open_browser: boolean`, `package_manager: string`, `package_type: string`, `packages: string[]`, `project: string`, `python: string`, `repo: string`, `server_id: string`, `session_uuid: string`, `url: string`, `version: string`, `workspace_root: string` |
| [`exp-audit_agent_guardrails`](postgres-common-contracts/a.md#exp-audit_agent_guardrails) |  | `skill: string` |
| [`exp-audit_database`](postgres-common-contracts/a.md#exp-audit_database) |  | `schema: string` |
| [`exp-audit_global_config`](postgres-common-contracts/a.md#exp-audit_global_config) |  | `repo_skill_homes: string[]` |
| [`exp-aws_knowledge_call`](postgres-common-contracts/a.md#exp-aws_knowledge_call) | `tool: string` | `arguments: object` |
| [`exp-aws_knowledge_get_regional_availability`](postgres-common-contracts/a.md#exp-aws_knowledge_get_regional_availability) | `resource_type: string` | `filters: string[]`, `next_token: string`, `region: string`, `regions: string[]` |
| [`exp-aws_knowledge_list_regions`](postgres-common-contracts/a.md#exp-aws_knowledge_list_regions) |  |  |
| [`exp-aws_knowledge_read_documentation`](postgres-common-contracts/a.md#exp-aws_knowledge_read_documentation) |  | `requests: object[]` |
| [`exp-aws_knowledge_retrieve_skill`](postgres-common-contracts/a.md#exp-aws_knowledge_retrieve_skill) | `skill_name: string` | `file: string` |
| [`exp-aws_knowledge_search_documentation`](postgres-common-contracts/a.md#exp-aws_knowledge_search_documentation) | `search_phrase: string` | `limit: integer`, `topics: string[]` |
| [`exp-azure_cli_login`](postgres-common-contracts/a.md#exp-azure_cli_login) |  | `action: string`, `confirm: boolean`, `subscription: string`, `tenant: string` |
| [`exp-azure_flexible_server_get`](postgres-common-contracts/a.md#exp-azure_flexible_server_get) | `name: string`, `resource_group: string`, `subscription: string` |  |
| [`exp-azure_flexible_server_restart`](postgres-common-contracts/a.md#exp-azure_flexible_server_restart) | `name: string`, `subscription: string` | `action: string`, `confirm: boolean`, `resource_group: string` |
| [`exp-azure_tenant_id`](postgres-common-contracts/a.md#exp-azure_tenant_id) |  | `environment: string`, `subscription: string` |

## B

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-backfill_graph`](postgres-common-contracts/b.md#exp-backfill_graph) |  | `chunk_ids: string[]`, `limit: integer`, `max_attempts: integer` |
| [`exp-backup_hermes_sqlite`](postgres-common-contracts/b.md#exp-backup_hermes_sqlite) |  | `dbs: string[]`, `retain: integer`, `what: string` |
| [`exp-bastion_psql`](postgres-common-contracts/b.md#exp-bastion_psql) | `bastion: string`, `host: string`, `sql: string`, `user: string` | `dbname: string`, `dry_run: boolean`, `password: string`, `read_only: boolean`, `statement_timeout_ms: integer`, `wait: boolean`, `wait_timeout_seconds: number` |
| [`exp-bastion_psql_cancel`](postgres-common-contracts/b.md#exp-bastion_psql_cancel) | `job_id: string` |  |
| [`exp-bastion_psql_status`](postgres-common-contracts/b.md#exp-bastion_psql_status) | `job_id: string` |  |
| [`exp-batch_tools`](postgres-common-contracts/b.md#exp-batch_tools) | `calls: object[]` |  |
| [`exp-bloat_check`](postgres-common-contracts/b.md#exp-bloat_check) |  | `limit: integer`, `schema: string`, `table: string` |
| [`exp-bonsai_slack_last`](postgres-common-contracts/b.md#exp-bonsai_slack_last) | `channel: string` | `dry_run: boolean`, `expect_name: string`, `limit: integer`, `team: string` |
| [`exp-build_e2e_teardown_branches`](postgres-common-contracts/b.md#exp-build_e2e_teardown_branches) | `branches: object[]` | `confirm: boolean`, `dry_run: boolean`, `repo_path: string` |

## C

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-cache_answer`](postgres-common-contracts/c.md#exp-cache_answer) | `answer: string`, `question: string` | `replace: boolean`, `status: string`, `tenant_id: string` |
| [`exp-cache_hit_ratio`](postgres-common-contracts/c.md#exp-cache_hit_ratio) |  |  |
| [`exp-cancel_query`](postgres-common-contracts/c.md#exp-cancel_query) | `pid: integer` |  |
| [`exp-capacity_planning`](postgres-common-contracts/c.md#exp-capacity_planning) |  | `projection_days: integer` |
| [`exp-capture_aws_rds_primary_flags`](postgres-common-contracts/c.md#exp-capture_aws_rds_primary_flags) |  | `files: string[]`, `profile: string`, `repo_path: string` |
| [`exp-capture_azure_flexible_primary_flags`](postgres-common-contracts/c.md#exp-capture_azure_flexible_primary_flags) | `subscription_by_region: object` | `files: string[]`, `repo_path: string` |
| [`exp-cascade_simulator`](postgres-common-contracts/c.md#exp-cascade_simulator) | `table: string` | `operation: string`, `schema: string` |
| [`exp-check_aws_cost`](postgres-common-contracts/c.md#exp-check_aws_cost) |  | `end: string`, `granularity: string`, `metric: string`, `profile: string`, `project_name: string`, `start: string` |
| [`exp-check_confluent_token`](postgres-common-contracts/c.md#exp-check_confluent_token) |  | `token_file: string` |
| [`exp-check_db_info_registration`](postgres-common-contracts/c.md#exp-check_db_info_registration) | `infrastructure_path: string`, `service_configuration_path: string` | `git_ref: string` |
| [`exp-check_env0_deployment_gates`](postgres-common-contracts/c.md#exp-check_env0_deployment_gates) |  | `compare_live: boolean`, `deployment_id: string`, `environment_id: string`, `project_id: string`, `url: string` |
| [`exp-check_env0_environment_gates_and_apply`](postgres-common-contracts/c.md#exp-check_env0_environment_gates_and_apply) |  | `acknowledge_gate_failures: boolean`, `confirm: boolean`, `deployment_id: string`, `dry_run: boolean`, `environment_id: string`, `plan_timeout_s: number`, `poll_s: number`, `project_id: string`, `url: string` |
| [`exp-check_gcp_connection_headroom`](postgres-common-contracts/c.md#exp-check_gcp_connection_headroom) |  | `days: integer`, `projects: string[]`, `threshold: number` |
| [`exp-check_instance_consistency`](postgres-common-contracts/c.md#exp-check_instance_consistency) |  | `clouds: string[]`, `extra_exclude_fields: string[]`, `files: string[]`, `only_flag_inconsistent: boolean` |
| [`exp-check_iops_feasibility`](postgres-common-contracts/c.md#exp-check_iops_feasibility) | `cloud: string`, `instance_name: string` | `project: string`, `region: string`, `resource_group: string`, `subscription: string` |
| [`exp-check_kms_key_usage`](postgres-common-contracts/c.md#exp-check_kms_key_usage) | `key: string`, `project_name: string`, `region: string` | `auto_login: boolean`, `include_ebs: boolean`, `role_names: string[]` |
| [`exp-check_metric_exists`](postgres-common-contracts/c.md#exp-check_metric_exists) | `metric: string` | `accounts: string[]`, `lookback: string` |
| [`exp-check_pg_dumpall_url_file`](postgres-common-contracts/c.md#exp-check_pg_dumpall_url_file) |  | `fix_permissions: boolean` |
| [`exp-check_pr_subregion_influence_and_apply`](postgres-common-contracts/c.md#exp-check_pr_subregion_influence_and_apply) | `pr: string` | `acknowledge_gate_failures: string[]`, `approve_subregions: string[]`, `confirm: boolean`, `dry_run: boolean`, `plan_timeout_s: number`, `poll_s: number`, `repo: string`, `skip_describe: boolean` |
| [`exp-check_rds_dr_replica_overrides`](postgres-common-contracts/c.md#exp-check_rds_dr_replica_overrides) |  | `files: string[]`, `git_ref: string`, `include_existing: boolean`, `infrastructure_path: string`, `keys: string[]` |
| [`exp-check_rds_drift`](postgres-common-contracts/c.md#exp-check_rds_drift) |  | `approve_downgrades: string[]`, `check_state: boolean`, `confirm: boolean`, `dry_run: boolean`, `files: string[]`, `fix: boolean`, `include_converging: boolean`, `parameters: string[]`, `profile: string`, `project_name: string` |
| [`exp-check_replica_lag`](postgres-common-contracts/c.md#exp-check_replica_lag) |  | `crit_bytes: integer`, `crit_seconds: number`, `include_logical: boolean`, `include_slots: boolean`, `warn_bytes: integer`, `warn_seconds: number` |
| [`exp-claude_plugin_install`](postgres-common-contracts/c.md#exp-claude_plugin_install) |  | `action: string`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-cleanup_e2e_aws_staging_servers`](postgres-common-contracts/c.md#exp-cleanup_e2e_aws_staging_servers) | `customer_name: string`, `environment_id: string`, `primary: string`, `primary_region: string`, `replica: string`, `replica_region: string` | `confirm: boolean`, `dry_run: boolean`, `plan_timeout_s: number`, `poll_s: number` |
| [`exp-cleanup_e2e_azure_staging_servers`](postgres-common-contracts/c.md#exp-cleanup_e2e_azure_staging_servers) | `customer: string`, `name: string`, `resource_group: string`, `subscription: string` | `dry_run: boolean`, `replica_resource_group: string` |
| [`exp-comment_jira_issue`](postgres-common-contracts/c.md#exp-comment_jira_issue) | `body: string`, `issue_key: string` | `confirm: boolean`, `dry_run: boolean`, `jira_email: string` |
| [`exp-config_service_copy_param_to_yaml`](postgres-common-contracts/c.md#exp-config_service_copy_param_to_yaml) | `param: string`, `path: string`, `region: string` | `environment: string` |
| [`exp-config_service_region_details`](postgres-common-contracts/c.md#exp-config_service_region_details) | `region: string` | `contains: string`, `environment: string`, `param: string` |
| [`exp-config_service_region_param_compare`](postgres-common-contracts/c.md#exp-config_service_region_param_compare) | `regions: string[]` | `environment: string`, `params: string[]` |
| [`exp-config_service_secret_match`](postgres-common-contracts/c.md#exp-config_service_secret_match) | `params: string[]`, `regions: string[]` | `environment: string`, `local_label: string`, `local_yaml: string`, `profile: string` |
| [`exp-configure_hermes_bots`](postgres-common-contracts/c.md#exp-configure_hermes_bots) |  | `clone_from: string`, `confirm: boolean`, `dry_run: boolean`, `profiles: string[]` |
| [`exp-confluence_read_page`](postgres-common-contracts/c.md#exp-confluence_read_page) | `page_id: string` | `include_body: boolean`, `include_children: boolean`, `max_chars: integer`, `token_file: string` |
| [`exp-connect_hermes_expert_mcp`](postgres-common-contracts/c.md#exp-connect_hermes_expert_mcp) |  | `config_path: string`, `confirm: boolean`, `dry_run: boolean`, `home: string` |
| [`exp-connection_pool_optimize`](postgres-common-contracts/c.md#exp-connection_pool_optimize) |  |  |
| [`exp-connection_stats`](postgres-common-contracts/c.md#exp-connection_stats) |  | `database: string` |
| [`exp-constraint_analysis`](postgres-common-contracts/c.md#exp-constraint_analysis) |  | `checks: string[]`, `schema: string`, `table: string` |
| [`exp-copy_designated_db_constraints`](postgres-common-contracts/c.md#exp-copy_designated_db_constraints) | `dbname: string`, `expected_port: integer`, `resource: string` | `confirm: boolean`, `connect: boolean`, `detach: boolean`, `dry_run: boolean`, `workers: integer` |
| [`exp-copy_designated_db_constraints_status`](postgres-common-contracts/c.md#exp-copy_designated_db_constraints_status) | `job_id: string` |  |
| [`exp-copy_designated_db_database`](postgres-common-contracts/c.md#exp-copy_designated_db_database) | `dbname: string`, `expected_port: integer`, `resource: string` | `confirm: boolean`, `connect: boolean`, `dry_run: boolean`, `timeout_seconds: integer` |
| [`exp-copy_designated_db_indexes`](postgres-common-contracts/c.md#exp-copy_designated_db_indexes) | `dbname: string`, `expected_port: integer`, `resource: string` | `confirm: boolean`, `connect: boolean`, `dry_run: boolean`, `workers: integer` |
| [`exp-copy_designated_db_roles`](postgres-common-contracts/c.md#exp-copy_designated_db_roles) | `dbname: string`, `expected_port: integer`, `resource: string` | `confirm: boolean`, `connect: boolean`, `dry_run: boolean`, `workers: integer` |
| [`exp-copy_designated_db_table_data`](postgres-common-contracts/c.md#exp-copy_designated_db_table_data) | `dbname: string`, `resource: string`, `tables: string[]` | `confirm: boolean`, `connect: boolean`, `dry_run: boolean`, `expected_port: integer`, `schema: string`, `timeout_seconds: integer` |
| [`exp-create_aws_support_case`](postgres-common-contracts/c.md#exp-create_aws_support_case) | `category_code: string`, `communication_body: string`, `service_code: string`, `subject: string` | `body: string`, `cc_email_addresses: string[]`, `confirm: boolean`, `dry_run: boolean`, `issue_type: string`, `language: string`, `profile: string`, `project_name: string`, `severity_code: string` |
| [`exp-create_azure_support_ticket`](postgres-common-contracts/c.md#exp-create_azure_support_ticket) | `description: string`, `problem_classification: string`, `title: string` | `advanced_diagnostic_consent: string`, `confirm: boolean`, `contact_additional_emails: string[]`, `contact_country: string`, `contact_email: string`, `contact_first_name: string`, `contact_language: string`, `contact_last_name: string`, `contact_method: string`, `contact_phone_number: string`, `contact_timezone: string`, `dry_run: boolean`, `issue_type: string`, `jira_issue_key: string`, `quota_change_requests: any`, `quota_change_subtype: string`, `severity: string`, `start_time: string`, `subscription_id: string`, `technical_resource: string`, `ticket_name: string` |
| [`exp-create_gcp_support_case`](postgres-common-contracts/c.md#exp-create_gcp_support_case) | `classification_id: string`, `description: string`, `display_name: string`, `project_id: string` | `confirm: boolean`, `contact_email: string`, `dry_run: boolean`, `include_default_subscriber: boolean`, `priority: string`, `quota_request: boolean`, `subscriber_email_addresses: string[]`, `test_case: boolean`, `time_zone: string`, `title: string` |
| [`exp-create_pull_request`](postgres-common-contracts/c.md#exp-create_pull_request) | `confirm: boolean`, `head: string`, `repo: string`, `title: string` | `base: string`, `body: string` |
| [`exp-create_temp_links`](postgres-common-contracts/c.md#exp-create_temp_links) |  | `allow_local_bin_create: boolean`, `base: string`, `dry_run: boolean`, `links: object[]`, `name: string`, `replace: boolean`, `target: string` |
| [`exp-current_local_date`](postgres-common-contracts/c.md#exp-current_local_date) |  |  |
| [`exp-cursor_agent_cli`](postgres-common-contracts/c.md#exp-cursor_agent_cli) |  | `action: string`, `bundle_file: string`, `context_chars: integer`, `ignore_case: boolean`, `max_matches: integer`, `pattern: string`, `timeout_seconds: integer` |
| [`exp-cursor_plugin_toggle`](postgres-common-contracts/c.md#exp-cursor_plugin_toggle) |  | `action: string`, `confirm: boolean`, `dry_run: boolean`, `plugin: string`, `scope: string`, `team_id: string` |

## D

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-database_size`](postgres-common-contracts/d.md#exp-database_size) |  | `database: string` |
| [`exp-db_entry_schema`](postgres-common-contracts/d.md#exp-db_entry_schema) |  | `kind: string` |
| [`exp-debug_database`](postgres-common-contracts/d.md#exp-debug_database) |  | `issue: string` |
| [`exp-dedup_data`](postgres-common-contracts/d.md#exp-dedup_data) |  | `confirm: boolean`, `delete_duplicates: boolean`, `dry_run: boolean`, `include_near: boolean`, `limit_pairs: integer`, `scope: string`, `threshold: number` |
| [`exp-delete_document`](postgres-common-contracts/d.md#exp-delete_document) |  | `confirm: boolean`, `document_id: string`, `id: string`, `source: string` |
| [`exp-delete_merged_pr_branch`](postgres-common-contracts/d.md#exp-delete_merged_pr_branch) | `pr_number: integer`, `repo: string` | `allow_divergent: boolean`, `authors: string[]`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-dependency_graph`](postgres-common-contracts/d.md#exp-dependency_graph) |  | `compact: boolean`, `excludeExtensionSchemas: boolean`, `includeRowCounts: boolean`, `limit: integer`, `schema: string` |
| [`exp-deploy_env0_environment_revision`](postgres-common-contracts/d.md#exp-deploy_env0_environment_revision) | `environment_id: string`, `expected_destroy_addresses: string[]`, `revision: string` | `allow_first_plan: boolean`, `compare_live: boolean`, `confirm: boolean`, `dry_run: boolean`, `plan_deployment_id: string`, `plan_timeout_s: number`, `poll_s: number` |
| [`exp-describe_elasticache_endpoints`](postgres-common-contracts/d.md#exp-describe_elasticache_endpoints) | `groups: object[]` |  |
| [`exp-describe_env0_db_drift`](postgres-common-contracts/d.md#exp-describe_env0_db_drift) |  | `environment_id: string`, `environment_ids: string[]`, `only_changed: boolean` |
| [`exp-describe_env0_deployment_failure`](postgres-common-contracts/d.md#exp-describe_env0_deployment_failure) |  | `deployment_id: string`, `environment_id: string`, `url: string` |
| [`exp-describe_env0_environment_variables`](postgres-common-contracts/d.md#exp-describe_env0_environment_variables) |  | `environment_id: string`, `name_contains: string`, `organization_id: string`, `url: string` |
| [`exp-describe_rds_instances`](postgres-common-contracts/d.md#exp-describe_rds_instances) | `db_instance_identifiers: string[]`, `project_name: string`, `region: string` | `auto_login: boolean` |
| [`exp-designated_db_readonly_query`](postgres-common-contracts/d.md#exp-designated_db_readonly_query) |  | `dbname: string`, `include_error_text: boolean`, `list_databases: boolean`, `max_rows: integer`, `sql: string`, `statement_timeout_ms: integer` |
| [`exp-detect_bloat_risk`](postgres-common-contracts/d.md#exp-detect_bloat_risk) |  | `min_rows: integer`, `schema: string` |
| [`exp-detect_connection_spike`](postgres-common-contracts/d.md#exp-detect_connection_spike) |  | `warningPercent: number` |
| [`exp-detect_n_plus_one`](postgres-common-contracts/d.md#exp-detect_n_plus_one) |  | `limit: integer`, `min_calls: integer` |
| [`exp-detect_query_anomalies`](postgres-common-contracts/d.md#exp-detect_query_anomalies) |  | `limit: integer`, `min_calls: integer`, `threshold: number` |
| [`exp-diagnose_database_performance`](postgres-common-contracts/d.md#exp-diagnose_database_performance) |  | `schema: string`, `topN: integer` |
| [`exp-diff_designated_db_catalog`](postgres-common-contracts/d.md#exp-diff_designated_db_catalog) | `dbname: string`, `expected_port: integer`, `resource: string` | `connect: boolean`, `max_names: integer` |
| [`exp-direct_squash_merge_pr`](postgres-common-contracts/d.md#exp-direct_squash_merge_pr) | `confirm: boolean`, `pull_number: integer`, `repo: string` |  |
| [`exp-disconnect_hermes_default_mcp`](postgres-common-contracts/d.md#exp-disconnect_hermes_default_mcp) |  | `confirm: boolean`, `dry_run: boolean`, `home: string` |

## E

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-ec2_instance_connect_probe`](postgres-common-contracts/e.md#exp-ec2_instance_connect_probe) | `instance_id: string` | `profile: string`, `project_name: string`, `region: string`, `ssh_user: string` |
| [`exp-embed_service`](postgres-common-contracts/e.md#exp-embed_service) |  | `action: string`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-enable_aws_catalog_cache`](postgres-common-contracts/e.md#exp-enable_aws_catalog_cache) | `region: string` | `auto_login: boolean`, `aws_profile: string`, `aws_region: string`, `catalog_cache_url: string`, `confirm: boolean`, `dry_run: boolean`, `environment: string`, `project_name: string`, `push_config_service: boolean`, `replication_group_id: string`, `service_configuration_path: string`, `service_configuration_yaml: string` |
| [`exp-enable_aws_shared_cache_redis`](postgres-common-contracts/e.md#exp-enable_aws_shared_cache_redis) | `region: string` | `auto_login: boolean`, `aws_profile: string`, `cmk_alias: string`, `confirm: boolean`, `dry_run: boolean`, `environment: string`, `seed_cell1_redis_yaml: string`, `service_configuration_path: string`, `skip_configs_sync: boolean`, `tls_verification_mode: string` |
| [`exp-enable_extension`](postgres-common-contracts/e.md#exp-enable_extension) | `name: string` |  |
| [`exp-enable_pr_squash_auto_merge`](postgres-common-contracts/e.md#exp-enable_pr_squash_auto_merge) | `confirm: boolean`, `pull_number: integer`, `repo: string` |  |
| [`exp-encrypt_config_binary_from_file`](postgres-common-contracts/e.md#exp-encrypt_config_binary_from_file) |  | `aws_profile: string`, `cmk_alias: string`, `confirm: boolean`, `dry_run: boolean`, `hostname: string`, `replace_all: boolean`, `source_path: string`, `yaml_key: string`, `yaml_path: string` |
| [`exp-enforce_cursor_permissions`](postgres-common-contracts/e.md#exp-enforce_cursor_permissions) |  | `dry_run: boolean` |
| [`exp-ensure_developer_cli`](postgres-common-contracts/e.md#exp-ensure_developer_cli) |  | `apply: boolean`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-ensure_local_postgres`](postgres-common-contracts/e.md#exp-ensure_local_postgres) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-ensure_perf_extensions`](postgres-common-contracts/e.md#exp-ensure_perf_extensions) |  | `confirm: boolean`, `dry_run: boolean`, `extensions: string[]`, `include_optional: boolean`, `update_outdated: boolean` |
| [`exp-ensure_service_deployer_config_link`](postgres-common-contracts/e.md#exp-ensure_service_deployer_config_link) |  | `config_dir: string`, `confirm: boolean`, `deployer_dir: string`, `dry_run: boolean` |
| [`exp-entity_neighbors`](postgres-common-contracts/e.md#exp-entity_neighbors) | `name: string` | `depth: integer`, `tenant_id: string` |
| [`exp-env0_my_running_deployments`](postgres-common-contracts/e.md#exp-env0_my_running_deployments) |  | `email: string`, `environment_ids: string[]`, `include_pr_plans: boolean`, `max_envs: integer`, `max_per_env: integer`, `organization_id: string`, `pr_author: string`, `project_ids: string[]`, `statuses: string[]`, `user_id: string` |
| [`exp-evaluate_rag_answers`](postgres-common-contracts/e.md#exp-evaluate_rag_answers) | `cases: object[]`, `predictions: object[]` |  |
| [`exp-evaluation_score`](postgres-common-contracts/e.md#exp-evaluation_score) | `context: string`, `options: string[]` | `chat: boolean`, `norm: string` |
| [`exp-execute_explain`](postgres-common-contracts/e.md#exp-execute_explain) |  | `analyze: boolean`, `buffers: boolean`, `format: string`, `query: string`, `sql: string` |
| [`exp-execute_sql`](postgres-common-contracts/e.md#exp-execute_sql) | `sql: string` | `maxRows: integer`, `max_rows: integer` |
| [`exp-expert_package_config`](postgres-common-contracts/e.md#exp-expert_package_config) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-explain_query`](postgres-common-contracts/e.md#exp-explain_query) | `sql: string` | `analyze: boolean`, `buffers: boolean`, `format: string`, `hypothetical_indexes: string[]` |
| [`exp-explain_view_flattened`](postgres-common-contracts/e.md#exp-explain_view_flattened) | `original_sql: string` | `analyze: boolean`, `flattened_sql: string` |
| [`exp-export_query`](postgres-common-contracts/e.md#exp-export_query) | `sql: string` | `format: string`, `max_rows: integer` |
| [`exp-export_rds_password_from_remote_state`](postgres-common-contracts/e.md#exp-export_rds_password_from_remote_state) | `db_instance_identifier: string`, `workspace: string` | `auto_login: boolean`, `destination: string` |
| [`exp-export_table`](postgres-common-contracts/e.md#exp-export_table) | `name: string` | `format: string`, `max_rows: integer`, `schema: string` |
| [`exp-export_terraform_password`](postgres-common-contracts/e.md#exp-export_terraform_password) | `environment: string`, `resource_address: string`, `workspace: string` | `auto_login: boolean`, `destination: string`, `dry_run: boolean` |
| [`exp-extract_chunk_graph`](postgres-common-contracts/e.md#exp-extract_chunk_graph) | `chunk_id: string` |  |
| [`exp-extract_pdf_text`](postgres-common-contracts/e.md#exp-extract_pdf_text) |  | `base64_field: string`, `json_path: string`, `pdf_path: string` |

## F

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-fail_infrastructure_job`](postgres-common-contracts/f.md#exp-fail_infrastructure_job) | `name: string`, `reason: string` | `confirm: boolean`, `organization_region: string`, `repo: string`, `resource: string` |
| [`exp-fetch_neighbors`](postgres-common-contracts/f.md#exp-fetch_neighbors) |  | `chunk_id: string`, `chunk_index: integer`, `document_id: string`, `n: integer`, `radius: integer` |
| [`exp-file_text_extract`](postgres-common-contracts/f.md#exp-file_text_extract) | `path: string`, `pattern: string` | `context_chars: integer`, `ignore_case: boolean`, `max_matches: integer` |
| [`exp-find_db_instance_references`](postgres-common-contracts/f.md#exp-find_db_instance_references) | `instance: string` | `fetch: boolean`, `git_ref: string`, `infrastructure_path: string`, `max_matches: integer`, `service_configuration_path: string` |
| [`exp-find_duplicate_indexes`](postgres-common-contracts/f.md#exp-find_duplicate_indexes) |  | `schema: string` |
| [`exp-find_sensitive_columns`](postgres-common-contracts/f.md#exp-find_sensitive_columns) |  | `schema: string` |
| [`exp-find_seq_scan_queries`](postgres-common-contracts/f.md#exp-find_seq_scan_queries) |  | `candidates: integer`, `explain_queries: boolean`, `limit: integer`, `min_calls: integer`, `schema: string` |
| [`exp-find_unindexed_foreign_keys`](postgres-common-contracts/f.md#exp-find_unindexed_foreign_keys) |  | `schema: string` |
| [`exp-find_unused_objects`](postgres-common-contracts/f.md#exp-find_unused_objects) |  | `schema: string` |
| [`exp-fix_bloat`](postgres-common-contracts/f.md#exp-fix_bloat) |  | `action: string`, `concurrent: boolean`, `confirm: boolean`, `dry_run: boolean`, `index: string`, `min_dead_pct: number`, `schema: string`, `table: string` |
| [`exp-fix_brew_path_shadow`](postgres-common-contracts/f.md#exp-fix_brew_path_shadow) | `formula: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-fix_env0_snapshot_destroy_failure`](postgres-common-contracts/f.md#exp-fix_env0_snapshot_destroy_failure) |  | `confirm: boolean`, `deployment_id: string`, `dry_run: boolean`, `environment_id: string`, `plan_timeout_s: number`, `poll_s: number`, `project_id: string`, `url: string` |
| [`exp-fix_performance`](postgres-common-contracts/f.md#exp-fix_performance) |  | `action: string`, `confirm: boolean`, `dry_run: boolean`, `min_wait_seconds: number`, `pid: integer` |
| [`exp-follow_infrastructure_job`](postgres-common-contracts/f.md#exp-follow_infrastructure_job) | `name: string` | `interval_seconds: integer`, `organization_region: string`, `repo: string`, `resource: string`, `timeout_seconds: integer` |
| [`exp-full_text_search`](postgres-common-contracts/f.md#exp-full_text_search) | `query: string` | `column: string`, `schema: string`, `table: string`, `top_n: integer` |
| [`exp-fuzzy_search`](postgres-common-contracts/f.md#exp-fuzzy_search) | `query: string` | `column: string`, `schema: string`, `table: string`, `top_n: integer` |

## G

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-generate_embedding`](postgres-common-contracts/g.md#exp-generate_embedding) | `text: string` |  |
| [`exp-generate_schema_diagram`](postgres-common-contracts/g.md#exp-generate_schema_diagram) |  | `schema: string` |
| [`exp-get_async_io_status`](postgres-common-contracts/g.md#exp-get_async_io_status) |  |  |
| [`exp-get_autovacuum_activity`](postgres-common-contracts/g.md#exp-get_autovacuum_activity) |  | `hours_back: integer`, `limit: integer`, `schema_name: string` |
| [`exp-get_autovacuum_status`](postgres-common-contracts/g.md#exp-get_autovacuum_status) |  | `limit: integer`, `schema_name: string` |
| [`exp-get_aws_support_case_communications`](postgres-common-contracts/g.md#exp-get_aws_support_case_communications) |  | `after_time: string`, `before_time: string`, `case_id: string`, `display_id: string`, `max_results: integer`, `next_token: string`, `profile: string`, `project_name: string` |
| [`exp-get_azure_support_ticket_communications`](postgres-common-contracts/g.md#exp-get_azure_support_ticket_communications) |  | `page_token: string`, `subscription_id: string`, `support_ticket_id: string`, `ticket_name: string` |
| [`exp-get_comments`](postgres-common-contracts/g.md#exp-get_comments) |  | `objectName: string`, `object_name: string`, `schema: string`, `table: string` |
| [`exp-get_constraints`](postgres-common-contracts/g.md#exp-get_constraints) |  | `constraint_type: string`, `schema: string`, `table: string`, `tableName: string` |
| [`exp-get_current_database_info`](postgres-common-contracts/g.md#exp-get_current_database_info) |  |  |
| [`exp-get_database_conflicts_stats`](postgres-common-contracts/g.md#exp-get_database_conflicts_stats) |  |  |
| [`exp-get_database_schema_info`](postgres-common-contracts/g.md#exp-get_database_schema_info) |  | `schema_name: string` |
| [`exp-get_document`](postgres-common-contracts/g.md#exp-get_document) |  | `document_id: string`, `full_content: boolean`, `id: string`, `summary_chars: integer` |
| [`exp-get_enums`](postgres-common-contracts/g.md#exp-get_enums) |  | `enumName: string`, `enum_name: string`, `schema: string` |
| [`exp-get_env0_deployment_actor`](postgres-common-contracts/g.md#exp-get_env0_deployment_actor) |  | `deployment_id: string`, `include_audit: boolean`, `organization_id: string`, `url: string` |
| [`exp-get_functions`](postgres-common-contracts/g.md#exp-get_functions) |  | `functionName: string`, `include_definition: boolean`, `name: string`, `schema: string` |
| [`exp-get_gcp_support_case_comments`](postgres-common-contracts/g.md#exp-get_gcp_support_case_comments) | `project_id: string` | `case_name: string`, `case_number: string`, `include_case: boolean`, `page_size: integer`, `page_token: string` |
| [`exp-get_github_actions_job_log`](postgres-common-contracts/g.md#exp-get_github_actions_job_log) |  | `grep: string`, `job_id: integer`, `repo: string`, `tail_lines: integer`, `url: string` |
| [`exp-get_heavy_queries_by_cpu`](postgres-common-contracts/g.md#exp-get_heavy_queries_by_cpu) |  | `limit: integer`, `min_calls: integer`, `sort_by: string` |
| [`exp-get_heavy_queries_by_io`](postgres-common-contracts/g.md#exp-get_heavy_queries_by_io) |  | `limit: integer`, `min_calls: integer`, `sort_by: string` |
| [`exp-get_index_io_stats`](postgres-common-contracts/g.md#exp-get_index_io_stats) |  | `schema_name: string` |
| [`exp-get_join_graph`](postgres-common-contracts/g.md#exp-get_join_graph) |  | `min_executions: integer` |
| [`exp-get_join_summary`](postgres-common-contracts/g.md#exp-get_join_summary) |  |  |
| [`exp-get_lock_monitoring`](postgres-common-contracts/g.md#exp-get_lock_monitoring) |  | `granted_only: boolean`, `limit: integer` |
| [`exp-get_object_details`](postgres-common-contracts/g.md#exp-get_object_details) |  | `name: string`, `object_name: string`, `object_type: string`, `schema: string`, `schema_name: string` |
| [`exp-get_per_backend_io_stats`](postgres-common-contracts/g.md#exp-get_per_backend_io_stats) |  | `limit: integer` |
| [`exp-get_pg_stat_monitor_recent_queries`](postgres-common-contracts/g.md#exp-get_pg_stat_monitor_recent_queries) |  | `limit: integer` |
| [`exp-get_prompt_template`](postgres-common-contracts/g.md#exp-get_prompt_template) |  | `mode: string`, `section: string` |
| [`exp-get_pull_request_diff`](postgres-common-contracts/g.md#exp-get_pull_request_diff) |  | `max_chars: integer`, `pull_number: integer`, `repo: string`, `url: string` |
| [`exp-get_rds_endpoint`](postgres-common-contracts/g.md#exp-get_rds_endpoint) | `db_instance_identifier: string`, `project_name: string`, `region: string` | `db_cluster_identifier: string` |
| [`exp-get_rls_policies`](postgres-common-contracts/g.md#exp-get_rls_policies) |  | `schema: string`, `table: string`, `tableName: string` |
| [`exp-get_running_vacuum_operations`](postgres-common-contracts/g.md#exp-get_running_vacuum_operations) |  |  |
| [`exp-get_schema_info`](postgres-common-contracts/g.md#exp-get_schema_info) |  | `compact: boolean`, `schema_name: string`, `table_name: string`, `vector_tables_only: boolean` |
| [`exp-get_table_interactions`](postgres-common-contracts/g.md#exp-get_table_interactions) |  | `min_joins: integer` |
| [`exp-get_table_io_stats`](postgres-common-contracts/g.md#exp-get_table_io_stats) |  | `schema_name: string` |
| [`exp-get_table_schema_info`](postgres-common-contracts/g.md#exp-get_table_schema_info) |  | `schema_name: string`, `table_name: string` |
| [`exp-get_table_size_info`](postgres-common-contracts/g.md#exp-get_table_size_info) |  | `limit: integer`, `pattern: string`, `schema: string` |
| [`exp-get_top_queries`](postgres-common-contracts/g.md#exp-get_top_queries) |  | `frac_threshold: number`, `limit: integer`, `sort_by: string` |
| [`exp-get_triggers`](postgres-common-contracts/g.md#exp-get_triggers) |  | `schema: string`, `table: string`, `tableName: string` |
| [`exp-get_user_functions_stats`](postgres-common-contracts/g.md#exp-get_user_functions_stats) |  |  |
| [`exp-get_user_list`](postgres-common-contracts/g.md#exp-get_user_list) |  |  |
| [`exp-get_vacuum_effectiveness_analysis`](postgres-common-contracts/g.md#exp-get_vacuum_effectiveness_analysis) |  | `limit: integer`, `schema_name: string` |
| [`exp-get_wait_events`](postgres-common-contracts/g.md#exp-get_wait_events) |  | `wait_event_type: string` |
| [`exp-get_wal_status`](postgres-common-contracts/g.md#exp-get_wal_status) |  |  |
| [`exp-get_wal_summarizer_status`](postgres-common-contracts/g.md#exp-get_wal_summarizer_status) |  |  |
| [`exp-git_commit_and_push`](postgres-common-contracts/g.md#exp-git_commit_and_push) | `cwd: string`, `message: string` | `confirm: boolean`, `dry_run: boolean`, `paths: string[]`, `push: boolean`, `set_upstream: boolean` |
| [`exp-git_linearize_branch_onto_base`](postgres-common-contracts/g.md#exp-git_linearize_branch_onto_base) | `cwd: string`, `message: string` | `base_ref: string`, `branch: string`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-git_review_diff`](postgres-common-contracts/g.md#exp-git_review_diff) |  | `commit: string`, `context_lines: integer`, `max_bytes: integer`, `max_files: integer`, `paths: string[]`, `range: string`, `repo: string`, `stat_only: boolean` |
| [`exp-github_app_private_key`](postgres-common-contracts/g.md#exp-github_app_private_key) |  | `confirm: boolean`, `dry_run: boolean`, `environment: string`, `replace: boolean`, `store: boolean` |
| [`exp-gmail_create_app_passwords`](postgres-common-contracts/g.md#exp-gmail_create_app_passwords) |  | `accounts: string[]`, `confirm: boolean` |
| [`exp-gmail_imap_accounts`](postgres-common-contracts/g.md#exp-gmail_imap_accounts) |  |  |
| [`exp-gmail_imap_delete_marketing`](postgres-common-contracts/g.md#exp-gmail_imap_delete_marketing) | `confirm: boolean` | `account: string`, `permanent: boolean`, `query: string` |
| [`exp-gmail_imap_delete_old_mail`](postgres-common-contracts/g.md#exp-gmail_imap_delete_old_mail) | `confirm: boolean`, `older_than: string`, `senders: string[]` | `account: string`, `permanent: boolean` |
| [`exp-gmail_imap_empty_spam`](postgres-common-contracts/g.md#exp-gmail_imap_empty_spam) | `confirm: boolean` | `account: string` |
| [`exp-gmail_imap_prune_all_domains`](postgres-common-contracts/g.md#exp-gmail_imap_prune_all_domains) | `confirm: boolean` | `account: string`, `exclude: string[]`, `keep: integer`, `max_moves: integer` |
| [`exp-gmail_imap_prune_sender`](postgres-common-contracts/g.md#exp-gmail_imap_prune_sender) | `confirm: boolean`, `senders: string[]` | `account: string`, `keep: integer` |
| [`exp-gmail_imap_read`](postgres-common-contracts/g.md#exp-gmail_imap_read) | `uid: string` | `account: string`, `mailbox: string` |
| [`exp-gmail_imap_restore_to_label`](postgres-common-contracts/g.md#exp-gmail_imap_restore_to_label) | `confirm: boolean`, `label: string`, `sender: string` | `account: string` |
| [`exp-gmail_imap_search`](postgres-common-contracts/g.md#exp-gmail_imap_search) | `query: string` | `account: string`, `limit: integer`, `mailbox: string` |
| [`exp-gmail_imap_setup_terminal`](postgres-common-contracts/g.md#exp-gmail_imap_setup_terminal) |  | `accounts: string[]`, `confirm: boolean` |
| [`exp-gmail_imap_unsubscribe`](postgres-common-contracts/g.md#exp-gmail_imap_unsubscribe) | `uid: string` | `account: string`, `confirm: boolean` |
| [`exp-gmail_imap_unsubscribe_batch`](postgres-common-contracts/g.md#exp-gmail_imap_unsubscribe_batch) | `confirm: boolean` | `account: string`, `limit: integer`, `query: string`, `senders: string[]` |
| [`exp-google_drive_comment_write`](postgres-common-contracts/g.md#exp-google_drive_comment_write) | `action: string`, `confirm: boolean`, `file_id: string` | `anchor: string`, `comment_id: string`, `content: string`, `reply_id: string` |
| [`exp-google_drive_comments_list`](postgres-common-contracts/g.md#exp-google_drive_comments_list) | `file_id: string` | `include_deleted: boolean`, `page_size: integer`, `page_token: string`, `start_modified_time: string` |
| [`exp-google_drive_delete`](postgres-common-contracts/g.md#exp-google_drive_delete) | `action: string`, `confirm: boolean`, `file_id: string` |  |
| [`exp-google_drive_download`](postgres-common-contracts/g.md#exp-google_drive_download) | `file_id: string` | `dest_dir: string` |
| [`exp-google_drive_find`](postgres-common-contracts/g.md#exp-google_drive_find) |  | `folder_id: string`, `path: string` |
| [`exp-google_drive_share`](postgres-common-contracts/g.md#exp-google_drive_share) | `file_id: string` | `email: string`, `role: string`, `type: string` |
| [`exp-google_drive_upload`](postgres-common-contracts/g.md#exp-google_drive_upload) | `confirm: boolean`, `local_path: string` | `file_id: string`, `folder_id: string`, `mime_type: string`, `name: string` |
| [`exp-google_slides_batch_update`](postgres-common-contracts/g.md#exp-google_slides_batch_update) | `presentation_id: string`, `requests: object[]` | `required_revision_id: string` |
| [`exp-google_slides_create`](postgres-common-contracts/g.md#exp-google_slides_create) |  | `title: string` |
| [`exp-google_slides_fill_two_column`](postgres-common-contracts/g.md#exp-google_slides_fill_two_column) | `presentation_id: string`, `slides: object[]` | `required_revision_id: string` |
| [`exp-google_slides_get`](postgres-common-contracts/g.md#exp-google_slides_get) | `presentation_id: string` |  |
| [`exp-graph_assertion_evidence`](postgres-common-contracts/g.md#exp-graph_assertion_evidence) | `name: string`, `tenant_id: string` | `limit: integer` |
| [`exp-graph_augmented_search`](postgres-common-contracts/g.md#exp-graph_augmented_search) | `query_text: string` | `candidate_limit: integer`, `entity_names: string[]`, `graph_depth: integer`, `include_graph: boolean`, `include_lexical: boolean`, `max_entities: integer`, `metadata: object`, `source: string`, `top_n: integer` |
| [`exp-graph_query`](postgres-common-contracts/g.md#exp-graph_query) | `query: string` | `columns: string` |
| [`exp-graph_stats`](postgres-common-contracts/g.md#exp-graph_stats) |  |  |

## H

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-hermes_cli_run`](postgres-common-contracts/h.md#exp-hermes_cli_run) | `argv: string[]` | `confirm: boolean`, `dry_run: boolean`, `expect: string`, `max_attempts: integer`, `timeout_seconds: integer` |
| [`exp-hermes_desktop_rebuild`](postgres-common-contracts/h.md#exp-hermes_desktop_rebuild) |  | `action: string`, `confirm: boolean`, `force_build: boolean`, `relaunch: boolean` |
| [`exp-hermes_mem0_backend_check`](postgres-common-contracts/h.md#exp-hermes_mem0_backend_check) |  | `action: string`, `confirm: boolean`, `dry_run: boolean` |
| [`exp-hermes_profile`](postgres-common-contracts/h.md#exp-hermes_profile) |  | `action: string`, `clone_from: string`, `confirm: boolean`, `description: string`, `dry_run: boolean`, `name: string`, `new_name: string`, `old_name: string` |
| [`exp-hermes_update`](postgres-common-contracts/h.md#exp-hermes_update) |  | `action: string`, `confirm: boolean` |
| [`exp-hybrid_search`](postgres-common-contracts/h.md#exp-hybrid_search) | `query_text: string` | `apply_reranker: boolean`, `candidate_limit: integer`, `graph_depth: integer`, `include_fts: boolean`, `include_graph: boolean`, `max_context_chars: integer`, `metadata: object`, `rerank_limit: integer`, `source: string`, `status: string`, `table_name: string`, `tenant_id: string`, `top_n: integer` |

## I

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-identify_missing_indexes`](postgres-common-contracts/i.md#exp-identify_missing_indexes) |  | `min_uses: integer` |
| [`exp-index_recommendations`](postgres-common-contracts/i.md#exp-index_recommendations) |  | `candidates: string[]`, `max_candidates: integer`, `min_improvement_pct: number`, `params: any[]`, `queryid: integer`, `range_days: number`, `schema: string`, `sql: string`, `table: string` |
| [`exp-index_stats`](postgres-common-contracts/i.md#exp-index_stats) |  | `limit: integer`, `schema: string`, `table: string` |
| [`exp-index_tuning_report`](postgres-common-contracts/i.md#exp-index_tuning_report) |  | `known_new_indexes: string[]`, `min_table_bytes: integer`, `range_days: integer`, `recommendation_limit: integer`, `schema: string`, `statement_limit: integer`, `target: string` |
| [`exp-infrastructure_local_branch_test`](postgres-common-contracts/i.md#exp-infrastructure_local_branch_test) |  | `db_name: string`, `port: integer`, `repo: string` |
| [`exp-infrastructure_local_pg_tests`](postgres-common-contracts/i.md#exp-infrastructure_local_pg_tests) |  | `db_name: string`, `keyword: string`, `paths: string[]`, `repo: string` |
| [`exp-infrastructure_local_worker_start`](postgres-common-contracts/i.md#exp-infrastructure_local_worker_start) |  | `db_name: string`, `env_file: string`, `port: integer`, `regions: string[]`, `repo: string` |
| [`exp-infrastructure_local_worker_status`](postgres-common-contracts/i.md#exp-infrastructure_local_worker_status) |  | `log_lines: integer` |
| [`exp-infrastructure_local_worker_stop`](postgres-common-contracts/i.md#exp-infrastructure_local_worker_stop) |  |  |
| [`exp-infrastructure_local_worker_submit`](postgres-common-contracts/i.md#exp-infrastructure_local_worker_submit) |  | `case: string`, `confirm: string`, `region: string` |
| [`exp-infrastructure_staging_e2e_api_status`](postgres-common-contracts/i.md#exp-infrastructure_staging_e2e_api_status) | `name: string` | `organization_region: string`, `repo: string`, `resource: string` |
| [`exp-infrastructure_staging_e2e_status`](postgres-common-contracts/i.md#exp-infrastructure_staging_e2e_status) | `job_id: string` |  |
| [`exp-infrastructure_tier_b_admission`](postgres-common-contracts/i.md#exp-infrastructure_tier_b_admission) |  | `confirm: boolean`, `repo: string` |
| [`exp-ingest_document`](postgres-common-contracts/i.md#exp-ingest_document) |  | `chunk_overlap: integer`, `chunk_words: integer`, `content: string`, `extract_graph: boolean`, `metadata: object`, `path: string`, `source: string`, `status: string`, `tenant_id: string`, `title: string` |
| [`exp-initialize_join_analysis_schema`](postgres-common-contracts/i.md#exp-initialize_join_analysis_schema) |  |  |
| [`exp-inspect_airflow_internet_gates`](postgres-common-contracts/i.md#exp-inspect_airflow_internet_gates) |  |  |
| [`exp-inspect_airflow_postgres_gates`](postgres-common-contracts/i.md#exp-inspect_airflow_postgres_gates) |  |  |
| [`exp-inspect_db_pull_request`](postgres-common-contracts/i.md#exp-inspect_db_pull_request) |  | `compare_live_dr_replica: string`, `files: string[]`, `infrastructure_path: string`, `keys: string[]`, `profile: string`, `project_name: string`, `pull_number: integer`, `repo: string`, `url: string`, `verify_aws: boolean` |
| [`exp-inspect_local_postgres_watchdog`](postgres-common-contracts/i.md#exp-inspect_local_postgres_watchdog) |  |  |
| [`exp-inspect_mcp_processes`](postgres-common-contracts/i.md#exp-inspect_mcp_processes) |  | `kill_window_minutes: integer` |
| [`exp-inspect_tcc_prompts`](postgres-common-contracts/i.md#exp-inspect_tcc_prompts) |  | `service: string`, `window_minutes: integer` |
| [`exp-install_local_postgres_watchdog`](postgres-common-contracts/i.md#exp-install_local_postgres_watchdog) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-install_python_package_all`](postgres-common-contracts/i.md#exp-install_python_package_all) |  | `action: string`, `dry_run: boolean`, `exclude: string[]`, `module: string`, `package: string`, `version: string` |

## K

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-k8s_deployment_status`](postgres-common-contracts/k.md#exp-k8s_deployment_status) | `context: string`, `deployment: string`, `namespace: string` |  |
| [`exp-k8s_find_namespace_contexts`](postgres-common-contracts/k.md#exp-k8s_find_namespace_contexts) | `namespace: string` | `contexts: string[]`, `timeout_seconds: integer` |
| [`exp-k8s_pod_logs`](postgres-common-contracts/k.md#exp-k8s_pod_logs) | `context: string`, `namespace: string` | `container: string`, `contains: string[]`, `deployment: string`, `max_chars: integer`, `pod: string`, `previous: boolean`, `since_seconds: integer`, `tail_lines: integer`, `timestamps: boolean` |
| [`exp-k8s_rollout_restart`](postgres-common-contracts/k.md#exp-k8s_rollout_restart) | `context: string`, `deployment: string`, `namespace: string` | `confirm: boolean`, `wait_seconds: integer` |
| [`exp-kill_postgres_mcp`](postgres-common-contracts/k.md#exp-kill_postgres_mcp) |  |  |

## L

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-link_azure_support_case_to_jira`](postgres-common-contracts/l.md#exp-link_azure_support_case_to_jira) | `jira_issue_key: string`, `support_ticket_id: string` | `confirm: boolean`, `dry_run: boolean`, `jira_email: string`, `resource: string`, `subscription: string`, `ticket_name: string`, `title: string` |
| [`exp-list_active_queries`](postgres-common-contracts/l.md#exp-list_active_queries) |  | `limit: integer`, `min_seconds: number` |
| [`exp-list_approved_unmerged_or_unapplied_prs`](postgres-common-contracts/l.md#exp-list_approved_unmerged_or_unapplied_prs) |  | `days: integer`, `limit: integer`, `repos: string[]` |
| [`exp-list_aws_account_regions`](postgres-common-contracts/l.md#exp-list_aws_account_regions) | `project_name: string` | `profile: string`, `regions: string[]` |
| [`exp-list_azure_support_tickets`](postgres-common-contracts/l.md#exp-list_azure_support_tickets) |  | `all_subscriptions: boolean`, `contact_email: string`, `created_by_me: boolean`, `max_tickets: integer`, `subscription_id: string` |
| [`exp-list_blockers`](postgres-common-contracts/l.md#exp-list_blockers) |  | `include_granted: boolean`, `min_wait_seconds: number` |
| [`exp-list_connections`](postgres-common-contracts/l.md#exp-list_connections) |  |  |
| [`exp-list_databases`](postgres-common-contracts/l.md#exp-list_databases) |  | `include_system: boolean` |
| [`exp-list_db_entries`](postgres-common-contracts/l.md#exp-list_db_entries) |  | `files: string[]`, `kind: string` |
| [`exp-list_db_info_entries`](postgres-common-contracts/l.md#exp-list_db_info_entries) |  | `cloud_resource_name: string`, `environment: string`, `region: string` |
| [`exp-list_documents`](postgres-common-contracts/l.md#exp-list_documents) |  | `limit: integer`, `source: string`, `status: string`, `tenant_id: string` |
| [`exp-list_e2e_staging_instances`](postgres-common-contracts/l.md#exp-list_e2e_staging_instances) |  | `aws_profile: string`, `aws_regions: string[]`, `clouds: string[]`, `gcp_projects: string[]`, `name_contains: string` |
| [`exp-list_env0_db_drifted`](postgres-common-contracts/l.md#exp-list_env0_db_drifted) |  | `always_include_environments: string[]`, `exclude_environments: string[]`, `include_disabled: boolean`, `include_excluded: boolean`, `include_ok: boolean`, `only_last_deploy_success: boolean`, `organization_id: string` |
| [`exp-list_env0_db_not_approved`](postgres-common-contracts/l.md#exp-list_env0_db_not_approved) |  | `deployers: string[]`, `exclude_environments: string[]`, `include_excluded: boolean`, `organization_id: string` |
| [`exp-list_env0_environment_deployments`](postgres-common-contracts/l.md#exp-list_env0_environment_deployments) |  | `created_after: string`, `created_before: string`, `deployer: string`, `environment_id: string`, `limit: integer`, `project_id: string`, `statuses: string[]`, `url: string` |
| [`exp-list_gcp_old_network_arch_instances`](postgres-common-contracts/l.md#exp-list_gcp_old_network_arch_instances) |  | `projects: string[]`, `region: string` |
| [`exp-list_locks`](postgres-common-contracts/l.md#exp-list_locks) |  | `granted_only: boolean`, `limit: integer` |
| [`exp-list_merged_undeployed_prs`](postgres-common-contracts/l.md#exp-list_merged_undeployed_prs) |  | `days: integer`, `deployed_ref: string`, `limit: integer`, `repo: string` |
| [`exp-list_objects`](postgres-common-contracts/l.md#exp-list_objects) |  | `cursor: string`, `kind: string`, `limit: integer`, `name_filter: string`, `object_type: string`, `page_size: integer`, `schema: string` |
| [`exp-list_open_authored_prs`](postgres-common-contracts/l.md#exp-list_open_authored_prs) |  | `approved_only: boolean`, `limit: integer`, `not_approved_only: boolean`, `owner: string`, `repos: string[]` |
| [`exp-list_open_prs_not_by_me`](postgres-common-contracts/l.md#exp-list_open_prs_not_by_me) |  | `db_only: boolean`, `exclude_already_approved: boolean`, `exclude_already_approved_by_me: boolean`, `include_drafts: boolean`, `limit: integer`, `owner: string`, `repos: string[]`, `requested_reviewer_only: boolean` |
| [`exp-list_organization_ec2_instances`](postgres-common-contracts/l.md#exp-list_organization_ec2_instances) |  | `describe_instance_id: string`, `instance_states: string[]`, `name_contains: string`, `profile: string`, `project_name: string`, `region: string` |
| [`exp-list_review_threads`](postgres-common-contracts/l.md#exp-list_review_threads) | `pull_number: integer`, `repo: string` | `comment_preview_chars: integer`, `include_reviews: boolean`, `include_threads: boolean`, `omit_comments: boolean`, `review_author_contains: string`, `unresolved_only: boolean` |
| [`exp-list_schemas`](postgres-common-contracts/l.md#exp-list_schemas) |  | `include_system: boolean` |
| [`exp-list_sdm_connection_pool_hotspots`](postgres-common-contracts/l.md#exp-list_sdm_connection_pool_hotspots) |  | `clouds: string[]`, `dry_run: boolean`, `env: string`, `min_pct: number`, `workers: integer`, `write_path: string` |
| [`exp-list_tables`](postgres-common-contracts/l.md#exp-list_tables) |  | `schema: string` |
| [`exp-llm_gateway_models`](postgres-common-contracts/l.md#exp-llm_gateway_models) |  | `check: string[]`, `contains: string`, `include_pricing: boolean`, `owned_by: string` |
| [`exp-llm_gateway_probe_model`](postgres-common-contracts/l.md#exp-llm_gateway_probe_model) | `models: string[]` | `endpoint: string`, `max_tokens: integer`, `prompt: string` |
| [`exp-llm_gateway_sync_credentials`](postgres-common-contracts/l.md#exp-llm_gateway_sync_credentials) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-llm_gateway_usage`](postgres-common-contracts/l.md#exp-llm_gateway_usage) |  | `days: integer`, `include_daily: boolean`, `include_raw: boolean`, `top_models: integer` |
| [`exp-local_file_copy`](postgres-common-contracts/l.md#exp-local_file_copy) | `destination: string`, `source: string` | `confirm: boolean`, `dry_run: boolean`, `overwrite: boolean` |
| [`exp-local_file_create`](postgres-common-contracts/l.md#exp-local_file_create) | `content: string`, `path: string` | `confirm: boolean`, `dry_run: boolean`, `overwrite: boolean` |
| [`exp-local_file_delete`](postgres-common-contracts/l.md#exp-local_file_delete) | `path: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-local_file_rename`](postgres-common-contracts/l.md#exp-local_file_rename) | `destination: string`, `source: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-lookup_ip_region`](postgres-common-contracts/l.md#exp-lookup_ip_region) | `ip: string` |  |
| [`exp-lookup_qa_cache`](postgres-common-contracts/l.md#exp-lookup_qa_cache) | `question: string` | `max_distance: number`, `status: string`, `tenant_id: string`, `top_n: integer` |

## M

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-mem0_add`](postgres-common-contracts/m.md#exp-mem0_add) | `data: any` | `app_id: string`, `infer: boolean`, `metadata: object`, `type: string`, `user_id: string` |
| [`exp-mem0_search`](postgres-common-contracts/m.md#exp-mem0_search) |  | `app_id: string`, `limit: integer`, `queries: string[]`, `query: string`, `question: string`, `rerank: boolean`, `threshold: number`, `top_n: integer`, `type: string`, `user_id: string` |
| [`exp-migrate_browser_profile`](postgres-common-contracts/m.md#exp-migrate_browser_profile) | `source_profile_dir: string`, `target_profile_dir: string` | `dry_run: boolean`, `mode: string`, `scope: string`, `source_keychain_service: string`, `target_keychain_service: string` |
| [`exp-migration_apply`](postgres-common-contracts/m.md#exp-migration_apply) | `migration_sql: string`, `version: string` | `applied_by: string`, `description: string`, `rollback_sql: string`, `schema: string`, `source_system: string` |
| [`exp-migration_history`](postgres-common-contracts/m.md#exp-migration_history) |  | `limit: integer`, `offset: integer`, `schema: string`, `source_system: string`, `status: string` |
| [`exp-migration_init`](postgres-common-contracts/m.md#exp-migration_init) |  | `schema: string` |
| [`exp-migration_record`](postgres-common-contracts/m.md#exp-migration_record) | `migration_sql: string`, `version: string` | `applied_by: string`, `description: string`, `rollback_sql: string`, `schema: string`, `source_system: string` |
| [`exp-migration_risks`](postgres-common-contracts/m.md#exp-migration_risks) | `migration_sql: string` | `sql: string` |
| [`exp-migration_rollback`](postgres-common-contracts/m.md#exp-migration_rollback) |  | `dry_run: boolean`, `id: integer`, `schema: string`, `version: string` |
| [`exp-migration_status`](postgres-common-contracts/m.md#exp-migration_status) |  | `schema: string` |
| [`exp-monitor_database`](postgres-common-contracts/m.md#exp-monitor_database) |  | `alertThresholds: object`, `includeLocks: boolean`, `includeQueries: boolean`, `includeReplication: boolean`, `includeTables: boolean` |

## N

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-normalize_graph`](postgres-common-contracts/n.md#exp-normalize_graph) |  | `dry_run: boolean` |

## O

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-odp_slides`](postgres-common-contracts/o.md#exp-odp_slides) | `path: string` | `edits: object[]`, `font_map: object`, `gap_cm: number`, `margin_cm: number`, `min_font_pt: number`, `mode: string`, `output_path: string`, `picture: object`, `shapes: object[]`, `slides: integer[]`, `text_chars: integer` |
| [`exp-onepassword_service_account`](postgres-common-contracts/o.md#exp-onepassword_service_account) |  | `confirm: boolean`, `dry_run: boolean`, `name: string`, `replace: boolean`, `vaults: string[]` |
| [`exp-onepassword_status`](postgres-common-contracts/o.md#exp-onepassword_status) |  |  |
| [`exp-open_gcloud_login_terminal`](postgres-common-contracts/o.md#exp-open_gcloud_login_terminal) |  | `account: string`, `dry_run: boolean` |
| [`exp-open_local_file`](postgres-common-contracts/o.md#exp-open_local_file) | `path: string` | `app: string` |
| [`exp-open_macos_app`](postgres-common-contracts/o.md#exp-open_macos_app) |  | `bundle: string`, `dry_run: boolean`, `name: string`, `relaunch: boolean`, `settings_pane: string` |
| [`exp-open_slack_cli_login_terminal`](postgres-common-contracts/o.md#exp-open_slack_cli_login_terminal) |  | `confirm: boolean`, `dry_run: boolean` |

## P

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-parallel_query_history`](postgres-common-contracts/p.md#exp-parallel_query_history) |  | `limit: integer`, `min_calls: integer`, `min_launched: integer` |
| [`exp-parallel_query_snapshot`](postgres-common-contracts/p.md#exp-parallel_query_snapshot) |  | `leader_pid: integer`, `min_elapsed_seconds: number` |
| [`exp-partition_strategy_suggest`](postgres-common-contracts/p.md#exp-partition_strategy_suggest) | `table: string` | `schema: string` |
| [`exp-performance_baseline`](postgres-common-contracts/p.md#exp-performance_baseline) |  | `name: string` |
| [`exp-pg_cluster_backup_status`](postgres-common-contracts/p.md#exp-pg_cluster_backup_status) |  | `out_dir: string` |
| [`exp-pg_kcache_database_stats`](postgres-common-contracts/p.md#exp-pg_kcache_database_stats) |  | `compact: boolean`, `database: string` |
| [`exp-pg_kcache_query_stats`](postgres-common-contracts/p.md#exp-pg_kcache_query_stats) |  | `compact: boolean`, `dbname: string`, `limit: integer`, `minCalls: integer`, `orderBy: string`, `queryPreviewLength: integer`, `username: string` |
| [`exp-pg_kcache_resource_analysis`](postgres-common-contracts/p.md#exp-pg_kcache_resource_analysis) |  | `compact: boolean`, `limit: integer`, `minCalls: integer`, `queryId: string`, `queryPreviewLength: integer`, `threshold: number` |
| [`exp-pg_kcache_top_cpu`](postgres-common-contracts/p.md#exp-pg_kcache_top_cpu) |  | `compact: boolean`, `limit: integer`, `queryPreviewLength: integer` |
| [`exp-pg_kcache_top_io`](postgres-common-contracts/p.md#exp-pg_kcache_top_io) |  | `compact: boolean`, `limit: integer`, `queryPreviewLength: integer`, `type: string` |
| [`exp-pg_partman_analyze_partition_health`](postgres-common-contracts/p.md#exp-pg_partman_analyze_partition_health) |  | `limit: integer`, `parentTable: string` |
| [`exp-pg_partman_check_default`](postgres-common-contracts/p.md#exp-pg_partman_check_default) | `parentTable: string` |  |
| [`exp-pg_partman_show_config`](postgres-common-contracts/p.md#exp-pg_partman_show_config) |  | `limit: integer`, `parentTable: string` |
| [`exp-pg_partman_show_partitions`](postgres-common-contracts/p.md#exp-pg_partman_show_partitions) | `parentTable: string` | `includeDefault: boolean`, `limit: integer`, `order: string` |
| [`exp-pg_vector_performance`](postgres-common-contracts/p.md#exp-pg_vector_performance) |  | `column: string`, `schema: string`, `table: string`, `testVector: number[]` |
| [`exp-pin_db_live_primary_flags`](postgres-common-contracts/p.md#exp-pin_db_live_primary_flags) | `capture: object`, `cloud: string`, `override_file: string` | `confirm: boolean`, `dry_run: boolean`, `repo_path: string` |
| [`exp-pin_db_replica_raise_flags`](postgres-common-contracts/p.md#exp-pin_db_replica_raise_flags) | `cloud: string`, `override_file: string` | `confirm: boolean`, `dry_run: boolean`, `repo_path: string` |
| [`exp-plan_azure_e2e_destroy_sequence`](postgres-common-contracts/p.md#exp-plan_azure_e2e_destroy_sequence) | `customer: string`, `name: string`, `resource_group: string`, `subscription: string` | `dry_run: boolean`, `replica_resource_group: string` |
| [`exp-post_pr_comment`](postgres-common-contracts/p.md#exp-post_pr_comment) | `body: string`, `pull_number: integer`, `repo: string` |  |
| [`exp-postgres_performance_advisor`](postgres-common-contracts/p.md#exp-postgres_performance_advisor) |  | `health_type: string`, `schema: string`, `sections: string[]`, `target: string`, `topN: integer` |
| [`exp-pr_apply_status`](postgres-common-contracts/p.md#exp-pr_apply_status) |  | `stale_after_s: integer`, `status_path: string` |
| [`exp-probe_expert_package`](postgres-common-contracts/p.md#exp-probe_expert_package) |  | `packages: string[]`, `timeout: integer` |
| [`exp-probe_https_trust`](postgres-common-contracts/p.md#exp-probe_https_trust) | `python: string`, `url: string` | `clean_env: boolean`, `hermes_root: string` |
| [`exp-project_session_graph`](postgres-common-contracts/p.md#exp-project_session_graph) |  | `rebuild: boolean`, `session_id: string` |
| [`exp-propose_mcp_improvements`](postgres-common-contracts/p.md#exp-propose_mcp_improvements) |  | `limit: integer`, `min_sessions: integer` |
| [`exp-prune_claude_md`](postgres-common-contracts/p.md#exp-prune_claude_md) |  | `confirm: boolean`, `dry_run: boolean`, `min_words: integer`, `notes_dir: string`, `path: string` |
| [`exp-prune_legacy_agent_legacy_symlinks`](postgres-common-contracts/p.md#exp-prune_legacy_agent_legacy_symlinks) |  | `confirm: boolean`, `dry_run: boolean` |

## Q

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-query`](postgres-common-contracts/q.md#exp-query) | `sql: string` | `max_rows: integer` |
| [`exp-query_plan_compare`](postgres-common-contracts/q.md#exp-query_plan_compare) | `query1: string`, `query2: string` | `analyze: boolean`, `compact: boolean` |
| [`exp-query_plan_stats`](postgres-common-contracts/q.md#exp-query_plan_stats) |  | `limit: integer`, `truncateQuery: integer` |
| [`exp-queue_env0_cleanup_plan`](postgres-common-contracts/q.md#exp-queue_env0_cleanup_plan) | `customer_name: string` | `confirm: boolean`, `dry_run: boolean`, `environment_id: string`, `plan_timeout_s: number`, `poll_s: number`, `project_id: string`, `resource_identifiers: string[]`, `url: string` |

## R

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-rds_endpoints_from_terraform_state`](postgres-common-contracts/r.md#exp-rds_endpoints_from_terraform_state) | `workspace: string` | `auto_login: boolean`, `db_instance_identifiers: string[]` |
| [`exp-rds_postgresql_log_auth_failures`](postgres-common-contracts/r.md#exp-rds_postgresql_log_auth_failures) | `db_instance_identifier: string`, `project_name: string`, `region: string` | `auto_login: boolean`, `max_lines: integer`, `max_log_files: integer` |
| [`exp-read_env0_deployment_output`](postgres-common-contracts/r.md#exp-read_env0_deployment_output) |  | `context_lines: integer`, `deployment_id: string`, `environment_id: string`, `key_filter: string`, `max_lines: integer`, `max_log_pages: integer`, `max_value_chars: integer`, `sources: string[]`, `steps: string[]`, `url: string` |
| [`exp-read_pg_stat_io`](postgres-common-contracts/r.md#exp-read_pg_stat_io) |  | `limit: integer` |
| [`exp-recommend_index_types`](postgres-common-contracts/r.md#exp-recommend_index_types) |  | `min_table_bytes: integer`, `schema: string` |
| [`exp-recommend_indexes`](postgres-common-contracts/r.md#exp-recommend_indexes) | `queries: any` |  |
| [`exp-record_action`](postgres-common-contracts/r.md#exp-record_action) | `session_id: string`, `tool: string` | `duration_ms: integer`, `metadata: object`, `ok: boolean`, `target: string`, `turn_id: integer` |
| [`exp-record_failure`](postgres-common-contracts/r.md#exp-record_failure) | `kind: string`, `session_id: string` | `action_id: integer`, `metadata: object`, `raw_error: string`, `signature: string`, `tool: string`, `turn_id: integer` |
| [`exp-record_turn`](postgres-common-contracts/r.md#exp-record_turn) | `session_id: string` | `intent: string`, `metadata: object`, `outcome: string`, `turn_index: integer` |
| [`exp-recovery_status`](postgres-common-contracts/r.md#exp-recovery_status) |  |  |
| [`exp-refresh_airflow_postgres_dag`](postgres-common-contracts/r.md#exp-refresh_airflow_postgres_dag) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-regenerate_pq_workbook`](postgres-common-contracts/r.md#exp-regenerate_pq_workbook) |  | `path: string`, `source: string` |
| [`exp-remove_db_entry`](postgres-common-contracts/r.md#exp-remove_db_entry) | `file: string`, `kind: string` | `confirm: boolean`, `dry_run: boolean`, `key: string`, `map_var: string`, `parent: string`, `primary: string` |
| [`exp-remove_local_git_checkout`](postgres-common-contracts/r.md#exp-remove_local_git_checkout) | `path: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-remove_skill_links`](postgres-common-contracts/r.md#exp-remove_skill_links) | `homes: string[]`, `name: string` | `confirm: boolean`, `dry_run: boolean`, `include_real_dirs: boolean`, `remove_canonical: boolean` |
| [`exp-remove_untracked_file`](postgres-common-contracts/r.md#exp-remove_untracked_file) | `path: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-repack_table`](postgres-common-contracts/r.md#exp-repack_table) |  | `confirm: boolean`, `dry_run: boolean`, `echo: boolean`, `index: string`, `jobs: integer`, `kill_backends: boolean`, `min_dead_pct: number`, `moveidx: boolean`, `no_analyze: boolean`, `no_order: boolean`, `no_superuser_check: boolean`, `only_indexes: boolean`, `order_by: string`, `schema: string`, `tables: string[]`, `tablespace: string`, `timeout_seconds: integer`, `wait_timeout: integer`, `whole_schema: boolean` |
| [`exp-repair_dev_bastion_sdm_ssh`](postgres-common-contracts/r.md#exp-repair_dev_bastion_sdm_ssh) |  | `confirm: boolean`, `dry_run: boolean`, `iam_instance_profile_name: string`, `instance_name: string`, `profile: string`, `project_name: string`, `region: string` |
| [`exp-repair_hermes_skill_index`](postgres-common-contracts/r.md#exp-repair_hermes_skill_index) |  | `confirm: boolean`, `dry_run: boolean` |
| [`exp-replication_status`](postgres-common-contracts/r.md#exp-replication_status) |  |  |
| [`exp-reply_to_review_thread`](postgres-common-contracts/r.md#exp-reply_to_review_thread) | `body: string`, `pull_number: integer`, `repo: string`, `thread_id: string` |  |
| [`exp-report_not_approved_prs_to_slack`](postgres-common-contracts/r.md#exp-report_not_approved_prs_to_slack) |  | `channel: string`, `dry_run: boolean`, `include_drafts: boolean`, `limit: integer`, `owner: string`, `repos: string[]`, `skip_if_empty: boolean` |
| [`exp-request_aws_service_quota_increase`](postgres-common-contracts/r.md#exp-request_aws_service_quota_increase) | `desired_value: number`, `quota_code: string`, `region: string`, `service_code: string` | `confirm: boolean`, `dry_run: boolean`, `profile: string`, `project_name: string` |
| [`exp-request_pr_approvals`](postgres-common-contracts/r.md#exp-request_pr_approvals) |  | `channel: string`, `dry_run: boolean`, `limit: integer`, `logical_date: string`, `repos: string[]` |
| [`exp-reset_query_stats`](postgres-common-contracts/r.md#exp-reset_query_stats) |  | `dry_run: boolean`, `queryid: string` |
| [`exp-resolve_failure`](postgres-common-contracts/r.md#exp-resolve_failure) | `failure_id: integer`, `fix_kind: string` | `fix_ref: string`, `lesson: string`, `promote: boolean`, `root_cause: string` |
| [`exp-resolve_graph_fact`](postgres-common-contracts/r.md#exp-resolve_graph_fact) | `predicate: string`, `subject: string`, `tenant_id: string` | `environment: string`, `max_assertions: integer`, `sources: string[]`, `temporal_scope: string` |
| [`exp-resolve_review_thread`](postgres-common-contracts/r.md#exp-resolve_review_thread) | `pull_number: integer`, `reply: string`, `repo: string`, `thread_id: string` |  |
| [`exp-restart_e2e_from_teardown`](postgres-common-contracts/r.md#exp-restart_e2e_from_teardown) |  | `case: string`, `confirm: boolean`, `dry_run: boolean`, `organization_region: string`, `source_slug: string` |
| [`exp-restart_launchd_service`](postgres-common-contracts/r.md#exp-restart_launchd_service) | `label: string` | `confirm: boolean`, `dry_run: boolean`, `start_only: boolean`, `stop: boolean` |
| [`exp-restart_own_super_mcp_router`](postgres-common-contracts/r.md#exp-restart_own_super_mcp_router) |  | `confirm: boolean` |
| [`exp-resume_infrastructure_job`](postgres-common-contracts/r.md#exp-resume_infrastructure_job) | `decision: string`, `name: string`, `reason: string` | `adopt_external_id: string`, `confirm: boolean`, `organization_region: string`, `repo: string`, `resource: string` |
| [`exp-review_failures`](postgres-common-contracts/r.md#exp-review_failures) |  | `limit: integer`, `only_recurring: boolean` |
| [`exp-run_aws_staging_e2e_cleanup`](postgres-common-contracts/r.md#exp-run_aws_staging_e2e_cleanup) | `customer_name: string` | `confirm: boolean`, `dry_run: boolean`, `protection_revision: string` |
| [`exp-run_confluence_rag_sync`](postgres-common-contracts/r.md#exp-run_confluence_rag_sync) |  | `dry_run: boolean`, `full: boolean`, `quiet: boolean`, `root_page_id: string`, `timeout_s: integer` |
| [`exp-run_gcp_storage_headroom`](postgres-common-contracts/r.md#exp-run_gcp_storage_headroom) |  | `confirm: boolean`, `dry_run: boolean`, `jira_key: string`, `min_free: number`, `repo_path: string`, `target_free: number`, `targets: object[]` |
| [`exp-run_infrastructure_staging_e2e`](postgres-common-contracts/r.md#exp-run_infrastructure_staging_e2e) |  | `apps: string[]`, `background: boolean`, `case: string`, `confirm: string`, `create_read_replica: boolean`, `dedicated: boolean`, `instance_class: string`, `matrix: boolean`, `regions: string[]`, `repo: string`, `resource: string`, `skip_drift_check: boolean`, `teardown_plan: string[]` |
| [`exp-run_maintenance`](postgres-common-contracts/r.md#exp-run_maintenance) |  | `dry_run: boolean`, `operation: string`, `schema: string`, `table: string` |
| [`exp-run_mcp_weekly_sync`](postgres-common-contracts/r.md#exp-run_mcp_weekly_sync) |  | `timeout_s: integer` |
| [`exp-run_operations_job`](postgres-common-contracts/r.md#exp-run_operations_job) |  | `confirm: boolean`, `dry_run: boolean`, `jira_key: string`, `only_last_deploy_success: boolean`, `repo_path: string`, `skip_describe: boolean` |
| [`exp-run_os_command`](postgres-common-contracts/r.md#exp-run_os_command) | `command: any`, `confirm: boolean` | `cwd: string`, `shell: boolean`, `timeout_s: integer` |
| [`exp-run_pg_cluster_backup`](postgres-common-contracts/r.md#exp-run_pg_cluster_backup) |  | `no_role_passwords: boolean`, `resume_dir: string`, `timeout_seconds: integer` |
| [`exp-run_pg_dumpall`](postgres-common-contracts/r.md#exp-run_pg_dumpall) |  | `globals_only: boolean`, `include_error_text: boolean`, `no_role_passwords: boolean`, `timeout_seconds: integer` |
| [`exp-run_postgres_mcp_smoke`](postgres-common-contracts/r.md#exp-run_postgres_mcp_smoke) |  | `repo_path: string`, `tail_lines: integer`, `timeout: integer` |
| [`exp-run_pr_apply`](postgres-common-contracts/r.md#exp-run_pr_apply) |  | `confirm: boolean`, `dry_run: boolean`, `max_prs: integer`, `repos: string[]`, `run_id: string`, `skip_describe: boolean`, `status_path: string` |
| [`exp-run_pr_unapproved`](postgres-common-contracts/r.md#exp-run_pr_unapproved) |  | `confirm: boolean`, `dry_run: boolean`, `max_prs: integer`, `repo_path: string`, `repos: string[]`, `skip_describe: boolean` |
| [`exp-run_shared_cache_script`](postgres-common-contracts/r.md#exp-run_shared_cache_script) | `region: string` | `confirm: boolean`, `dry_run: boolean`, `environment: string` |
| [`exp-run_shell_script`](postgres-common-contracts/r.md#exp-run_shell_script) | `confirm: boolean`, `path: string` | `args: string[]`, `cwd: string`, `interpreter: string`, `timeout_s: integer` |
| [`exp-run_support_workflow`](postgres-common-contracts/r.md#exp-run_support_workflow) |  | `channel: string`, `checks_before_cooldown: integer`, `confirm: boolean`, `cooldown_seconds: number`, `dry_run: boolean`, `grace_seconds: number`, `question: string` |

## S

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-safe_redeploy_azure_db`](postgres-common-contracts/s.md#exp-safe_redeploy_azure_db) |  | `cancel_on_fail: boolean`, `compare_live: boolean`, `confirm: boolean`, `deploy: boolean`, `deployment_id: string`, `dry_run: boolean`, `environment_id: string`, `environment_name: string`, `jira_key: string`, `open_pr: boolean`, `override_file: string`, `pin_on_fail: boolean`, `poll_interval_seconds: number`, `push_pr: boolean`, `repo_path: string`, `subscription_by_region: object`, `wait_timeout_seconds: number` |
| [`exp-schema_snapshot`](postgres-common-contracts/s.md#exp-schema_snapshot) |  | `compact: boolean`, `limit: integer`, `schema: string` |
| [`exp-scope_bot_config`](postgres-common-contracts/s.md#exp-scope_bot_config) |  | `confirm: boolean`, `dry_run: boolean`, `profiles: string[]` |
| [`exp-scope_bot_delegation`](postgres-common-contracts/s.md#exp-scope_bot_delegation) |  | `confirm: boolean`, `dry_run: boolean`, `include_default: boolean`, `include_general: boolean`, `profiles: string[]` |
| [`exp-sdm_login`](postgres-common-contracts/s.md#exp-sdm_login) |  | `confirm: boolean`, `local_ssh_port: integer`, `local_ssh_user: string`, `open_app: boolean`, `probe_ssh: boolean`, `resource_filter: string`, `wait_seconds: number` |
| [`exp-sdm_readonly_query`](postgres-common-contracts/s.md#exp-sdm_readonly_query) | `resource: string` | `connect: boolean`, `dbname: string`, `list_databases: boolean`, `max_rows: integer`, `sql: string`, `statement_timeout_ms: integer` |
| [`exp-search_cursor_plugin_config`](postgres-common-contracts/s.md#exp-search_cursor_plugin_config) |  | `get_key: string`, `include_sqlite: boolean`, `keys_only: boolean`, `max_hits: integer`, `pattern: string`, `roots: string[]` |
| [`exp-search_objects`](postgres-common-contracts/s.md#exp-search_objects) | `object_type: string` | `detail_level: string`, `limit: integer`, `pattern: string`, `schema: string` |
| [`exp-seq_scan_tables`](postgres-common-contracts/s.md#exp-seq_scan_tables) |  | `limit: integer`, `minScans: integer`, `schema: string` |
| [`exp-server_version`](postgres-common-contracts/s.md#exp-server_version) |  |  |
| [`exp-session_graph_query`](postgres-common-contracts/s.md#exp-session_graph_query) | `query: string` | `columns: string` |
| [`exp-session_retention_status`](postgres-common-contracts/s.md#exp-session_retention_status) |  |  |
| [`exp-set_db_info_hostname_password`](postgres-common-contracts/s.md#exp-set_db_info_hostname_password) | `environment: string`, `hostname: string`, `region: string` | `aws_profile: string`, `cmk_alias: string`, `confirm: boolean`, `dry_run: boolean`, `source_path: string` |
| [`exp-set_dotenv_variable`](postgres-common-contracts/s.md#exp-set_dotenv_variable) | `name: string`, `path: string`, `value: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-set_gui_login_env`](postgres-common-contracts/s.md#exp-set_gui_login_env) | `name: string`, `value: string` | `confirm: boolean`, `dry_run: boolean` |
| [`exp-show_settings`](postgres-common-contracts/s.md#exp-show_settings) |  | `limit: integer`, `name: string`, `pattern: string`, `setting: string` |
| [`exp-similarity_search`](postgres-common-contracts/s.md#exp-similarity_search) | `query_text: string` | `candidate_limit: integer`, `max_context_chars: integer`, `metadata: object`, `source: string`, `status: string`, `table_name: string`, `tenant_id: string`, `top_n: integer` |
| [`exp-slack_bot_send_message`](postgres-common-contracts/s.md#exp-slack_bot_send_message) | `text: string` | `channel: string`, `dry_run: boolean`, `verify_token: boolean` |
| [`exp-slack_cli_login`](postgres-common-contracts/s.md#exp-slack_cli_login) |  | `action: string`, `challenge: string`, `confirm: boolean`, `ticket: string`, `workspace_hint: string`, `workspace_name_contains: string` |
| [`exp-slack_desktop_post`](postgres-common-contracts/s.md#exp-slack_desktop_post) | `channel: string`, `text: string` | `dry_run: boolean`, `expect_name: string`, `inspect: boolean`, `relaunch_slack: boolean`, `replace_draft: boolean`, `team: string` |
| [`exp-slack_family_auth_check`](postgres-common-contracts/s.md#exp-slack_family_auth_check) |  |  |
| [`exp-slack_family_post`](postgres-common-contracts/s.md#exp-slack_family_post) | `channel: string`, `text: string` | `dry_run: boolean`, `identity: string` |
| [`exp-slack_family_read`](postgres-common-contracts/s.md#exp-slack_family_read) | `channel: string` | `dry_run: boolean`, `identity: string`, `limit: integer` |
| [`exp-slack_request_and_wait`](postgres-common-contracts/s.md#exp-slack_request_and_wait) |  | `channel: string`, `dry_run: boolean`, `kind: string`, `poll_interval_seconds: number`, `text: string`, `timeout_seconds: number` |
| [`exp-sonar_pr_diagnostics`](postgres-common-contracts/s.md#exp-sonar_pr_diagnostics) | `project_key: string`, `pull_request: integer` |  |
| [`exp-ssm_run_shell_on_instance`](postgres-common-contracts/s.md#exp-ssm_run_shell_on_instance) | `commands: string[]`, `instance_id: string` | `profile: string`, `project_name: string`, `region: string`, `wait_timeout_s: number` |
| [`exp-start_gcp_rdr_instances`](postgres-common-contracts/s.md#exp-start_gcp_rdr_instances) | `instances: string[]` | `dry_run: boolean`, `environment: string`, `jenkins_user: string`, `poll_interval_seconds: number`, `wait: boolean`, `wait_timeout_seconds: number` |
| [`exp-start_jump_db`](postgres-common-contracts/s.md#exp-start_jump_db) | `environment: string`, `regions: string[]` | `action: string`, `dry_run: boolean`, `jenkins_user: string`, `poll_interval_seconds: number`, `wait: boolean`, `wait_timeout_seconds: number` |
| [`exp-start_session`](postgres-common-contracts/s.md#exp-start_session) | `session_id: string` | `agent: string`, `cwd: string`, `git_branch: string`, `metadata: object`, `retention_days: integer` |
| [`exp-statement_scan_audit`](postgres-common-contracts/s.md#exp-statement_scan_audit) |  | `kinds: string[]`, `large_table_bytes: integer`, `limit: integer`, `min_calls: integer`, `queryids: integer[]`, `range_days: number` |
| [`exp-stock_history`](postgres-common-contracts/s.md#exp-stock_history) | `symbol: string` | `crypto: boolean`, `include_daily: boolean`, `range: string` |
| [`exp-stock_quote`](postgres-common-contracts/s.md#exp-stock_quote) | `symbols: any` | `crypto: boolean` |
| [`exp-stock_search`](postgres-common-contracts/s.md#exp-stock_search) | `query: string` |  |
| [`exp-storage_plus_30`](postgres-common-contracts/s.md#exp-storage_plus_30) | `existing_gb: number` |  |
| [`exp-summarize_table`](postgres-common-contracts/s.md#exp-summarize_table) | `name: string` | `schema: string` |
| [`exp-super_mcp_package`](postgres-common-contracts/s.md#exp-super_mcp_package) |  | `action: string`, `confirm: boolean`, `dry_run: boolean`, `package: string` |
| [`exp-sync_agent_model_catalogs`](postgres-common-contracts/s.md#exp-sync_agent_model_catalogs) |  | `dry_run: boolean` |
| [`exp-sync_bot_config`](postgres-common-contracts/s.md#exp-sync_bot_config) |  | `approve_hooks: boolean`, `confirm: boolean`, `dry_run: boolean`, `min_score: number`, `profiles: string[]`, `reconsider: boolean`, `sync_global: boolean` |
| [`exp-sync_global_config`](postgres-common-contracts/s.md#exp-sync_global_config) |  | `confirm: boolean`, `dry_run: boolean`, `parts: string[]`, `prune: boolean`, `replace_dir: boolean`, `repo_skill_homes: string[]` |
| [`exp-sync_global_skill`](postgres-common-contracts/s.md#exp-sync_global_skill) | `name: string` | `create_home: boolean`, `dry_run: boolean`, `replace_dir: boolean`, `skip_store: boolean` |
| [`exp-sync_profile_skills`](postgres-common-contracts/s.md#exp-sync_profile_skills) |  | `backup_dir: string`, `confirm: boolean`, `dry_run: boolean`, `profiles: string[]`, `summary_only: boolean` |
| [`exp-sync_tool_docs`](postgres-common-contracts/s.md#exp-sync_tool_docs) |  | `action: string`, `confirm: boolean`, `limit: integer`, `only: string[]` |
| [`exp-system_health`](postgres-common-contracts/s.md#exp-system_health) |  |  |

## T

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-table_sizes`](postgres-common-contracts/t.md#exp-table_sizes) |  | `limit: integer`, `pattern: string`, `schema: string` |
| [`exp-table_stats`](postgres-common-contracts/t.md#exp-table_stats) |  | `limit: integer`, `schema: string`, `table: string` |
| [`exp-terminate_backend`](postgres-common-contracts/t.md#exp-terminate_backend) | `pid: integer` | `confirm: boolean` |
| [`exp-test_valkey_auth`](postgres-common-contracts/t.md#exp-test_valkey_auth) | `blob_region: string`, `host: string`, `jump_region: string`, `kube_context: string`, `param: string` | `environment: string`, `port: integer`, `profile: string` |
| [`exp-tofu_plan_consequences`](postgres-common-contracts/t.md#exp-tofu_plan_consequences) | `stack_dir: string` | `compare_live: boolean`, `init: boolean`, `override_caps: object[]`, `plan_json_path: string`, `repo_path: string`, `timeout_s: integer`, `var_files: string[]`, `workspace: string` |
| [`exp-tofu_provider_schema_probe`](postgres-common-contracts/t.md#exp-tofu_provider_schema_probe) | `providers: object[]` | `checks: object[]`, `timeout_s: integer` |
| [`exp-tofu_stack_workspaces`](postgres-common-contracts/t.md#exp-tofu_stack_workspaces) | `stack_dir: string` | `auto_login: boolean`, `backend_profile: string`, `init: boolean`, `repo_path: string`, `timeout_s: integer`, `upgrade: boolean` |
| [`exp-topological_sort`](postgres-common-contracts/t.md#exp-topological_sort) |  | `direction: string`, `schema: string` |
| [`exp-track_query_execution`](postgres-common-contracts/t.md#exp-track_query_execution) | `query_hash: string` |  |

## U

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-unused_indexes`](postgres-common-contracts/u.md#exp-unused_indexes) |  | `limit: integer`, `schema: string`, `summary: boolean` |
| [`exp-update_environment_variables`](postgres-common-contracts/u.md#exp-update_environment_variables) |  | `action: string`, `api_key_id: string`, `api_key_secret: string`, `apply_to_process: boolean`, `confirm: boolean`, `dotenv_path: string`, `dry_run: boolean`, `hermes_root: string`, `key_id_name: string`, `names: string[]`, `package_id: string`, `profiles: string[]`, `secret_name: string`, `shell_paths: string[]`, `shell_source: boolean`, `source_dotenv: string`, `super_mcp_config_path: string`, `token: string`, `token_file: string`, `token_name: string`, `variables: object`, `write_super_mcp: boolean`, `write_zshrc: boolean`, `zprofile_path: string`, `zshrc_path: string` |
| [`exp-upgrade_vscode`](postgres-common-contracts/u.md#exp-upgrade_vscode) |  | `confirm: boolean`, `dry_run: boolean`, `extensions: string[]`, `phase: string`, `variant: string` |
| [`exp-upload_config_service_config_binary`](postgres-common-contracts/u.md#exp-upload_config_service_config_binary) | `region: string` | `config_name: string`, `confirm: boolean`, `dry_run: boolean`, `environment: string`, `service_configuration_path: string`, `yaml_path: string` |
| [`exp-uptime`](postgres-common-contracts/u.md#exp-uptime) |  |  |
| [`exp-uv_venv_rebuild`](postgres-common-contracts/u.md#exp-uv_venv_rebuild) | `project: string` | `action: string`, `confirm: boolean`, `extras: string[]`, `overrides: object`, `python: string`, `venv: string`, `verify_import: string` |

## V

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-vacuum_parallel`](postgres-common-contracts/v.md#exp-vacuum_parallel) |  | `all_tables: boolean`, `analyze: boolean`, `analyze_only: boolean`, `confirm: boolean`, `dry_run: boolean`, `freeze: boolean`, `full: boolean`, `jobs: integer`, `min_dead_pct: number`, `parallel: integer`, `schema: string`, `skip_locked: boolean`, `tables: string[]`, `timeout_seconds: integer`, `verbose: boolean` |
| [`exp-vacuum_stats`](postgres-common-contracts/v.md#exp-vacuum_stats) |  | `limit: integer`, `schema: string`, `table: string` |
| [`exp-validate_terraform_password_export`](postgres-common-contracts/v.md#exp-validate_terraform_password_export) | `environment: string`, `resource_address: string`, `workspace: string` | `dry_run: boolean` |
| [`exp-vector_search`](postgres-common-contracts/v.md#exp-vector_search) | `query_text: string` | `candidate_limit: integer`, `max_context_chars: integer`, `metadata: object`, `source: string`, `status: string`, `table_name: string`, `tenant_id: string`, `top_n: integer` |
| [`exp-verify_db_info_passwords`](postgres-common-contracts/v.md#exp-verify_db_info_passwords) | `environment: string`, `region: string` | `hostnames: string[]`, `profile: string`, `reference_hostname: string`, `reference_path: string` |
| [`exp-verify_postgres_param_caps`](postgres-common-contracts/v.md#exp-verify_postgres_param_caps) |  | `cloud: string`, `instances: object[]`, `names: string[]`, `override_file: string`, `repo_path: string` |
| [`exp-verify_shared_cache_params`](postgres-common-contracts/v.md#exp-verify_shared_cache_params) | `region: string` | `aws_profile: string`, `environment: string`, `tls_verification_mode: string` |

## W

| Інструмент | Обов’язкові аргументи | Необов’язкові аргументи |
|---|---|---|
| [`exp-whatsapp_desktop_post`](postgres-common-contracts/w.md#exp-whatsapp_desktop_post) | `chat: string`, `text: string` | `dry_run: boolean`, `replace_draft: boolean` |
| [`exp-why_is_this_slow`](postgres-common-contracts/w.md#exp-why_is_this_slow) | `sql: string` | `analyze: boolean` |
