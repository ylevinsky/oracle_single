# Сервер `postgres-common`: P

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="parallel_query_history"></a>

## exp-parallel_query_history

За даними `pg_stat_statements` знаходить запити, плани яких запускали паралельні процеси, та впорядковує їх за сумарним часом виконання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "min_calls": {
      "type": "integer"
    },
    "min_launched": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="parallel_query_snapshot"></a>

## exp-parallel_query_snapshot

Показує знімок паралельних процесів із `pg_stat_activity`: групує керівний і робочі процеси за `leader_pid`, додає `backend_type`, події очікування й поточний запит.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "leader_pid": {
      "type": "integer"
    },
    "min_elapsed_seconds": {
      "type": "number"
    }
  }
}
```

</details>

<a id="partition_strategy_suggest"></a>

## exp-partition_strategy_suggest

Рекомендує спосіб секціонування таблиці.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "table": {
      "type": "string"
    }
  },
  "required": [
    "table"
  ]
}
```

</details>

<a id="performance_baseline"></a>

## exp-performance_baseline

Фіксує базові показники продуктивності для подальших порівнянь.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    }
  }
}
```

</details>

<a id="pg_cluster_backup_status"></a>

## exp-pg_cluster_backup_status

Перевіряє стан резервного копіювання та створені файли у вибраному каталозі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "out_dir": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="pg_kcache_database_stats"></a>

## exp-pg_kcache_database_stats

Узагальнює статистику використання ресурсів ядра за базами даних, а не за окремими запитами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "database": {
      "type": "string"
    },
    "compact": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="pg_kcache_query_stats"></a>

## exp-pg_kcache_query_stats

Читає статистику використання ресурсів ядра для окремих запитів, якщо її збирає розширення PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 5
    },
    "dbname": {
      "type": "string"
    },
    "username": {
      "type": "string"
    },
    "orderBy": {
      "type": "string",
      "enum": [
        "total_time",
        "cpu_time",
        "reads",
        "writes"
      ]
    },
    "minCalls": {
      "type": "integer"
    },
    "queryPreviewLength": {
      "type": "integer",
      "default": 100
    },
    "compact": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="pg_kcache_resource_analysis"></a>

## exp-pg_kcache_resource_analysis

Аналізує споживання процесорного часу й операції введення та виведення за даними обліку ресурсів ядра для PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "queryId": {
      "type": "string"
    },
    "threshold": {
      "type": "number",
      "default": 0.5
    },
    "limit": {
      "type": "integer",
      "default": 5
    },
    "minCalls": {
      "type": "integer"
    },
    "queryPreviewLength": {
      "type": "integer",
      "default": 100
    },
    "compact": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="pg_kcache_top_cpu"></a>

## exp-pg_kcache_top_cpu

За даними `pg_stat_kcache` знаходить запити, що споживають найбільше процесорного часу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 5
    },
    "queryPreviewLength": {
      "type": "integer",
      "default": 100
    },
    "compact": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="pg_kcache_top_io"></a>

## exp-pg_kcache_top_io

Упорядковує запити за показниками введення та виведення, які ядро зафіксувало за період спостереження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "type": {
      "type": "string",
      "enum": [
        "read",
        "write",
        "reads",
        "writes",
        "both"
      ],
      "default": "both"
    },
    "limit": {
      "type": "integer",
      "default": 5
    },
    "queryPreviewLength": {
      "type": "integer",
      "default": 100
    },
    "compact": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="pg_partman_analyze_partition_health"></a>

## exp-pg_partman_analyze_partition_health

Оцінює стан секцій під керуванням `pg_partman` і пропонує рекомендації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "parentTable": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 50
    }
  }
}
```

</details>

<a id="pg_partman_check_default"></a>

## exp-pg_partman_check_default

Перевіряє, чи містить типова секція хоча б один рядок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "parentTable": {
      "type": "string"
    }
  },
  "required": [
    "parentTable"
  ]
}
```

</details>

<a id="pg_partman_show_config"></a>

## exp-pg_partman_show_config

Показує записи конфігурації `part_config` розширення `pg_partman`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "parentTable": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 50
    }
  }
}
```

</details>

<a id="pg_partman_show_partitions"></a>

## exp-pg_partman_show_partitions

Перелічує дочірні секції батьківської таблиці під керуванням `pg_partman`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "parentTable": {
      "type": "string"
    },
    "includeDefault": {
      "type": "boolean",
      "default": false
    },
    "order": {
      "type": "string",
      "enum": [
        "asc",
        "desc"
      ],
      "default": "asc"
    },
    "limit": {
      "type": "integer",
      "default": 50
    }
  },
  "required": [
    "parentTable"
  ]
}
```

</details>

<a id="pg_vector_performance"></a>

## exp-pg_vector_performance

Вимірює швидкість векторного пошуку й показує, наскільки ефективний індекс.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "table": {
      "type": "string",
      "default": "chunks"
    },
    "schema": {
      "type": "string",
      "default": "public"
    },
    "column": {
      "type": "string"
    },
    "testVector": {
      "type": "array",
      "items": {
        "type": "number"
      }
    }
  }
}
```

