# Сервер `postgres-common`: D

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="database_size"></a>

## exp-database_size

Повертає розмір бази даних за допомогою `pg_database_size`.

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

<a id="db_entry_schema"></a>

## exp-db_entry_schema

Описує допустимі поля записів конфігурації баз даних.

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
    }
  }
}
```

</details>

<a id="debug_database"></a>

## exp-debug_database

Збирає діагностичні відомості про базу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "issue": {
      "type": "string",
      "enum": [
        "connection",
        "performance",
        "locks",
        "replication"
      ],
      "default": "performance"
    }
  }
}
```

</details>

<a id="dedup_data"></a>

## exp-dedup_data

Знаходить однакові або майже однакові документи та фрагменти. Видалення дублікатів потребує явного вибору й підтвердження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "scope": {
      "type": "string",
      "enum": [
        "documents",
        "chunks",
        "both"
      ]
    },
    "include_near": {
      "type": "boolean"
    },
    "threshold": {
      "type": "number"
    },
    "dry_run": {
      "type": "boolean"
    },
    "delete_duplicates": {
      "type": "boolean"
    },
    "confirm": {
      "type": "boolean"
    },
    "limit_pairs": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="delete_document"></a>

## exp-delete_document

Видаляє документ із `rag_hybrid` за UUID або точним значенням джерела. Пов’язані фрагменти видаляються каскадно.

Пов’язані об’єкти сховища: [`public.documents`](../postgres-common-relations/public.md#documents).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "document_id": {
      "type": "string"
    },
    "id": {
      "type": "string"
    },
    "source": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="delete_merged_pr_branch"></a>

## exp-delete_merged_pr_branch

Видаляє вихідну гілку вже злитого запиту після перевірки її ідентичності та розходження з цільовою гілкою.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "pr_number": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "allow_divergent": {
      "type": "boolean",
      "default": false
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "authors": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "required": [
    "repo",
    "pr_number"
  ]
}
```

</details>

<a id="dependency_graph"></a>

## exp-dependency_graph

Будує граф залежностей зовнішніх ключів із циклами, кількістю рядків і позначенням каскадних дій.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "includeRowCounts": {
      "type": "boolean",
      "default": true
    },
    "excludeExtensionSchemas": {
      "type": "boolean",
      "default": true
    },
    "compact": {
      "type": "boolean",
      "default": false
    },
    "limit": {
      "type": "integer",
      "default": 100
    }
  }
}
```

</details>

<a id="deploy_env0_environment_revision"></a>

## exp-deploy_env0_environment_revision

Розгортає одну явно задану гілку або ревізію Git в одному середовищі env0 після схвалення. Гілка `master` не підставляється автоматично.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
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
    "plan_deployment_id": {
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
    "compare_live": {
      "type": "boolean",
      "default": true
    },
    "plan_timeout_s": {
      "type": "number",
      "default": 7200,
      "minimum": 60,
      "maximum": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 15,
      "minimum": 0.01,
      "maximum": 60
    },
    "allow_first_plan": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "environment_id",
    "revision",
    "expected_destroy_addresses"
  ],
  "additionalProperties": false
}
```

</details>

<a id="describe_elasticache_endpoints"></a>

## exp-describe_elasticache_endpoints

Визначає метадані кінцевих точок для вказаних груп ElastiCache.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "groups": {
      "type": "array",
      "minItems": 1,
      "maxItems": 5,
      "items": {
        "type": "object",
        "properties": {
          "replication_group_id": {
            "type": "string"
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
          }
        },
        "required": [
          "replication_group_id",
          "region",
          "project_name"
        ],
        "additionalProperties": false
      }
    }
  },
  "required": [
    "groups"
  ],
  "additionalProperties": false
}
```

</details>

<a id="describe_env0_db_drift"></a>

## exp-describe_env0_db_drift

Для кожного середовища env0 читає журнал плану OpenTofu з останньої успішної перевірки `driftDetection`. Повертає ресурси зі змінами, назви атрибутів, попередні й нові значення. Змін не вносить.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment_id": {
      "type": "string"
    },
    "environment_ids": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "only_changed": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="describe_env0_deployment_failure"></a>

## exp-describe_env0_deployment_failure

Пояснює причину невдалого розгортання env0 без внесення змін.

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
    }
  }
}
```

</details>

<a id="describe_env0_environment_variables"></a>

## exp-describe_env0_environment_variables

Читає назву, значення, область дії та тип змінних середовища env0.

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
    "organization_id": {
      "type": "string"
    },
    "name_contains": {
      "type": "string"
    }
  }
}
```

</details>

<a id="describe_rds_instances"></a>

## exp-describe_rds_instances

Читає метадані провайдера для вибраних ідентифікаторів екземплярів RDS у регіоні.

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
    "project_name",
    "region",
    "db_instance_identifiers"
  ],
  "additionalProperties": false
}
```

</details>

## exp-designated_db_readonly_query

Виконує обмежений SQL-запит лише для читання на фіксованому сервері PostgreSQL. Не приймає облікових даних підключення або іншої віддаленої цілі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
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
    "include_error_text": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="detect_bloat_risk"></a>

## exp-detect_bloat_risk

Оцінює ризик розростання таблиць за кількома показниками.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "min_rows": {
      "type": "integer",
      "default": 1000
    }
  }
}
```

</details>

<a id="detect_connection_spike"></a>

## exp-detect_connection_spike

Виявляє аномальну концентрацію з’єднань за користувачем, застосунком і станом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "warningPercent": {
      "type": "number",
      "default": 70
    }
  }
}
```

</details>

<a id="detect_n_plus_one"></a>

## exp-detect_n_plus_one

Евристично виявляє шаблон запитів N+1 за даними `pg_stat_statements`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_calls": {
      "type": "integer"
    },
    "limit": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="detect_query_anomalies"></a>

## exp-detect_query_anomalies

Знаходить запити з нетиповим часом виконання за даними `pg_stat_statements`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "threshold": {
      "type": "number",
      "default": 2.0
    },
    "min_calls": {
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

<a id="diagnose_database_performance"></a>

## exp-diagnose_database_performance

Формує зведений звіт про продуктивність з окремою оцінкою для кожного розділу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "topN": {
      "type": "integer",
      "default": 5
    }
  }
}
```

</details>

## exp-diff_designated_db_catalog

Порівнює об’єкти каталогів налаштованої вихідної та цільової баз, обмежуючи довжину списків назв.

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
    "connect": {
      "type": "boolean",
      "default": true
    },
    "max_names": {
      "type": "integer",
      "default": 50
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

<a id="direct_squash_merge_pr"></a>

## exp-direct_squash_merge_pr

Виконує привілейовану операцію злиття зі згортанням комітів, яка змінює стан запиту та гілки GitHub. Це не перегляд і не рецензія.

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
    "confirm": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "repo",
    "pull_number",
    "confirm"
  ],
  "additionalProperties": false
}
```

</details>

<a id="disconnect_hermes_default_mcp"></a>

## exp-disconnect_hermes_default_mcp

Вилучає типове підключення MCP із вибраної конфігурації асистента.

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
    "home": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>
