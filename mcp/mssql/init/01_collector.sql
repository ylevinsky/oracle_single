IF DB_ID(N'mssql_collector') IS NULL
    CREATE DATABASE [mssql_collector];
GO

ALTER DATABASE [mssql_collector] SET QUERY_STORE = ON
(
    OPERATION_MODE = READ_WRITE,
    CLEANUP_POLICY = (STALE_QUERY_THRESHOLD_DAYS = 30),
    DATA_FLUSH_INTERVAL_SECONDS = 900,
    INTERVAL_LENGTH_MINUTES = 15,
    MAX_STORAGE_SIZE_MB = 256,
    QUERY_CAPTURE_MODE = AUTO,
    SIZE_BASED_CLEANUP_MODE = AUTO,
    WAIT_STATS_CAPTURE_MODE = ON
);
GO

USE [master];
GO
GRANT VIEW SERVER STATE TO [mssql_collector];
GRANT VIEW SERVER PERFORMANCE STATE TO [mssql_collector];
GO

USE [mssql_collector];
GO
IF SCHEMA_ID(N'collector') IS NULL EXEC(N'CREATE SCHEMA [collector] AUTHORIZATION [dbo]');
GO
IF SCHEMA_ID(N'sample') IS NULL EXEC(N'CREATE SCHEMA [sample] AUTHORIZATION [dbo]');
GO

IF DATABASE_PRINCIPAL_ID(N'mssql_collector') IS NULL
    CREATE USER [mssql_collector] FOR LOGIN [mssql_collector];
IF NOT EXISTS (SELECT 1 FROM sys.database_role_members drm
               JOIN sys.database_principals r ON r.principal_id = drm.role_principal_id
               JOIN sys.database_principals m ON m.principal_id = drm.member_principal_id
               WHERE r.name = N'db_datareader' AND m.name = N'mssql_collector')
    ALTER ROLE [db_datareader] ADD MEMBER [mssql_collector];
GRANT VIEW DEFINITION TO [mssql_collector];
GRANT VIEW DATABASE STATE TO [mssql_collector];
GO

IF OBJECT_ID(N'sample.categories', N'U') IS NULL
    CREATE TABLE [sample].[categories]
    (
        [category_id] int NOT NULL CONSTRAINT [pk_categories] PRIMARY KEY,
        [category_name] nvarchar(80) NOT NULL
    );
GO
IF OBJECT_ID(N'sample.work_items', N'U') IS NULL
    CREATE TABLE [sample].[work_items]
    (
        [work_item_id] int IDENTITY(1,1) NOT NULL CONSTRAINT [pk_work_items] PRIMARY KEY,
        [category_id] int NULL,
        [title] nvarchar(160) NOT NULL,
        [status] nvarchar(24) NOT NULL CONSTRAINT [df_work_items_status] DEFAULT (N'open'),
        [priority] tinyint NOT NULL CONSTRAINT [ck_work_items_priority] CHECK ([priority] BETWEEN 1 AND 5),
        [created_at] datetime2(3) NOT NULL CONSTRAINT [df_work_items_created_at] DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [fk_work_items_categories] FOREIGN KEY ([category_id]) REFERENCES [sample].[categories]([category_id])
    );
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'sample.work_items') AND name = N'ix_work_items_status')
    CREATE INDEX [ix_work_items_status] ON [sample].[work_items]([status]) INCLUDE ([priority]);
GO
IF NOT EXISTS (SELECT 1 FROM [sample].[categories] WHERE [category_id] = 1)
    INSERT INTO [sample].[categories] ([category_id], [category_name]) VALUES (1, N'demo');
IF NOT EXISTS (SELECT 1 FROM [sample].[work_items] WHERE [title] = N'collector smoke sample')
    INSERT INTO [sample].[work_items] ([category_id], [title], [priority]) VALUES (1, N'collector smoke sample', 3);
