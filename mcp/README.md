# postgres-common MCP server

This is an independent MCP server implementing contracts from `spec/`. Start
it from the repository root with:

```powershell
uv run --project .\myoracle_mcp --with-requirements .\mcp\requirements.txt python .\mcp\postgres_mcp.py
```

The contract documents contain 472 tool interfaces. The server publishes their
neutral names (without the documentation-only `exp-` prefix) and validates
arguments against the source JSON Schemas. Four hundred seventy-two contracts dispatch
to local handlers: document/search/cache operations, evidence-backed graph reads,
eight session-memory operations, PostgreSQL catalog/read-only diagnostics,
query-plan analysis, schema introspection and snapshots, heuristic index
recommendations, optional pg_stat_monitor/pg_kcache/pg_partman and pgvector
inspection, migration history and execution, WAL and object-catalog browsing,
backup-directory inspection, backend actions with confirmation guards,
guarded vacuum/analyze, bloat and performance remediation, extension management,
and join-execution tracking, tenant-scoped lexical, fuzzy, vector, and graph
search, embedding generation, deterministic RAG evaluation, and query/export
helpers, plus a local token-frequency option scorer, embedding-service status and
self-check, Mem0 backend configuration/probing plus separate-store memory add/search
through the configured Mem0 OSS REST API, read-only Coralogix Prometheus metric
availability checks through the Metrics API, and tenant-scoped duplicate
detection with optional bounded vector-neighbor review and confirmation-gated
soft archival, and a command runner that requires explicit confirmation, bounds
execution time and returned output, and redacts common credential patterns, plus
Cursor Agent CLI inspection and bounded bundle-file searches, read-only Cursor
configuration scanning with SQLite support and credential redaction, plus Cursor
settings permission enforcement with a dry-run preview and current-user access grant, plus
read-only Windows MCP process inspection with Security-log attribution limits and
targeted termination of other local `postgres_mcp.py` processes, and
tenant-scoped graph extraction/backfill with exact-evidence validation, including
optional per-chunk graph extraction during document ingestion plus
dry-run-first relational graph normalization; database partitioning advice,
performance baselines, function-statistics reporting, rule-based slow-query
plan diagnosis, and read-only Kubernetes context/deployment/log inspection with
bounded output and credential redaction, plus a confirmation-gated Kubernetes deployment rollout restart with bounded wait; configured pg_dumpall backups exclude role password hashes; dry-run-first named symbolic links are available under configured temp and local-bin directories, and deployer config links require confirmation; local PostgreSQL recovery probes the saved connection and starts only with confirmation; Hermes SQLite backups use a dedicated destination with sanitized config copies and bounded retention; database registry readers scan JSON, JSONC, TOML, and YAML without connecting or returning credential values; entry schemas report observed fields from configured registry files, and infrastructure-to-registry comparison and instance-reference search support local files or a selected Git revision; Yahoo Finance stock search, quotes, and price history are available through its search and chart endpoints; PostgreSQL COMMENT metadata is available for relations and columns. Slack CLI authentication can be opened in a confirmation-gated Windows terminal; recent merged pull requests can be compared with a deployed GitHub ref, and approved open or deployment-unverified changes can be listed across repositories, and Google Cloud CLI authentication can be opened in a Windows terminal; LaunchAgents can be started, stopped, or restarted with a confirmation gate; pg_repack supports dry-run previews and confirmation-gated table maintenance; Env0 deployment outputs and step logs can be read with bounded, redacted results; 1Password service-account creation is confirmation-gated and stores tokens with restrictive local permissions; Gmail IMAP account inventory and search reveal no passwords; message reading returns bounded, unformatted text without changing mailbox state; marketing-message cleanup previews matches and requires confirmation before trashing or permanent deletion; sender- and age-filtered old-mail cleanup supports preview, Trash, and confirmed permanent deletion; Spam cleanup previews the Gmail Spam mailbox and permanently deletes only after confirmation; sender pruning keeps the newest requested count and previews before moving excess Inbox messages to Trash; Trash messages can be previewed, restored, and labeled after confirmation; domain pruning groups Inbox messages, honors exclusions and move caps, and retains the newest requested count before confirmed Trash moves; single-message unsubscribe requests are previewed from List-Unsubscribe headers and sent only after confirmation; batch unsubscribe previews eligible messages, limits each batch to 20, and sends only after confirmation; a confirmation-gated Windows PowerShell window guides Gmail IMAP setup without collecting passwords; Google app-password setup opens the official settings page and leaves credential creation to the account owner; expert-package probes check import availability across local Python interpreters within a bounded timeout, and marked expert packages can be enabled through a confirmed Super-MCP config update; PostgreSQL parameter cap checks compare supplied values with explicit per-instance or JSON override bounds and enforce primary/replica minimum relationships; shared-cache parameters can be read from AWS Systems Manager and checked against the requested region, environment, and TLS verification mode; local infrastructure workers can be started with an explicitly configured command and state file, queried with a bounded, redacted log tail, stopped only after process identity matching, and given jobs through a loopback HTTP endpoint; PostgreSQL infrastructure tests can be launched through an explicitly configured command with repository-scoped paths and bounded redacted output; infrastructure branch tests use a separate configured command with bounded time and redacted output; staging E2E job and resource status are read from a configured HTTPS API with bounded responses and redacted fields; Tier B admission evaluates a repository policy and requires confirmation before invoking an explicitly configured queue command; StrongDM connection-pool hotspots are measured with bounded parallel read-only PostgreSQL probes and optional JSON report output; Valkey AUTH checks retrieve credentials from AWS Systems Manager and return only authentication status, never credential values; AWS shared Redis cache configuration has a dry-run preview and confirmation-gated setup command for TLS, key alias, and configuration sync options; regional catalog cache configuration supports an ElastiCache replication group or credential-free Redis URL, with optional service-config push through a separate confirmation-gated command; Hermes skill-index repair rebuilds a bounded JSON index from local SKILL.md frontmatter after a dry-run preview and confirmation; Codex, Claude, and Hermes model catalogs can be synchronized through a configured command with bounded redacted output; bot profile configuration scoping, delegation scoping, and sync use structured configured commands with dry-run and confirmation gates; browser profile transfer supports bounded SQLite stores and metadata files with dry-run preview, SQLite merge, and explicit encrypted-keychain limitations; StrongDM CLI auth status supports an optional confirmed login launch, bounded resource filtering, and a strict-host-key SSH tunnel probe; StrongDM mapped PostgreSQL resources support read-only single-statement queries with a statement timeout and bounded row output; config-binary encryption and config-service upload use dry-run previews, protected file metadata, configured commands, and confirmation gates; Azure E2E destroy sequencing checks customer ownership and replica topology, then returns a read-only replica-first plan; unapproved infrastructure PR remediation runs through a configured command with repository selection and dry-run/confirmation gates; approved infrastructure PR review/merge/deploy coordination also runs through a separate configured command with bounded PR count and explicit confirmation; Slack latest-message reads use the configured workspace token, confirm the requested team, and resolve a bounded number of sender names; Env0 revision deployments create or inspect an exact revision plan, gate destructive addresses, and require explicit confirmation before approval; configured infrastructure job APIs support bounded follow polling and confirmation-gated fail or retry/adopt actions; Slack family tools verify user/bot identity, preview posts, and read bounded conversation history with the selected token; Azure E2E parameter alignment compares direct replicas and requires confirmation before raising primary values; tool documentation can be audited, synchronized, or pruned against the contract catalog with confirmation; selected global rules, skills, hooks, and agent files can be merged or pruned across configured client homes with dry-run and confirmation gates; legacy symlink cleanup previews broken or explicitly legacy-target links before confirmation-gated removal; GUI-session environment variables can be updated for the current Windows user without returning their values; VS Code upgrades, extension maintenance, reinstall, and profile reset use confirmation-gated phases; Codex hook fragments merge into the global hooks configuration alongside named rule files after preview and explicit approval; remote ANALYZE enumerates user tables, runs bounded concurrent jobs against an explicitly mapped saved PostgreSQL connection, and exposes in-process status handles; Cursor marketplace plugin enablement can be previewed, checked, or updated by team and workspace scope through its SQLite state; jump-database pod deployment can be previewed or queued through a configured Jenkins controller and polled to a bounded timeout; SSH bastion PostgreSQL operations default to read-only, support cancellable in-process jobs, and cap returned rows and result bytes; environment synchronization supports dotenv, shell, profile, and package-config paths without returning values; configured Super-MCP packages can be inspected or previewed and then enabled, disabled, or removed with confirmation; Hermes expert MCP server definitions can be copied to the default and named profile configs after a secret-safe preview, and the configured default MCP connection can be removed from them after confirmation; MCP weekly maintenance can launch an administrator-configured command with bounded time and redacted output; Super-MCP router restart invokes an explicitly configured command only after confirmation; Cloud SQL disaster-recovery instances can be queued through a configured Jenkins job with bounded status polling. Graph extraction uses
`POSTGRES_COMMON_CHAT_COMPLETIONS_URL`, `POSTGRES_COMMON_GRAPH_MODEL`, and an
optional `POSTGRES_COMMON_GRAPH_API_KEY` or `OPENAI_API_KEY`. The scorer is explicitly
heuristic and does not claim language-model likelihoods. A PostgreSQL MCP import
and catalog smoke check plus a 30-percent storage-sizing calculator are also
available. Foreign-key dependency
graphs report topological order and cycles; cascade simulation is catalog-only,
never executes the requested operation, and notes where row effects cannot be
estimated. Replication lag reports
the currently selected primary or standby and
states that it cannot compare a second saved connection without a selector.
Batch dispatch runs up to eight validated local calls sequentially and reports
each failure without hiding earlier results. Local file changes are dry-run by
default and require explicit confirmation. Local document helpers include
bounded text extraction and PDF reader fallbacks. Skill link removal is dry-run
first, preserves real directories by default, and requires confirmation for changes.
`get_prompt_template` reads the bundled [PostgreSQL operations request template](spec/postgres-ops-request-template.md).
It can return the full template, its headings, or the section matching a heading keyword.
It does not read agent configuration or require a database connection.
Global configuration audit compares only detected client roots and returns fingerprints,
rule and skill inventories, and hook counts without file contents. Global skill sync uses
a configured source/store and target homes, stages each copy
before replacement, and excludes symbolic links from the source tree. The shell-script runner
requires confirmation, uses configured interpreter aliases, bounds execution, and redacts output.
Agent guardrail audit reports policy-text term signals and hook-count differences across
clients without returning policy contents; these are review signals rather than pass/fail proof.
Hermes profile skill synchronization previews copies that can be replaced with links to the
configured shared skill store; it keeps a backup before swapping each profile directory.
Developer CLI setup checks `codex` by default and previews an npm install of `@openai/codex`
when absent; the executable and package are configurable, and installation requires explicit confirmation.
Local Git diff review accepts a commit, a two-revision range, or the current worktree and
limits selected files, context lines, and returned bytes without invoking external diff tools;
common credential patterns and private-key blocks are redacted from returned diff text.
The local commit helper previews selected or staged paths, requires explicit confirmation,
avoids including unrelated staged paths when a path selection is supplied, and can push
with a non-interactive Git prompt only when requested.
PR-apply status reads a configured JSON status file, returns only the current PR, stage,
and activity age, and reports staleness against a bounded threshold.
Markdown pruning previews only long notes, findings, conclusions, lessons, or decision-history
sections, writes them to digest-named note files, and leaves source links after confirmation.
Azure PostgreSQL Flexible Server lookup returns selected server and replication metadata;
restart supports a status action and requires explicit confirmation before restarting.
Azure tenant lookup selects a supplied subscription or a subscription mapped to the requested
environment, and returns tenant metadata without tokens.
Azure CLI login reports account status and requires explicit confirmation before browser login;
it suppresses raw CLI output and can select a requested subscription after authentication.
Python package synchronization discovers registered local interpreters, checks the package
version in each, supports exclusions, and suppresses installer output; `sync_status` is read-only.
AWS Knowledge search, documentation, regional availability, region listing, and skill retrieval
are forwarded to the public AWS Knowledge MCP endpoint through an allowlisted Streamable HTTP client.
OpenTofu/Terraform workspace listing can optionally initialize a stack and upgrade providers;
S3 backend profiles are selected explicitly and SSO login is attempted only for configured SSO profiles.
OpenTofu/Terraform plan summaries report resource actions, drift, output names, and check status
without returning any planned, prior, or sensitive values.
OpenTofu/Terraform provider schema probes download providers into a temporary backend-free
directory and return only resource, data-source, and provider attribute names.
GitHub CLI handlers retrieve pull request diffs and Actions job logs with repository/URL checks,
bounded output, literal filtering, and common secret redaction.
Pull request creation and squash merge use the GitHub CLI and require explicit confirmation;
creation will not push the head branch, and squash merge requests remote branch deletion.
Authored open pull requests can be listed across selected repositories or an owner, with
optional review-decision filters and bounded output.
Open pull requests from other authors can be filtered by requested review, draft status,
approval state, and a documented database-path heuristic.
Pull request comments and squash auto-merge requests use the GitHub CLI; comment bodies
are passed through temporary files, and enabling auto-merge requires explicit confirmation.
Review thread listing, reply-only, and reply-then-resolve operations use the GitHub GraphQL API;
the combined operation reports a posted reply if resolving the thread later fails.
`probe_https_trust` uses the selected Python interpreter's default TLS trust store and reports
certificate validation separately from application health; clean-environment mode omits custom
CA environment overrides.
`git_linearize_branch_onto_base` previews by default, requires a clean checkout and an ancestor
base, keeps a recovery ref, then replaces the selected branch history with one commit without pushing.
`lookup_ip_region` validates public IP literals before querying ipapi.co, bounds response size
and time, and marks the result as approximate geolocation. `confluence_read_page` reads a page
and optionally its child-page metadata from Confluence Cloud or Data Center over HTTPS, using
environment credentials or a bounded local token file; returned page text is bounded and redacted.
`env0_my_running_deployments` uses ENV0_API_KEY and ENV0_API_SECRET to list bounded active
deployments for environments visible to the configured account; set ENV0_ORGANIZATION_ID when
the API key spans organizations. It returns selected deployment metadata only and does not mutate Env0.
`get_env0_deployment_actor` reads the deployment initiator metadata and can search organization audit
events when the deployment record lacks an actor; it returns only the matching actor and event fields.
`list_env0_environment_deployments` lists selected deployment metadata with environment/project,
status, deployer, and ISO timestamp filters, capped at 100 results.
`describe_env0_db_drift` reads the latest successful drift-detection plan for up to 50 environments;
`describe_env0_deployment_failure` summarizes failed Env0 steps with bounded, redacted log excerpts.
`describe_env0_environment_variables` reads scope/type metadata and matching values, redacting values
that Env0 marks sensitive or whose names resemble credentials.
`list_env0_db_drifted` filters organization environments by database-like names and Env0 drift status;
it returns the name signals used and supports explicit excluded and always-include lists.
`list_env0_db_not_approved` lists database-like environments whose latest deployment is waiting for
approval, with optional deployer and environment exclusion filters.
`check_env0_deployment_gates` evaluates a deployment's status, structured plan, reviewer approvals,
and optionally its current live environment/project match; it reports readiness without approving
or applying the deployment.
`check_env0_environment_gates_and_apply` reports the same gates in dry-run mode by default; applying
requires `dry_run=false`, `confirm=true`, and an existing `WAITING_FOR_USER` deployment. Failed gates
block resume unless `acknowledge_gate_failures=true`; bounded polling reports completion or timeout.
`check_gcp_connection_headroom` compares a bounded recent Cloud SQL PostgreSQL connection peak with
the configured `max_connections` flag using Cloud Monitoring and Cloud SQL Admin APIs. It reports
unknown limits when that flag is not explicitly set rather than inferring server defaults.
`check_iops_feasibility` reads current AWS RDS, Azure Database for PostgreSQL Flexible Server, or
Cloud SQL storage settings and reports provider-specific IOPS support. It remains read-only and
leaves the incremental monthly price unset because the contract has no target IOPS input.
`check_kms_key_usage` reads regional AWS KMS key metadata, policy principals, grants, matching RDS
instances/clusters, and optional EBS volumes. It never changes keys or resource encryption settings.
`check_pr_subregion_influence_and_apply` maps changed PR paths through
`POSTGRES_COMMON_SUBREGION_PATHS_JSON` (or `subregions/<name>` and `regions/<name>` paths), checks
GitHub status checks, and defaults to dry run. A confirmed apply requires per-subregion approval and
dispatches `POSTGRES_COMMON_SUBREGION_DEPLOY_WORKFLOW`, with bounded run polling.
`claude_plugin_install` reports the installed state of `git-oracle-agent@git-agent`; installation
adds this repository's local marketplace at user scope and requires `action=install`, `dry_run=false`,
and `confirm=true`. An already installed but disabled plugin is explicitly enabled at its existing scope.
`cleanup_e2e_aws_staging_servers` verifies an exact PostgreSQL primary/replica pair, customer and
staging tags, AWS account, Env0 environment, and resource names in the latest Env0 plan. Destruction
is dry-run by default and requires confirmation before Env0 receives a destroy request.
`cleanup_e2e_azure_staging_servers` reports the Azure primary and direct replicas, checks source IDs,
customer/staging tags, and Ready state, and lists deletion blockers without deleting resources.
`comment_jira_issue` previews by default and posts an Atlassian Document Format comment through
Jira Cloud REST API v3 only when `dry_run=false` and `confirm=true`; configure `JIRA_BASE_URL`,
`JIRA_API_TOKEN`, and `JIRA_EMAIL` (or pass `jira_email`).
`configure_hermes_bots` previews profile creation by default and clones the selected target profiles
from `clone_from` (default `default`); applying creates requires `dry_run=false` and `confirm=true`.
`approve_other_authors_prs` selects eligible open pull requests and submits approvals only when
`dry_run=false` and `confirm=true`; selection supports repository, reviewer, approval-state, and
database-only filters.
`add_db_info_entry` previews by default, adds a unique environment/region/resource record to the
single configured `POSTGRES_COMMON_DB_INFO_REGISTRY_FILES` file, and requires `dry_run=false` plus
`confirm=true` to write; sensitive-looking fields are redacted in its response.
`append_ec2_authorized_key_via_ssm` previews a public-key fingerprint and submits an idempotent
append command through SSM only to a running, online managed instance when `dry_run=false` and `confirm=true`.
`approve_env0_named_destroys` approves only an existing `WAITING_FOR_USER` deployment whose live
environment, revision, and complete set of destructive resource addresses match the request.
`slack_bot_send_message` posts through Slack Web API using `SLACK_BOT_TOKEN` (and optional
`SLACK_DEFAULT_CHANNEL`); `announce_pr_approval` confirms through GitHub CLI that the PR has an
approved review decision, then sends the announcement. Both tools support previews with `dry_run=true`.
`report_not_approved_prs_to_slack` reports eligible open pull requests, refuses partial reports when
repository scans fail, and can preview or skip empty reports before posting.
`list_azure_support_tickets` lists ticket metadata across one or up to 50 enabled subscriptions and
supports exact contact-email or signed-in-user filtering; it does not return ticket descriptions.
`create_azure_support_ticket` previews by default and requires `dry_run=false` plus `confirm=true`
to submit a ticket through Azure Support REST API 2024-04-01; asynchronous submissions are reported
as submitted until Azure returns a ticket resource. The API currently does not honor submitted
diagnostic consent values.
`create_aws_support_case` previews by default, maps the documented customer-service issue choice to
the AWS Support API value, stores request input temporarily instead of exposing message text in CLI
arguments, and requires `dry_run=false` plus `confirm=true` to create a case.
`create_gcp_support_case` previews by default and requires `dry_run=false` plus `confirm=true` to
create a Google Cloud Support case; it maps priority choices to P1-P4 and reports case metadata only.
Quota requests are rejected because the Support API case-create endpoint has no quota-request field.
`fix_brew_path_shadow` finds earlier PATH entries hiding executables installed by a Homebrew formula;
it previews by default, and moving the shadowing files to adjacent backup names requires confirmation.
`list_organization_ec2_instances` lists bounded EC2 instance metadata for one explicitly
configured project alias/profile and Region; optional state, Name substring, and instance ID
filters narrow the result, and the response omits user data, credentials, and raw CLI errors.
`check_aws_cost` reads Cost Explorer totals for one configured project alias or all configured
aliases, for an explicit ISO date range of at most 400 days; it returns only the requested metric
amount and unit for each period. `get_aws_support_case_communications` resolves a case display ID
when needed and reads one bounded page of messages and attachment metadata without sending replies.
`get_azure_support_ticket_communications` reads one paged set of Azure support ticket messages
through the Support REST API and accepts only same-ticket continuation links.
`get_gcp_support_case_comments` reads one bounded page of Google Cloud Support comments using an
access token from GOOGLE_OAUTH_ACCESS_TOKEN or `gcloud auth print-access-token`; it can resolve a
case by its exact display name and optionally returns selected case metadata.
`onepassword_status` reports the 1Password CLI version, active account URL and email, and accessible
vault names; CLI diagnostics and secret values are suppressed.
`list_gcp_old_network_arch_instances` inventories Cloud SQL instances using the old network
architecture in up to 50 specified projects, or the active gcloud project when none are supplied;
the optional region filter narrows the output.
`open_macos_app` supports dry-run previews, opens an app by name or bundle ID, or opens one of the
supported System Settings panes; relaunch requests use a graceful quit first and run only on macOS.
`request_aws_service_quota_increase` previews by default, identifies the selected AWS caller before
submission, and requires `dry_run=false` plus `confirm=true`; it returns only quota request metadata.
`list_e2e_staging_instances` lists read-only staging/E2E/preproduction database-server candidates
from AWS RDS, Azure PostgreSQL Flexible Server, and GCP Cloud SQL, using resource names or environment
labels as markers and returning partial results when one selected cloud is unavailable.
`link_azure_support_case_to_jira` previews the Jira comment by default and requires
`dry_run=false` plus `confirm=true` to post the support ticket ID and optional resource context.
`hermes_profile` lists profiles and previews profile create/delete/rename/identity-repair actions;
mutating commands require dry_run=false and confirm=true, and default-profile deletion or rename is blocked.
`hermes_update` reports the installed version and runs Hermes' update check for status; an actual
update requires confirm=true and is bounded to 30 minutes.
`hermes_desktop_rebuild` reports the Hermes CLI and configured desktop checkout/build state;
build or launch requires confirm=true, supports force_build, and is bounded to 30 minutes.
`inspect_tcc_prompts` reads a capped, recent macOS TCC Unified Log window and returns filtered
authorization-related records with home paths and common credentials redacted.
`inspect_db_pull_request` extracts changed database configuration assignments from a GitHub PR diff
and can query visible RDS instance identifiers through a configured AWS profile, including an optional
live comparison against a DR replica identifier.
`inspect_local_postgres_watchdog` reads PostgreSQL watchdog LaunchAgent property lists and bounded
launchd state on macOS, returning sanitized paths, arguments, run counts, and the last exit code.
`inspect_airflow_internet_gates` and `inspect_airflow_postgres_gates` scan bounded local Airflow DAG
source trees for connectivity checks and retry settings without claiming current service health.
`install_local_postgres_watchdog` previews by default and requires both `dry_run=false` and
`confirm=true`; it installs a user LaunchAgent that records only `pg_isready` status every 60 seconds.
`add_db_entry` and `remove_db_entry` edit a selected database resource map with a dry-run preview,
explicit confirmation, atomic file replacement, and credential redaction in returned details.
`hermes_cli_run` previews by default, runs argv without a shell, redacts output, and retries only
recognized harmless option aliases or transient failures within the requested attempt/time limits.
`check_rds_dr_replica_overrides` statically compares selected fields in paired primary and DR RDS
records from local infrastructure data or a repository Git revision; it reports differences without
asserting which side is correct.
check_rds_drift compares literal Terraform DB instance attributes with live RDS values and returns
gated correction proposals and can compare Terraform state. It previews literal corrections by
default; applying them requires fix, confirm, and dry_run=false, while numeric decreases require
explicit approval.
`capture_aws_rds_primary_flags` resolves literal commercial AWS Regions and DB parameter group names
from production Terraform resources, excludes read replicas, and reads three PostgreSQL replication
settings through the AWS CLI.
`capture_azure_flexible_primary_flags` reads those three settings for primary Azure Flexible Server
resources in production Terraform files using the supplied Region-to-subscription map.
`check_confluent_token` (Confluence) checks configured credentials by reading the page selected
with CONFLUENCE_CHECK_PAGE_ID; it does not return the page body.
The merged PR branch remover previews by default, requires a merged pull request and explicit
confirmation to delete its source branch, and blocks branches with commits outside the target unless
allow_divergent is explicitly enabled.
The config service region reader, cross-region parameter comparator, and YAML parameter copier use
POSTGRES_COMMON_CONFIG_SERVICE_DIR as their source checkout. The copier merges one selected
parameter into the explicit YAML target. Secret matching compares local YAML values without
returning them and can resolve AWS Secrets Manager references through the selected AWS profile.
`list_aws_account_regions` reads the selected AWS account's Region opt-in state through the AWS
CLI; configure project alias-to-profile mappings with `POSTGRES_COMMON_AWS_PROJECTS_JSON` or pass
an explicit profile, and set its region through the profile or standard AWS region environment.
`ec2_instance_connect_probe` pushes a newly generated one-use SSH key through EC2 Instance Connect,
then attempts a bounded SSH command using the selected project profile and Region. The private key
and temporary host-key database are removed after the probe; command output and diagnostics are suppressed.
AWS RDS instance and cluster endpoint metadata, plus ElastiCache replication-group endpoints,
use the same profile mapping and return only selected non-secret fields; RDS instance inspection
honors its SSO auto-login option and suppresses CLI error output.
`rds_postgresql_log_auth_failures` scans bounded recent PostgreSQL log portions for failed
authentication involving the `root` role; it redacts matching lines and never returns raw CLI errors.
`rds_endpoints_from_terraform_state` reads the selected Terraform workspace using `state pull`,
but returns only endpoint metadata from RDS resource attributes, never raw state or output values.
Set `POSTGRES_COMMON_TERRAFORM_DIR` to an initialized stack directory; `TF_WORKSPACE` is scoped to
the tool process and the stored workspace selection is not changed.
`uv_venv_rebuild` reports the selected project environment and can create or swap it with
`uv`; replacement is confirmation-gated, keeps a timestamped backup, and restores it if
creation fails. The dotenv editor preserves existing line endings and permissions, requires an explicit
non-dry-run confirmation to write, and never returns the supplied value.
Untracked-file removal is limited to regular files inside a Git worktree, checks the
index before deletion, and remains dry-run-first.
`recovery_status` reports the selected PostgreSQL server's recovery role, WAL receive
and replay positions, replay pause state, and pending replay bytes.
Local checkout removal previews the selected Git worktree, reports whether it is dirty,
and requires both non-dry-run mode and confirmation before deleting it. Linked worktrees
are removed through Git to clear their worktree registration.
All 472 documented contracts are routed to local handlers. Some handlers return
capability limits where optional extensions or historical samples are unavailable.
Search calls can opt into an in-process BM25 reranking pass with `apply_reranker`;
`explain_query` accepts hypothetical `CREATE INDEX` definitions when HypoPG is
installed in the selected database. `index_recommendations` can compare supplied
candidate indexes against a query plan and apply a minimum improvement threshold;
query and workload index analysis derive bounded candidates from sequential-scan
filters and simulate them when HypoPG is available. `index_tuning_report` also
adds bounded workload simulations and filters proposed DDL using
`known_new_indexes`; its `range_days` field is reported with the limitation that
`pg_stat_statements` has no per-query timestamps. It also examines up to 30
large tables for partitioning candidates.
Hypothetical indexes are reset after planning and are never persisted as database
objects.
`statement_scan_audit` binds normalized query parameters with representative
`pg_stats` values for `EXPLAIN`, redacts those sampled literals from returned scan
filters, applies the configured large-table size threshold, and reports the
`pg_stat_statements` reset time as coverage metadata when a range is requested.
`check_instance_consistency` compares peer records from explicitly configured
instance files and reports field differences without labeling them invalid.

