# Сервер `postgres-common`: F

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

## exp-fail_infrastructure_job

Позначає вибране інфраструктурне завдання як невдале.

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
    "reason": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "repo": {
      "type": "string"
    }
  },
  "required": [
    "name",
    "reason"
  ],
  "additionalProperties": false
}
```

</details>

<a id="fetch_neighbors"></a>

## exp-fetch_neighbors

Повертає сусідні фрагменти того самого документа. Приймає UUID фрагмента або UUID документа разом із позицією фрагмента.

Пов’язані об’єкти сховища: [`public.chunks`](../postgres-common-relations/public.md#chunks).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "chunk_id": {
      "type": "string"
    },
    "document_id": {
      "type": "string"
    },
    "chunk_index": {
      "type": "integer"
    },
    "radius": {
      "type": "integer"
    },
    "n": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="file_text_extract"></a>

## exp-file_text_extract

Читає з одного наявного локального файла обмежені за розміром уривки навколо збігів із регулярним виразом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "pattern": {
      "type": "string"
    },
    "ignore_case": {
      "type": "boolean",
      "default": true
    },
    "context_chars": {
      "type": "integer",
      "default": 200,
      "minimum": 0,
      "maximum": 4000
    },
    "max_matches": {
      "type": "integer",
      "default": 5,
      "minimum": 1,
      "maximum": 100
    }
  },
  "required": [
    "path",
    "pattern"
  ],
  "additionalProperties": false
}
```

</details>

<a id="find_db_instance_references"></a>

## exp-find_db_instance_references

Знаходить посилання на екземпляр бази в конфігураціях сервісу й інфраструктури для вибраної ревізії.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "instance": {
      "type": "string"
    },
    "infrastructure_path": {
      "type": "string"
    },
    "service_configuration_path": {
      "type": "string"
    },
    "git_ref": {
      "type": "string"
    },
    "fetch": {
      "type": "boolean"
    },
    "max_matches": {
      "type": "integer"
    }
  },
  "required": [
    "instance"
  ],
  "additionalProperties": false
}
```

</details>

<a id="find_duplicate_indexes"></a>

## exp-find_duplicate_indexes

Знаходить потенційно надлишкові індекси.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    }
  }
}
```

</details>

<a id="find_sensitive_columns"></a>

## exp-find_sensitive_columns

Знаходить стовпці, що можуть містити чутливу інформацію. Така ознака не підтверджує фактичний вміст рядків.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    }
  }
}
```

</details>

<a id="find_seq_scan_queries"></a>

## exp-find_seq_scan_queries

Знаходить запити з повним скануванням таблиць (`Seq Scan`) у плані `EXPLAIN` та таблиці з високим лічильником `seq_scan`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "candidates": {
      "type": "integer"
    },
    "min_calls": {
      "type": "integer"
    },
    "schema": {
      "type": "string"
    },
    "explain_queries": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="find_unindexed_foreign_keys"></a>

## exp-find_unindexed_foreign_keys

Знаходить стовпці зовнішніх ключів без індексу, який їх охоплює.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    }
  }
}
```

</details>

<a id="find_unused_objects"></a>

## exp-find_unused_objects

Знаходить невикористані індекси, порожні таблиці й таблиці, для яких не зафіксовано сканувань.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    }
  }
}
```

</details>

<a id="fix_bloat"></a>

## exp-fix_bloat

Залежно від режиму пропонує або застосовує дії для зменшення розростання об’єктів бази.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "report",
        "vacuum",
        "reindex",
        "vacuum_full",
        "auto"
      ]
    },
    "schema": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "index": {
      "type": "string"
    },
    "min_dead_pct": {
      "type": "number"
    },
    "dry_run": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    },
    "concurrent": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="fix_brew_path_shadow"></a>

## exp-fix_brew_path_shadow

Виявляє виконуваний файл пакета, перекритий іншим файлом у шляху пошуку, і пропонує виправлення з перевіркою умов.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "formula": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "formula"
  ],
  "additionalProperties": false
}
```

</details>

<a id="fix_env0_snapshot_destroy_failure"></a>

## exp-fix_env0_snapshot_destroy_failure

Виправляє збій застосування плану env0 для бази AWS, якщо після вилучення записів конфігурації бракує `final_snapshot_identifier`, а `skip_final_snapshot` має значення `false`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "deployment_id": {
      "type": "string"
    },
    "project_id": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "plan_timeout_s": {
      "type": "number",
      "default": 7200,
      "minimum": 0,
      "maximum": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 15,
      "minimum": 0.01,
      "maximum": 60
    }
  }
}
```

</details>

<a id="fix_performance"></a>

## exp-fix_performance

Пропонує дії для поліпшення продуктивності вибраної бази.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "report",
        "cancel_backend",
        "terminate_backend",
        "cancel_blockers"
      ]
    },
    "pid": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    },
    "min_wait_seconds": {
      "type": "number"
    }
  }
}
```

</details>

## exp-follow_infrastructure_job

Опитує вказане регіональне інфраструктурне завдання до завершення або закінчення часу очікування.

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
    "interval_seconds": {
      "type": "integer",
      "default": 30
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 10800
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

<a id="full_text_search"></a>

## exp-full_text_search

Виконує повнотекстовий пошук PostgreSQL у текстовому стовпці.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "column": {
      "type": "string"
    },
    "schema": {
      "type": "string"
    },
    "top_n": {
      "type": "integer"
    }
  },
  "required": [
    "query"
  ]
}
```

</details>

<a id="fuzzy_search"></a>

## exp-fuzzy_search

Виконує нечіткий пошук за допомогою `pg_trgm`, а якщо розширення недоступне — за допомогою `ILIKE`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "column": {
      "type": "string"
    },
    "schema": {
      "type": "string"
    },
    "top_n": {
      "type": "integer"
    }
  },
  "required": [
    "query"
  ]
}
```

</details>
