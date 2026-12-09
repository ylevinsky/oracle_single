# Сервер `postgres-common`: A

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="add_db_entry"></a>

## exp-add_db_entry

Додає ресурс бази даних під заданим ключем до конфігурації інфраструктури; під час редагування JSONC коментарі зберігаються.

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
    "values": {
      "type": "object"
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

<a id="add_db_info_entry"></a>

## exp-add_db_info_entry

Реєструє параметри підключення до бази для вибраного середовища й регіону; підтримує JSONC зі збереженням коментарів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment": {
      "type": "string",
      "enum": [
        "production",
        "staging",
        "development"
      ]
    },
    "region": {
      "type": "string"
    },
    "cloud_resource_name": {
      "type": "string"
    },
    "hostname": {
      "type": "string"
    },
    "password_from": {
      "type": "string"
    },
    "username": {
      "type": "string"
    },
    "port": {
      "type": "integer",
      "default": 5432
    },
    "type": {
      "type": "string",
      "enum": [
        "postgresql",
        "mysql"
      ],
      "default": "postgresql"
    },
    "cloud_service_name": {
      "type": "string"
    },
    "ssl_enabled": {
      "type": "boolean"
    },
    "pgbouncer_enabled": {
      "type": "boolean"
    },
    "pgbouncer_endpoint": {
      "type": "string"
    },
    "dr_hostname": {
      "type": "string"
    },
    "rdr_hostname": {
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
    "environment",
    "region",
    "cloud_resource_name"
  ]
}
```

</details>

<a id="add_global_hook_and_rule"></a>

## exp-add_global_hook_and_rule

Показує в Терміналі macOS точний вміст `hook_text` і `rule_text` та запитує дозвіл додати саме цей текст. Якщо задано `remove_hook_command`, режим додавання не використовується: видаляється лише один точний збіг після попереднього перегляду й підтвердження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "hook_text": {
      "type": "string"
    },
    "rule_text": {
      "type": "string"
    },
    "rule_name": {
      "type": "string",
      "pattern": "^[a-z0-9][a-z0-9-]{1,62}$"
    },
    "rule_description": {
      "type": "string"
    },
    "interactive": {
      "type": "boolean",
      "default": false
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "timeout_seconds": {
      "type": "integer",
      "minimum": 5,
      "maximum": 300,
      "default": 120
    },
    "cancellation_only": {
      "type": "boolean",
      "default": false
    },
    "request_id": {
      "type": "string",
      "pattern": "^[0-9a-f]{32}$"
    },
    "remove_hook_command": {
      "type": "string",
      "description": "Exact existing command to remove; the value must match a single hook entry."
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

<a id="align_azure_e2e_source_params"></a>

## exp-align_azure_e2e_source_params

Перед демонтажем узгоджує параметри основного сервера з типовими параметрами репліки, щоб значення на репліці не були нижчими.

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
    "params": {
      "type": "array",
      "items": {
        "type": "string"
      }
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
    "subscription",
    "resource_group",
    "name",
    "customer"
  ],
  "additionalProperties": false
}
```

</details>

<a id="analyze_bloat"></a>

## exp-analyze_bloat

Оцінює обсяг невикористаного місця в об’єктах PostgreSQL. Коли `use_pgstattuple=true`, фізичні сканування обмежуються загальним бюджетом `max_detail_bytes`; для пропущених таблиць залишаються статистичні оцінки каталогу.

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
    "min_dead_pct": {
      "type": "number"
    },
    "use_pgstattuple": {
      "type": "boolean"
    },
    "max_detail_bytes": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="analyze_db_health"></a>

## exp-analyze_db_health

