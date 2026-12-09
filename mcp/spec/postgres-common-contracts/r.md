# Сервер `postgres-common`: R

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="rds_endpoints_from_terraform_state"></a>

## exp-rds_endpoints_from_terraform_state

Знаходить адреси вибраних баз даних у стані інфраструктури для заданого робочого простору.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "workspace": {
      "type": "string"
    },
    "db_instance_identifiers": {
      "type": "array",
      "minItems": 1,
      "maxItems": 50,
      "items": {
        "type": "string"
      }
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "workspace"
  ],
  "additionalProperties": false
}
```

</details>

<a id="rds_postgresql_log_auth_failures"></a>

## exp-rds_postgresql_log_auth_failures

Читає нещодавні фрагменти журналу помилок PostgreSQL одного екземпляра RDS і повертає рядки про невдалий вхід користувача `root`. Нічого не змінює.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "project_name": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4"
      ]
    },
    "region": {
      "type": "string"
    },
    "db_instance_identifier": {
      "type": "string"
    },
    "max_lines": {
      "type": "integer",
      "default": 400,
      "minimum": 1,
      "maximum": 2000
    },
    "max_log_files": {
      "type": "integer",
      "default": 3,
      "minimum": 1,
      "maximum": 10
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "project_name",
    "region",
    "db_instance_identifier"
  ],
  "additionalProperties": false
}
```

</details>

<a id="read_env0_deployment_output"></a>

## exp-read_env0_deployment_output

Читає вивід і журнали розгортання в заданих межах, фільтруючи їх за джерелом, кроком або ключем.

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
    "key_filter": {
      "type": "string"
    },
    "sources": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "outputs",
          "log"
        ]
      }
    },
    "steps": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_lines": {
      "type": "integer",
      "default": 200,
      "minimum": 1,
      "maximum": 2000
    },
    "max_value_chars": {
      "type": "integer",
      "default": 4000,
      "minimum": 100,
      "maximum": 20000
    },
    "context_lines": {
      "type": "integer",
      "default": 0,
      "minimum": 0,
      "maximum": 5
    },
    "max_log_pages": {
      "type": "integer",
      "default": 40,
      "minimum": 1,
      "maximum": 40
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="read_pg_stat_io"></a>

## exp-read_pg_stat_io

Читає статистику введення та виведення з `pg_stat_io` у PostgreSQL версії 16 або новішій.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="recommend_index_types"></a>

## exp-recommend_index_types

За системним каталогом добирає стовпці для індексів BRIN, GIN, GiST і хеш-індексів, а також для часткових і покривних індексів (`INCLUDE`). Повертає готові команди `CREATE INDEX CONCURRENTLY`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "min_table_bytes": {
      "type": "integer",
      "default": 10485760
    }
  }
}
```

</details>

<a id="recommend_indexes"></a>

## exp-recommend_indexes

Рекомендує індекси для вказаних SQL-запитів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "queries": {
      "oneOf": [
        {
          "type": "array",
          "items": {
            "type": "string"
          }
        },
        {
          "type": "string"
        }
      ]
    }
  },
  "required": [
    "queries"
  ]
}
```

</details>

<a id="record_action"></a>

## exp-record_action

Записує важливий виклик інструмента, зокрема той, що завершився помилкою або змінив стан.

