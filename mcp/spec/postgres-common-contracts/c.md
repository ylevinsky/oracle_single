# Сервер `postgres-common`: C

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="cache_answer"></a>

## exp-cache_answer

Зберігає перевірене запитання та відповідь. Для заміни потрібен точний збіг нормалізованого запитання в межах орендаря, а не семантична подібність.

Пов’язані об’єкти сховища: [`public.qa_cache`](../postgres-common-relations/public.md#qa_cache).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "question": {
      "type": "string"
    },
    "answer": {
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
    "replace": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "question",
    "answer"
  ]
}
```

</details>

<a id="cache_hit_ratio"></a>

## exp-cache_hit_ratio

Обчислює частку влучань у буферний кеш за `pg_statio_user_tables`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="cancel_query"></a>

## exp-cancel_query

Скасовує запит серверного процесу за його PID.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "pid": {
      "type": "integer"
    }
  },
  "required": [
    "pid"
  ]
}
```

</details>

<a id="capacity_planning"></a>

## exp-capacity_planning

Аналізує темпи зростання бази та прогнозує потребу в місткості.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "projection_days": {
      "type": "integer",
      "default": 30
    }
  }
}
```

</details>

<a id="capture_aws_rds_primary_flags"></a>

## exp-capture_aws_rds_primary_flags

Зчитує `max_worker_processes`, `max_wal_senders` і `max_replication_slots` із груп параметрів основних серверів AWS RDS у комерційних регіонах, заданих у виробничих конфігураціях Terraform.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo_path": {
      "type": "string"
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "profile": {
      "type": "string"
    }
  }
}
```

</details>

<a id="capture_azure_flexible_primary_flags"></a>

## exp-capture_azure_flexible_primary_flags

Зчитує `max_worker_processes`, `max_wal_senders` і `max_replication_slots` з основних серверів Azure PostgreSQL Flexible у комерційних регіонах, заданих у виробничих конфігураціях Terraform.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo_path": {
      "type": "string"
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "subscription_by_region": {
      "type": "object",
      "additionalProperties": {
        "type": "string"
      }
    }
  },
  "required": [
    "subscription_by_region"
  ]
}
```

</details>

<a id="cascade_simulator"></a>

## exp-cascade_simulator

Моделює наслідки каскадних операцій у базі без застосування змін.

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
    "operation": {
      "type": "string",
      "enum": [
        "DELETE",
        "DROP",
        "TRUNCATE"
      ],
      "default": "DELETE"
    }
  },
  "required": [
    "table"
  ]
}
```

</details>

<a id="check_aws_cost"></a>

## exp-check_aws_cost

Отримує дані про витрати AWS для вибраних ресурсів у межах наданих прав.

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
        "private-choice-4",
        "all"
      ]
    },
    "profile": {
      "type": "string"
    },
    "granularity": {
      "type": "string",
      "enum": [
        "DAILY",
        "MONTHLY",
        "HOURLY"
      ]
    },
    "metric": {
      "type": "string"
    },
    "start": {
      "type": "string"
    },
    "end": {
      "type": "string"
    }
  }
}
```

</details>

<a id="check_confluent_token"></a>

## exp-check_confluent_token

Перевіряє автентифікацію, читаючи визначену сторінку Confluence.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "token_file": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="check_db_info_registration"></a>

## exp-check_db_info_registration

Звіряє створені ресурси баз даних із реєстром підключень сервісу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "infrastructure_path": {
      "type": "string"
    },
    "service_configuration_path": {
      "type": "string"
    },
    "git_ref": {
      "type": "string"
    }
  },
  "required": [
    "infrastructure_path",
    "service_configuration_path"
  ],
  "additionalProperties": false
}
```

</details>

<a id="check_env0_deployment_gates"></a>

## exp-check_env0_deployment_gates

Перевіряє план розгортання й повідомляє, чи виконано всі обов’язкові умови.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "deployment_id": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "project_id": {
      "type": "string"
    },
    "compare_live": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="check_env0_environment_gates_and_apply"></a>

## exp-check_env0_environment_gates_and_apply

