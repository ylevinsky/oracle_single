# Сервер `postgres-common`: S

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="safe_redeploy_azure_db"></a>

## exp-safe_redeploy_azure_db

Ставить у чергу створення плану розгортання бази Azure та перевіряє, чи можливі перебої. Не схвалює і не застосовує план.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment_name": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "deployment_id": {
      "type": "string"
    },
    "override_file": {
      "type": "string"
    },
    "repo_path": {
      "type": "string"
    },
    "subscription_by_region": {
      "type": "object",
      "additionalProperties": {
        "type": "string"
      }
    },
    "deploy": {
      "type": "boolean",
      "default": true
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean"
    },
    "compare_live": {
      "type": "boolean",
      "default": true
    },
    "pin_on_fail": {
      "type": "boolean",
      "default": true
    },
    "open_pr": {
      "type": "boolean",
      "default": true
    },
    "push_pr": {
      "type": "boolean",
      "default": true
    },
    "cancel_on_fail": {
      "type": "boolean",
      "default": true
    },
    "jira_key": {
      "type": "string"
    },
    "wait_timeout_seconds": {
      "type": "number",
      "default": 7200
    },
    "poll_interval_seconds": {
      "type": "number",
      "default": 30
    }
  }
}
```

</details>

<a id="schema_snapshot"></a>

## exp-schema_snapshot

Створює знімок структури бази: таблиць, індексів, обмежень і розширень.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "compact": {
      "type": "boolean",
      "default": true
    },
    "limit": {
      "type": "integer",
      "default": 100
    }
  }
}
```

</details>

<a id="scope_bot_config"></a>

## exp-scope_bot_config

Добирає навички, обробники подій і правила для профілів ботів відповідно до їхніх ролей.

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
    "profiles": {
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

<a id="scope_bot_delegation"></a>

## exp-scope_bot_delegation

Визначає, яким профілям асистентів дозволено передавати завдання один одному.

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
    "profiles": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_default": {
      "type": "boolean",
      "default": true
    },
    "include_general": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="sdm_login"></a>

## exp-sdm_login

Перевіряє стан автентифікації в клієнті командного рядка StrongDM.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "wait_seconds": {
      "type": "number",
      "default": 0
    },
    "open_app": {
      "type": "boolean",
      "default": false
    },
    "resource_filter": {
      "type": "string"
    },
    "probe_ssh": {
      "type": "boolean",
      "default": false
    },
    "local_ssh_port": {
      "type": "integer"
    },
    "local_ssh_user": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="sdm_readonly_query"></a>

## exp-sdm_readonly_query

Виконує SQL-запит лише для читання до одного джерела PostgreSQL у StrongDM за назвою ресурсу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "resource": {
      "type": "string"
    },
    "sql": {
      "type": "string"
    },
    "dbname": {
      "type": "string"
    },
    "list_databases": {
      "type": "boolean",
      "default": false
    },
    "max_rows": {
      "type": "integer",
      "default": 200
    },
    "statement_timeout_ms": {
      "type": "integer",
      "default": 60000
    },
    "connect": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "resource"
  ],
  "additionalProperties": false
}
```

</details>

<a id="search_cursor_plugin_config"></a>

## exp-search_cursor_plugin_config

Шукає ключі та значення в конфігурації розширення, обмежуючи кількість результатів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "pattern": {
      "type": "string"
    },
    "roots": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_hits": {
      "type": "integer",
      "default": 80
    },
    "include_sqlite": {
      "type": "boolean",
      "default": true
    },
    "keys_only": {
      "type": "boolean",
      "default": false
    },
    "get_key": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="search_objects"></a>

## exp-search_objects

Знаходить об’єкти системного каталогу, що відповідають заданим критеріям.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "object_type": {
      "type": "string",
      "enum": [
        "schema",
        "table",
        "column",
        "procedure",
        "function",
        "index"
      ]
    },
    "pattern": {
      "type": "string"
    },
    "schema": {
      "type": "string"
    },
    "detail_level": {
      "type": "string",
      "enum": [
        "names",
        "summary",
        "full"
      ]
    },
    "limit": {
      "type": "integer"
    }
  },
  "required": [
    "object_type"
  ]
}
```

</details>

<a id="seq_scan_tables"></a>

## exp-seq_scan_tables

