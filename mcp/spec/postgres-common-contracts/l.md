# Сервер `postgres-common`: L

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="link_azure_support_case_to_jira"></a>

## exp-link_azure_support_case_to_jira

Додає ідентифікатор звернення Azure `supportTicketId` до завдання Jira як коментар.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "jira_issue_key": {
      "type": "string"
    },
    "support_ticket_id": {
      "type": "string"
    },
    "title": {
      "type": "string"
    },
    "subscription": {
      "type": "string"
    },
    "ticket_name": {
      "type": "string"
    },
    "resource": {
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
    "jira_issue_key",
    "support_ticket_id"
  ]
}
```

</details>

<a id="list_active_queries"></a>

## exp-list_active_queries

Показує запити PostgreSQL, що виконуються зараз, а не історію завершених запитів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_seconds": {
      "type": "number"
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="list_approved_unmerged_or_unapplied_prs"></a>

## exp-list_approved_unmerged_or_unapplied_prs

Знаходить схвалені зміни, які ще не злито або не доведено до етапу розгортання.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "days": {
      "type": "integer",
      "default": 14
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
    }
  }
}
```

</details>

<a id="list_aws_account_regions"></a>

## exp-list_aws_account_regions

Повертає доступність регіонів для вибраного облікового запису AWS.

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
    "regions": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "maxItems": 40
    }
  },
  "required": [
    "project_name"
  ],
  "additionalProperties": false
}
```

</details>

<a id="list_azure_support_tickets"></a>

## exp-list_azure_support_tickets

Перелічує звернення до підтримки Azure із зазначенням авторів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "subscription_id": {
      "type": "string"
    },
    "all_subscriptions": {
      "type": "boolean",
      "default": false
    },
    "contact_email": {
      "type": "string"
    },
    "created_by_me": {
      "type": "boolean",
      "default": false
    },
    "max_tickets": {
      "type": "integer",
      "default": 200
    }
  },
  "required": []
}
```

</details>

<a id="list_blockers"></a>

## exp-list_blockers

Повертає сеанси, які утримують блокування, заблоковані сеанси та їхні SQL-запити.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_wait_seconds": {
      "type": "number"
    },
    "include_granted": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="list_connections"></a>

## exp-list_connections

Перелічує типовий DSN процесу та налаштовані цілі `MCP_REMOTE_TARGETS`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="list_databases"></a>

## exp-list_databases

Перелічує бази сервера, до яких можна підключитися.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "include_system": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="list_db_entries"></a>

## exp-list_db_entries

Перелічує бази з налаштованого реєстру, не відкриваючи кожну базу окремо.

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
    "files": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="list_db_info_entries"></a>

## exp-list_db_info_entries

Фільтрує реєстр підключень за середовищем, регіоном і назвою ресурсу.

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
    }
  }
}
```

</details>

<a id="list_documents"></a>

## exp-list_documents

Перелічує документи `rag_hybrid` із полями `id` (UUID), `tenant_id`, `status`, `source`, `title`, `chunk_count` і `created_at`.

Пов’язані об’єкти сховища: [`public.documents`](../postgres-common-relations/public.md#documents).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "source": {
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
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="list_e2e_staging_instances"></a>

## exp-list_e2e_staging_instances

Знаходить тестові екземпляри передвиробничого середовища у вибраних хмарних ресурсах.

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
    "name_contains": {
      "type": "string"
    },
    "aws_profile": {
      "type": "string"
    },
    "aws_regions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "gcp_projects": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="list_env0_db_drifted"></a>

## exp-list_env0_db_drifted

Перелічує середовища розгортання баз за станом розбіжностей із конфігурацією, враховуючи фільтри включення та виключення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "organization_id": {
      "type": "string"
    },
    "include_disabled": {
      "type": "boolean",
      "default": false
    },
    "include_ok": {
      "type": "boolean",
      "default": false
    },
    "only_last_deploy_success": {
      "type": "boolean",
      "default": false
    },
    "exclude_environments": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_excluded": {
      "type": "boolean",
      "default": false
    },
    "always_include_environments": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="list_env0_db_not_approved"></a>

## exp-list_env0_db_not_approved

Знаходить розгортання баз даних, які ще очікують схвалення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "deployers": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "organization_id": {
      "type": "string"
    },
    "include_excluded": {
      "type": "boolean"
    },
    "exclude_environments": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="list_env0_environment_deployments"></a>

## exp-list_env0_environment_deployments

Перелічує розгортання середовища за статусом, ініціатором і періодом створення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment_id": {
      "type": "string"
    },
    "url": {
      "type": "string"
    },
    "project_id": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 20,
      "minimum": 1,
      "maximum": 100
    },
    "statuses": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "deployer": {
      "type": "string"
    },
    "created_after": {
      "type": "string"
    },
    "created_before": {
      "type": "string"
    }
  }
}
```