Пов’язані об’єкти сховища: [`session_memory.actions`](../postgres-common-relations/session_memory.md#actions).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "session_id": {
      "type": "string"
    },
    "turn_id": {
      "type": "integer"
    },
    "tool": {
      "type": "string"
    },
    "target": {
      "type": "string"
    },
    "ok": {
      "type": "boolean"
    },
    "duration_ms": {
      "type": "integer"
    },
    "metadata": {
      "type": "object"
    }
  },
  "required": [
    "session_id",
    "tool"
  ]
}
```

</details>

<a id="record_failure"></a>

## exp-record_failure

Реєструє новий збій для подальшого розгляду.

Пов’язані об’єкти сховища: [`session_memory.failures`](../postgres-common-relations/session_memory.md#failures).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "session_id": {
      "type": "string"
    },
    "turn_id": {
      "type": "integer"
    },
    "action_id": {
      "type": "integer"
    },
    "kind": {
      "type": "string",
      "enum": [
        "env_failure",
        "missing_tool",
        "rule_violation",
        "tool_error",
        "wrong_approach",
        "wrong_result"
      ]
    },
    "tool": {
      "type": "string"
    },
    "raw_error": {
      "type": "string"
    },
    "signature": {
      "type": "string"
    },
    "metadata": {
      "type": "object"
    }
  },
  "required": [
    "session_id",
    "kind"
  ]
}
```

</details>

<a id="record_turn"></a>

## exp-record_turn

Додає один крок взаємодії до історії сеансу.

Пов’язані об’єкти сховища: [`session_memory.turns`](../postgres-common-relations/session_memory.md#turns).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "session_id": {
      "type": "string"
    },
    "turn_index": {
      "type": "integer"
    },
    "intent": {
      "type": "string"
    },
    "outcome": {
      "type": "string",
      "enum": [
        "failed",
        "ok",
        "partial",
        "unknown"
      ]
    },
    "metadata": {
      "type": "object"
    }
  },
  "required": [
    "session_id"
  ]
}
```

</details>

<a id="recovery_status"></a>

## exp-recovery_status

Перевіряє стан відновлення бази даних.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="refresh_airflow_postgres_dag"></a>

## exp-refresh_airflow_postgres_dag

Реєструє й оновлює процес нагляду за базою даних, не запускаючи його.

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

<a id="regenerate_pq_workbook"></a>

## exp-regenerate_pq_workbook

Заново створює налаштовану книгу електронних таблиць.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "source": {
      "type": "string"
    }
  },
  "required": []
}
```

</details>

<a id="remove_db_entry"></a>

## exp-remove_db_entry

Видаляє визначення однієї бази за ключем із вибраної конфігурації; під час редагування JSONC коментарі зберігаються.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "kind": {
      "type": "string",
      "enum": [
        "rds",
        "rds_replica",
        "rds_local_replica",
        "aurora_cluster",
        "aurora_instance",
        "aurora_global"
      ]
    },
    "file": {
      "type": "string"
    },
    "key": {
      "type": "string"
    },
    "parent": {
      "type": "string"
    },
    "primary": {
      "type": "string"
    },
    "map_var": {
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
    "kind",
    "file"
  ]
}
```

</details>

<a id="remove_local_git_checkout"></a>

## exp-remove_local_git_checkout

Після попереднього перегляду та підтвердження видаляє вибрану локальну робочу копію репозиторію.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "path": {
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
    "path"
  ]
}
```

</details>

<a id="remove_skill_links"></a>

## exp-remove_skill_links

Видаляє посилання на вказану навичку. Для видалення вихідного каталогу або звичайних каталогів потрібно явно задати окремі параметри.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "homes": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "hermes",
          "cursor",
          "claude",
          "vscode",
          "codex",
          "private-choice-6"
        ]
      },
      "minItems": 1
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "remove_canonical": {
      "type": "boolean",
      "default": false
    },
    "include_real_dirs": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "name",
    "homes"
  ],
  "additionalProperties": false
}
```

</details>

<a id="remove_untracked_file"></a>

## exp-remove_untracked_file

Перевіряє, чи можна видалити вибраний файл, який не відстежує Git, і видаляє його.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "path": {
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
    "path"
  ]
}
```

</details>

<a id="repack_table"></a>

## exp-repack_table