Перелічує таблиці з великою кількістю послідовних сканувань.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "minScans": {
      "type": "integer",
      "default": 10
    },
    "limit": {
      "type": "integer",
      "default": 20
    }
  }
}
```

</details>

<a id="server_version"></a>

## exp-server_version

Показує відомості про версію сервера PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="session_graph_query"></a>

## exp-session_graph_query

Виконує запит мовою openCypher до графа `session_graph` в Apache AGE.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "columns": {
      "type": "string"
    }
  },
  "required": [
    "query"
  ]
}
```

</details>

<a id="session_retention_status"></a>

## exp-session_retention_status

Показує кількість записів, які з них підлягають видаленню після закінчення строку зберігання та що перешкоджає очищенню.

Пов’язані об’єкти сховища: [`session_memory.sessions`](../postgres-common-relations/session_memory.md#sessions), [`session_memory.turns`](../postgres-common-relations/session_memory.md#turns), [`session_memory.v_gc_preview`](../postgres-common-relations/session_memory.md#v_gc_preview).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="set_db_info_hostname_password"></a>

## exp-set_db_info_hostname_password

Оновлює конфігурацію підключення до бази даних у визначеному репозиторії.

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
    "hostname": {
      "type": "string"
    },
    "source_path": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2"
      ]
    },
    "aws_profile": {
      "type": "string"
    },
    "cmk_alias": {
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
    "hostname"
  ]
}
```

</details>

<a id="set_dotenv_variable"></a>

## exp-set_dotenv_variable

Оновлює вибрану змінну середовища в зазначеному локальному файлі конфігурації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "value": {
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
    "path",
    "name",
    "value"
  ],
  "additionalProperties": false
}
```

</details>

<a id="set_gui_login_env"></a>

## exp-set_gui_login_env

Задає значення іменованої змінної в середовищі графічного сеансу користувача.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "value": {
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
    "name",
    "value"
  ],
  "additionalProperties": false
}
```

</details>

<a id="show_settings"></a>

## exp-show_settings

Фільтрує записи `pg_settings` за назвою або шаблоном.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "pattern": {
      "type": "string"
    },
    "setting": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 100
    }
  }
}
```

</details>

<a id="similarity_search"></a>

## exp-similarity_search

Повертає кандидатів у порядку векторної схожості.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query_text": {
      "type": "string"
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
    "top_n": {
      "type": "integer"
    },
    "candidate_limit": {
      "type": "integer"
    },
    "max_context_chars": {
      "type": "integer"
    },
    "source": {
      "type": "string"
    },
    "metadata": {
      "type": "object"
    },
    "table_name": {
      "type": "string",
      "enum": [
        "chunks"
      ]
    }
  },
  "required": [
    "query_text"
  ]
}
```

</details>

<a id="slack_bot_send_message"></a>

## exp-slack_bot_send_message

Надсилає повідомлення в Slack і відразу повертає керування. На відміну від `exp-slack_request_and_wait`, не чекає відповіді.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string"
    },
    "channel": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "verify_token": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "text"
  ]
}
```

</details>

<a id="slack_cli_login"></a>

## exp-slack_cli_login

Керує входом у Slack через командний рядок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "auth_list",
        "start_ticket",
        "complete",
        "private-choice-4"
      ],
      "default": "auth_list"
    },
    "workspace_hint": {
      "type": "string"
    },
    "workspace_name_contains": {
      "type": "string"
    },
    "ticket": {
      "type": "string"
    },
    "challenge": {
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

<a id="slack_desktop_post"></a>

## exp-slack_desktop_post

Надсилає повідомлення від імені поточного користувача через настільний застосунок Slack у фоновому режимі, без мовної моделі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string"
    },
    "channel": {
      "type": "string"
    },
    "team": {
      "type": "string"
    },
    "expect_name": {
      "type": "string"
    },
    "replace_draft": {
      "type": "boolean",
      "default": false
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "inspect": {
      "type": "boolean",
      "default": false
    },
    "relaunch_slack": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "text",
    "channel"
  ]
}
```

</details>

<a id="slack_family_auth_check"></a>

## exp-slack_family_auth_check

Перевіряє, від чийого імені відбуватиметься читання чи надсилання повідомлень.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="slack_family_post"></a>

## exp-slack_family_post

Публікує повідомлення у вибраній розмові.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "channel": {
      "type": "string"
    },
    "text": {
      "type": "string"
    },
    "identity": {
      "type": "string",
      "enum": [
        "user",
        "bot"
      ],
      "default": "user"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "channel",
    "text"
  ]
}
```

