# Сервер `postgres-common`: W

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="whatsapp_desktop_post"></a>

## exp-whatsapp_desktop_post

Надсилає повідомлення від імені поточного користувача через настільний застосунок WhatsApp, без токена хмарного інтерфейсу.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string"
    },
    "chat": {
      "type": "string"
    },
    "replace_draft": {
      "type": "boolean",
      "default": false
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "text",
    "chat"
  ]
}
```

</details>

<a id="why_is_this_slow"></a>

## exp-why_is_this_slow

Виконує запит із `EXPLAIN ANALYZE` та пояснює ймовірні причини повільної роботи.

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
    }
  },
  "required": [
    "sql"
  ]
}
```

</details>
