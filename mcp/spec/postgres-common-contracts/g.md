# Сервер `postgres-common`: G

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="generate_embedding"></a>

## exp-generate_embedding

Перетворює текст на вектор. Для пошуку потрібні та сама модель і розмірність, що й для векторів корпусу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string"
    }
  },
  "required": [
    "text"
  ]
}
```

</details>

<a id="generate_schema_diagram"></a>

## exp-generate_schema_diagram

Створює діаграму «сутність — зв’язок» у форматі Mermaid для вибраної схеми.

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

<a id="get_async_io_status"></a>

## exp-get_async_io_status

Показує стан асинхронного введення-виведення, якщо його підтримує поточна версія PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_autovacuum_activity"></a>

## exp-get_autovacuum_activity

Показує роботу автоматичного очищення й дає змогу відрізнити активні операції від таблиць, що очікують на обслуговування.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string"
    },
    "hours_back": {
      "type": "integer",
      "default": 24
    },
    "limit": {
      "type": "integer",
      "default": 50
    }
  }
}
```

</details>

<a id="get_autovacuum_status"></a>

## exp-get_autovacuum_status

Повертає історію автоматичного очищення таблиць та їхні параметри `reloptions`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 50
    }
  }
}
```

</details>

<a id="get_aws_support_case_communications"></a>

## exp-get_aws_support_case_communications

Читає листування за одним зверненням до підтримки AWS, не надсилаючи відповіді.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "case_id": {
      "type": "string"
    },
    "display_id": {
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
    "max_results": {
      "type": "integer",
      "minimum": 10,
      "maximum": 100
    },
    "next_token": {
      "type": "string"
    },
    "after_time": {
      "type": "string"
    },
    "before_time": {
      "type": "string"
    }
  },
  "oneOf": [
    {
      "required": [
        "case_id"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "display_id"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "display_id"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "case_id"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "case_id",
        "display_id"
      ]
    }
  ]
}
```

</details>

<a id="get_azure_support_ticket_communications"></a>

## exp-get_azure_support_ticket_communications

Читає листування за зверненням до підтримки Azure.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "ticket_name": {
      "type": "string"
    },
    "support_ticket_id": {
      "type": "string"
    },
    "subscription_id": {
      "type": "string"
    },
    "page_token": {
      "type": "string"
    }
  },
  "oneOf": [
    {
      "required": [
        "ticket_name"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "support_ticket_id"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "support_ticket_id"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "ticket_name"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "ticket_name",
        "support_ticket_id"
      ]
    }
  ]
}
```

</details>

<a id="get_comments"></a>

## exp-get_comments

Читає коментарі до таблиць і стовпців, задані через `COMMENT ON`.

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
    "object_name": {
      "type": "string"
    },
    "objectName": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_constraints"></a>

## exp-get_constraints

Перелічує обмеження таблиці за допомогою `pg_get_constraintdef`.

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
    "tableName": {
      "type": "string"
    },
    "constraint_type": {
      "type": "string",
      "enum": [
        "PRIMARY KEY",
        "FOREIGN KEY",
        "UNIQUE",
        "CHECK",
        "EXCLUDE"
      ]
    }
  }
}
```

</details>

<a id="get_current_database_info"></a>

## exp-get_current_database_info

Повертає кодування й розмір поточної бази та контекст сеансу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_database_conflicts_stats"></a>

## exp-get_database_conflicts_stats

Читає `pg_stat_database_conflicts` на репліках у режимі гарячого резерву.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_database_schema_info"></a>

## exp-get_database_schema_info

Перелічує схеми бази даних або об’єкти вибраної схеми.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_document"></a>

## exp-get_document

Читає документ за UUID. Повертає метадані та, залежно від параметрів, стислий виклад або повний текст.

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
    "full_content": {
      "type": "boolean"
    },
    "summary_chars": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="get_enums"></a>

## exp-get_enums

Перелічує типи `ENUM` та їхні значення у вибраній схемі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "enum_name": {
      "type": "string"
    },
    "enumName": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_env0_deployment_actor"></a>

