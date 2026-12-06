# Сервер `postgres-common`: I

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="identify_missing_indexes"></a>

## exp-identify_missing_indexes

Знаходить неіндексовані стовпці, які часто використовують в умовах з’єднання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_uses": {
      "type": "integer",
      "default": 10
    }
  }
}
```

</details>

<a id="index_recommendations"></a>

## exp-index_recommendations

Пропонує індекси, яких бракує.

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
    },
    "sql": {
      "type": "string"
    },
    "queryid": {
      "type": "integer"
    },
    "params": {
      "type": "array"
    },
    "min_improvement_pct": {
      "type": "number",
      "default": 10.0
    },
    "max_candidates": {
      "type": "integer",
      "default": 8
    },
    "range_days": {
      "type": "number"
    },
    "candidates": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="index_stats"></a>

## exp-index_stats

Читає статистику використання індексів із `pg_stat_user_indexes`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 10
    }
  }
}
```

</details>

<a id="index_tuning_report"></a>

## exp-index_tuning_report

Без внесення змін формує зведення навантаження, повних DDL-визначень індексів, даних планувальника, дублікатів і стану очищення. За відповідних умов пропонує стратегію секціонування.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "statement_limit": {
      "type": "integer",
      "minimum": 1,
      "maximum": 1000,
      "default": 100
    },
    "recommendation_limit": {
      "type": "integer",
      "minimum": 0,
      "maximum": 1000,
      "default": 15
    },
    "range_days": {
      "type": "integer",
      "minimum": 1,
      "default": 30
    },
    "known_new_indexes": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "min_table_bytes": {
      "type": "integer",
      "minimum": 0,
      "default": 104857600
    },
    "target": {
      "type": "string"
    }
  }
}
```

</details>

## exp-infrastructure_local_branch_test

Локально перевіряє інфраструктурну гілку.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "db_name": {
      "type": "string"
    },
    "port": {
      "type": "integer",
      "default": 8765
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_local_pg_tests

Запускає для вибраного коду локальні перевірки інфраструктури, пов’язані з PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "paths": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "keyword": {
      "type": "string"
    },
    "db_name": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_local_worker_start

Запускає локальний процес, який обробляє подані завдання перевірки інфраструктури.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "db_name": {
      "type": "string"
    },
    "port": {
      "type": "integer",
      "default": 8766
    },
    "env_file": {
      "type": "string"
    },
    "regions": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "private-choice-1",
          "private-choice-2",
          "private-choice-3"
        ]
      }
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_local_worker_status

Повертає стан локального виконавця перевірок і обмежену кількість останніх рядків журналу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "log_lines": {
      "type": "integer",
      "default": 3000
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_local_worker_stop

Зупиняє локальний робочий процес сигналом `SIGTERM`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_local_worker_submit

Передає завдання локальному виконавцю перевірок інфраструктури.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "case": {
      "type": "string"
    },
    "region": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3"
      ]
    },
    "confirm": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_staging_e2e_api_status

Запитує в API перевірок стан іменованого інфраструктурного завдання в передвиробничому середовищі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "resource": {
      "type": "string",
      "enum": [
        "bucket",
        "node",
        "db"
      ]
    },
    "organization_region": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    }
  },
  "required": [
    "name"
  ],
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_staging_e2e_status

Читає стан наскрізної перевірки в передвиробничому середовищі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^[0-9a-f]{12}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

</details>

## exp-infrastructure_tier_b_admission

Оцінює, чи можна допустити завдання до відповідного рівня інфраструктурних перевірок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "repo": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="ingest_document"></a>

## exp-ingest_document

Зберігає одне джерело, ділить його на фрагменти й повертає UUID документа. Видобування даних графа може завершитися помилкою вже після фіксації документа.

Пов’язані об’єкти сховища: [`public.chunks`](../postgres-common-relations/public.md#chunks), [`public.documents`](../postgres-common-relations/public.md#documents).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "content": {
      "type": "string"
    },
    "title": {
      "type": "string"
    },
    "source": {
      "type": "string"
    },
    "metadata": {
      "type": "object"
    },
    "tenant_id": {
      "type": "string"
    },
    "status": {
      "type": "string",
      "enum": [
        "active",
        "archived"
      ]
    },
    "chunk_words": {
      "type": "integer"
    },
    "chunk_overlap": {
      "type": "integer"
    },
    "extract_graph": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="initialize_join_analysis_schema"></a>

## exp-initialize_join_analysis_schema

Видаляє та створює заново допоміжні таблиці відстеження для аналізу з’єднань.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="inspect_airflow_internet_gates"></a>

## exp-inspect_airflow_internet_gates

Перевіряє, які робочі процеси контролюють доступність мережі та як налаштовано повторні спроби.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

<a id="inspect_airflow_postgres_gates"></a>

## exp-inspect_airflow_postgres_gates

Перевіряє, які робочі процеси контролюють доступність PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

<a id="inspect_db_pull_request"></a>

## exp-inspect_db_pull_request

Переглядає зміни конфігурації бази в запиті на злиття та за потреби порівнює їх із фактичними налаштуваннями бази.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    },
    "pull_number": {
      "type": "integer",
      "minimum": 1
    },
    "infrastructure_path": {
      "type": "string"
    },
    "keys": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "verify_aws": {
      "type": "boolean",
      "default": true
    },
    "project_name": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4"
      ]
    },
    "profile": {
      "type": "string"
    },
    "compare_live_dr_replica": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="inspect_local_postgres_watchdog"></a>

## exp-inspect_local_postgres_watchdog

Без внесення змін звіряє локальний файл plist монітора PostgreSQL із завданням launchctl: перевіряє стан завантаження, інтервал, програму, аргументи, запуск під час завантаження, каталоги й шляхи. Повертає кількість запусків, останній код завершення та очищені від приватних даних відомості про стан.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

<a id="inspect_mcp_processes"></a>

## exp-inspect_mcp_processes

Перевіряє процеси MCP та їх завершення протягом вибраного періоду.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "kill_window_minutes": {
      "type": "integer",
      "default": 120
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="inspect_tcc_prompts"></a>

## exp-inspect_tcc_prompts

Переглядає нещодавні системні запити дозволів на доступ до приватних даних, за потреби фільтруючи їх за службою.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "window_minutes": {
      "type": "integer",
      "default": 180
    },
    "service": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="install_local_postgres_watchdog"></a>

## exp-install_local_postgres_watchdog

Після попереднього перегляду й підтвердження встановлює локальний монітор доступності бази.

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

<a id="install_python_package_all"></a>

## exp-install_python_package_all

Знаходить окремі локальні інтерпретатори Python і для кожного вибраного інтерпретатора перевіряє або встановлює пакет.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "package": {
      "type": "string"
    },
    "version": {
      "type": "string"
    },
    "module": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "action": {
      "type": "string",
      "enum": [
        "install",
        "sync",
        "sync_status"
      ]
    },
    "exclude": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "additionalProperties": false
}
```

</details>
