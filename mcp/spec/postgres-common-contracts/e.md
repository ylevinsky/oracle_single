# Сервер `postgres-common`: E

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="ec2_instance_connect_probe"></a>

## exp-ec2_instance_connect_probe

Перевіряє доступ до екземпляра через EC2 Instance Connect.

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
    "profile": {
      "type": "string"
    }
  },
  "required": [
    "instance_id"
  ],
  "additionalProperties": false
}
```

</details>

<a id="embed_service"></a>

## exp-embed_service

Керує спільним сервісом векторизації, повідомляє про готовність моделі та розмірність векторів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "install",
        "configure",
        "unconfigure",
        "selfcheck"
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

<a id="enable_aws_catalog_cache"></a>

## exp-enable_aws_catalog_cache

Налаштовує регіональний кеш каталогу через кінцеву точку ElastiCache.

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
    "catalog_cache_url": {
      "type": "string"
    },
    "replication_group_id": {
      "type": "string"
    },
    "aws_region": {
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
    "aws_profile": {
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
    "push_config_service": {
      "type": "boolean",
      "default": false
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    },
    "service_configuration_path": {
      "type": "string"
    },
    "service_configuration_yaml": {
      "type": "string"
    }
  }
}
```

</details>

<a id="enable_aws_shared_cache_redis"></a>

## exp-enable_aws_shared_cache_redis

Налаштовує спільний регіональний кеш Redis, зокрема TLS і вибір ключа.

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
    "tls_verification_mode": {
      "type": "string",
      "default": "none"
    },
    "cmk_alias": {
      "type": "string"
    },
    "aws_profile": {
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
    "seed_cell1_redis_yaml": {
      "type": "string"
    },
    "service_configuration_path": {
      "type": "string"
    },
    "skip_configs_sync": {
      "type": "boolean",
      "default": false
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="enable_extension"></a>

## exp-enable_extension

Створює розширення командою `CREATE EXTENSION IF NOT EXISTS`.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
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

<a id="enable_pr_squash_auto_merge"></a>

## exp-enable_pr_squash_auto_merge

Вмикає автоматичне злиття зі згортанням комітів після виконання вимог репозиторію. Увімкнення не означає, що злиття вже відбулося.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "repo": {
      "type": "string"
    },
    "pull_number": {
      "type": "integer"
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
  ]
}
```

</details>

<a id="encrypt_config_binary_from_file"></a>

## exp-encrypt_config_binary_from_file

Шифрує конфігурацію із захищеного локального файла.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "source_path": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2"
      ]
    },
    "cmk_alias": {
      "type": "string"
    },
    "aws_profile": {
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
    "yaml_path": {
      "type": "string"
    },
    "yaml_key": {
      "type": "string"
    },
    "replace_all": {
      "type": "boolean",
      "default": false
    },
    "hostname": {
      "type": "string"
    }
  }
}
```

</details>

<a id="enforce_cursor_permissions"></a>

## exp-enforce_cursor_permissions

Змінює локальні налаштування дозволів Cursor. Режим попереднього перегляду показує зміни, не застосовуючи їх.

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

## exp-ensure_developer_cli

Перевіряє доступність CLI розробника та підтримує його налаштування після перевірки необхідних умов.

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
    "apply": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="ensure_local_postgres"></a>

## exp-ensure_local_postgres

Перевіряє доступність локального PostgreSQL і підтримує відновлення його роботи після перевірки необхідних умов.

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

<a id="ensure_perf_extensions"></a>

## exp-ensure_perf_extensions

Перевіряє розширення PostgreSQL для аналізу продуктивності та може встановити або оновити вибрані розширення.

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
    "update_outdated": {
      "type": "boolean",
      "default": true
    },
    "include_optional": {
      "type": "boolean",
      "default": false
    },
    "extensions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

## exp-ensure_service_deployer_config_link

Перевіряє або створює посилання з робочої копії засобу розгортання на робочу копію конфігурації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "deployer_dir": {
      "type": "string"
    },
    "config_dir": {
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

<a id="entity_neighbors"></a>

## exp-entity_neighbors

Повертає фрагменти, де згадано сутність, і сусідні сутності на відстані до N переходів зв’язками `CONNECTED_TO`.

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
    "depth": {
      "type": "integer"
    }
  },
  "required": [
    "name"
  ]
}
```

</details>

<a id="env0_my_running_deployments"></a>

## exp-env0_my_running_deployments

Знаходить незавершені розгортання, запущені налаштованим обліковим записом.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "email": {
      "type": "string"
    },
    "user_id": {
      "type": "string"
    },
    "pr_author": {
      "type": "string"
    },
    "project_ids": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "environment_ids": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "organization_id": {
      "type": "string"
    },
    "statuses": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "include_pr_plans": {
      "type": "boolean",
      "default": true
    },
    "max_envs": {
      "type": "integer",
      "default": 200
    },
    "max_per_env": {
      "type": "integer",
      "default": 10
    }
  }
}
```