Реорганізує вибрані таблиці або індекси з урахуванням заданого обсягу робіт, режиму блокування й кількості паралельних процесів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "tables": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "schema": {
      "type": "string"
    },
    "whole_schema": {
      "type": "boolean"
    },
    "min_dead_pct": {
      "type": "number"
    },
    "index": {
      "type": "string"
    },
    "only_indexes": {
      "type": "boolean"
    },
    "jobs": {
      "type": "integer"
    },
    "order_by": {
      "type": "string"
    },
    "no_order": {
      "type": "boolean"
    },
    "no_analyze": {
      "type": "boolean"
    },
    "tablespace": {
      "type": "string"
    },
    "moveidx": {
      "type": "boolean"
    },
    "wait_timeout": {
      "type": "integer"
    },
    "kill_backends": {
      "type": "boolean"
    },
    "no_superuser_check": {
      "type": "boolean"
    },
    "echo": {
      "type": "boolean"
    },
    "timeout_seconds": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="repair_dev_bastion_sdm_ssh"></a>

## exp-repair_dev_bastion_sdm_ssh

Відновлює доступ через SSH до проміжного сервера розробки. Це привілейована зміна, а не перевірка з’єднання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "project_name": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3"
      ]
    },
    "region": {
      "type": "string"
    },
    "instance_name": {
      "type": "string"
    },
    "iam_instance_profile_name": {
      "type": "string"
    },
    "profile": {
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
  "additionalProperties": false
}
```

</details>

<a id="repair_hermes_skill_index"></a>

## exp-repair_hermes_skill_index

Перевіряє покажчик навичок асистента й за потреби виправляє його конфігурацію.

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

<a id="replication_status"></a>

## exp-replication_status

Показує роль екземпляра в реплікації та величину відставання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="reply_to_review_thread"></a>

## exp-reply_to_review_thread

Додає відповідь до відкритого обговорення рецензії в GitHub.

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
    "thread_id": {
      "type": "string"
    },
    "body": {
      "type": "string",
      "minLength": 1
    }
  },
  "required": [
    "repo",
    "pull_number",
    "thread_id",
    "body"
  ],
  "additionalProperties": false
}
```

</details>

<a id="report_not_approved_prs_to_slack"></a>

## exp-report_not_approved_prs_to_slack

Надсилає до вибраної розмови перелік запитів на злиття, що досі не отримали схвалення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "channel": {
      "type": "string"
    },
    "include_drafts": {
      "type": "boolean",
      "default": true
    },
    "skip_if_empty": {
      "type": "boolean",
      "default": false
    },
    "owner": {
      "type": "string"
    },
    "repos": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "limit": {
      "type": "integer",
      "default": 100
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="request_aws_service_quota_increase"></a>

## exp-request_aws_service_quota_increase

Надсилає запит на збільшення однієї квоти сервісу AWS у вибраному регіоні.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "service_code": {
      "type": "string"
    },
    "quota_code": {
      "type": "string"
    },
    "desired_value": {
      "type": "number"
    },
    "region": {
      "type": "string"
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
    "service_code",
    "quota_code",
    "desired_value",
    "region"
  ]
}
```

</details>

<a id="request_pr_approvals"></a>

## exp-request_pr_approvals

Запитує схвалення змін у рецензентів. Сам запит на рецензію не означає схвалення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "channel": {
      "type": "string"
    },
    "repos": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "limit": {
      "type": "integer",
      "default": 100
    },
    "logical_date": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="reset_query_stats"></a>

## exp-reset_query_stats

Скидає лічильники `pg_stat_statements` для всіх запитів або для одного `queryid`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "queryid": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="resolve_failure"></a>

## exp-resolve_failure

Фіксує рішення щодо вже зареєстрованого збою.

Пов’язані об’єкти сховища: [`session_memory.failures`](../postgres-common-relations/session_memory.md#failures).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "failure_id": {
      "type": "integer"
    },
    "root_cause": {
      "type": "string"
    },
    "fix_kind": {
      "type": "string",
      "enum": [
        "doc_only",
        "duplicate",
        "env_fix",
        "mcp_change",
        "rule_change",
        "wont_fix"
      ]
    },
    "fix_ref": {
      "type": "string"
    },
    "lesson": {
      "type": "string"
    },
    "promote": {
      "type": "boolean"
    }
  },
  "required": [
    "failure_id",
    "fix_kind"
  ]
}
```