Coralogix metric checks use `CORALOGIX_<ACCOUNT>_METRICS_URL` and
`CORALOGIX_<ACCOUNT>_API_KEY` (for example, the `PROD` account); the key is sent
only as a bearer token and is never included in a result.

The existing `myoracle` MCP server also exposes `list_postgres_common_tools`
and `call_postgres_common_tool` as a compatibility bridge. Clients can browse
the full catalogue in pages and call an implemented neutral tool name through
the original endpoint.

Configure the PostgreSQL connection in `.db/connections.json` (selected by
`POSTGRES_COMMON_CONNECTION`, default `local_rag`) and set
`POSTGRES_COMMON_TENANT_ID`, `POSTGRES_COMMON_EMBEDDING_URL`, and
`POSTGRES_COMMON_EMBEDDING_MODEL` for document and QA retrieval operations.
The embedding endpoint must be
OpenAI-compatible and return vectors with 1536 dimensions. `POSTGRES_COMMON_EMBEDDING_API_KEY`
is optional. RAG reads and writes use the same tenant ID. Graph queries also
require tenant filters; `session_graph_query` uses the configured
`POSTGRES_COMMON_SESSION_ID` or a `session_id` argument.

Apply all six database migrations in order using [the schema guide](sql/README.md)
before using the RAG, graph, and session-memory tools. Apply the fifth migration
before calling `performance_baseline` and the sixth before calling
`analyze_explain_plan` with `store_in_db=true`. The server does not execute DDL
automatically. Failure recording redacts common token, password, and
credential patterns before storing error text.