</details>

<a id="slack_family_read"></a>

## exp-slack_family_read

Читає повідомлення з вибраної розмови.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "channel": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 5
    },
    "identity": {
      "type": "string",
      "enum": [
        "auto",
        "user",
        "bot"
      ],
      "default": "auto"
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

<a id="slack_request_and_wait"></a>

## exp-slack_request_and_wait

Надсилає повідомлення й чекає відповіді. Якщо час очікування сплив, це не означає, що повідомлення не надіслано.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string"
    },
    "channel": {
      "type": "string"
    },
    "timeout_seconds": {
      "type": "number",
      "default": 7200
    },
    "poll_interval_seconds": {
      "type": "number",
      "default": 5
    },
    "kind": {
      "type": "string",
      "enum": [
        "implement",
        "approval"
      ],
      "default": "implement"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="sonar_pr_diagnostics"></a>

## exp-sonar_pr_diagnostics

Отримує результати діагностики для проєкту та запиту на злиття.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "project_key": {
      "type": "string"
    },
    "pull_request": {
      "type": "integer",
      "minimum": 1
    }
  },
  "required": [
    "project_key",
    "pull_request"
  ],
  "additionalProperties": false
}
```

</details>

<a id="ssm_run_shell_on_instance"></a>

## exp-ssm_run_shell_on_instance

Виконує `AWS-RunShellScript` на одному екземплярі EC2 в обліковому записі самого проєкту.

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
    "commands": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "wait_timeout_s": {
      "type": "number",
      "default": 90
    },
    "profile": {
      "type": "string"
    }
  },
  "required": [
    "instance_id",
    "commands"
  ],
  "additionalProperties": false
}
```

</details>

<a id="start_gcp_rdr_instances"></a>

## exp-start_gcp_rdr_instances

Запускає придатні для аварійного відновлення екземпляри Cloud SQL. Це змінює доступність і може спричинити витрати.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "instances": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "environment": {
      "type": "string",
      "enum": [
        "production",
        "staging"
      ],
      "default": "production"
    },
    "jenkins_user": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "wait": {
      "type": "boolean",
      "default": true
    },
    "wait_timeout_seconds": {
      "type": "number",
      "default": 7200
    },
    "poll_interval_seconds": {
      "type": "number",
      "default": 60
    }
  },
  "required": [
    "instances"
  ]
}
```

</details>

<a id="start_jump_db"></a>

## exp-start_jump_db

Ставить у чергу розгортання допоміжного пода для роботи з базами у вибраних регіонах і за потреби чекає завершення завдання.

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
    "environment": {
      "type": "string",
      "enum": [
        "Production",
        "Staging",
        "private-choice-3"
      ]
    },
    "action": {
      "type": "string",
      "enum": [
        "dryrun",
        "deploy",
        "replace"
      ],
      "default": "deploy"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "wait": {
      "type": "boolean",
      "default": true
    },
    "wait_timeout_seconds": {
      "type": "number",
      "default": 900
    },
    "poll_interval_seconds": {
      "type": "number",
      "default": 10
    },
    "jenkins_user": {
      "type": "string"
    }
  },
  "required": [
    "regions",
    "environment"
  ]
}
```

</details>

<a id="start_session"></a>

## exp-start_session

Створює запис сеансу, що об’єднує його подальші кроки, дії та збої.

