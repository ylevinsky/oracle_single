# Сервер `postgres-common`: U

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="unused_indexes"></a>

## exp-unused_indexes

Знаходить індекси, для яких зафіксовано мало звернень або жодного.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "schema": {
      "type": "string"
    },
    "summary": {
      "type": "boolean",
      "default": false
    },
    "limit": {
      "type": "integer",
      "default": 20
    }
  }
}
```

</details>

<a id="update_environment_variables"></a>

## exp-update_environment_variables

Синхронізує вибрані змінні середовища між налаштованими місцями призначення. Їхні значення не є частиною контракту інструмента.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "update",
        "verify",
        "dotenv_status",
        "copy_profile_dotenv",
        "sync_shell_from_package",
        "sync_shell_from_dotenv"
      ],
      "default": "update"
    },
    "names": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "source_dotenv": {
      "type": "string"
    },
    "hermes_root": {
      "type": "string"
    },
    "profiles": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "token_file": {
      "type": "string"
    },
    "api_key_id": {
      "type": "string"
    },
    "api_key_secret": {
      "type": "string"
    },
    "token": {
      "type": "string"
    },
    "token_name": {
      "type": "string"
    },
    "shell_source": {
      "type": "boolean",
      "default": false
    },
    "key_id_name": {
      "type": "string"
    },
    "secret_name": {
      "type": "string"
    },
    "variables": {
      "type": "object"
    },
    "package_id": {
      "type": "string"
    },
    "write_zshrc": {
      "type": "boolean",
      "default": true
    },
    "write_super_mcp": {
      "type": "boolean",
      "default": true
    },
    "apply_to_process": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean"
    },
    "dry_run": {
      "type": "boolean",
      "default": false
    },
    "dotenv_path": {
      "type": "string"
    },
    "zshrc_path": {
      "type": "string"
    },
    "zprofile_path": {
      "type": "string"
    },
    "shell_paths": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "super_mcp_config_path": {
      "type": "string"
    }
  }
}
```

</details>

<a id="upgrade_vscode"></a>

## exp-upgrade_vscode

Виконує вибраний етап оновлення редактора для вказаної версії дистрибутива й розширень.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "phase": {
      "type": "string",
      "enum": [
        "status",
        "upgrade_app",
        "update_extensions",
        "install_shell_command",
        "reinstall_app",
        "reset_app",
        "install_extensions",
        "all"
      ],
      "default": "all"
    },
    "variant": {
      "type": "string",
      "enum": [
        "stable",
        "insiders"
      ],
      "default": "stable"
    },
    "dry_run": {
      "type": "boolean",
      "default": true
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "extensions": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "additionalProperties": false
}
```

</details>

## exp-upload_config_service_config_binary

Завантажує один файл конфігурації для вибраного регіону й середовища.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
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
    "yaml_path": {
      "type": "string"
    },
    "config_name": {
      "type": "string"
    },
    "service_configuration_path": {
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
    "region"
  ],
  "additionalProperties": false
}
```

</details>

<a id="uptime"></a>

## exp-uptime

Показує тривалість роботи сервера й час запуску головного процесу PostgreSQL.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {}
}
```

</details>

<a id="uv_venv_rebuild"></a>

## exp-uv_venv_rebuild

Створює віртуальне середовище Python заново.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "action": {
      "type": "string",
      "enum": [
        "start",
        "status",
        "swap"
      ],
      "default": "status"
    },
    "project": {
      "type": "string"
    },
    "venv": {
      "type": "string"
    },
    "python": {
      "type": "string"
    },
    "extras": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "verify_import": {
      "type": "string"
    },
    "overrides": {
      "type": "object",
      "additionalProperties": {
        "type": "string"
      }
    },
    "confirm": {
      "type": "boolean",
      "default": false
    }
  },
  "required": [
    "project"
  ],
  "additionalProperties": false
}
```

</details>
