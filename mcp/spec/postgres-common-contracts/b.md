# Сервер `postgres-common`: B

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="backfill_graph"></a>

## exp-backfill_graph

Видобуває дані графа з придатних збережених фрагментів. Може звертатися до моделі й записувати докази.

Пов’язані об’єкти сховища: [`public.graph_extractions`](../postgres-common-relations/public.md#graph_extractions).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "max_attempts": {
      "type": "integer",
      "minimum": 1,
      "maximum": 10
    },
    "chunk_ids": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="backup_hermes_sqlite"></a>

## exp-backup_hermes_sqlite

Створює резервну копію локальної бази SQLite асистента, окремої від корпусу PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "what": {
      "type": "string",
      "enum": [
        "all",
        "databases",
        "configs"
      ]
    },
    "dbs": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "retain": {
      "type": "integer"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="bastion_psql"></a>

## exp-bastion_psql

Виконує операцію з базою даних через налаштований проміжний сервер.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "bastion": {
      "type": "string"
    },
    "host": {
      "type": "string"
    },
    "user": {
      "type": "string"
    },
    "dbname": {
      "type": "string"
    },
    "sql": {
      "type": "string"
    },
    "password": {
      "type": "string"
    },
    "read_only": {
      "type": "boolean",
      "default": true
    },
    "wait": {
      "type": "boolean",
      "default": false
    },
    "wait_timeout_seconds": {
      "type": "number",
      "default": 7200
    },
    "statement_timeout_ms": {
      "type": "integer",
      "default": 120000
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "bastion",
    "host",
    "user",
    "sql"
  ]
}
```

</details>

<a id="bastion_psql_cancel"></a>

## exp-bastion_psql_cancel

Надсилає сигнал `SIGTERM` активному фоновому завданню `exp-bastion_psql`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string"
    }
  },
  "required": [
    "job_id"
  ]
}
```

</details>

<a id="bastion_psql_status"></a>

## exp-bastion_psql_status

Перевіряє стан фонового завдання `exp-bastion_psql`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string"
    }
  },
  "required": [
    "job_id"
  ]
}
```

</details>

<a id="batch_tools"></a>

## exp-batch_tools

Послідовно викликає обмежену кількість інструментів сервера. Помилка одного виклику не скасовує змін від попередніх.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "calls": {
      "type": "array",
      "minItems": 1,
      "maxItems": 8,
      "items": {
        "type": "object",
        "properties": {
          "tool": {
            "type": "string"
          },
          "args": {
            "type": "object"
          }
        },
        "required": [
          "tool"
        ]
      }
    }
  },
  "required": [
    "calls"
  ]
}
```

</details>

<a id="bloat_check"></a>

## exp-bloat_check

Знаходить таблиці з неактуальними версіями рядків за статистикою PostgreSQL. Їхня оцінена кількість не визначає обсяг місця, яке можна звільнити.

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
      "default": 20
    }
  }
}
```

</details>

<a id="bonsai_slack_last"></a>

## exp-bonsai_slack_last

Читає останні повідомлення та імена відправників із уже відкритого настільного клієнта Slack з активним сеансом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "channel": {
      "type": "string"
    },
    "team": {
      "type": "string"
    },
    "expect_name": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 1
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "channel"
  ]
}
```

</details>

<a id="build_e2e_teardown_branches"></a>

## exp-build_e2e_teardown_branches

Створює та публікує гілки для видалення залишкових тестових баз у передвиробничому середовищі. Не відкриває запитів на злиття й не застосовує планів env0.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "branches": {
      "type": "array",
      "items": {
        "type": "object",
        "required": [
          "branch_name",
          "cloud",
          "env0_env_id",
          "override_relpath",
          "e2e_key"
        ],
        "properties": {
          "branch_name": {
            "type": "string"
          },
          "cloud": {
            "type": "string",
            "enum": [
              "AWS",
              "Azure",
              "GCP"
            ]
          },
          "env0_env_id": {
            "type": "string"
          },
          "override_relpath": {
            "type": "string"
          },
          "e2e_key": {
            "type": "string"
          },
          "jira_message": {
            "type": "string"
          },
          "skip_drift_pins": {
            "type": "boolean",
            "default": false
          },
          "customer": {
            "type": "string"
          },
          "force_push": {
            "type": "boolean",
            "default": false
          }
        }
      }
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "repo_path": {
      "type": "string"
    }
  },
  "required": [
    "branches"
  ]
}
```

</details>
