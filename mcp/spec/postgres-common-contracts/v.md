# Сервер `postgres-common`: V

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="vacuum_parallel"></a>

## exp-vacuum_parallel

Виконує `VACUUM` або збирає статистику для вибраних об’єктів, обмежуючи кількість одночасних завдань.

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
    "all_tables": {
      "type": "boolean"
    },
    "min_dead_pct": {
      "type": "number"
    },
    "full": {
      "type": "boolean"
    },
    "jobs": {
      "type": "integer"
    },
    "parallel": {
      "type": "integer"
    },
    "analyze": {
      "type": "boolean"
    },
    "analyze_only": {
      "type": "boolean"
    },
    "freeze": {
      "type": "boolean"
    },
    "skip_locked": {
      "type": "boolean"
    },
    "verbose": {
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

<a id="vacuum_stats"></a>

## exp-vacuum_stats

Показує кількість мертвих версій рядків, час останнього `VACUUM` і ризик переповнення лічильника ідентифікаторів транзакцій.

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
      "default": 10
    }
  }
}
```

</details>

<a id="validate_terraform_password_export"></a>

## exp-validate_terraform_password_export

Перевіряє захищену процедуру експорту Terraform. Саме секретне значення передавати не потрібно.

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
    "workspace": {
      "type": "string"
    },
    "resource_address": {
      "type": "string"
    },
    "dry_run": {
      "type": "boolean",
      "const": true,
      "default": true
    }
  },
  "required": [
    "environment",
    "workspace",
    "resource_address"
  ],
  "additionalProperties": false
}
```

</details>

<a id="vector_search"></a>

## exp-vector_search

Упорядковує фрагменти корпусу за векторною схожістю.

Пов’язані об’єкти сховища: [`public.chunks`](../postgres-common-relations/public.md#chunks).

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

<a id="verify_db_info_passwords"></a>

## exp-verify_db_info_passwords

Звіряє налаштовані дані доступу до бази з вибраним еталоном, не розкриваючи значень.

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
    "hostnames": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "profile": {
      "type": "string"
    },
    "reference_hostname": {
      "type": "string"
    },
    "reference_path": {
      "type": "string",
      "enum": [
        "private-choice-1",
        "private-choice-2"
      ]
    }
  },
  "required": [
    "environment",
    "region"
  ],
  "additionalProperties": false
}
```

</details>

<a id="verify_postgres_param_caps"></a>

## exp-verify_postgres_param_caps

Перевіряє запропоновані параметри PostgreSQL з урахуванням меж екземпляра та вимог до узгодженості основного сервера й репліки.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "cloud": {
      "type": "string",
      "enum": [
        "azure",
        "aws",
        "gcp"
      ]
    },
    "instances": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "override_file": {
      "type": "string"
    },
    "repo_path": {
      "type": "string"
    },
    "names": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  }
}
```

</details>

<a id="verify_shared_cache_params"></a>

## exp-verify_shared_cache_params

Перевіряє, чи відповідають параметри спільного кешу регіону очікуваним налаштуванням TLS і середовища.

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
    "aws_profile": {
      "type": "string"
    }
  }
}
```

</details>