GO
IF OBJECT_ID(N'sample.work_item_summary', N'V') IS NULL
    EXEC(N'CREATE VIEW [sample].[work_item_summary] AS
          SELECT w.work_item_id, w.title, w.status, w.priority, c.category_name
          FROM [sample].[work_items] AS w
          LEFT JOIN [sample].[categories] AS c ON c.category_id = w.category_id');
GO
IF OBJECT_ID(N'sample.list_work_items', N'P') IS NULL
    EXEC(N'CREATE PROCEDURE [sample].[list_work_items] @status nvarchar(24) = NULL AS
          SELECT work_item_id, title, status FROM [sample].[work_items]
          WHERE @status IS NULL OR status = @status');
GO
IF OBJECT_ID(N'sample.trg_work_items_touch', N'TR') IS NULL
    EXEC(N'CREATE TRIGGER [sample].[trg_work_items_touch] ON [sample].[work_items]
          AFTER UPDATE AS BEGIN SET NOCOUNT ON; END');
GO
IF OBJECT_ID(N'sample.work_item_seq', N'SO') IS NULL
    EXEC(N'CREATE SEQUENCE [sample].[work_item_seq] AS int START WITH 100 INCREMENT BY 1');
GO
IF NOT EXISTS (SELECT 1 FROM sys.synonyms WHERE schema_id = SCHEMA_ID(N'sample') AND name = N'work_items_alias')
    CREATE SYNONYM [sample].[work_items_alias] FOR [sample].[work_items];
GO
IF NOT EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(N'sample.work_items') AND minor_id = 0 AND name = N'MS_Description')
    EXEC sys.sp_addextendedproperty @name = N'MS_Description', @value = N'Sample table used to smoke-test catalog collection.',
         @level0type = N'SCHEMA', @level0name = N'sample', @level1type = N'TABLE', @level1name = N'work_items';
IF NOT EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(N'sample.work_items') AND minor_id = COLUMNPROPERTY(OBJECT_ID(N'sample.work_items'), N'title', 'ColumnId') AND name = N'MS_Description')
    EXEC sys.sp_addextendedproperty @name = N'MS_Description', @value = N'Human-readable work item title.',
         @level0type = N'SCHEMA', @level0name = N'sample', @level1type = N'TABLE', @level1name = N'work_items',
         @level2type = N'COLUMN', @level2name = N'title';
GO
IF DATABASE_PRINCIPAL_ID(N'collector_demo_role') IS NULL CREATE ROLE [collector_demo_role];
ALTER ROLE [collector_demo_role] ADD MEMBER [mssql_collector];
GRANT SELECT ON SCHEMA::[sample] TO [collector_demo_role];
GO

CREATE OR ALTER VIEW [collector].[instance_info] AS
SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS server_name,
       CONVERT(nvarchar(128), SERVERPROPERTY('MachineName')) AS machine_name,
       CONVERT(nvarchar(128), SERVERPROPERTY('InstanceName')) AS instance_name,
       CONVERT(nvarchar(128), SERVERPROPERTY('ProductVersion')) AS product_version,
       CONVERT(nvarchar(128), SERVERPROPERTY('ProductLevel')) AS product_level,
       CONVERT(nvarchar(128), SERVERPROPERTY('Edition')) AS edition,
       CONVERT(int, SERVERPROPERTY('EngineEdition')) AS engine_edition,
       CONVERT(nvarchar(128), SERVERPROPERTY('Collation')) AS server_collation,
       @@VERSION AS version_text;
GO
CREATE OR ALTER VIEW [collector].[databases] AS
SELECT d.name AS database_name, d.database_id, d.state_desc, d.recovery_model_desc,
       d.compatibility_level, d.collation_name, d.create_date, d.user_access_desc,
       d.is_read_only, d.is_auto_close_on, d.is_auto_shrink_on,
       d.page_verify_option_desc, d.log_reuse_wait_desc
FROM sys.databases AS d;
GO
CREATE OR ALTER VIEW [collector].[schemas] AS
SELECT s.name AS schema_name, USER_NAME(s.principal_id) AS owner_name, s.schema_id
FROM sys.schemas AS s;
GO
CREATE OR ALTER VIEW [collector].[tables] AS
SELECT s.name AS schema_name, t.name AS table_name, t.object_id, t.create_date, t.modify_date,
       t.temporal_type_desc, t.is_memory_optimized, t.is_filetable,
       (SELECT COUNT_BIG(*) FROM sys.columns AS c WHERE c.object_id = t.object_id) AS column_count,
       COALESCE(p.row_count, 0) AS row_count
FROM sys.tables AS t
JOIN sys.schemas AS s ON s.schema_id = t.schema_id
OUTER APPLY (SELECT SUM(CONVERT(bigint, p.rows)) AS row_count
             FROM sys.partitions AS p WHERE p.object_id = t.object_id AND p.index_id IN (0,1)) AS p
WHERE t.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[columns] AS
SELECT s.name AS schema_name, o.name AS object_name, c.column_id, c.name AS column_name,
       ty.name AS type_name, c.max_length, c.precision, c.scale, c.is_nullable,
       c.is_identity, c.is_computed, c.is_rowguidcol, c.is_sparse, c.collation_name,
       dc.definition AS default_definition, cc.definition AS computed_definition,
       CONVERT(nvarchar(4000), ep.value) AS description
FROM sys.columns AS c
JOIN sys.objects AS o ON o.object_id = c.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
JOIN sys.types AS ty ON ty.user_type_id = c.user_type_id
LEFT JOIN sys.default_constraints AS dc ON dc.object_id = c.default_object_id
LEFT JOIN sys.computed_columns AS cc ON cc.object_id = c.object_id AND cc.column_id = c.column_id
LEFT JOIN sys.extended_properties AS ep ON ep.class = 1 AND ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = N'MS_Description'
WHERE o.type IN ('U','V') AND o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[views] AS
SELECT s.name AS schema_name, v.name AS view_name, v.object_id, v.create_date, v.modify_date,
       v.with_check_option, CONVERT(bit, OBJECTPROPERTY(v.object_id, 'IsSchemaBound')) AS is_schema_bound,
       OBJECT_DEFINITION(v.object_id) AS definition
FROM sys.views AS v JOIN sys.schemas AS s ON s.schema_id = v.schema_id
WHERE v.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[procedures] AS
SELECT s.name AS schema_name, p.name AS procedure_name, p.object_id, p.create_date, p.modify_date,
       p.type_desc, OBJECT_DEFINITION(p.object_id) AS definition
FROM sys.procedures AS p JOIN sys.schemas AS s ON s.schema_id = p.schema_id
WHERE p.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[parameters] AS
SELECT s.name AS schema_name, o.name AS object_name, p.parameter_id,
       COALESCE(NULLIF(p.name, N''), N'(return value)') AS parameter_name,
       ty.name AS type_name, p.max_length, p.precision, p.scale, p.is_output,
       p.is_readonly, p.has_default_value, CONVERT(nvarchar(4000), p.default_value) AS default_value
FROM sys.parameters AS p
JOIN sys.objects AS o ON o.object_id = p.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
JOIN sys.types AS ty ON ty.user_type_id = p.user_type_id
WHERE o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[indexes] AS
SELECT s.name AS schema_name, o.name AS object_name, i.name AS index_name, i.index_id,
       i.type_desc, i.is_unique, i.is_primary_key, i.is_unique_constraint,
       i.is_disabled, i.is_hypothetical, i.fill_factor, i.has_filter, i.filter_definition
FROM sys.indexes AS i
JOIN sys.objects AS o ON o.object_id = i.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE o.type IN ('U','V') AND o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[index_columns] AS
SELECT s.name AS schema_name, o.name AS object_name, i.name AS index_name,
       ic.index_id, ic.index_column_id, ic.key_ordinal, ic.is_included_column,
       ic.is_descending_key, c.name AS column_name
FROM sys.index_columns AS ic
JOIN sys.indexes AS i ON i.object_id = ic.object_id AND i.index_id = ic.index_id
JOIN sys.objects AS o ON o.object_id = ic.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
JOIN sys.columns AS c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
WHERE o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[foreign_keys] AS
SELECT s.name AS schema_name, pt.name AS table_name, fk.name AS foreign_key_name,
       rc.name AS referenced_schema, rt.name AS referenced_table,
       pc.name AS column_name, rcol.name AS referenced_column,
       fkc.constraint_column_id, fk.delete_referential_action_desc,
       fk.update_referential_action_desc, fk.is_disabled, fk.is_not_trusted
FROM sys.foreign_keys AS fk
JOIN sys.foreign_key_columns AS fkc ON fkc.constraint_object_id = fk.object_id
JOIN sys.tables AS pt ON pt.object_id = fk.parent_object_id
JOIN sys.schemas AS s ON s.schema_id = pt.schema_id
JOIN sys.tables AS rt ON rt.object_id = fk.referenced_object_id
JOIN sys.schemas AS rc ON rc.schema_id = rt.schema_id
JOIN sys.columns AS pc ON pc.object_id = fkc.parent_object_id AND pc.column_id = fkc.parent_column_id
JOIN sys.columns AS rcol ON rcol.object_id = fkc.referenced_object_id AND rcol.column_id = fkc.referenced_column_id
WHERE fk.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[key_constraints] AS
SELECT s.name AS schema_name, t.name AS table_name, kc.name AS constraint_name,
       kc.type_desc, i.name AS index_name, kc.unique_index_id
FROM sys.key_constraints AS kc
JOIN sys.tables AS t ON t.object_id = kc.parent_object_id
JOIN sys.schemas AS s ON s.schema_id = t.schema_id
LEFT JOIN sys.indexes AS i ON i.object_id = kc.parent_object_id AND i.index_id = kc.unique_index_id;
GO
CREATE OR ALTER VIEW [collector].[check_constraints] AS
SELECT s.name AS schema_name, t.name AS table_name, cc.name AS constraint_name,
       cc.definition, cc.is_disabled, cc.is_not_trusted, cc.is_not_for_replication
FROM sys.check_constraints AS cc
JOIN sys.tables AS t ON t.object_id = cc.parent_object_id
JOIN sys.schemas AS s ON s.schema_id = t.schema_id;
GO
CREATE OR ALTER VIEW [collector].[default_constraints] AS
SELECT s.name AS schema_name, t.name AS table_name, c.name AS column_name,
       dc.name AS constraint_name, dc.definition, dc.is_system_named
FROM sys.default_constraints AS dc
JOIN sys.tables AS t ON t.object_id = dc.parent_object_id
JOIN sys.schemas AS s ON s.schema_id = t.schema_id
JOIN sys.columns AS c ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id;
GO
CREATE OR ALTER VIEW [collector].[triggers] AS
SELECT s.name AS schema_name, OBJECT_NAME(tr.parent_id) AS parent_object_name,
       tr.name AS trigger_name, tr.type_desc, tr.is_disabled, tr.is_instead_of_trigger,
       tr.create_date, tr.modify_date, sm.definition
FROM sys.triggers AS tr
JOIN sys.objects AS o ON o.object_id = tr.parent_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
LEFT JOIN sys.sql_modules AS sm ON sm.object_id = tr.object_id
WHERE tr.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[sequences] AS
SELECT s.name AS schema_name, seq.name AS sequence_name, ty.name AS type_name,
       seq.start_value, seq.increment, seq.minimum_value, seq.maximum_value,
       seq.is_cycling, seq.is_cached, seq.cache_size, seq.current_value
FROM sys.sequences AS seq
JOIN sys.schemas AS s ON s.schema_id = seq.schema_id
JOIN sys.types AS ty ON ty.user_type_id = seq.user_type_id;
GO
CREATE OR ALTER VIEW [collector].[synonyms] AS
SELECT s.name AS schema_name, sy.name AS synonym_name, sy.base_object_name,
       sy.object_id, sy.create_date, sy.modify_date
FROM sys.synonyms AS sy JOIN sys.schemas AS s ON s.schema_id = sy.schema_id;
GO
CREATE OR ALTER VIEW [collector].[user_types] AS
SELECT s.name AS schema_name, ty.name AS type_name, ty.is_user_defined,
       ty.is_assembly_type, ty.is_table_type, base.name AS base_type_name,
       ty.max_length, ty.precision, ty.scale, ty.is_nullable
FROM sys.types AS ty
JOIN sys.schemas AS s ON s.schema_id = ty.schema_id
LEFT JOIN sys.types AS base ON base.user_type_id = ty.system_type_id AND base.user_type_id = base.system_type_id
WHERE ty.is_user_defined = 1;
GO
CREATE OR ALTER VIEW [collector].[extended_properties] AS
SELECT s.name AS schema_name, o.name AS object_name,
       c.name AS column_name, ep.name AS property_name,
       CONVERT(nvarchar(4000), ep.value) AS property_value
FROM sys.extended_properties AS ep
JOIN sys.objects AS o ON o.object_id = ep.major_id AND ep.class = 1
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
LEFT JOIN sys.columns AS c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id
WHERE o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[security_principals] AS
SELECT p.name AS principal_name, p.type_desc AS principal_type,
       p.authentication_type_desc, p.default_schema_name, p.create_date,
       p.modify_date, p.is_fixed_role
FROM sys.database_principals AS p
WHERE p.type NOT IN ('A','R') OR p.name NOT LIKE N'##%';
GO
CREATE OR ALTER VIEW [collector].[role_members] AS
SELECT r.name AS role_name, m.name AS member_name,
       r.type_desc AS role_type, m.type_desc AS member_type
FROM sys.database_role_members AS drm
JOIN sys.database_principals AS r ON r.principal_id = drm.role_principal_id
JOIN sys.database_principals AS m ON m.principal_id = drm.member_principal_id;
GO
CREATE OR ALTER VIEW [collector].[permissions] AS
SELECT grantee.name AS grantee_name, grantor.name AS grantor_name,
       dp.permission_name, dp.state_desc, dp.class_desc,
       SCHEMA_NAME(o.schema_id) AS schema_name, o.name AS object_name,
       dp.minor_id AS column_id
FROM sys.database_permissions AS dp
JOIN sys.database_principals AS grantee ON grantee.principal_id = dp.grantee_principal_id
JOIN sys.database_principals AS grantor ON grantor.principal_id = dp.grantor_principal_id
LEFT JOIN sys.objects AS o ON dp.class = 1 AND o.object_id = dp.major_id;
GO
CREATE OR ALTER VIEW [collector].[database_files] AS
SELECT file_id, name AS logical_name, type_desc, data_space_id,
       CONVERT(bigint, size) * 8 AS size_kb, max_size, growth, is_percent_growth,
       physical_name, state_desc
FROM sys.database_files;
GO
CREATE OR ALTER VIEW [collector].[partitions] AS
SELECT s.name AS schema_name, o.name AS object_name, i.name AS index_name,
       p.index_id, p.partition_number, p.rows AS row_count,
       p.data_compression_desc, p.hobt_id
FROM sys.partitions AS p
JOIN sys.objects AS o ON o.object_id = p.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
LEFT JOIN sys.indexes AS i ON i.object_id = p.object_id AND i.index_id = p.index_id
WHERE o.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[dependencies] AS
SELECT SCHEMA_NAME(referencing.schema_id) AS referencing_schema,
       referencing.name AS referencing_entity, d.referencing_class_desc,
       d.referenced_server_name, d.referenced_database_name,
       COALESCE(SCHEMA_NAME(referenced.schema_id), d.referenced_schema_name) AS referenced_schema,
       COALESCE(referenced.name, d.referenced_entity_name) AS referenced_entity,
       d.referenced_class_desc, d.is_schema_bound_reference,
       d.is_caller_dependent, d.is_ambiguous
FROM sys.sql_expression_dependencies AS d
LEFT JOIN sys.objects AS referencing ON referencing.object_id = d.referencing_id
LEFT JOIN sys.objects AS referenced ON referenced.object_id = d.referenced_id
WHERE referencing.is_ms_shipped = 0;
GO
CREATE OR ALTER VIEW [collector].[query_store_settings] AS
SELECT DB_NAME() AS database_name, actual_state_desc, desired_state_desc,
       readonly_reason, current_storage_size_mb, max_storage_size_mb,
       interval_length_minutes, stale_query_threshold_days, size_based_cleanup_mode_desc,
       query_capture_mode_desc, wait_stats_capture_mode_desc
FROM sys.database_query_store_options;
GO
CREATE OR ALTER VIEW [collector].[query_store_queries] AS
WITH runtime_by_plan AS
(
    SELECT plan_id, SUM(count_executions) AS execution_count,
           SUM(CONVERT(float, avg_duration) * count_executions) AS duration_total_us,
           SUM(CONVERT(float, avg_cpu_time) * count_executions) AS cpu_total_us,
           MAX(max_duration) AS max_duration_us,
           SUM(CONVERT(float, avg_logical_io_reads) * count_executions) AS logical_reads_total
    FROM sys.query_store_runtime_stats
    GROUP BY plan_id
)
SELECT q.query_id, q.query_hash, q.object_id,
       SCHEMA_NAME(o.schema_id) AS schema_name, o.name AS object_name,
       SUM(COALESCE(r.execution_count, 0)) AS total_executions,
       CONVERT(decimal(20,2), SUM(COALESCE(r.cpu_total_us, 0)) / 1000.0) AS total_cpu_ms,
       CONVERT(decimal(20,2), SUM(COALESCE(r.duration_total_us, 0)) / NULLIF(SUM(COALESCE(r.execution_count, 0)), 0) / 1000.0) AS avg_duration_ms,
       CONVERT(decimal(20,2), SUM(COALESCE(r.cpu_total_us, 0)) / NULLIF(SUM(COALESCE(r.execution_count, 0)), 0) / 1000.0) AS avg_cpu_ms,
       CONVERT(decimal(20,2), MAX(r.max_duration_us) / 1000.0) AS max_duration_ms,
       CONVERT(decimal(20,2), SUM(COALESCE(r.logical_reads_total, 0))) AS total_logical_reads,
       MAX(r.execution_count) AS last_interval_executions,
       MAX(q.last_execution_time) AS last_execution_time,
       qt.query_sql_text
FROM sys.query_store_query AS q
JOIN sys.query_store_query_text AS qt ON qt.query_text_id = q.query_text_id
LEFT JOIN sys.objects AS o ON o.object_id = q.object_id
LEFT JOIN sys.query_store_plan AS p ON p.query_id = q.query_id
LEFT JOIN runtime_by_plan AS r ON r.plan_id = p.plan_id
GROUP BY q.query_id, q.query_hash, q.object_id, o.schema_id, o.name, qt.query_sql_text;
GO
CREATE OR ALTER VIEW [collector].[active_requests] AS
SELECT r.session_id, s.login_name, s.host_name, s.program_name,
       DB_NAME(r.database_id) AS database_name, r.status, r.command,
       r.cpu_time AS cpu_time_ms, r.total_elapsed_time AS elapsed_time_ms,
       r.wait_type, r.wait_time AS wait_time_ms, r.blocking_session_id,
       r.logical_reads, r.reads, r.writes, SUBSTRING(txt.text, 1, 4000) AS query_text
FROM sys.dm_exec_requests AS r
JOIN sys.dm_exec_sessions AS s ON s.session_id = r.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) AS txt
WHERE r.session_id <> @@SPID;
GO
CREATE OR ALTER VIEW [collector].[wait_stats] AS
SELECT wait_type, waiting_tasks_count, wait_time_ms, signal_wait_time_ms,
       wait_time_ms - signal_wait_time_ms AS resource_wait_time_ms