## exp-get_env0_deployment_actor

Визначає, хто ініціював розгортання, за потреби використовуючи записи аудиту.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "deployment_id": {
      "type": "string"
    },
    "url": {
      "type": "string"
    },
    "organization_id": {
      "type": "string"
    },
    "include_audit": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="get_functions"></a>

## exp-get_functions

Перелічує SQL-функції заданої схеми.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "name": {
      "type": "string"
    },
    "functionName": {
      "type": "string"
    },
    "include_definition": {
      "type": "boolean",
      "default": false
    }
  }
}
```

</details>

<a id="get_gcp_support_case_comments"></a>

## exp-get_gcp_support_case_comments

Читає коментарі до вибраного звернення в підтримку Google Cloud, не додаючи нових.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "project_id": {
      "type": "string"
    },
    "case_number": {
      "type": "string"
    },
    "case_name": {
      "type": "string"
    },
    "page_size": {
      "type": "integer"
    },
    "page_token": {
      "type": "string"
    },
    "include_case": {
      "type": "boolean"
    }
  },
  "required": [
    "project_id"
  ],
  "oneOf": [
    {
      "required": [
        "case_number"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "case_name"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "case_name"
      ],
      "allOf": [
        {
          "not": {
            "required": [
              "case_number"
            ]
          }
        }
      ]
    },
    {
      "required": [
        "case_number",
        "case_name"
      ]
    }
  ]
}
```

</details>

<a id="get_github_actions_job_log"></a>

## exp-get_github_actions_job_log

Читає журнал завдання GitHub Actions; можна задати текстовий фільтр та обмежити кількість останніх рядків.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "repo": {
      "type": "string"
    },
    "job_id": {
      "type": "integer"
    },
    "tail_lines": {
      "type": "integer",
      "default": 200,
      "minimum": 1,
      "maximum": 2000
    },
    "grep": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_heavy_queries_by_cpu"></a>

## exp-get_heavy_queries_by_cpu

Упорядковує запити за фактичним навантаженням на процесор.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "sort_by": {
      "type": "string",
      "enum": [
        "total",
        "mean",
        "max"
      ]
    },
    "min_calls": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="get_heavy_queries_by_io"></a>

## exp-get_heavy_queries_by_io

Упорядковує запити за фактичним навантаженням на підсистему введення-виведення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "sort_by": {
      "type": "string",
      "enum": [
        "blocks",
        "time"
      ]
    },
    "min_calls": {
      "type": "integer"
    }
  }
}
```

</details>

<a id="get_index_io_stats"></a>

## exp-get_index_io_stats

Повертає частку влучань у буферний кеш для кожного індексу за `pg_statio_user_indexes`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string",
      "default": "public"
    }
  }
}
```

</details>

<a id="get_join_graph"></a>

## exp-get_join_graph

Повертає повний граф з’єднань із кількістю рядків таблиць і даними про кардинальність.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_executions": {
      "type": "integer",
      "default": 0
    }
  }
}
```

</details>

<a id="get_join_summary"></a>

## exp-get_join_summary

Повертає кількість виявлених з’єднань, шаблони запитів, частоту та середній час виконання, а також типи з’єднань.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_lock_monitoring"></a>

## exp-get_lock_monitoring

Відстежує блокування та процеси, які їх утримують.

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

<a id="get_object_details"></a>

## exp-get_object_details

Повертає відомості про іменований об’єкт. Схема й тип об’єкта дають змогу розрізнити однакові назви.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string",
      "default": "public"
    },
    "schema_name": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "object_name": {
      "type": "string"
    },
    "object_type": {
      "type": "string",
      "enum": [
        "table",
        "partitioned_table",
        "view",
        "materialized_view",
        "foreign_table",
        "sequence",
        "extension"
      ],
      "default": "table"
    }
  },
  "required": []
}
```

</details>

<a id="get_per_backend_io_stats"></a>