Slack CLI authentication supports workspace listing, opening an interactive login terminal, and confirmation-gated ticket completion with credential output suppressed.

The configured OpenAI-compatible gateway model catalog can be listed and filtered by model ID or owner; gateway credentials remain environment-only and pricing is explicitly omitted.

A bounded gateway probe can send a short prompt to selected OpenAI-compatible, Anthropic-compatible, or both endpoints, with at most ten models per request.

Slack can send a request and poll for a human reply with bounded wait and polling intervals; timeouts report that the original message was still sent.

Sonar pull request diagnostics can return the quality gate and a bounded issue summary using SONAR_HOST_URL and SONAR_TOKEN from the environment.

Shared-cache setup can be previewed or run from an administrator-configured script path; execution is confirmation-gated and output is bounded and redacted.

Configured PostgreSQL cluster backup is available through the existing pg_dumpall path, with optional resume directory, bounded timeout, and role password hashes excluded by policy.

Approval requests can gather open PRs awaiting review from configured repositories and post a bounded digest to Slack, with dry-run support.

Confluence RAG sync can traverse a bounded page tree, preview in dry-run mode, skip unchanged page bodies, and archive the prior active document only after a replacement is ingested.

Google Slides can be read by presentation ID, returning revision metadata and bounded text grouped by slide and text object, using an environment-only OAuth token.

