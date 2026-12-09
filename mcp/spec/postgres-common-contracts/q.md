# Сервер `postgres-common`: Q

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="query"></a>

## exp-query

Виконує один SQL-запит з обмеженнями й лише для читання. Якщо задано `max_rows`, повертає рядки та ознаку того, чи було скорочено результат.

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
    }
  },
  "required": [
    "sql"
  ]
}
```

</details>

<a id="query_plan_compare"></a>

## exp-query_plan_compare

Зіставляє результати `EXPLAIN` для двох SQL-запитів: оцінки вартості та рядків, а з `analyze=true` також фактичний час виконання й планування, і кількість вузлів кожного типу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "query1": {
      "type": "string"
    },
    "query2": {
      "type": "string"
    },
    "analyze": {
      "type": "boolean"
    },
    "compact": {
      "type": "boolean"
    }
  },
  "required": [
    "query1",
    "query2"
  ]
}
```

</details>

<a id="query_plan_stats"></a>

## exp-query_plan_stats

За даними `pg_stat_statements` порівнює час планування та час виконання запитів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "default": 10
    },
    "truncateQuery": {
      "type": "integer",
      "default": 100
    }
  }
}
```

</details>

<a id="queue_env0_cleanup_plan"></a>

## exp-queue_env0_cleanup_plan

Ставить у чергу env0 розгортання з ревізії `master`, щоб прибрати залишки одного невдалого наскрізного прогону. Чекає саме його плану та класифікує зміни; застосування потребує схвалення.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "customer_name": {
      "type": "string"
    },
    "url": {
      "type": "string"
    },
    "environment_id": {
      "type": "string"
    },
    "project_id": {
      "type": "string"
    },
    "resource_identifiers": {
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
    "plan_timeout_s": {
      "type": "number",
      "default": 7200,
      "minimum": 0,
      "maximum": 7200
    },
    "poll_s": {
      "type": "number",
      "default": 15,
      "minimum": 0.01,
      "maximum": 60
    }
  },
  "required": [
    "customer_name"
  ],
  "additionalProperties": false
}
```

</details>
