# `rag_hybrid`: схема `rag_knowledge_graph`

[Усі схеми](../postgres-common-tables.md) | [Каталог інструментів](../postgres-common-tools.md)

Порядок стовпців і позначки `NOT NULL` відповідають метаданим PostgreSQL. Якщо клітинка типового значення порожня, такого значення немає. Ключі та умови перевірки наведено окремо.

Об’єкти схеми: [CONNECTED_TO](#connected_to) | [ChunkNode](#chunknode) | [DocumentNode](#documentnode) | [EntityNode](#entitynode) | [HAS_CHUNK](#has_chunk) | [MENTIONS](#mentions) | [_ag_label_edge](#_ag_label_edge) | [_ag_label_vertex](#_ag_label_vertex)

## CONNECTED_TO

**Таблиця** `rag_knowledge_graph.CONNECTED_TO`. Шлях пошуку між сутностями; сам по собі не підтверджує факту. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `CONNECTED_TO_end_id_idx`: `btree (end_id)`
- `CONNECTED_TO_start_id_idx`: `btree (start_id)`
- `rag_knowledge_connected_to_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## ChunkNode

**Таблиця** `rag_knowledge_graph.ChunkNode`. Вершина фрагмента для пошуку. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `ChunkNode_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `ChunkNode_pkey`: унікальний, `btree (id)`
- `rag_knowledge_chunk_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## DocumentNode

**Таблиця** `rag_knowledge_graph.DocumentNode`. Вершина документа. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `DocumentNode_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `DocumentNode_pkey`: унікальний, `btree (id)`
- `rag_knowledge_document_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## EntityNode

**Таблиця** `rag_knowledge_graph.EntityNode`. Сутність, виявлена в тексті. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `EntityNode_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `EntityNode_pkey`: унікальний, `btree (id)`
- `rag_knowledge_entity_name_trgm_idx`: `gin ((((properties)::jsonb ->> 'name'::text)) gin_trgm_ops)`
- `rag_knowledge_entity_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## HAS_CHUNK

**Таблиця** `rag_knowledge_graph.HAS_CHUNK`. Зв’язок документа з одним із його фрагментів. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `HAS_CHUNK_end_id_idx`: `btree (end_id)`
- `HAS_CHUNK_start_id_idx`: `btree (start_id)`
- `rag_knowledge_has_chunk_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## MENTIONS

**Таблиця** `rag_knowledge_graph.MENTIONS`. Зв’язок фрагмента зі згаданою в ньому сутністю. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

Успадковує від: `rag_knowledge_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `MENTIONS_end_id_idx`: `btree (end_id)`
- `MENTIONS_start_id_idx`: `btree (start_id)`
- `rag_knowledge_mentions_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## _ag_label_edge

**Таблиця** `rag_knowledge_graph._ag_label_edge`. Базова таблиця ребер AGE. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `_ag_label_edge_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `_ag_label_edge_end_id_idx`: `btree (end_id)`
- `_ag_label_edge_pkey`: унікальний, `btree (id)`
- `_ag_label_edge_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## _ag_label_vertex

**Таблиця** `rag_knowledge_graph._ag_label_vertex`. Базова таблиця вершин AGE. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-graph_query`](../postgres-common-contracts/g.md#exp-graph_query), [`exp-graph_stats`](../postgres-common-contracts/g.md#exp-graph_stats).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `_ag_label_vertex_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `_ag_label_vertex_pkey`: унікальний, `btree (id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`