Пов’язані об’єкти сховища: [`session_memory.sessions`](../postgres-common-relations/session_memory.md#sessions).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "session_id": {
      "type": "string"
    },
    "agent": {
      "type": "string"
    },
    "cwd": {
      "type": "string"
    },
    "git_branch": {
      "type": "string"
    },
    "retention_days": {
      "type": "integer"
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

<a id="statement_scan_audit"></a>

## exp-statement_scan_audit

За вибіркою з `pg_stat_statements` виявляє послідовні сканування у планах запитів. Використовує `PREPARE` та `EXPLAIN`, але не виконує самих запитів. Параметри підбирає за `pg_stats`; враховує умови часткових індексів і вартість типового плану. Це оцінка, а не спостереження за виконанням у робочому середовищі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "kinds": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "read",
          "write"
        ]
      }
    },
    "limit": {
      "type": "integer",
      "default": 200
    },
    "min_calls": {
      "type": "integer",
      "default": 0
    },
    "queryids": {
      "type": "array",
      "items": {
        "type": "integer"
      }
    },
    "large_table_bytes": {
      "type": "integer",
      "default": 104857600
    },
    "range_days": {
      "type": "number"
    }
  }
}
```

</details>

<a id="stock_history"></a>

## exp-stock_history

Отримує історію цін одного фінансового інструмента за вибраний період.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "symbol": {
      "type": "string"
    },
    "range": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4",
        "ytd",
        "private-choice-6",
        "private-choice-7",
        "private-choice-8",
        "max"
      ]
    },
    "include_daily": {
      "type": "boolean",
      "default": false
    },
    "crypto": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "symbol"
  ]
}
```

</details>

<a id="stock_quote"></a>

## exp-stock_quote

Отримує поточні котирування акцій або криптовалют за вказаними біржовими позначеннями.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "symbols": {
      "anyOf": [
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
    "crypto": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "symbols"
  ]
}
```

</details>

<a id="stock_search"></a>

## exp-stock_search

Шукає біржові позначення за назвою компанії в Yahoo Finance.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    }
  },
  "required": [
    "query"
  ]
}
```

</details>

<a id="storage_plus_30"></a>

## exp-storage_plus_30

Множить наявний розмір на 1,3 й округлює до найближчого десятка. Якщо значення рівновіддалене від двох десятків, вибирає більший.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "existing_gb": {
      "type": "number"
    }
  },
  "required": [
    "existing_gb"
  ],
  "additionalProperties": false
}
```

</details>

<a id="summarize_table"></a>

## exp-summarize_table

Показує стовпці, статистику, індекси та приклади рядків таблиці.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "name": {
      "type": "string"
    }
  },
  "required": [
    "name"
  ]
}
```

</details>

<a id="super_mcp_package"></a>

## exp-super_mcp_package

Показує відомості про вибраний пакет або керує ним у налаштованому маршрутизаторі MCP.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "disable",
        "enable",
        "remove"
      ],
      "default": "status"
    },
    "package": {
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

<a id="sync_agent_model_catalogs"></a>

## exp-sync_agent_model_catalogs

Оновлює локальні каталоги моделей Codex, шлюзу Claude й типового профілю Hermes.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="sync_bot_config"></a>

## exp-sync_bot_config

Синхронізує конфігурацію вибраних профілів ботів. Спільні налаштування й обробники подій можна синхронізувати окремо.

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
    "sync_global": {
      "type": "boolean",
      "default": true
    },
    "profiles": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "min_score": {
      "type": "number",
      "default": 6.0
    },
    "reconsider": {
      "type": "boolean",
      "default": false
    },
    "approve_hooks": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="sync_global_config"></a>

## exp-sync_global_config

Порівнює або синхронізує вибрані спільні складові конфігурації між клієнтами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "parts": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "rules",
          "skills",
          "hooks",
          "agents"
        ]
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
    "prune": {
      "type": "boolean",
      "default": false
    },
    "replace_dir": {
      "type": "boolean",
      "default": false
    },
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

<a id="sync_global_skill"></a>

## exp-sync_global_skill

Поширює вихідну версію вказаної навички на налаштовані клієнти.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "replace_dir": {
      "type": "boolean",
      "default": false
    },
    "create_home": {
      "type": "boolean",
      "default": false
    },
    "skip_store": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "name"
  ]
}
```

</details>

<a id="sync_profile_skills"></a>

## exp-sync_profile_skills

Замінює окремі копії навичок у профілях Hermes символічними посиланнями на спільні оригінали.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "profiles": {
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
    },
    "backup_dir": {
      "type": "string"
    },
    "summary_only": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="sync_tool_docs"></a>

## exp-sync_tool_docs

Звіряє документацію інструментів із реєстром. Перевірка лише читає дані, а синхронізація та очищення можуть змінювати або видаляти записи.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "audit",
        "sync",
        "prune"
      ],
      "default": "audit"
    },
    "only": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "limit": {
      "type": "integer",
      "default": 25
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="system_health"></a>

## exp-system_health

Узагальнює показники стану бази даних.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>