Перевіряє індекси, з’єднання, очищення таблиць, послідовності, реплікацію, буфери й обмеження. Перевірки можна вибирати окремо.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "health_type": {
      "type": "string",
      "enum": [
        "all",
        "indexes",
        "connections",
        "vacuum",
        "sequences",
        "replication",
        "buffers",
        "limits"
      ],
      "default": "all"
    }
  }
}
```

</details>

<a id="analyze_explain_plan"></a>

## exp-analyze_explain_plan

Розбирає результат `EXPLAIN (ANALYZE, FORMAT JSON)`: стратегії з’єднання, оцінки кількості рядків, використання індексів і показники виконання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "plan_json": {
      "type": "string"
    },
    "store_in_db": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "query",
    "plan_json"
  ]
}
```

</details>

<a id="analyze_index_usage"></a>

## exp-analyze_index_usage

Формує спільний звіт про невикористані, дубльовані та рідко використовувані індекси.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "tableName": {
      "type": "string"
    },
    "table": {
      "type": "string"
    },
    "minSizeBytes": {
      "type": "integer",
      "default": 0
    },
    "showUnused": {
      "type": "boolean",
      "default": true
    },
    "showDuplicates": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="analyze_join_cardinality"></a>

## exp-analyze_join_cardinality

Виявляє ризиковані з’єднання за розміром декартового добутку.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "threshold_rows": {
      "type": "integer",
      "default": 1000000000000
    }
  }
}
```

</details>

<a id="analyze_parallel_remote"></a>

## exp-analyze_parallel_remote

Паралельно запускає `ANALYZE` для збирання статистики на вибраному сервері. Очищення `VACUUM` не виконується.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "source": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "sdm"
      ]
    },
    "resource": {
      "type": "string"
    },
    "dbname": {
      "type": "string"
    },
    "jobs": {
      "type": "integer",
      "default": 100
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "wait": {
      "type": "boolean",
      "default": true
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 21600
    },
    "connect": {
      "type": "boolean",
      "default": true
    },
    "expected_port": {
      "type": "integer"
    }
  },
  "required": [
    "source"
  ],
  "additionalProperties": false
}
```

</details>

<a id="analyze_parallel_remote_status"></a>

## exp-analyze_parallel_remote_status

Повертає стан фонового завдання `exp-analyze_parallel_remote` за `job_id` із 12 шістнадцяткових символів.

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
  ],
  "additionalProperties": false
}
```

</details>

<a id="analyze_parallel_waits"></a>

## exp-analyze_parallel_waits

Спостерігає за паралельними запитами й показує для кожного `leader_pid`, скільки робочих процесів читають дані, а скільки очікують.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "samples": {
      "type": "integer"
    },
    "interval_seconds": {
      "type": "number"
    },
    "min_elapsed_seconds": {
      "type": "number"
    },
    "query_pattern": {
      "type": "string"
    }
  }
}
```

</details>

<a id="analyze_performance"></a>

## exp-analyze_performance

Аналізує тривалі запити, очікування, блокування, влучання в кеш, послідовні сканування й невикористані індекси та надає рекомендації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "long_running_seconds": {
      "type": "number"
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="analyze_query_indexes"></a>

## exp-analyze_query_indexes

Рекомендує індекси щонайбільше для 10 SQL-запитів за допомогою hypopg DTA або евристичних правил.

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
    },
    "method": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "heuristic"
      ]
    },
    "max_index_size_mb": {
      "type": "integer",
      "default": 10000
    },
    "max_runtime_seconds": {
      "type": "integer",
      "default": 30
    },
    "fallback_heuristic": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "queries"
  ]
}
```

</details>

<a id="analyze_query_joins"></a>

## exp-analyze_query_joins

Аналізує зв’язки у SQL-запиті, щоб виявити дорогі або неочікувані з’єднання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "store_in_db": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "query"
  ]
}
```

</details>

<a id="analyze_view_hierarchy"></a>

## exp-analyze_view_hierarchy