</details>

<a id="evaluate_rag_answers"></a>

## exp-evaluate_rag_answers

Оцінює відповіді пошукової системи за контрольними прикладами.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cases": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1
          },
          "target": {
            "type": "object",
            "properties": {
              "tenant_id": {
                "type": [
                  "string",
                  "null"
                ]
              },
              "temporal_scope": {
                "type": [
                  "string",
                  "null"
                ]
              },
              "environment": {
                "type": [
                  "string",
                  "null"
                ]
              },
              "subject": {
                "type": "string",
                "minLength": 1
              },
              "predicate": {
                "type": "string",
                "minLength": 1
              }
            },
            "required": [
              "subject",
              "predicate"
            ],
            "additionalProperties": false
          },
          "expected": {
            "type": "object",
            "properties": {
              "status": {
                "type": "string",
                "enum": [
                  "supported",
                  "conflict",
                  "unknown"
                ]
              },
              "value": {
                "type": [
                  "string",
                  "null"
                ]
              }
            },
            "required": [
              "status",
              "value"
            ],
            "additionalProperties": false
          },
          "evidence": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "tenant_id": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "temporal_scope": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "environment": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "id": {
                  "type": "string",
                  "minLength": 1
                },
                "subject": {
                  "type": "string",
                  "minLength": 1
                },
                "predicate": {
                  "type": "string",
                  "minLength": 1
                },
                "object": {
                  "type": "string",
                  "minLength": 1
                },
                "complete": {
                  "type": "boolean"
                },
                "polarity": {
                  "type": "string",
                  "enum": [
                    "positive",
                    "negative"
                  ]
                }
              },
              "required": [
                "id",
                "subject",
                "predicate",
                "object",
                "polarity"
              ]
            }
          }
        },
        "required": [
          "id",
          "target",
          "expected",
          "evidence"
        ],
        "additionalProperties": false
      }
    },
    "predictions": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "properties": {
          "status": {
            "type": "string",
            "enum": [
              "supported",
              "conflict",
              "unknown"
            ]
          },
          "value": {
            "type": [
              "string",
              "null"
            ]
          },
          "id": {
            "type": "string",
            "minLength": 1
          },
          "complete": {
            "type": "boolean"
          },
          "claims": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "tenant_id": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "temporal_scope": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "environment": {
                  "type": [
                    "string",
                    "null"
                  ]
                },
                "subject": {
                  "type": "string",
                  "minLength": 1
                },
                "predicate": {
                  "type": "string",
                  "minLength": 1
                },
                "value": {
                  "type": "string",
                  "minLength": 1
                },
                "polarity": {
                  "type": "string",
                  "enum": [
                    "positive",
                    "negative"
                  ]
                },
                "citations": {
                  "type": "array",
                  "items": {
                    "type": "string",
                    "minLength": 1
                  },
                  "uniqueItems": true
                }
              },
              "required": [
                "subject",
                "predicate",
                "value",
                "polarity",
                "citations"
              ],
              "additionalProperties": false
            }
          }
        },
        "required": [
          "id",
          "status",
          "value",
          "complete",
          "claims"
        ],
        "additionalProperties": false
      }
    }
  },
  "required": [
    "cases",
    "predictions"
  ],
  "additionalProperties": false
}
```

</details>

## exp-evaluation_score

Локально оцінює варіанти продовження тексту, повертає ймовірність кожного та вибирає найкращий.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "context": {
      "type": "string"
    },
    "options": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "minItems": 1,
      "maxItems": 32
    },
    "norm": {
      "type": "string",
      "enum": [
        "mean",
        "private-choice-2",
        "sum"
      ],
      "default": "mean"
    },
    "chat": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "context",
    "options"
  ],
  "additionalProperties": false
}
```

</details>

<a id="execute_explain"></a>

## exp-execute_explain