Google Slides can be created and updated through bounded batch requests, with optional revision guards; the two-column filler creates title, summary, and detail text boxes on specified slides.

Google Drive files can be found by path and downloaded to a chosen directory; downloads are bounded, native files export as PDF, and existing local files are never overwritten.

Google Drive file comments can be read page by page with modified-time and deleted-comment filters.

Google Drive uploads and permission changes are available with environment-only OAuth; uploads require confirmation, and deletion moves items to trash only after confirmation.

Google Drive comment writing supports create, reply, resolve/reopen, and edits, with an explicit confirmation gate.

Model-gateway usage can be summarized by model and day for a bounded 90-day window, with optional raw bucket data.

Designated PostgreSQL database catalogs can be compared read-only through saved source and target connection records, with port/database checks and bounded object-name differences.

Designated PostgreSQL role copying is preview-first, requires confirmation to run, and excludes role password hashes while keeping connection credentials out of process arguments.

Designated PostgreSQL index copying previews missing definitions and requires confirmation; target index creation can use a bounded worker pool.

Designated PostgreSQL constraint copying previews missing and conflicting definitions; missing constraints require confirmation and can use bounded workers.

Designated database table data copies can be previewed by selected table and row count, compare source/target column layouts, and require confirmation before transfer with a 1 GiB per-table bound.