## exp-get_per_backend_io_stats

Групує фактичні показники введення-виведення PostgreSQL за серверними процесами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 20
    }
  }
}
```

</details>

<a id="get_pg_stat_monitor_recent_queries"></a>

## exp-get_pg_stat_monitor_recent_queries

Повертає нещодавні запити з `pg_stat_monitor` разом із часовими інтервалами збирання статистики.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 20
    }
  }
}
```

</details>

<a id="get_prompt_template"></a>

## exp-get_prompt_template

Повертає шаблон запиту MCP-PostgreSQL-Ops повністю, його заголовки або розділ за ключовим словом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "section": {
      "type": "string"
    },
    "mode": {
      "type": "string",
      "enum": [
        "headings"
      ]
    }
  }
}
```

</details>

<a id="get_pull_request_diff"></a>

## exp-get_pull_request_diff

Отримує зміни файлів одного запиту на злиття. Приймає URL запиту або репозиторій і номер запиту; якщо подано обидва варіанти, вони мають указувати на той самий запит.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "url": {
      "type": "string"
    },
    "pull_number": {
      "type": "integer",
      "minimum": 1
    },
    "max_chars": {
      "type": "integer",
      "default": 80000,
      "minimum": 1000,
      "maximum": 200000
    }
  }
}
```

</details>

<a id="get_rds_endpoint"></a>

## exp-get_rds_endpoint

Визначає метадані кінцевої точки підключення за ідентифікатором екземпляра або кластера бази.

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
    "db_cluster_identifier": {
      "type": "string"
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

<a id="get_rls_policies"></a>

## exp-get_rls_policies

Перелічує політики безпеки на рівні рядків із `pg_policies`.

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
    "tableName": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_running_vacuum_operations"></a>

## exp-get_running_vacuum_operations

Показує поточні операції `VACUUM`. Порожній результат не означає, що очищення ніколи не виконувалося.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_schema_info"></a>

## exp-get_schema_info

Повертає метадані вибраної схеми PostgreSQL, а не вміст її таблиць.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string"
    },
    "table_name": {
      "type": "string"
    },
    "vector_tables_only": {
      "type": "boolean"
    },
    "compact": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="get_table_interactions"></a>

## exp-get_table_interactions

Показує, які таблиці часто з’єднують у запитах.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "min_joins": {
      "type": "integer",
      "default": 0
    }
  }
}
```

</details>

<a id="get_table_io_stats"></a>

## exp-get_table_io_stats

Повертає статистику введення-виведення для основного сховища таблиць та індексів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string",
      "default": "public"
    }
  }
}
```

</details>

<a id="get_table_schema_info"></a>

## exp-get_table_schema_info

Повертає відомості про схему та стовпці вибраної таблиці без читання її даних.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string",
      "default": "public"
    },
    "table_name": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_table_size_info"></a>

## exp-get_table_size_info

Упорядковує таблиці за розміром.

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

<a id="get_top_queries"></a>

## exp-get_top_queries

Знаходить найповільніші або найресурсомісткіші запити за `pg_stat_statements`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer"
    },
    "sort_by": {
      "type": "string",
      "enum": [
        "total",
        "total_time",
        "mean",
        "mean_time",
        "resources"
      ]
    },
    "frac_threshold": {
      "type": "number",
      "default": 0.05
    }
  }
}
```

</details>

<a id="get_triggers"></a>

## exp-get_triggers

Перелічує тригери вибраної схеми, крім внутрішніх тригерів PostgreSQL.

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
    "tableName": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_user_functions_stats"></a>

## exp-get_user_functions_stats

Повертає тривалість і кількість викликів функцій за `pg_stat_user_functions`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_user_list"></a>

## exp-get_user_list

Перелічує ролі бази з правом входу та ознаки їхніх привілеїв.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_vacuum_effectiveness_analysis"></a>

## exp-get_vacuum_effectiveness_analysis

Аналізує ефективність `VACUUM` і закономірності обслуговування бази.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema_name": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "default": 30
    }
  }
}
```