Повертає план виконання PostgreSQL. Режим аналізу виконує запит, щоб зібрати фактичну статистику.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "sql": {
      "type": "string"
    },
    "analyze": {
      "type": "boolean",
      "default": true
    },
    "buffers": {
      "type": "boolean",
      "default": true
    },
    "format": {
      "type": "string",
      "enum": [
        "text",
        "json"
      ],
      "default": "text"
    }
  }
}
```

</details>

<a id="execute_sql"></a>

## exp-execute_sql

Виконує обмежений SQL-запит лише для читання й повертає рядки та ознаку скорочення результату.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "sql": {
      "type": "string"
    },
    "max_rows": {
      "type": "integer"
    },
    "maxRows": {
      "type": "integer"
    }
  },
  "required": [
    "sql"
  ]
}
```

</details>

<a id="expert_package_config"></a>

## exp-expert_package_config

Перевіряє або налаштовує відфільтровані пакети MCP для спеціалізованих клієнтів.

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

<a id="explain_query"></a>

## exp-explain_query

Отримує план SQL-запиту лише для читання. Якщо запитано фактичні показники виконання, сервер виконує запит.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "sql": {
      "type": "string"
    },
    "analyze": {
      "type": "boolean"
    },
    "buffers": {
      "type": "boolean"
    },
    "format": {
      "type": "string",
      "enum": [
        "json",
        "text"
      ],
      "default": "json"
    },
    "hypothetical_indexes": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "required": [
    "sql"
  ]
}
```

</details>

<a id="explain_view_flattened"></a>

## exp-explain_view_flattened

Аналізує план розгорнутого визначення подання, щоб відокремити вкладеність подань від вартості операцій плану.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "original_sql": {
      "type": "string"
    },
    "flattened_sql": {
      "type": "string"
    },
    "analyze": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "original_sql"
  ]
}
```

</details>

<a id="export_query"></a>

## exp-export_query

Експортує результат запиту `SELECT` лише для читання у формат JSON або CSV.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "sql": {
      "type": "string"
    },
    "format": {
      "type": "string",
      "enum": [
        "json",
        "csv"
      ]
    },
    "max_rows": {
      "type": "integer"
    }
  },
  "required": [
    "sql"
  ]
}
```

</details>

<a id="export_rds_password_from_remote_state"></a>

## exp-export_rds_password_from_remote_state

Експортує секрет RDS із керованого стану до дозволеного локального місця призначення. Доступ обмежено.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "workspace": {
      "type": "string"
    },
    "db_instance_identifier": {
      "type": "string"
    },
    "destination": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2"
      ]
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    }
  },
  "required": [
    "workspace",
    "db_instance_identifier"
  ],
  "additionalProperties": false
}
```

</details>

<a id="export_table"></a>

## exp-export_table

Експортує таблицю у формат JSON або CSV.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "schema": {
      "type": "string"
    },
    "format": {
      "type": "string",
      "enum": [
        "json",
        "csv"
      ]
    },
    "max_rows": {
      "type": "integer"
    }
  },
  "required": [
    "name"
  ]
}
```

</details>

<a id="export_terraform_password"></a>

## exp-export_terraform_password

Експортує секрет під керуванням Terraform до дозволеного місця призначення. Доступ обмежено.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "environment",
    "workspace",
    "resource_address"
  ],
  "properties": {
    "environment": {
      "type": "string",
      "enum": [
        "production",
        "staging",
        "development"
      ]
    },
    "workspace": {
      "type": "string"
    },
    "resource_address": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "destination": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2"
      ]
    },
    "auto_login": {
      "type": "boolean",
      "default": true
    }
  }
}
```

</details>

<a id="extract_chunk_graph"></a>

## exp-extract_chunk_graph

Видобуває графові дані з вибраного збереженого фрагмента.

Пов’язані об’єкти сховища: [`public.graph_assertions`](../postgres-common-relations/public.md#graph_assertions), [`public.graph_extractions`](../postgres-common-relations/public.md#graph_extractions).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "chunk_id": {
      "type": "string"
    }
  },
  "required": [
    "chunk_id"
  ]
}
```

</details>

<a id="extract_pdf_text"></a>

## exp-extract_pdf_text

Читає PDF із поля base64 локального JSON-файла або безпосередньо з файла `.pdf`. Повертає весь видобутий текст за допомогою pypdf, за потреби послідовно переходячи до pdftotext і strings.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "json_path": {
      "type": "string"
    },
    "pdf_path": {
      "type": "string"
    },
    "base64_field": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

</details>