</details>

<a id="list_gcp_old_network_arch_instances"></a>

## exp-list_gcp_old_network_arch_instances

Знаходить у вибраних проєктах екземпляри баз зі старішою мережевою архітектурою.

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
    "region": {
      "type": "string"
    }
  }
}
```

</details>

<a id="list_locks"></a>

## exp-list_locks

Перелічує поточні блокування та SQL-запити сеансів, які їх утримують.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "granted_only": {
      "type": "boolean"
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="list_merged_undeployed_prs"></a>

## exp-list_merged_undeployed_prs

Порівнює злиті зміни з розгорнутою ревізією й показує, що ще не розгорнуто.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "days": {
      "type": "integer",
      "default": 14
    },
    "repo": {
      "type": "string"
    },
    "deployed_ref": {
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

<a id="list_objects"></a>

## exp-list_objects

Перелічує об’єкти вибраної схеми за типом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "object_type": {
      "type": "string",
      "enum": [
        "table",
        "view",
        "materialized_view",
        "foreign_table",
        "sequence",
        "extension",
        "schema",
        "all"
      ],
      "default": "table"
    },
    "kind": {
      "type": "string"
    },
    "name_filter": {
      "type": "string"
    },
    "cursor": {
      "type": "string"
    },
    "page_size": {
      "type": "integer",
      "default": 100
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="list_open_authored_prs"></a>

## exp-list_open_authored_prs

Перелічує відкриті запити на злиття налаштованого автора з необов’язковим фільтром за станом рецензування.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "approved_only": {
      "type": "boolean",
      "default": false
    },
    "not_approved_only": {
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
    }
  }
}
```

</details>

<a id="list_open_prs_not_by_me"></a>

## exp-list_open_prs_not_by_me

Перелічує відкриті запити інших авторів із фільтрами за ознакою чернетки, станом рецензування та охопленням баз даних.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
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
    "include_drafts": {
      "type": "boolean",
      "default": true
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
      "default": false
    }
  }
}
```

</details>

## exp-list_organization_ec2_instances

Перелічує екземпляри EC2 у налаштованих межах організації.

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
    "name_contains": {
      "type": "string"
    },
    "instance_states": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "profile": {
      "type": "string"
    },
    "describe_instance_id": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="list_review_threads"></a>

## exp-list_review_threads

Читає обговорення рецензії запиту на злиття. За потреби повертає лише незакриті обговорення.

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
    "include_threads": {
      "type": "boolean",
      "default": true
    },
    "review_author_contains": {
      "type": "string"
    },
    "unresolved_only": {
      "type": "boolean",
      "default": false
    },
    "comment_preview_chars": {
      "type": "integer",
      "minimum": 0,
      "maximum": 2000
    },
    "omit_comments": {
      "type": "boolean",
      "default": false
    },
    "include_reviews": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "repo",
    "pull_number"
  ],
  "additionalProperties": false
}
```

</details>

<a id="list_schemas"></a>

## exp-list_schemas