Designated database copying streams a custom pg_dump archive into pg_restore, defaults to a preview, validates the target mapping, and requires confirmation before replacing target objects.

## SQL Server collector

`mssql_mcp.py` is a standalone MCP collector for Microsoft SQL Server. It reads only
fixed catalog and monitoring datasets through the `collector` views; it does not
accept arbitrary SQL. The catalog layer covers instance/database metadata, schemas,
tables, columns, views, procedures and parameters, indexes, foreign keys and other
constraints, triggers, sequences, synonyms, user types, extended properties,
principals, roles, permissions, files, partitions, dependencies, active requests,
wait statistics, and index usage. Query Store settings and aggregated query runtime
statistics are included as separate datasets.

A SQL Server 2025 Developer container and one-shot bootstrap are defined in
`mssql/compose.yaml`. The bootstrap explicitly enables Query Store in READ_WRITE
mode, installs the views in `mssql/init/01_collector.sql`, and creates a least-
privileged `mssql_collector` login. The development database includes a small
`sample` schema for catalog smoke tests. The collector account has data-reader,
view-definition, database-state, and server-state visibility grants; it is not
`sysadmin` or `db_owner`.

From `mcp/mssql`, copy `.env.example` to `.env`, replace both password placeholders
with unique strong values, then run:

```sh
docker compose -f compose.yaml up -d --build
```

The SQL Server endpoint is `localhost:1433` by default. To run the stdio MCP server
from the repository root, set `MSSQL_SERVER`, `MSSQL_PORT`, `MSSQL_DATABASE`,
`MSSQL_USERNAME`, and `MSSQL_PASSWORD` in the MCP client's environment, then start
`mssql_mcp.py` with the `myoracle_mcp` uv project and `mcp/requirements.txt`.
Set `MSSQL_TLS_CA` to a trusted PEM CA bundle when connecting to a TLS-enabled
remote SQL Server. The local `.env` file is ignored by Git.
