# Сервер `postgres-common`: K

[Каталог](../postgres-common-tools.md) | [Посібник із відтворення](../postgres-common-recipe.md) | [Довідник сховища RAG](../postgres-common-tables.md)

Для кожного інструмента наведено призначення та схему вхідних даних. Назви з префіксом `exp-` і значення `private-choice-N` є псевдонімами. Щоб отримати значення для виклику, скористайтеся `tools/list`.

<a id="k8s_deployment_status"></a>

## exp-k8s_deployment_status

Читає стан розгортання у вибраному контексті й просторі імен кластера.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "context": {
      "type": "string"
    },
    "namespace": {
      "type": "string"
    },
    "deployment": {
      "type": "string"
    }
  },
  "required": [
    "context",
    "namespace",
    "deployment"
  ],
  "additionalProperties": false
}
```

</details>

<a id="k8s_find_namespace_contexts"></a>

## exp-k8s_find_namespace_contexts

Без внесення змін знаходить контексти Kubernetes, що містять заданий простір імен.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "namespace": {
      "type": "string"
    },
    "contexts": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "timeout_seconds": {
      "type": "integer",
      "default": 15
    }
  },
  "required": [
    "namespace"
  ],
  "additionalProperties": false
}
```

</details>

<a id="k8s_pod_logs"></a>

## exp-k8s_pod_logs

Читає обмежений обсяг журналів контейнера для пода або розгортання. За запитом включає журнали попереднього контейнера.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "context": {
      "type": "string"
    },
    "namespace": {
      "type": "string"
    },
    "pod": {
      "type": "string"
    },
    "deployment": {
      "type": "string"
    },
    "container": {
      "type": "string"
    },
    "since_seconds": {
      "type": "integer"
    },
    "tail_lines": {
      "type": "integer",
      "default": 300
    },
    "previous": {
      "type": "boolean",
      "default": false
    },
    "timestamps": {
      "type": "boolean",
      "default": true
    },
    "contains": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "max_chars": {
      "type": "integer",
      "default": 20000
    }
  },
  "required": [
    "context",
    "namespace"
  ],
  "additionalProperties": false
}
```

</details>

<a id="k8s_rollout_restart"></a>

## exp-k8s_rollout_restart

Ініціює поступовий перезапуск вибраного робочого навантаження Kubernetes.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {
    "context": {
      "type": "string"
    },
    "namespace": {
      "type": "string"
    },
    "deployment": {
      "type": "string"
    },
    "confirm": {
      "type": "boolean",
      "default": false
    },
    "wait_seconds": {
      "type": "integer",
      "default": 300
    }
  },
  "required": [
    "context",
    "namespace",
    "deployment"
  ],
  "additionalProperties": false
}
```

</details>

<a id="kill_postgres_mcp"></a>

## exp-kill_postgres_mcp

Зупиняє відповідні процеси MCP. Це може розірвати активні клієнтські з’єднання; це не перевірка працездатності.

<details><summary>Схема вхідних даних</summary>

```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

</details>