</details>

<a id="get_wait_events"></a>

## exp-get_wait_events

Повертає каталог подій очікування у PostgreSQL 17 і новіших версіях та зведення очікувань активних сеансів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "wait_event_type": {
      "type": "string"
    }
  }
}
```

</details>

<a id="get_wal_status"></a>

## exp-get_wal_status

Показує стан журналу випереджального запису сервера.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="get_wal_summarizer_status"></a>

## exp-get_wal_summarizer_status

Показує стан процесу формування зведень WAL для інкрементних резервних копій у PostgreSQL 17 і новіших версіях.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="git_commit_and_push"></a>

## exp-git_commit_and_push

Створює коміт із вибраних шляхів. За потреби надсилає його до віддаленого репозиторію та задає гілку відстеження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cwd": {
      "type": "string"
    },
    "message": {
      "type": "string"
    },
    "paths": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "push": {
      "type": "boolean",
      "default": false
    },
    "set_upstream": {
      "type": "boolean",
      "default": true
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
    "cwd",
    "message"
  ],
  "additionalProperties": false
}
```

</details>

<a id="git_linearize_branch_onto_base"></a>

## exp-git_linearize_branch_onto_base

Переписує історію вибраної гілки відносно явно заданої базової ревізії.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cwd": {
      "type": "string"
    },
    "message": {
      "type": "string"
    },
    "branch": {
      "type": "string"
    },
    "base_ref": {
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
    "cwd",
    "message"
  ],
  "additionalProperties": false
}
```

</details>

<a id="git_review_diff"></a>

## exp-git_review_diff

Читає локальну різницю Git для рецензування коду, обмежуючи обсяг результату.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "commit": {
      "type": "string"
    },
    "range": {
      "type": "string"
    },
    "paths": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_files": {
      "type": "integer",
      "default": 50
    },
    "max_bytes": {
      "type": "integer",
      "default": 200000
    },
    "context_lines": {
      "type": "integer",
      "default": 3
    },
    "stat_only": {
      "type": "boolean",
      "default": false
    }
  },
  "required": []
}
```

</details>

<a id="github_app_private_key"></a>

## exp-github_app_private_key

Керує захищеним ключовим матеріалом застосунку GitHub.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "environment": {
      "type": "string",
      "enum": [
        "staging",
        "production"
      ],
      "default": "staging"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "store": {
      "type": "boolean",
      "default": false
    },
    "replace": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="gmail_create_app_passwords"></a>

## exp-gmail_create_app_passwords

Після підтвердження створює облікові дані застосунків для пошти Google.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "accounts": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "confirm": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="gmail_imap_accounts"></a>

## exp-gmail_imap_accounts

Перелічує адреси облікових записів Gmail, налаштованих для IMAP. Паролів не повертає.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="gmail_imap_delete_marketing"></a>

## exp-gmail_imap_delete_marketing

Видаляє рекламні листи з одного налаштованого облікового запису IMAP.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    },
    "permanent": {
      "type": "boolean"
    },
    "query": {
      "type": "string"
    }
  },
  "required": [
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_delete_old_mail"></a>

## exp-gmail_imap_delete_old_mail

Видаляє з одного облікового запису IMAP листи вибраних відправників, старші за вказаний вік.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "senders": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "older_than": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    },
    "permanent": {
      "type": "boolean"
    }
  },
  "required": [
    "senders",
    "older_than",
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_empty_spam"></a>

## exp-gmail_imap_empty_spam

Очищає папку спаму вибраної поштової скриньки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_prune_all_domains"></a>

## exp-gmail_imap_prune_all_domains

Видаляє вибрані повідомлення з кількох доменів відправників.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "keep": {
      "type": "integer"
    },
    "max_moves": {
      "type": "integer"
    },
    "exclude": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_prune_sender"></a>

## exp-gmail_imap_prune_sender

Видаляє вибрані листи певного відправника.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "senders": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "keep": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "senders",
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_read"></a>

## exp-gmail_imap_read

Читає одне повідомлення Gmail: заголовки та основний текст без форматування.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "uid": {
      "type": "string"
    },
    "mailbox": {
      "type": "string"
    }
  },
  "required": [
    "uid"
  ]
}
```

</details>

<a id="gmail_imap_restore_to_label"></a>

## exp-gmail_imap_restore_to_label

Відновлює вибрані повідомлення під указаною міткою поштової скриньки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "sender": {
      "type": "string"
    },
    "label": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "sender",
    "label",
    "confirm"
  ]
}
```

