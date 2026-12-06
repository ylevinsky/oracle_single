# `rag_hybrid`: схема `session_memory`

[Усі схеми](../postgres-common-tables.md) | [Каталог інструментів](../postgres-common-tools.md)

Порядок стовпців і позначки `NOT NULL` відповідають метаданим PostgreSQL. Якщо клітинка типового значення порожня, такого значення немає. Ключі та умови перевірки наведено окремо.

Об’єкти схеми: [actions](#actions) | [failures](#failures) | [sessions](#sessions) | [turns](#turns) | [v_gc_preview](#v_gc_preview) | [v_recurring_failures](#v_recurring_failures) | [v_review_queue](#v_review_queue)

## actions

**Таблиця** `session_memory.actions`. Фіксує вибрані дії інструментів, їхні цілі та результати.

Пов’язані інструменти: [`exp-record_action`](../postgres-common-contracts/r.md#exp-record_action), [`exp-propose_mcp_improvements`](../postgres-common-contracts/p.md#exp-propose_mcp_improvements).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `action_id` | `bigint` | так | `IDENTITY BY DEFAULT` |
| `session_id` | `text` | так |  |
| `turn_id` | `bigint` | ні |  |
| `ts` | `timestamp with time zone` | так | Час початку транзакції |
| `tool` | `text` | так |  |
| `target` | `text` | ні |  |
| `ok` | `boolean` | так |  |
| `duration_ms` | `integer` | ні |  |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |

**Обмеження:**
- `actions_pkey`: `PRIMARY KEY (action_id)`
- `actions_session_id_fkey`: `FOREIGN KEY (session_id) REFERENCES session_memory.sessions(session_id) ON DELETE CASCADE`
- `actions_turn_id_fkey`: `FOREIGN KEY (turn_id) REFERENCES session_memory.turns(turn_id) ON DELETE CASCADE`

**Індекси:**
- `actions_pkey`: унікальний, `btree (action_id)`
- `actions_session_ts_idx`: `btree (session_id, ts)`
- `actions_tool_idx`: `btree (tool) WHERE (NOT ok)`

**Користувацькі тригери:** немає.

## failures

**Таблиця** `session_memory.failures`. Зберігає записи про збої, стан розгляду, сигнатуру для виявлення дублікатів і необов’язкове посилання на висновки.

Пов’язані інструменти: [`exp-record_failure`](../postgres-common-contracts/r.md#exp-record_failure), [`exp-resolve_failure`](../postgres-common-contracts/r.md#exp-resolve_failure), [`exp-propose_mcp_improvements`](../postgres-common-contracts/p.md#exp-propose_mcp_improvements).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `failure_id` | `bigint` | так | `IDENTITY BY DEFAULT` |
| `session_id` | `text` | так |  |
| `turn_id` | `bigint` | ні |  |
| `action_id` | `bigint` | ні |  |
| `ts` | `timestamp with time zone` | так | Час початку транзакції |
| `kind` | `text` | так |  |
| `tool` | `text` | ні |  |
| `raw_error` | `text` | ні |  |
| `signature` | `text` | так |  |
| `signature_hash` | `text` | ні | `GENERATED STORED` Хеш MD5 сигнатури, зведеної до нижнього регістру |
| `reviewed_at` | `timestamp with time zone` | ні |  |
| `root_cause` | `text` | ні |  |
| `fix_kind` | `text` | ні |  |
| `fix_ref` | `text` | ні |  |
| `promoted_document_id` | `uuid` | ні |  |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |

**Обмеження:**
- `failures_action_id_fkey`: `FOREIGN KEY (action_id) REFERENCES session_memory.actions(action_id) ON DELETE SET NULL`
- `failures_fix_kind_check`: `CHECK ((fix_kind = ANY (ARRAY['mcp_change'::text, 'rule_change'::text, 'doc_only'::text, 'env_fix'::text, 'wont_fix'::text, 'duplicate'::text])))`
- `failures_kind_check`: `CHECK ((kind = ANY (ARRAY['tool_error'::text, 'wrong_result'::text, 'wrong_approach'::text, 'missing_tool'::text, 'env_failure'::text, 'rule_violation'::text])))`
- `failures_pkey`: `PRIMARY KEY (failure_id)`
- `failures_promoted_document_id_fkey`: `FOREIGN KEY (promoted_document_id) REFERENCES documents(id) ON DELETE SET NULL`
- `failures_session_id_fkey`: `FOREIGN KEY (session_id) REFERENCES session_memory.sessions(session_id) ON DELETE CASCADE`
- `failures_turn_id_fkey`: `FOREIGN KEY (turn_id) REFERENCES session_memory.turns(turn_id) ON DELETE SET NULL`

**Індекси:**
- `failures_open_idx`: `btree (ts) WHERE (reviewed_at IS NULL)`
- `failures_pkey`: унікальний, `btree (failure_id)`
- `failures_signature_idx`: `btree (signature_hash)`
- `failures_signature_session_key`: унікальний, `btree (signature_hash, session_id)`
- `failures_tool_idx`: `btree (tool)`

**Користувацькі тригери:** немає.

## sessions

**Таблиця** `session_memory.sessions`. Основний запис сеансу: ідентифікатор, строк зберігання та ознака закріплення.

Пов’язані інструменти: [`exp-start_session`](../postgres-common-contracts/s.md#exp-start_session), [`exp-session_retention_status`](../postgres-common-contracts/s.md#exp-session_retention_status).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `session_id` | `text` | так |  |
| `agent` | `text` | так | `claude` |
| `cwd` | `text` | ні |  |
| `git_branch` | `text` | ні |  |
| `started_at` | `timestamp with time zone` | так | Час початку транзакції |
| `ended_at` | `timestamp with time zone` | ні |  |
| `expires_at` | `timestamp with time zone` | так | Через 14 днів від початку транзакції |
| `pinned_reason` | `text` | ні |  |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |

**Обмеження:**
- `sessions_pkey`: `PRIMARY KEY (session_id)`

**Індекси:**
- `sessions_expires_at_idx`: `btree (expires_at) WHERE (pinned_reason IS NULL)`
- `sessions_pkey`: унікальний, `btree (session_id)`

**Користувацькі тригери:** немає.

## turns

**Таблиця** `session_memory.turns`. Містить стислий опис кроку взаємодії та його порядковий номер у сеансі.

Пов’язані інструменти: [`exp-record_turn`](../postgres-common-contracts/r.md#exp-record_turn), [`exp-session_retention_status`](../postgres-common-contracts/s.md#exp-session_retention_status).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `turn_id` | `bigint` | так | `IDENTITY BY DEFAULT` |
| `session_id` | `text` | так |  |
| `turn_index` | `integer` | так |  |
| `ts` | `timestamp with time zone` | так | Час початку транзакції |
| `intent` | `text` | ні |  |
| `outcome` | `text` | так | `unknown` |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |

**Обмеження:**
- `turns_outcome_check`: `CHECK ((outcome = ANY (ARRAY['ok'::text, 'partial'::text, 'failed'::text, 'unknown'::text])))`
- `turns_pkey`: `PRIMARY KEY (turn_id)`
- `turns_session_id_fkey`: `FOREIGN KEY (session_id) REFERENCES session_memory.sessions(session_id) ON DELETE CASCADE`
- `turns_session_id_turn_index_key`: `UNIQUE (session_id, turn_index)`

**Індекси:**
- `turns_pkey`: унікальний, `btree (turn_id)`
- `turns_session_id_turn_index_key`: унікальний, `btree (session_id, turn_index)`
- `turns_session_ts_idx`: `btree (session_id, ts)`

**Користувацькі тригери:** немає.

## v_gc_preview

**Подання** `session_memory.v_gc_preview`. Показує зведений прогноз очищення та кількість відкритих збоїв або висновків, ще не збережених надовго, які перешкоджають видаленню.

Пов’язані інструменти: [`exp-session_retention_status`](../postgres-common-contracts/s.md#exp-session_retention_status), [`exp-review_failures`](../postgres-common-contracts/r.md#exp-review_failures).

Прямі залежності за системним каталогом: `session_memory.failures`, `session_memory.sessions`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `sessions_expired` | `bigint` | ні |  |
| `sessions_pinned` | `bigint` | ні |  |
| `blocked_unreviewed` | `bigint` | ні |  |
| `reviewed_but_unpromoted` | `bigint` | ні |  |

**Обмеження:** немає.

**Індекси:** немає.

**Користувацькі тригери:** немає.

## v_recurring_failures

**Подання** `session_memory.v_recurring_failures`. Групує однакові збої, що траплялися в різних сеансах.

Пов’язані інструменти: [`exp-propose_mcp_improvements`](../postgres-common-contracts/p.md#exp-propose_mcp_improvements).

Прямі залежності за системним каталогом: `session_memory.failures`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `signature_hash` | `text` | ні |  |
| `signature` | `text` | ні |  |
| `occurrences` | `bigint` | ні |  |
| `sessions` | `bigint` | ні |  |
| `tools` | `text[]` | ні |  |
| `kinds` | `text[]` | ні |  |
| `first_seen` | `timestamp with time zone` | ні |  |
| `last_seen` | `timestamp with time zone` | ні |  |
| `open_count` | `bigint` | ні |  |
| `lesson_captured` | `boolean` | ні |  |

**Обмеження:** немає.

**Індекси:** немає.

**Користувацькі тригери:** немає.

## v_review_queue

**Подання** `session_memory.v_review_queue`. Упорядковує відкриті записи про збої для розгляду.

Пов’язані інструменти: [`exp-review_failures`](../postgres-common-contracts/r.md#exp-review_failures).

Прямі залежності за системним каталогом: `session_memory.failures`, `session_memory.sessions`, `session_memory.v_recurring_failures`.

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `failure_id` | `bigint` | ні |  |
| `session_id` | `text` | ні |  |
| `expires_at` | `timestamp with time zone` | ні |  |
| `ts` | `timestamp with time zone` | ні |  |
| `kind` | `text` | ні |  |
| `tool` | `text` | ні |  |
| `signature` | `text` | ні |  |
| `raw_error` | `text` | ні |  |
| `recurring_across_sessions` | `bigint` | ні |  |
| `expiring_soon` | `boolean` | ні |  |

**Обмеження:** немає.

**Індекси:** немає.

**Користувацькі тригери:** немає.