Перелічує схеми бази, їхніх власників і `schema_type`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "include_system": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="list_sdm_connection_pool_hotspots"></a>

## exp-list_sdm_connection_pool_hotspots

Перевіряє підключені джерела PostgreSQL у StrongDM і перелічує екземпляри, де кількість записів у `pg_stat_activity` сягає щонайменше `min_pct` від `max_connections` (типово 80%).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_pct": {
      "type": "number"
    },
    "env": {
      "type": "string"
    },
    "clouds": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "workers": {
      "type": "integer"
    },
    "write_path": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="list_tables"></a>

## exp-list_tables

Перелічує таблиці заданої схеми.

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

<a id="llm_gateway_models"></a>

## exp-llm_gateway_models

Перелічує моделі налаштованого шлюзу моделей. Наявність у переліку не гарантує права на виклик.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "contains": {
      "type": "string"
    },
    "owned_by": {
      "type": "string"
    },
    "check": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_pricing": {
      "type": "boolean",
      "default": true
    }
  },
  "required": []
}
```

</details>

<a id="llm_gateway_probe_model"></a>

## exp-llm_gateway_probe_model

Надсилає зовнішній пробний запит до вибраної моделі через налаштований шлюз.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "models": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "endpoint": {
      "type": "string",
      "enum": [
        "anthropic",
        "openai",
        "both"
      ],
      "default": "anthropic"
    },
    "max_tokens": {
      "type": "integer",
      "default": 5
    },
    "prompt": {
      "type": "string"
    }
  },
  "required": [
    "models"
  ]
}
```

</details>

<a id="llm_gateway_sync_credentials"></a>

## exp-llm_gateway_sync_credentials

Синхронізує параметри автентифікації налаштованого шлюзу моделей.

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

<a id="llm_gateway_usage"></a>

## exp-llm_gateway_usage

Повертає статистику використання налаштованого шлюзу моделей для вибраної області.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "days": {
      "type": "integer"
    },
    "top_models": {
      "type": "integer",
      "default": 10
    },
    "include_daily": {
      "type": "boolean",
      "default": true
    },
    "include_raw": {
      "type": "boolean",
      "default": false
    }
  },
  "required": []
}
```

</details>

<a id="local_file_copy"></a>

## exp-local_file_copy

Копіює один звичайний файл обмеженого розміру до нового місця призначення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "source": {
      "type": "string"
    },
    "destination": {
      "type": "string"
    },
    "overwrite": {
      "type": "boolean",
      "default": false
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
    "source",
    "destination"
  ]
}
```

</details>

<a id="local_file_create"></a>

## exp-local_file_create

Створює один текстовий файл.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "path": {
      "type": "string"
    },
    "content": {
      "type": "string"
    },
    "overwrite": {
      "type": "boolean",
      "default": false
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
    "content"
  ]
}
```

</details>

<a id="local_file_delete"></a>

## exp-local_file_delete

Видаляє один звичайний файл, але не каталог і не символічне посилання.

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

<a id="local_file_rename"></a>

## exp-local_file_rename

Перейменовує або переміщує один звичайний файл до шляху, якого ще не існує.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "source": {
      "type": "string"
    },
    "destination": {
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
    "source",
    "destination"
  ]
}
```

</details>

<a id="lookup_ip_region"></a>

## exp-lookup_ip_region

Визначає регіон за вказаною IP-адресою.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "ip": {
      "type": "string"
    }
  },
  "required": [
    "ip"
  ]
}
```

</details>

<a id="lookup_qa_cache"></a>

## exp-lookup_qa_cache

Знаходить у кеші семантично близькі запитання в межах вибраного орендаря й статусу.

Пов’язані об’єкти сховища: [`public.qa_cache`](../postgres-common-relations/public.md#qa_cache).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "question": {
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
    "max_distance": {
      "type": "number"
    }
  },
  "required": [
    "question"
  ]
}
```

</details>
