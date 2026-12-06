# Сервер `postgres-common`: O

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="odp_slides"></a>

## exp-odp_slides

Перевіряє або виправляє локальну презентацію OpenDocument (`.odp`).

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "mode": {
      "type": "string",
      "enum": [
        "inspect",
        "fix",
        "edit_slide",
        "preview_html"
      ],
      "default": "inspect"
    },
    "slides": {
      "type": "array",
      "items": {
        "type": "integer"
      }
    },
    "output_path": {
      "type": "string"
    },
    "edits": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "text_chars": {
      "type": "integer",
      "default": 60
    },
    "shapes": {
      "type": "array",
      "items": {
        "type": "object"
      }
    },
    "picture": {
      "type": "object"
    },
    "min_font_pt": {
      "type": "number",
      "default": 14
    },
    "font_map": {
      "type": "object"
    },
    "margin_cm": {
      "type": "number",
      "default": 1.0
    },
    "gap_cm": {
      "type": "number",
      "default": 0.8
    }
  },
  "required": [
    "path"
  ]
}
```

</details>

<a id="onepassword_service_account"></a>

## exp-onepassword_service_account

Створює службовий обліковий запис 1Password і зберігає його дані доступу локально. Типово лише показує заплановані дії; для створення потрібне підтвердження.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "vaults": {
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
    "replace": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="onepassword_status"></a>

## exp-onepassword_status

Перевіряє, чи встановлено клієнт командного рядка 1Password і чи виконано вхід. Показує версію, адресу облікового запису, пошту користувача та назви сховищ.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>

<a id="open_gcloud_login_terminal"></a>

## exp-open_gcloud_login_terminal

Відкриває інтерактивний термінал для входу в хмарний сервіс. Відкриття термінала саме по собі не означає успішної автентифікації.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "account": {
      "type": "string"
    }
  }
}
```

</details>

<a id="open_local_file"></a>

## exp-open_local_file

Відкриває наявний файл із домашнього каталогу у відповідному типовому застосунку macOS. Файл `.html` відкривається в типовому браузері.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "path": {
      "type": "string"
    },
    "app": {
      "type": "string"
    }
  },
  "required": [
    "path"
  ]
}
```

</details>

<a id="open_macos_app"></a>

## exp-open_macos_app

Активує встановлений застосунок macOS за назвою його пакета.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    },
    "bundle": {
      "type": "string"
    },
    "settings_pane": {
      "type": "string",
      "enum": [
        "accessibility",
        "app_data",
        "automation",
        "files_and_folders",
        "full_disk_access",
        "privacy",
        "screen_recording"
      ]
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "relaunch": {
      "type": "boolean",
      "default": false
    }
  },
  "additionalProperties": false
}
```

</details>

<a id="open_slack_cli_login_terminal"></a>

## exp-open_slack_cli_login_terminal

Відкриває інтерактивний термінал для входу в Slack через командний рядок.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "dry_run": {
      "type": "boolean",
      "default": false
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
