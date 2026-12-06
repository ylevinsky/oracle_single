# Сервер `postgres-common`: T

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="table_sizes"></a>

## exp-table_sizes

Упорядковує таблиці за сумарним розміром і показує розміри таблиць та індексів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "pattern": {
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

<a id="table_stats"></a>

## exp-table_stats

Читає статистику звернень до таблиць із `pg_stat_user_tables`.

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

<a id="terminate_backend"></a>

## exp-terminate_backend

Завершує весь вибраний сеанс бази даних, а не лише його поточний запит.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "pid": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "pid"
  ]
}
```

</details>

<a id="test_valkey_auth"></a>

## exp-test_valkey_auth

Перевіряє, чи працює налаштована автентифікація Valkey, не розкриваючи даних доступу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "blob_region": {
      "type": "string"
    },
    "jump_region": {
      "type": "string"
    },
    "kube_context": {
      "type": "string"
    },
    "param": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "shared_cache_params"
      ]
    },
    "host": {
      "type": "string"
    },
    "port": {
      "type": "integer",
      "default": 6379
    },
    "environment": {
      "type": "string",
      "enum": [
        "production",
        "staging",
        "development"
      ],
      "default": "production"
    },
    "profile": {
      "type": "string"
    }
  },
  "required": [
    "blob_region",
    "jump_region",
    "kube_context",
    "param",
    "host"
  ],
  "additionalProperties": false
}
```

</details>

<a id="tofu_plan_consequences"></a>

## exp-tofu_plan_consequences

Оцінює наслідки інфраструктурного плану для заданого стека й робочого простору.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "stack_dir": {
      "type": "string"
    },
    "repo_path": {
      "type": "string"
    },
    "workspace": {
      "type": "string"
    },
    "var_files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "init": {
      "type": "boolean",
      "default": false
    },
    "timeout_s": {
      "type": "integer",
      "default": 7200
    },
    "compare_live": {
      "type": "boolean",
      "default": true
    },
    "override_caps": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "plan_json_path": {
      "type": "string"
    }
  },
  "required": [
    "stack_dir"
  ]
}
```

</details>

<a id="tofu_provider_schema_probe"></a>

## exp-tofu_provider_schema_probe

Перевіряє схему провайдера, за якою описано інфраструктуру. Не визначає фактичного стану ресурсів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "providers": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "source": {
            "type": "string"
          },
          "version": {
            "type": "string"
          }
        },
        "required": [
          "source",
          "version"
        ]
      }
    },
    "checks": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "timeout_s": {
      "type": "integer",
      "default": 600
    }
  },
  "required": [
    "providers"
  ]
}
```

</details>

<a id="tofu_stack_workspaces"></a>

## exp-tofu_stack_workspaces

Перелічує робочі простори стека з урахуванням вибраного сховища стану та параметрів ініціалізації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "stack_dir": {
      "type": "string"
    },
    "repo_path": {
      "type": "string"
    },
    "init": {
      "type": "boolean",
      "default": false
    },
    "upgrade": {
      "type": "boolean",
      "default": false
    },
    "timeout_s": {
      "type": "integer",
      "default": 600
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    },
    "backend_profile": {
      "type": "string"
    }
  },
  "required": [
    "stack_dir"
  ]
}
```

</details>

<a id="topological_sort"></a>

## exp-topological_sort

Упорядковує таблиці за залежностями зовнішніх ключів, щоб зміни структури виконувалися в безпечному порядку.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "direction": {
      "type": "string",
      "enum": [
        "create",
        "drop"
      ],
      "default": "create"
    }
  }
}
```

</details>

<a id="track_query_execution"></a>

## exp-track_query_execution

Оновлює `last_executed` для запиту, щоб відстежувати, коли востаннє виконувалися відповідні з’єднання таблиць.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query_hash": {
      "type": "string"
    }
  },
  "required": [
    "query_hash"
  ]
}
```

</details>