Перевіряє умови розгортання для середовища. Застосування плану потребує окремого підтвердження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "deployment_id": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "project_id": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "plan_timeout_s": {
      "type": "number",
      "default": 7200,
      "minimum": 0,
      "maximum": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 5,
      "minimum": 0.01,
      "maximum": 60
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "acknowledge_gate_failures": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="check_gcp_connection_headroom"></a>

## exp-check_gcp_connection_headroom

Порівнює пікову кількість з’єднань із налаштованим лімітом екземплярів Cloud SQL, не змінюючи їх.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "projects": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "days": {
      "type": "integer",
      "default": 14
    },
    "threshold": {
      "type": "number",
      "default": 0.5
    }
  }
}
```

</details>

<a id="check_instance_consistency"></a>

## exp-check_instance_consistency

Виявляє розбіжності в конфігурації екземплярів баз даних.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "clouds": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "aws",
          "azure",
          "gcp"
        ]
      }
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "extra_exclude_fields": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "only_flag_inconsistent": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="check_iops_feasibility"></a>

## exp-check_iops_feasibility

Перевіряє, чи можна збільшити IOPS сховища PostgreSQL без зупинки, та оцінює вартість для AWS RDS, Azure Flexible або GCP Cloud SQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "instance_name": {
      "type": "string"
    },
    "cloud": {
      "type": "string",
      "enum": [
        "aws",
        "azure",
        "gcp"
      ]
    },
    "region": {
      "type": "string"
    },
    "subscription": {
      "type": "string"
    },
    "resource_group": {
      "type": "string"
    },
    "project": {
      "type": "string"
    }
  },
  "required": [
    "instance_name",
    "cloud"
  ],
  "additionalProperties": false
}
```

</details>

<a id="check_kms_key_usage"></a>

## exp-check_kms_key_usage

Знаходить ресурси й ролі, пов’язані з вибраним регіональним ключем шифрування.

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
    "key": {
      "type": "string"
    },
    "include_ebs": {
      "type": "boolean",
      "default": false
    },
    "role_names": {
      "type": "array",
      "maxItems": 10,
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
    "project_name",
    "region",
    "key"
  ],
  "additionalProperties": false
}
```

</details>

<a id="check_metric_exists"></a>

## exp-check_metric_exists

Перевіряє, чи є в Coralogix дані для заданої метрики Prometheus.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "metric": {
      "type": "string"
    },
    "accounts": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "prod",
          "private-choice-2",
          "private-choice-3",
          "private-choice-4"
        ]
      }
    },
    "lookback": {
      "type": "string"
    }
  },
  "required": [
    "metric"
  ],
  "additionalProperties": false
}
```

</details>

<a id="check_pg_dumpall_url_file"></a>

## exp-check_pg_dumpall_url_file

Перевіряє захищений файл параметрів підключення для логічного резервного копіювання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "fix_permissions": {
      "type": "boolean"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="check_pr_subregion_influence_and_apply"></a>

## exp-check_pr_subregion_influence_and_apply

Визначає, яких субрегіонів стосується запит на злиття, і перевіряє умови перед запитаним розгортанням.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "pr": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "plan_timeout_s": {
      "type": "number",
      "default": 7200,
      "minimum": 0,
      "maximum": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 5,
      "minimum": 0.01,
      "maximum": 60
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "approve_subregions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "acknowledge_gate_failures": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "skip_describe": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "pr"
  ]
}
```

</details>

<a id="check_rds_dr_replica_overrides"></a>

## exp-check_rds_dr_replica_overrides

Порівнює параметри реплік аварійного відновлення в конфігураціях інфраструктури.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "infrastructure_path": {
      "type": "string"
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "keys": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "git_ref": {
      "type": "string"
    },
    "include_existing": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="check_rds_drift"></a>

## exp-check_rds_drift

Звіряє конфігурацію інфраструктури з фактичними значеннями RDS і може підготувати виправлення конфігурації.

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
    "profile": {
      "type": "string"
    },
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "parameters": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_converging": {
      "type": "boolean"
    },
    "check_state": {
      "type": "boolean"
    },
    "fix": {
      "type": "boolean"
    },
    "dry_run": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    },
    "approve_downgrades": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="check_replica_lag"></a>

## exp-check_replica_lag

Перевіряє затримку реплікації PostgreSQL як з основного сервера, так і з репліки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "warn_seconds": {
      "type": "number"
    },
    "crit_seconds": {
      "type": "number"
    },
    "warn_bytes": {
      "type": "integer"
    },
    "crit_bytes": {
      "type": "integer"
    },
    "include_slots": {
      "type": "boolean"
    },
    "include_logical": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="claude_plugin_install"></a>

## exp-claude_plugin_install

Перевіряє налаштований модуль клієнта або виконує вибрану дію зі встановлення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "install"
      ],
      "default": "status"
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

<a id="cleanup_e2e_aws_staging_servers"></a>

## exp-cleanup_e2e_aws_staging_servers

Перевіряє вибраний основний сервер і репліку в передвиробничому середовищі перед формуванням плану очищення з обов’язковими перевірками.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "customer_name": {
      "type": "string"
    },
    "primary": {
      "type": "string"
    },
    "replica": {
      "type": "string"
    },
    "primary_region": {
      "type": "string"
    },
    "replica_region": {
      "type": "string"
    },
    "environment_id": {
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
      "default": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 15
    }
  },
  "required": [
    "customer_name",
    "primary",
    "replica",
    "primary_region",
    "replica_region",
    "environment_id"
  ],
  "additionalProperties": false
}
```

