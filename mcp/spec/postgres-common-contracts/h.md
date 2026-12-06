# Сервер `postgres-common`: H

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="hermes_cli_run"></a>

## exp-hermes_cli_run

Запускає CLI Hermes із заданими аргументами. Для розпізнаної помилки виправляє виклик і повторює його до успіху або вичерпання ліміту спроб.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "argv": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "expect": {
      "type": "string"
    },
    "max_attempts": {
      "type": "integer",
      "default": 3,
      "minimum": 1,
      "maximum": 5
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 180,
      "minimum": 1,
      "maximum": 300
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
    "argv"
  ],
  "additionalProperties": false
}
```

</details>

<a id="hermes_desktop_rebuild"></a>

## exp-hermes_desktop_rebuild

Повторно збирає налаштований настільний застосунок асистента.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "start"
      ],
      "default": "status"
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "relaunch": {
      "type": "boolean",
      "default": true
    },
    "force_build": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="hermes_mem0_backend_check"></a>

## exp-hermes_mem0_backend_check

Перевіряє серверну частину Hermes mem0 OSS у середовищі, яке фактично використовує шлюз.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "config",
        "probe",
        "ensure"
      ],
      "default": "config"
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

<a id="hermes_profile"></a>

## exp-hermes_profile

Через CLI Hermes перелічує, створює, перейменовує, видаляє або відновлює профілі ботів.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "list",
        "create",
        "delete",
        "rename",
        "heal_rename"
      ],
      "default": "list"
    },
    "name": {
      "type": "string"
    },
    "clone_from": {
      "type": "string"
    },
    "new_name": {
      "type": "string"
    },
    "old_name": {
      "type": "string"
    },
    "description": {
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

<a id="hermes_update"></a>

## exp-hermes_update

Перевіряє інсталяцію асистента або виконує запитане оновлення. Перегляд стану не змінює інсталяцію.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "status",
        "run"
      ],
      "default": "status"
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

<a id="hybrid_search"></a>

## exp-hybrid_search

Поєднує результати векторного, повнотекстового та графового пошуку за UUID фрагмента. Фільтри орендаря й джерела застосовує до ранжування.

Пов’язані об’єкти сховища: [`public.chunks`](../postgres-common-relations/public.md#chunks), [`public.documents`](../postgres-common-relations/public.md#documents).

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
    },
    "graph_depth": {
      "type": "integer",
      "minimum": 1,
      "maximum": 2
    },
    "rerank_limit": {
      "type": "integer"
    },
    "include_graph": {
      "type": "boolean"
    },
    "include_fts": {
      "type": "boolean"
    },
    "apply_reranker": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "query_text"
  ]
}
```

</details>