Проходить залежностями подань і показує рівні вкладеності, приховані за зовнішнім запитом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "view": {
      "type": "string"
    },
    "max_depth": {
      "type": "integer",
      "default": 10
    }
  },
  "required": [
    "view"
  ]
}
```

</details>

<a id="analyze_workload_indexes"></a>

## exp-analyze_workload_indexes

Добирає індекси для навантаження з `pg_stat_statements` за допомогою hypopg DTA.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 10
    },
    "sort_by": {
      "type": "string",
      "enum": [
        "total",
        "mean",
        "resources"
      ],
      "default": "total"
    },
    "method": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "heuristic"
      ]
    },
    "max_index_size_mb": {
      "type": "integer",
      "default": 10000
    },
    "max_runtime_seconds": {
      "type": "integer",
      "default": 30
    }
  }
}
```

</details>

<a id="analyze_write_amplification"></a>

## exp-analyze_write_amplification

Показує частку HOT-оновлень для кожної таблиці, витрати на запис індексів при інших оновленнях та індекси з найбільшим обсягом фізичного запису.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "min_dml": {
      "type": "integer",
      "default": 1000
    }
  }
}
```

</details>

<a id="announce_pr_approval"></a>

## exp-announce_pr_approval

Публікує повідомлення про схвалення запиту на злиття.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "number": {
      "type": "integer"
    },
    "channel": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "repo",
    "number"
  ]
}
```

</details>

<a id="append_ec2_authorized_key_via_ssm"></a>

## exp-append_ec2_authorized_key_via_ssm

Змінює налаштування авторизації SSH на екземплярі EC2; потребує відповідних привілеїв.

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
    "instance_id": {
      "type": "string"
    },
    "ssh_user": {
      "type": "string"
    },
    "public_key_line": {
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
  "required": [
    "instance_id",
    "public_key_line"
  ],
  "additionalProperties": false
}
```

</details>

<a id="approve_env0_named_destroys"></a>

## exp-approve_env0_named_destroys

Схвалює одне розгортання env0 у стані `WAITING_FOR_USER`, використовуючи `ENV0_API_KEY` із середовища процесу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "deployment_id": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "revision": {
      "type": "string"
    },
    "expected_destroy_addresses": {
      "type": "array",
      "items": {
        "type": "string"
      }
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
    "deployment_id",
    "environment_id",
    "revision",
    "expected_destroy_addresses"
  ]
}
```

</details>

<a id="approve_other_authors_prs"></a>

## exp-approve_other_authors_prs

Вибирає придатні запити на злиття інших авторів і в режимі з підтвердженням надсилає схвальні рецензії.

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
    "comment": {
      "type": "string"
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
      "default": 50
    },
    "requested_reviewer_only": {
      "type": "boolean",
      "default": false
    },
    "exclude_already_approved_by_me": {
      "type": "boolean",
      "default": true
    },
    "exclude_already_approved": {
      "type": "boolean",
      "default": true
    },
    "db_only": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

## exp-artifact_cli

Перевіряє налаштований клієнт артефактів, метадані пакетів і рішення про їх допуск. Деякі режими змінюють локальні залежності або конфігурацію та потребують підтвердження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "policy",
        "curation_status",
        "npm_dist",
        "npm_lock",
        "login_start",
        "login_finish",
        "use_default",
        "setup",
        "pip_install"
      ],
      "default": "status"
    },
    "url": {
      "type": "string"
    },
    "session_uuid": {
      "type": "string"
    },
    "open_browser": {
      "type": "boolean",
      "default": true
    },
    "server_id": {
      "type": "string"
    },
    "package_manager": {
      "type": "string"
    },
    "package_type": {
      "type": "string",
      "enum": [
        "docker",
        "go",
        "gradle",
        "maven",
        "npm",
        "nuget",
        "pypi"
      ]
    },
    "name": {
      "type": "string"
    },
    "version": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    },
    "workspace_root": {
      "type": "string"
    },
    "python": {
      "type": "string"
    },
    "project": {
      "type": "string"
    },
    "mode": {
      "type": "string",
      "enum": [
        "check",
        "sync"
      ],
      "default": "check"
    },
    "node": {
      "type": "string"
    },
    "npm_cli": {
      "type": "string"
    },
    "packages": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "maxItems": 10
    },
    "model_slug": {
      "type": "string"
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

<a id="audit_agent_guardrails"></a>

## exp-audit_agent_guardrails

Перевіряє узгодженість файлів політик агентів, обробки помилок інструментів і реєстрації обробників подій у різних клієнтах.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "skill": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="audit_database"></a>

## exp-audit_database

Оцінює стан бази, невикористані об’єкти, потенційно чутливі стовпці й блокування.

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

<a id="audit_global_config"></a>

## exp-audit_global_config

Порівнює конфігурацію, правила, навички та обробники подій агентів у встановлених клієнтах. Повідомляє про розбіжності, але не виправляє їх.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo_skill_homes": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "hermes",
          "cursor",
          "claude",
          "vscode",
          "codex"
        ]
      }
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="aws_knowledge_call"></a>