</details>

<a id="cleanup_e2e_azure_staging_servers"></a>

## exp-cleanup_e2e_azure_staging_servers

Шукає перешкоди для видалення основного сервера Azure та його репліки в передвиробничому середовищі. Сам обробник видалення не виконує.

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

<a id="comment_jira_issue"></a>

## exp-comment_jira_issue

Додає коментар до завдання Jira.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "issue_key": {
      "type": "string"
    },
    "body": {
      "type": "string"
    },
    "jira_email": {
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
    "issue_key",
    "body"
  ]
}
```

</details>

## exp-config_service_copy_param_to_yaml

Копіює вибраний параметр конфігурації у YAML.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "region": {
      "type": "string"
    },
    "param": {
      "type": "string"
    },
    "path": {
      "type": "string"
    },
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production",
        "development"
      ]
    }
  },
  "required": [
    "region",
    "param",
    "path"
  ]
}
```

</details>

## exp-config_service_region_details

Читає конфігурацію регіону з необов’язковими фільтрами за параметрами й текстом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "region": {
      "type": "string"
    },
    "param": {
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
    "contains": {
      "type": "string"
    }
  },
  "required": [
    "region"
  ]
}
```

</details>

## exp-config_service_region_param_compare

Порівнює вибрані параметри конфігурації в різних регіонах одного середовища.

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
    "params": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production",
        "development"
      ]
    }
  },
  "required": [
    "regions"
  ]
}
```

</details>

## exp-config_service_secret_match

Перевіряє відповідність захищеного параметра еталонному значенню, не розкриваючи самого значення.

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
    "params": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production",
        "development"
      ]
    },
    "profile": {
      "type": "string"
    },
    "local_yaml": {
      "type": "string"
    },
    "local_label": {
      "type": "string"
    }
  },
  "required": [
    "regions",
    "params"
  ]
}
```

</details>

<a id="configure_hermes_bots"></a>

## exp-configure_hermes_bots

Налаштовує вибрані профілі ботів за заданим шаблоном.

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
    "clone_from": {
      "type": "string",
      "default": "default"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="confluence_read_page"></a>

## exp-confluence_read_page

Читає сторінку за ідентифікатором. За запитом повертає обмежений обсяг тексту й метадані дочірніх сторінок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "page_id": {
      "type": "string"
    },
    "include_body": {
      "type": "boolean",
      "default": true
    },
    "include_children": {
      "type": "boolean",
      "default": true
    },
    "max_chars": {
      "type": "integer",
      "default": 20000,
      "minimum": 1,
      "maximum": 100000
    },
    "token_file": {
      "type": "string"
    }
  },
  "required": [
    "page_id"
  ],
  "additionalProperties": false
}
```

</details>

<a id="connect_hermes_expert_mcp"></a>

## exp-connect_hermes_expert_mcp

Підключає кожен активний профіль Hermes до окремого спеціалізованого сервера MCP.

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
    "config_path": {
      "type": "string"
    },
    "home": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="connection_pool_optimize"></a>

## exp-connection_pool_optimize

Оцінює роботу пулу з’єднань за станами сесій і розподілом за застосунками; рекомендації залежать від поточного навантаження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="connection_stats"></a>

## exp-connection_stats

Повертає розподіл з’єднань за базами даних і станами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "database": {
      "type": "string"
    }
  }
}
```

</details>

<a id="constraint_analysis"></a>

## exp-constraint_analysis

Знаходить таблиці без первинного ключа та зовнішні ключі без відповідного індексу.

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
    "checks": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "missing_pk",
          "unindexed_fk",
          "missing_not_null"
        ]
      }
    }
  }
}
```

</details>

## exp-copy_designated_db_constraints