</details>

<a id="pin_db_live_primary_flags"></a>

## exp-pin_db_live_primary_flags

За раніше зібраними значеннями фіксує три параметри PostgreSQL, що потребують перезапуску, в одному файлі перевизначень Terraform для Azure Flexible Server або AWS RDS.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cloud": {
      "type": "string",
      "enum": [
        "azure",
        "aws"
      ]
    },
    "repo_path": {
      "type": "string"
    },
    "override_file": {
      "type": "string"
    },
    "capture": {
      "type": "object"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "cloud",
    "override_file",
    "capture"
  ]
}
```

</details>

<a id="pin_db_replica_raise_flags"></a>

## exp-pin_db_replica_raise_flags

У файлі перевизначень Terraform для Azure Flexible Server або AWS RDS підвищує до `16` лише ті параметри репліки, для яких зафіксоване значення основного екземпляра ще менше за `16`. Зміни потребують перезапуску.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cloud": {
      "type": "string",
      "enum": [
        "azure",
        "aws"
      ]
    },
    "repo_path": {
      "type": "string"
    },
    "override_file": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "cloud",
    "override_file"
  ]
}
```

</details>

<a id="plan_azure_e2e_destroy_sequence"></a>

## exp-plan_azure_e2e_destroy_sequence

Визначає порядок видалення вибраної тестової бази Azure та її репліки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "subscription": {
      "type": "string"
    },
    "resource_group": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "customer": {
      "type": "string"
    },
    "replica_resource_group": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    }
  },
  "required": [
    "subscription",
    "resource_group",
    "name",
    "customer"
  ],
  "additionalProperties": false
}
```

</details>

<a id="post_pr_comment"></a>

## exp-post_pr_comment

Публікує коментар до запиту на злиття.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "pull_number": {
      "type": "integer",
      "minimum": 1
    },
    "body": {
      "type": "string",
      "minLength": 1
    }
  },
  "required": [
    "repo",
    "pull_number",
    "body"
  ],
  "additionalProperties": false
}
```

</details>

<a id="postgres_performance_advisor"></a>

## exp-postgres_performance_advisor

Об’єднує вибрані перевірки стану й продуктивності бази в один звіт обмеженого обсягу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "sections": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "health",
          "system",
          "performance",
          "extensions",
          "activity",
          "vacuum",
          "bloat",
          "indexes"
        ]
      }
    },
    "health_type": {
      "type": "string",
      "default": "all"
    },
    "schema": {
      "type": "string"
    },
    "topN": {
      "type": "integer",
      "default": 5
    },
    "target": {
      "type": "string"
    }
  }
}
```

</details>

<a id="pr_apply_status"></a>

## exp-pr_apply_status

Показує поточний запит на злиття, етап обробки й час від останнього сигналу активності.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "status_path": {
      "type": "string"
    },
    "stale_after_s": {
      "type": "integer",
      "default": 1800
    }
  }
}
```

</details>

<a id="probe_expert_package"></a>

## exp-probe_expert_package

Перевіряє, чи відповідають вибрані спеціалізовані пакети до закінчення відведеного часу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "packages": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "timeout": {
      "type": "integer",
      "default": 120
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="probe_https_trust"></a>

## exp-probe_https_trust

Перевіряє довіру до сертифіката HTTPS вибраної адреси. Результат не свідчить про справність самого застосунку.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "python": {
      "type": "string"
    },
    "hermes_root": {
      "type": "string"
    },
    "clean_env": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "url",
    "python"
  ],
  "additionalProperties": false
}
```

</details>

<a id="project_session_graph"></a>

## exp-project_session_graph

Перебудовує графову проєкцію `session_graph` в Apache AGE за даними `session_memory`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "session_id": {
      "type": "string"
    },
    "rebuild": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="propose_mcp_improvements"></a>

## exp-propose_mcp_improvements

Аналізує повторювані збої та частоту помилок кожного інструмента й пропонує зміни до MCP.

Пов’язані об’єкти сховища: [`session_memory.actions`](../postgres-common-relations/session_memory.md#actions), [`session_memory.failures`](../postgres-common-relations/session_memory.md#failures), [`session_memory.v_recurring_failures`](../postgres-common-relations/session_memory.md#v_recurring_failures).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_sessions": {
      "type": "integer"
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="prune_claude_md"></a>

## exp-prune_claude_md

Переносить розлогі висновки з документа інструкцій в окремі нотатки, залишаючи посилання на них.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "notes_dir": {
      "type": "string"
    },
    "min_words": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": []
}
```

</details>

## exp-prune_legacy_agent_legacy_symlinks

Знаходить і видаляє застарілі символічні посилання на конфігурацію асистента.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>