## exp-aws_knowledge_call

Викликає інструмент AWS Knowledge MCP за його віддаленим іменем із префіксом `aws___` або без нього.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "tool": {
      "type": "string"
    },
    "arguments": {
      "type": "object"
    }
  },
  "required": [
    "tool"
  ]
}
```

</details>

<a id="aws_knowledge_get_regional_availability"></a>

## exp-aws_knowledge_get_regional_availability

Перевіряє опубліковані дані про доступність пропозиції AWS у регіоні, а не квоту облікового запису.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "regions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "resource_type": {
      "type": "string"
    },
    "filters": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "next_token": {
      "type": "string"
    },
    "region": {
      "type": "string"
    }
  },
  "required": [
    "resource_type"
  ]
}
```

</details>

<a id="aws_knowledge_list_regions"></a>

## exp-aws_knowledge_list_regions

Перелічує регіони AWS, відомі службі документації. Не всі вони обов’язково ввімкнені для облікового запису.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "required": []
}
```

</details>

<a id="aws_knowledge_read_documentation"></a>

## exp-aws_knowledge_read_documentation

Читає вибрану сторінку документації AWS.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "requests": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "url": {
            "type": "string"
          },
          "max_length": {
            "type": "integer"
          },
          "start_index": {
            "type": "integer"
          }
        },
        "required": [
          "url"
        ]
      }
    }
  },
  "required": []
}
```

</details>

<a id="aws_knowledge_retrieve_skill"></a>

## exp-aws_knowledge_retrieve_skill

Отримує інструкції зі служби знань AWS.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file": {
      "type": "string"
    },
    "skill_name": {
      "type": "string"
    }
  },
  "required": [
    "skill_name"
  ]
}
```

</details>

<a id="aws_knowledge_search_documentation"></a>

## exp-aws_knowledge_search_documentation

Шукає матеріали в документації AWS.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "search_phrase": {
      "type": "string"
    },
    "topics": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "required": [
    "search_phrase"
  ]
}
```

</details>

<a id="azure_cli_login"></a>

## exp-azure_cli_login

Здійснює інтерактивний вхід через Azure CLI.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "start",
        "status"
      ]
    },
    "tenant": {
      "type": "string"
    },
    "subscription": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="azure_flexible_server_get"></a>

## exp-azure_flexible_server_get

Отримує ідентифікатор, поточний стан, рівень обслуговування та метадані реплікації вибраного Azure PostgreSQL Flexible Server.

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
    }
  },
  "required": [
    "subscription",
    "resource_group",
    "name"
  ],
  "additionalProperties": false
}
```

</details>

<a id="azure_flexible_server_restart"></a>

## exp-azure_flexible_server_restart

Перезапускає один Azure PostgreSQL Flexible Server.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "subscription": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "resource_group": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    },
    "action": {
      "type": "string",
      "enum": [
        "restart",
        "status"
      ]
    }
  },
  "required": [
    "subscription",
    "name"
  ],
  "additionalProperties": false
}
```

</details>

<a id="azure_tenant_id"></a>

## exp-azure_tenant_id

Визначає ідентифікатор орендаря для вибраного середовища або передплати Azure, не повертаючи токенів доступу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production",
        "development",
        "private-choice-4"
      ]
    },
    "subscription": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>