</details>

<a id="resolve_graph_fact"></a>

## exp-resolve_graph_fact

Зіставляє суб’єкт і предикат із доказами в заданих межах та розрізняє підтверджені, невідомі й суперечливі результати. Параметр `environment` порівнюється без урахування регістру з `documents.metadata.environment`, `env` або `stage`.

Пов’язані об’єкти сховища: [`public.graph_assertions`](../postgres-common-relations/public.md#graph_assertions), [`public.graph_entity_aliases`](../postgres-common-relations/public.md#graph_entity_aliases).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "tenant_id": {
      "type": "string"
    },
    "subject": {
      "type": "string"
    },
    "predicate": {
      "type": "string",
      "enum": [
        "uses",
        "contains",
        "manages",
        "monitors",
        "configures",
        "provides",
        "located_in",
        "runs_on",
        "deploys",
        "hosts",
        "stores",
        "requires",
        "depends_on",
        "enables",
        "supports",
        "part_of",
        "is_a",
        "same_as",
        "implements",
        "extends",
        "references",
        "defines",
        "creates",
        "updates",
        "deletes",
        "reads",
        "writes",
        "queries",
        "executes",
        "triggers",
        "connects_to",
        "integrates_with",
        "replicates_to",
        "routes_to",
        "authenticates",
        "authorizes",
        "encrypts",
        "backs_up",
        "migrates_to",
        "replaces",
        "owns",
        "controls",
        "limits",
        "validates",
        "tests",
        "measures",
        "affects",
        "causes",
        "fixes",
        "precedes",
        "alternative_to",
        "conflicts_with",
        "related_to"
      ]
    },
    "temporal_scope": {
      "type": "string"
    },
    "environment": {
      "type": "string"
    },
    "sources": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_assertions": {
      "type": "integer",
      "minimum": 1,
      "maximum": 1000,
      "default": 200
    }
  },
  "required": [
    "tenant_id",
    "subject",
    "predicate"
  ],
  "additionalProperties": false
}
```

</details>

<a id="resolve_review_thread"></a>

## exp-resolve_review_thread

Спочатку відповідає у відкритому обговоренні рецензії в GitHub, а потім закриває його.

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
    "thread_id": {
      "type": "string"
    },
    "reply": {
      "type": "string",
      "minLength": 1
    }
  },
  "required": [
    "repo",
    "pull_number",
    "thread_id",
    "reply"
  ],
  "additionalProperties": false
}
```

</details>

<a id="restart_e2e_from_teardown"></a>

## exp-restart_e2e_from_teardown

Прибирає ресурси останньої наскрізної перевірки в передвиробничому регіоні AWS й запускає ту саму перевірку знову.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "organization_region": {
      "type": "string"
    },
    "case": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4",
        "private-choice-5",
        "private-choice-6",
        "private-choice-7",
        "private-choice-8",
        "private-choice-9",
        "private-choice-10",
        "private-choice-11",
        "private-choice-12",
        "private-choice-13",
        "private-choice-14"
      ]
    },
    "source_slug": {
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
  "additionalProperties": false
}
```

</details>

<a id="restart_launchd_service"></a>

## exp-restart_launchd_service

Запускає, зупиняє або перезапускає локальну службу за її зареєстрованим іменем.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "label": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "start_only": {
      "type": "boolean",
      "default": false
    },
    "confirm": {
      "type": "boolean"
    },
    "stop": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "label"
  ],
  "additionalProperties": false
}
```

</details>

<a id="restart_own_super_mcp_router"></a>

## exp-restart_own_super_mcp_router