FROM sys.dm_os_wait_stats
WHERE wait_type NOT IN
(N'SLEEP_TASK', N'BROKER_TASK_STOP', N'BROKER_TO_FLUSH', N'SQLTRACE_BUFFER_FLUSH',
 N'CLR_AUTO_EVENT', N'CLR_MANUAL_EVENT', N'LAZYWRITER_SLEEP', N'SLEEP_SYSTEMTASK',
 N'XE_TIMER_EVENT', N'XE_DISPATCHER_WAIT', N'REQUEST_FOR_DEADLOCK_SEARCH', N'LOGMGR_QUEUE');
GO
CREATE OR ALTER VIEW [collector].[index_usage] AS
SELECT s.name AS schema_name, o.name AS object_name, i.name AS index_name,
       i.index_id, COALESCE(u.user_seeks, 0) AS user_seeks,
       COALESCE(u.user_scans, 0) AS user_scans,
       COALESCE(u.user_lookups, 0) AS user_lookups,
       COALESCE(u.user_updates, 0) AS user_updates,
       u.last_user_seek, u.last_user_scan, u.last_user_lookup, u.last_user_update
FROM sys.indexes AS i
JOIN sys.objects AS o ON o.object_id = i.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
LEFT JOIN sys.dm_db_index_usage_stats AS u ON u.object_id = i.object_id
    AND u.index_id = i.index_id AND u.database_id = DB_ID()
WHERE o.type = 'U' AND o.is_ms_shipped = 0;
GO

SELECT COUNT_BIG(*) AS sample_query_store_capture FROM [sample].[work_items] WHERE [status] = N'open';
GO
