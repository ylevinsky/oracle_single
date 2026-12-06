# `rag_hybrid`: схема `session_graph`

[Усі схеми](../postgres-common-tables.md) | [Каталог інструментів](../postgres-common-tools.md)

Порядок стовпців і позначки `NOT NULL` відповідають метаданим PostgreSQL. Якщо клітинка типового значення порожня, такого значення немає. Ключі та умови перевірки наведено окремо.

Об’єкти схеми: [Action](#action) | [FIXED_BY](#fixed_by) | [Failure](#failure) | [HAS_TURN](#has_turn) | [INVOKED](#invoked) | [Improvement](#improvement) | [LESSON_IN](#lesson_in) | [PRODUCED](#produced) | [RagDocument](#ragdocument) | [SAME_SIGNATURE](#same_signature) | [Session](#session) | [Turn](#turn) | [_ag_label_edge](#_ag_label_edge) | [_ag_label_vertex](#_ag_label_vertex)

## Action

**Таблиця** `session_graph.Action`. Проєкція дії інструмента. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `Action_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `Action_pkey`: унікальний, `btree (id)`
- `session_graph_action_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## FIXED_BY

**Таблиця** `session_graph.FIXED_BY`. Зв’язок збою з рішенням. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `FIXED_BY_end_id_idx`: `btree (end_id)`
- `FIXED_BY_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## Failure

**Таблиця** `session_graph.Failure`. Проєкція запису про збій. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `Failure_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `Failure_pkey`: унікальний, `btree (id)`
- `session_graph_failure_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## HAS_TURN

**Таблиця** `session_graph.HAS_TURN`. Зв’язок сеансу з його кроком. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `HAS_TURN_end_id_idx`: `btree (end_id)`
- `HAS_TURN_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## INVOKED

**Таблиця** `session_graph.INVOKED`. Зв’язок кроку з викликаною дією. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `INVOKED_end_id_idx`: `btree (end_id)`
- `INVOKED_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## Improvement

**Таблиця** `session_graph.Improvement`. Рішення щодо збою із зазначенням його категорії. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `Improvement_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `Improvement_pkey`: унікальний, `btree (id)`
- `session_graph_improvement_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## LESSON_IN

**Таблиця** `session_graph.LESSON_IN`. Зв’язок збою з документом, у якому збережено висновки. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `LESSON_IN_end_id_idx`: `btree (end_id)`
- `LESSON_IN_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## PRODUCED

**Таблиця** `session_graph.PRODUCED`. Зв’язок кроку зі збоєм. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `PRODUCED_end_id_idx`: `btree (end_id)`
- `PRODUCED_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## RagDocument

**Таблиця** `session_graph.RagDocument`. Посилання на документ із висновками, а не його текст. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `RagDocument_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `RagDocument_pkey`: унікальний, `btree (id)`
- `session_graph_ragdocument_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## SAME_SIGNATURE

**Таблиця** `session_graph.SAME_SIGNATURE`. Зв’язок збоїв з однаковою сигнатурою в різних сеансах. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_edge`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `start_id` | `ag_catalog.graphid` | так |  |
| `end_id` | `ag_catalog.graphid` | так |  |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:** немає.

**Індекси:**
- `SAME_SIGNATURE_end_id_idx`: `btree (end_id)`
- `SAME_SIGNATURE_start_id_idx`: `btree (start_id)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## Session

**Таблиця** `session_graph.Session`. Проєкція сеансу. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `Session_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `Session_pkey`: унікальний, `btree (id)`
- `session_graph_session_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## Turn

**Таблиця** `session_graph.Turn`. Проєкція кроку взаємодії. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

Успадковує від: `session_graph._ag_label_vertex`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `ag_catalog.graphid` | так | Ідентифікатор мітки AGE та значення її послідовності |
| `properties` | `ag_catalog.agtype` | так | Порожня карта властивостей |

**Обмеження:**
- `Turn_pkey`: `PRIMARY KEY (id)`

**Індекси:**
- `Turn_pkey`: унікальний, `btree (id)`
- `session_graph_turn_props_gin`: `gin (properties)`

**Користувацькі тригери:**
- `_age_cache_invalidate`: після `INSERT` / `DELETE` / `UPDATE` / `TRUNCATE`, один раз для команди, у вихідному або локальному режимі; функція `ag_catalog.age_invalidate_graph_cache`

## _ag_label_edge

**Таблиця** `session_graph._ag_label_edge`. Базова таблиця ребер AGE. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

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

**Таблиця** `session_graph._ag_label_vertex`. Базова таблиця вершин AGE. Об’єкт фізичного сховища AGE.

Пов’язані інструменти: [`exp-project_session_graph`](../postgres-common-contracts/p.md#exp-project_session_graph), [`exp-session_graph_query`](../postgres-common-contracts/s.md#exp-session_graph_query).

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