Запитує перезапуск окремо встановленого маршрутизатора. Для отримання переліку інструментів безпосередньо через `stdio` це не потрібно.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "confirm": {
      "type": "boolean"
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-resume_infrastructure_job

Продовжує раніше призупинене інфраструктурне завдання.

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
    "decision": {
      "type": "string",
      "enum": [
        "retry",
        "adopt"
      ]
    },
    "reason": {
      "type": "string"
    },
    "adopt_external_id": {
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
    "decision",
    "reason"
  ],
  "additionalProperties": false
}
```

</details>

<a id="review_failures"></a>

## exp-review_failures

Перелічує відкриті записи про збої. Спершу враховує повторюваність у різних сеансах, потім строк зберігання.

Пов’язані об’єкти сховища: [`session_memory.v_gc_preview`](../postgres-common-relations/session_memory.md#v_gc_preview), [`session_memory.v_review_queue`](../postgres-common-relations/session_memory.md#v_review_queue).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "only_recurring": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="run_aws_staging_e2e_cleanup"></a>

## exp-run_aws_staging_e2e_cleanup

Координує очищення вибраної пари баз у передвиробничому середовищі та пов’язаних реєстраційних записів із перевірками перед видаленням.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "customer_name": {
      "type": "string"
    },
    "protection_revision": {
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
    "customer_name"
  ],
  "additionalProperties": false
}
```

</details>

<a id="run_confluence_rag_sync"></a>

## exp-run_confluence_rag_sync

Синхронізує вибрані матеріали бази знань із корпусом RAG.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "root_page_id": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "quiet": {
      "type": "boolean",
      "default": false
    },
    "full": {
      "type": "boolean",
      "default": false
    },
    "timeout_s": {
      "type": "integer",
      "default": 3600
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="run_gcp_storage_headroom"></a>

## exp-run_gcp_storage_headroom

Зіставляє вільне місце на вибраних ресурсах із мінімальним і бажаним запасом.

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
    },
    "jira_key": {
      "type": "string"
    },
    "targets": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "override": {
            "type": "string"
          },
          "project": {
            "type": "string"
          }
        }
      }
    },
    "min_free": {
      "type": "number",
      "default": 0.2
    },
    "target_free": {
      "type": "number",
      "default": 0.4
    },
    "repo_path": {
      "type": "string"
    }
  }
}
```

</details>

## exp-run_infrastructure_staging_e2e

Запускає наскрізну перевірку інфраструктури в передвиробничому середовищі.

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
    "regions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "apps": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "create_read_replica": {
      "type": "boolean"
    },
    "dedicated": {
      "type": "boolean"
    },
    "instance_class": {
      "type": "string"
    },
    "case": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4",
        "private-choice-5",
        "private-choice-6",
        "private-choice-7",
        "private-choice-8",
        "private-choice-9",
        "private-choice-10",
        "private-choice-11",
        "private-choice-12",
        "private-choice-13",
        "private-choice-14"
      ]
    },
    "matrix": {
      "type": "boolean"
    },
    "teardown_plan": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "skip_drift_check": {
      "type": "boolean"
    },
    "confirm": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    },
    "background": {
      "type": "boolean"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="run_maintenance"></a>

## exp-run_maintenance

Виконує дозволені операції `VACUUM` або `ANALYZE` у PostgreSQL. Потребує виконання передумов і може створювати навантаження; це не попередній перегляд.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "operation": {
      "type": "string",
      "enum": [
        "analyze",
        "vacuum",
        "vacuum_analyze"
      ]
    },
    "schema": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="run_mcp_weekly_sync"></a>

## exp-run_mcp_weekly_sync

Запускає процедуру обслуговування, яка порівнює можливості зовнішніх проєктів MCP з локальним сервером.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "timeout_s": {
      "type": "integer"
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-run_operations_job

Зіставляє розбіжності в середовищах баз даних із відкритими змінами та пропонує перенести фактичні значення в конфігурацію. Не застосовує розгортань.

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
    },
    "jira_key": {
      "type": "string"
    },
    "only_last_deploy_success": {
      "type": "boolean",
      "default": true
    },
    "skip_describe": {
      "type": "boolean",
      "default": false
    },
    "repo_path": {
      "type": "string"
    }
  }
}
```

