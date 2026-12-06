# Сервер `postgres-common`: M

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="mem0_add"></a>

## exp-mem0_add

Записує дані в налаштоване сховище пам’яті для заданого користувача та застосунку, а не в основний корпус RAG.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "data": {
      "oneOf": [
        {
          "type": "string"
        },
        {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "role": {
                "type": "string"
              },
              "content": {
                "type": "string"
              }
            },
            "required": [
              "role",
              "content"
            ]
          }
        }
      ]
    },
    "user_id": {
      "type": "string"
    },
    "app_id": {
      "type": "string"
    },
    "metadata": {
      "type": "object"
    },
    "type": {
      "type": "string"
    },
    "infer": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "data"
  ],
  "additionalProperties": false
}
```

</details>

<a id="mem0_search"></a>

## exp-mem0_search

Шукає в налаштованому сховищі пам’яті за користувачем і застосунком. Як локальне, так і віддалене сховище відокремлене від основного корпусу RAG.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "queries": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "question": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    },
    "app_id": {
      "type": "string"
    },
    "top_n": {
      "type": "integer",
      "default": 10
    },
    "limit": {
      "type": "integer"
    },
    "threshold": {
      "type": "number",
      "default": 0.3
    },
    "rerank": {
      "type": "boolean",
      "default": false
    },
    "type": {
      "type": "string"
    }
  },
  "required": [],
  "additionalProperties": false
}
```

</details>

<a id="migrate_browser_profile"></a>

## exp-migrate_browser_profile

Переносить дані профілю браузера. Операція зачіпає приватні дані поза базою RAG.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "source_profile_dir": {
      "type": "string"
    },
    "target_profile_dir": {
      "type": "string"
    },
    "scope": {
      "type": "string",
      "enum": [
        "both",
        "cookies",
        "passwords"
      ]
    },
    "mode": {
      "type": "string",
      "enum": [
        "replace",
        "merge"
      ]
    },
    "source_keychain_service": {
      "type": "string"
    },
    "target_keychain_service": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    }
  },
  "required": [
    "source_profile_dir",
    "target_profile_dir"
  ],
  "additionalProperties": false
}
```

</details>

<a id="migration_apply"></a>

## exp-migration_apply

Виконує SQL-код міграції та реєструє її в одній транзакції.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "version": {
      "type": "string"
    },
    "migration_sql": {
      "type": "string"
    },
    "description": {
      "type": "string"
    },
    "applied_by": {
      "type": "string"
    },
    "source_system": {
      "type": "string"
    },
    "rollback_sql": {
      "type": "string"
    },
    "schema": {
      "type": "string",
      "default": "public"
    }
  },
  "required": [
    "version",
    "migration_sql"
  ]
}
```

</details>

<a id="migration_history"></a>

## exp-migration_history

Повертає журнал міграцій сторінками.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "status": {
      "type": "string"
    },
    "source_system": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 50
    },
    "offset": {
      "type": "integer",
      "default": 0
    }
  }
}
```

</details>

<a id="migration_init"></a>

## exp-migration_init

Створює таблицю `_mcp_schema_versions` для обліку міграцій.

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

<a id="migration_record"></a>

## exp-migration_record

Реєструє міграцію, не виконуючи її SQL-коду.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "version": {
      "type": "string"
    },
    "migration_sql": {
      "type": "string"
    },
    "description": {
      "type": "string"
    },
    "applied_by": {
      "type": "string"
    },
    "source_system": {
      "type": "string"
    },
    "rollback_sql": {
      "type": "string"
    },
    "schema": {
      "type": "string",
      "default": "public"
    }
  },
  "required": [
    "version",
    "migration_sql"
  ]
}
```

</details>

<a id="migration_risks"></a>

## exp-migration_risks

До запуску міграції перевіряє, які ризики мають запропоновані зміни структури бази.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "migration_sql": {
      "type": "string"
    },
    "sql": {
      "type": "string"
    }
  },
  "required": [
    "migration_sql"
  ]
}
```

</details>

<a id="migration_rollback"></a>

## exp-migration_rollback

Скасовує зареєстровану міграцію за допомогою збереженого `rollback_sql`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "id": {
      "type": "integer"
    },
    "version": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    },
    "schema": {
      "type": "string",
      "default": "public"
    }
  }
}
```

</details>

<a id="migration_status"></a>

## exp-migration_status

Показує поточний стан обліку міграцій і кількість міграцій у кожному стані.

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

<a id="monitor_database"></a>

## exp-monitor_database

Показує поточні показники бази даних і за потреби виводить попередження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "includeTables": {
      "type": "boolean",
      "default": false
    },
    "includeQueries": {
      "type": "boolean",
      "default": false
    },
    "includeLocks": {
      "type": "boolean",
      "default": false
    },
    "includeReplication": {
      "type": "boolean",
      "default": false
    },
    "alertThresholds": {
      "type": "object"
    }
  }
}
```

</details>