</details>

<a id="gmail_imap_search"></a>

## exp-gmail_imap_search

Шукає через IMAP в одному налаштованому обліковому записі Gmail.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "query": {
      "type": "string"
    },
    "mailbox": {
      "type": "string"
    },
    "limit": {
      "type": "integer"
    }
  },
  "required": [
    "query"
  ]
}
```

</details>

<a id="gmail_imap_setup_terminal"></a>

## exp-gmail_imap_setup_terminal

Відкриває інтерактивне налаштування поштового облікового запису.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "accounts": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "confirm": {
      "type": "boolean"
    }
  }
}
```

</details>

<a id="gmail_imap_unsubscribe"></a>

## exp-gmail_imap_unsubscribe

Надсилає запит на відписку від розсилки відправника.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "uid": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "uid"
  ]
}
```

</details>

<a id="gmail_imap_unsubscribe_batch"></a>

## exp-gmail_imap_unsubscribe_batch

Обробляє кілька вибраних розсилок для відписки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "account": {
      "type": "string"
    },
    "query": {
      "type": "string"
    },
    "senders": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "limit": {
      "type": "integer"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "confirm"
  ]
}
```

</details>

<a id="google_drive_comment_write"></a>

## exp-google_drive_comment_write

Додає коментар на Google Диску.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file_id": {
      "type": "string"
    },
    "action": {
      "type": "string",
      "enum": [
        "create",
        "reply",
        "resolve",
        "reopen",
        "update_comment",
        "update_reply"
      ]
    },
    "comment_id": {
      "type": "string"
    },
    "reply_id": {
      "type": "string"
    },
    "content": {
      "type": "string"
    },
    "anchor": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "file_id",
    "action",
    "confirm"
  ]
}
```

</details>

<a id="google_drive_comments_list"></a>

## exp-google_drive_comments_list

Посторінково читає коментарі до файла з фільтрами за часом зміни та ознакою видалення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file_id": {
      "type": "string"
    },
    "page_size": {
      "type": "integer",
      "minimum": 1,
      "maximum": 100,
      "default": 100
    },
    "page_token": {
      "type": "string"
    },
    "include_deleted": {
      "type": "boolean",
      "default": false
    },
    "start_modified_time": {
      "type": "string"
    }
  },
  "required": [
    "file_id"
  ]
}
```

</details>

<a id="google_drive_delete"></a>

## exp-google_drive_delete

Переміщує файл Google Диска до кошика, а не видаляє остаточно. Файл можна відновити.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file_id": {
      "type": "string"
    },
    "action": {
      "type": "string",
      "enum": [
        "trash"
      ]
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "file_id",
    "action",
    "confirm"
  ]
}
```

</details>

<a id="google_drive_download"></a>

## exp-google_drive_download

Завантажує вибраний об’єкт Google Диска до локального місця призначення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file_id": {
      "type": "string"
    },
    "dest_dir": {
      "type": "string"
    }
  },
  "required": [
    "file_id"
  ]
}
```

</details>

<a id="google_drive_find"></a>

## exp-google_drive_find