</details>

<a id="run_os_command"></a>

## exp-run_os_command

Виконує одну команду операційної системи без змін і повертає результат завершення. Команда може змінити стан системи.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "command": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "array",
          "items": {
            "type": "string"
          }
        }
      ]
    },
    "cwd": {
      "type": "string"
    },
    "timeout_s": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean"
    },
    "shell": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "command",
    "confirm"
  ]
}
```

</details>

<a id="run_pg_cluster_backup"></a>

## exp-run_pg_cluster_backup

Запускає налаштовану процедуру резервного копіювання кластера.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "resume_dir": {
      "type": "string"
    },
    "no_role_passwords": {
      "type": "boolean"
    },
    "timeout_seconds": {
      "type": "integer",
      "minimum": 1
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="run_pg_dumpall"></a>

## exp-run_pg_dumpall

Запитує створення логічної резервної копії всього кластера PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "no_role_passwords": {
      "type": "boolean"
    },
    "globals_only": {
      "type": "boolean"
    },
    "include_error_text": {
      "type": "boolean"
    },
    "timeout_seconds": {
      "type": "integer"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="run_postgres_mcp_smoke"></a>

## exp-run_postgres_mcp_smoke

Запускає набір базових перевірок працездатності сервера.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo_path": {
      "type": "string"
    },
    "timeout": {
      "type": "integer",
      "default": 300
    },
    "tail_lines": {
      "type": "integer",
      "default": 40
    }
  },
  "required": []
}
```

</details>

<a id="run_pr_apply"></a>

## exp-run_pr_apply

Обробляє схвалені зміни інфраструктури: координує завершення рецензування, злиття та розгортання.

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
    },
    "repos": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "skip_describe": {
      "type": "boolean",
      "default": false
    },
    "max_prs": {
      "type": "integer",
      "default": 5
    },
    "run_id": {
      "type": "string"
    },
    "status_path": {
      "type": "string"
    }
  }
}
```

</details>

<a id="run_pr_unapproved"></a>

## exp-run_pr_unapproved

Оновлює ще не схвалені зміни інфраструктури з урахуванням актуальних рецензій і розбіжностей між конфігурацією та фактичним станом.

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
    },
    "repos": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_prs": {
      "type": "integer",
      "default": 100
    },
    "skip_describe": {
      "type": "boolean",
      "default": false
    },
    "repo_path": {
      "type": "string"
    }
  }
}
```

</details>

<a id="run_shared_cache_script"></a>

## exp-run_shared_cache_script

Запускає налаштування спільного кешу для одного регіону й середовища.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "region"
  ],
  "properties": {
    "region": {
      "type": "string"
    },
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production",
        "development"
      ]
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="run_shell_script"></a>

## exp-run_shell_script

Запускає наявний сценарій командної оболонки за абсолютним шляхом і повертає результат завершення. Сценарій може змінити стан системи.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "args": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "interpreter": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3"
      ]
    },
    "cwd": {
      "type": "string"
    },
    "timeout_s": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "path",
    "confirm"
  ]
}
```

</details>

## exp-run_support_workflow

Надсилає запитання, періодично перевіряє наявність відповіді та зберігає її, не виконуючи її вміст.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "question": {
      "type": "string"
    },
    "channel": {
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
    "grace_seconds": {
      "type": "number",
      "default": 600
    },
    "checks_before_cooldown": {
      "type": "integer",
      "default": 2
    },
    "cooldown_seconds": {
      "type": "number",
      "default": 1800
    }
  }
}
```

</details>