Копіює обмеження бази на вибрану ціль незалежно від копіювання індексів і даних. `detach=true` повертає ідентифікатор фонового завдання; його стан читається через `copy_designated_db_constraints_status` у тому самому процесі MCP.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dbname": {
      "type": "string"
    },
    "resource": {
      "type": "string"
    },
    "expected_port": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "connect": {
      "type": "boolean",
      "default": true
    },
    "workers": {
      "type": "integer",
      "default": 1
    },
    "detach": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "dbname",
    "resource",
    "expected_port"
  ],
  "additionalProperties": false
}
```

</details>

## exp-copy_designated_db_constraints_status

Повертає стан фонового копіювання обмежень за `job_id`. Стан зберігається в пам’яті процесу MCP і стає недоступним після його перезапуску.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "format": "uuid"
    }
  },
  "required": ["job_id"],
  "additionalProperties": false
}
```

</details>

## exp-copy_designated_db_database

Планує або виконує копіювання бази до вибраного ресурсу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dbname": {
      "type": "string"
    },
    "resource": {
      "type": "string"
    },
    "expected_port": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 3600
    },
    "connect": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "dbname",
    "resource",
    "expected_port"
  ],
  "additionalProperties": false
}
```

</details>

## exp-copy_designated_db_indexes

Відтворює індекси в цільовій базі з обмеженою кількістю паралельних виконавців.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dbname": {
      "type": "string"
    },
    "resource": {
      "type": "string"
    },
    "expected_port": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "connect": {
      "type": "boolean",
      "default": true
    },
    "workers": {
      "type": "integer",
      "default": 1
    }
  },
  "required": [
    "dbname",
    "resource",
    "expected_port"
  ],
  "additionalProperties": false
}
```

</details>

## exp-copy_designated_db_roles

Планує або виконує копіювання ролей PostgreSQL між налаштованими системами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dbname": {
      "type": "string"
    },
    "resource": {
      "type": "string"
    },
    "expected_port": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "connect": {
      "type": "boolean",
      "default": true
    },
    "workers": {
      "type": "integer",
      "default": 1
    }
  },
  "required": [
    "dbname",
    "resource",
    "expected_port"
  ],
  "additionalProperties": false
}
```

</details>

## exp-copy_designated_db_table_data

Копіює рядки з явно вказаного переліку таблиць вибраної схеми.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dbname": {
      "type": "string"
    },
    "schema": {
      "type": "string",
      "default": "public"
    },
    "tables": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "resource": {
      "type": "string"
    },
    "expected_port": {
      "type": "integer"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 600
    },
    "connect": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "dbname",
    "tables",
    "resource"
  ],
  "additionalProperties": false
}
```

</details>

<a id="create_aws_support_case"></a>

## exp-create_aws_support_case

Створює звернення до підтримки AWS із зазначенням сервісу, категорії, серйозності, теми й тексту.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "subject": {
      "type": "string"
    },
    "communication_body": {
      "type": "string"
    },
    "body": {
      "type": "string"
    },
    "service_code": {
      "type": "string"
    },
    "category_code": {
      "type": "string"
    },
    "severity_code": {
      "type": "string",
      "enum": [
        "critical",
        "high",
        "low",
        "normal",
        "urgent"
      ],
      "default": "low"
    },
    "issue_type": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "technical"
      ],
      "default": "technical"
    },
    "language": {
      "type": "string",
      "enum": [
        "en",
        "ja",
        "ko",
        "zh"
      ],
      "default": "en"
    },
    "cc_email_addresses": {
      "type": "array",
      "items": {
        "type": "string"
      }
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
    "subject",
    "communication_body",
    "service_code",
    "category_code"
  ]
}
```

</details>

<a id="create_azure_support_ticket"></a>

## exp-create_azure_support_ticket

Створює звернення до підтримки Azure для певної передплати із зазначенням категорії та контактної особи.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "title": {
      "type": "string"
    },
    "description": {
      "type": "string"
    },
    "problem_classification": {
      "type": "string"
    },
    "severity": {
      "type": "string",
      "enum": [
        "critical",
        "highestcriticalimpact",
        "minimal",
        "moderate"
      ],
      "default": "minimal"
    },
    "issue_type": {
      "type": "string",
      "enum": [
        "billing",
        "quota",
        "subscription",
        "technical"
      ],
      "default": "technical"
    },
    "subscription_id": {
      "type": "string"
    },
    "ticket_name": {
      "type": "string"
    },
    "technical_resource": {
      "type": "string"
    },
    "start_time": {
      "type": "string"
    },
    "jira_issue_key": {
      "type": "string"
    },
    "advanced_diagnostic_consent": {
      "type": "string",
      "enum": [
        "Yes",
        "No"
      ],
      "default": "Yes"
    },
    "quota_change_subtype": {
      "type": "string"
    },
    "quota_change_requests": {},
    "contact_first_name": {
      "type": "string"
    },
    "contact_last_name": {
      "type": "string"
    },
    "contact_email": {
      "type": "string"
    },
    "contact_method": {
      "type": "string",
      "enum": [
        "email",
        "phone"
      ],
      "default": "email"
    },
    "contact_country": {
      "type": "string"
    },
    "contact_language": {
      "type": "string"
    },
    "contact_timezone": {
      "type": "string"
    },
    "contact_additional_emails": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "contact_phone_number": {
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
    "title",
    "description",
    "problem_classification"
  ]
}
```