Знаходить об’єкт на Google Диску за шляхом, зокрема відносно вказаної папки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "folder_id": {
      "type": "string"
    }
  }
}
```

</details>

<a id="google_drive_share"></a>

## exp-google_drive_share

Змінює рівень доступу одержувача до об’єкта на Google Диску.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "file_id": {
      "type": "string"
    },
    "type": {
      "type": "string",
      "enum": [
        "anyone",
        "user"
      ],
      "default": "anyone"
    },
    "role": {
      "type": "string",
      "enum": [
        "reader",
        "commenter",
        "writer"
      ],
      "default": "reader"
    },
    "email": {
      "type": "string"
    }
  },
  "required": [
    "file_id"
  ]
}
```

</details>

<a id="google_drive_upload"></a>

## exp-google_drive_upload

Записує локальний файл на Google Диск.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "local_path": {
      "type": "string"
    },
    "file_id": {
      "type": "string"
    },
    "folder_id": {
      "type": "string"
    },
    "name": {
      "type": "string"
    },
    "mime_type": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean"
    }
  },
  "required": [
    "local_path",
    "confirm"
  ]
}
```

</details>

<a id="google_slides_batch_update"></a>

## exp-google_slides_batch_update

Змінює презентацію Google пакетними запитами API `batchUpdate`, зокрема `createSlide`, `insertText`, `replaceAllText`, `deleteObject` і `createImage`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "presentation_id": {
      "type": "string"
    },
    "requests": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "required_revision_id": {
      "type": "string"
    }
  },
  "required": [
    "presentation_id",
    "requests"
  ]
}
```

</details>

<a id="google_slides_create"></a>

## exp-google_slides_create

Створює презентацію на налаштованому Google Диску та повертає її URL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "title": {
      "type": "string"
    }
  }
}
```

</details>

<a id="google_slides_fill_two_column"></a>

## exp-google_slides_fill_two_column

Заповнює наявні слайди макета `BLANK`: додає заголовок, стислий виклад ліворуч і подробиці праворуч, задає щільний міжрядковий інтервал і фіксовані поля.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "presentation_id": {
      "type": "string"
    },
    "required_revision_id": {
      "type": "string"
    },
    "slides": {
      "type": "array",
      "items": {
        "type": "object"
      }
    }
  },
  "required": [
    "presentation_id",
    "slides"
  ]
}
```

</details>

<a id="google_slides_get"></a>

## exp-google_slides_get

Читає назву презентації Google, ідентифікатор ревізії, а також ідентифікатор об’єкта й текст кожного слайда.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "presentation_id": {
      "type": "string"
    }
  },
  "required": [
    "presentation_id"
  ]
}
```

</details>

<a id="graph_assertion_evidence"></a>

## exp-graph_assertion_evidence

Читає чинні зв’язки сутностей разом із точними уривками-доказами, полярністю та ревізією джерела. Враховує явно задані псевдоніми в межах фрагмента.

Пов’язані об’єкти сховища: [`public.graph_assertions`](../postgres-common-relations/public.md#graph_assertions), [`public.graph_entity_aliases`](../postgres-common-relations/public.md#graph_entity_aliases).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "tenant_id": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "minimum": 1,
      "maximum": 200
    }
  },
  "required": [
    "name",
    "tenant_id"
  ]
}
```

</details>

<a id="graph_augmented_search"></a>

## exp-graph_augmented_search

Розширює набір уривків-кандидатів за допомогою зв’язків у графі.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query_text": {
      "type": "string"
    },
    "top_n": {
      "type": "integer"
    },
    "candidate_limit": {
      "type": "integer"
    },
    "entity_names": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "graph_depth": {
      "type": "integer"
    },
    "max_entities": {
      "type": "integer"
    },
    "include_graph": {
      "type": "boolean"
    },
    "include_lexical": {
      "type": "boolean"
    },
    "source": {
      "type": "string"
    },
    "metadata": {
      "type": "object"
    }
  },
  "required": [
    "query_text"
  ]
}
```

</details>

<a id="graph_query"></a>

## exp-graph_query

Виконує переданий запит openCypher до графа `rag_knowledge_graph`.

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

<a id="graph_stats"></a>

## exp-graph_stats

Повертає зведені відомості про вміст графа.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>