</details>

<a id="create_gcp_support_case"></a>

## exp-create_gcp_support_case

Створює звернення до підтримки GCP у вибраному проєкті, указуючи пріоритет і категорію проблеми.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "project_id": {
      "type": "string"
    },
    "display_name": {
      "type": "string"
    },
    "title": {
      "type": "string"
    },
    "description": {
      "type": "string"
    },
    "classification_id": {
      "type": "string"
    },
    "priority": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2",
        "private-choice-3",
        "private-choice-4"
      ]
    },
    "time_zone": {
      "type": "string"
    },
    "subscriber_email_addresses": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_default_subscriber": {
      "type": "boolean",
      "default": false
    },
    "contact_email": {
      "type": "string"
    },
    "test_case": {
      "type": "boolean",
      "default": false
    },
    "quota_request": {
      "type": "boolean"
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
    "project_id",
    "display_name",
    "description",
    "classification_id"
  ]
}
```

</details>

<a id="create_pull_request"></a>

## exp-create_pull_request

Створює запит на злиття для вказаних гілок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "head": {
      "type": "string"
    },
    "base": {
      "type": "string"
    },
    "title": {
      "type": "string"
    },
    "body": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "repo",
    "head",
    "title",
    "confirm"
  ]
}
```

</details>

<a id="create_temp_links"></a>

## exp-create_temp_links

Створює іменовані символічні посилання у вибраному каталозі. Заміну наявних посилань задають явно.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "links": {
      "type": "array",
      "minItems": 1,
      "maxItems": 50,
      "items": {
        "type": "object",
        "properties": {
          "name": {
            "type": "string"
          },
          "target": {
            "type": "string"
          }
        },
        "required": [
          "name",
          "target"
        ],
        "additionalProperties": false
      }
    },
    "base": {
      "type": "string",
      "enum": [
        "local_bin",
        "temp"
      ],
      "default": "temp"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "replace": {
      "type": "boolean",
      "default": false
    },
    "allow_local_bin_create": {
      "type": "boolean",
      "default": false
    },
    "name": {
      "type": "string"
    },
    "target": {
      "type": "string"
    }
  },
  "required": [],
  "additionalProperties": false
}
```

</details>

<a id="current_local_date"></a>

## exp-current_local_date

Повертає дату за локальним годинником: дату у форматі ISO, день тижня, місцеві дату й час, часовий пояс IANA та зміщення від UTC.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

<a id="cursor_agent_cli"></a>

## exp-cursor_agent_cli

Перевіряє CLI агента або шукає у файлах його дистрибутива, обмежуючи обсяг результату.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "help",
        "version",
        "models",
        "about",
        "search_bundle"
      ],
      "default": "help"
    },
    "pattern": {
      "type": "string"
    },
    "bundle_file": {
      "type": "string"
    },
    "context_chars": {
      "type": "integer",
      "default": 200,
      "minimum": 0,
      "maximum": 4000
    },
    "max_matches": {
      "type": "integer",
      "default": 30,
      "minimum": 1,
      "maximum": 100
    },
    "ignore_case": {
      "type": "boolean",
      "default": true
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 60,
      "minimum": 1,
      "maximum": 120
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="cursor_plugin_toggle"></a>

## exp-cursor_plugin_toggle

Вмикає або вимикає модуль на вказаному рівні конфігурації.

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
        "enable"
      ],
      "default": "status"
    },
    "plugin": {
      "type": "string"
    },
    "scope": {
      "type": "string",
      "enum": [
        "global",
        "workspace",
        "all"
      ],
      "default": "global"
    },
    "team_id": {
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
