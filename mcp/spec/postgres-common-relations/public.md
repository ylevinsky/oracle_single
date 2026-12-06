# `rag_hybrid`: схема `public`

[Усі схеми](../postgres-common-tables.md) | [Каталог інструментів](../postgres-common-tools.md)

Порядок стовпців і позначки `NOT NULL` відповідають метаданим PostgreSQL. Якщо клітинка типового значення порожня, такого значення немає. Ключі та умови перевірки наведено окремо.

Об’єкти схеми: [chunks](#chunks) | [documents](#documents) | [graph_assertions](#graph_assertions) | [graph_entity_aliases](#graph_entity_aliases) | [graph_extractions](#graph_extractions) | [qa_cache](#qa_cache)

## chunks

**Таблиця** `public.chunks`. Зберігає впорядковані фрагменти документа. Пошук ранжує фрагменти за їхніми ідентифікаторами, а вектор повнотекстового пошуку формується з вмісту.

Пов’язані інструменти: [`exp-ingest_document`](../postgres-common-contracts/i.md#exp-ingest_document), [`exp-fetch_neighbors`](../postgres-common-contracts/f.md#exp-fetch_neighbors), [`exp-vector_search`](../postgres-common-contracts/v.md#exp-vector_search), [`exp-hybrid_search`](../postgres-common-contracts/h.md#exp-hybrid_search).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `uuid` | так | Випадковий UUID |
| `legacy_id` | `bigint` | ні |  |
| `document_id` | `uuid` | так |  |
| `tenant_id` | `uuid` | так | Спільний типовий UUID орендаря |
| `status` | `text` | так | `active` |
| `chunk_index` | `integer` | так |  |
| `content` | `text` | так |  |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |
| `created_at` | `timestamp with time zone` | так | Час початку транзакції |
| `embedding` | `vector(1536)` | ні |  |
| `search_vector` | `tsvector` | ні | `GENERATED STORED` Вектор повнотекстового пошуку за вмістом з мовною конфігурацією `english` |

**Обмеження:**
- `chunks_chunk_index_check`: `CHECK ((chunk_index >= 0))`
- `chunks_document_id_chunk_index_key`: `UNIQUE (document_id, chunk_index)`
- `chunks_document_id_fkey`: `FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE`
- `chunks_legacy_id_key`: `UNIQUE (legacy_id)`
- `chunks_pkey`: `PRIMARY KEY (id)`
- `chunks_status_check`: `CHECK ((status = ANY (ARRAY['active'::text, 'archived'::text])))`

**Індекси:**
- `chunks_document_id_chunk_index_key`: унікальний, `btree (document_id, chunk_index)`
- `chunks_legacy_id_key`: унікальний, `btree (legacy_id)`
- `chunks_pkey`: унікальний, `btree (id)`
- `hybrid_chunks_document_idx`: `btree (document_id, chunk_index)`
- `hybrid_chunks_embedding_hnsw`: `hnsw (embedding vector_cosine_ops)`
- `hybrid_chunks_metadata_gin`: `gin (metadata)`
- `hybrid_chunks_search_vector_gin`: `gin (search_vector)`
- `hybrid_chunks_tenant_status_idx`: `btree (tenant_id, status)`

**Користувацькі тригери:**
- `invalidate_chunk_graph_evidence`: після `UPDATE`, для кожного рядка, у вихідному або локальному режимі; функція `public.invalidate_chunk_graph_evidence`

## documents

**Таблиця** `public.documents`. Зберігає вихідний текст і відомості про його походження. Значення `source` може повторюватися, тому ідентифікуйте документ за UUID.

Пов’язані інструменти: [`exp-ingest_document`](../postgres-common-contracts/i.md#exp-ingest_document), [`exp-list_documents`](../postgres-common-contracts/l.md#exp-list_documents), [`exp-get_document`](../postgres-common-contracts/g.md#exp-get_document), [`exp-delete_document`](../postgres-common-contracts/d.md#exp-delete_document), [`exp-hybrid_search`](../postgres-common-contracts/h.md#exp-hybrid_search).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `uuid` | так | Випадковий UUID |
| `legacy_id` | `bigint` | ні |  |
| `tenant_id` | `uuid` | так | Спільний типовий UUID орендаря |
| `status` | `text` | так | `active` |
| `source` | `text` | ні |  |
| `title` | `text` | ні |  |
| `content` | `text` | так |  |
| `metadata` | `jsonb` | так | Порожній об’єкт JSON |
| `created_at` | `timestamp with time zone` | так | Час початку транзакції |
| `embedding` | `vector(1536)` | ні |  |

**Обмеження:**
- `documents_legacy_id_key`: `UNIQUE (legacy_id)`
- `documents_pkey`: `PRIMARY KEY (id)`
- `documents_status_check`: `CHECK ((status = ANY (ARRAY['active'::text, 'archived'::text])))`

**Індекси:**
- `documents_legacy_id_key`: унікальний, `btree (legacy_id)`
- `documents_pkey`: унікальний, `btree (id)`
- `hybrid_documents_embedding_hnsw`: `hnsw (embedding vector_cosine_ops)`
- `hybrid_documents_metadata_gin`: `gin (metadata)`
- `hybrid_documents_source_pattern_idx`: `btree (source text_pattern_ops)`
- `hybrid_documents_tenant_status_created_idx`: `btree (tenant_id, status, created_at DESC, id DESC)`
- `hybrid_documents_tenant_status_idx`: `btree (tenant_id, status)`
- `hybrid_documents_tenant_status_source_idx`: `btree (tenant_id, status, source text_pattern_ops)`

**Користувацькі тригери:**
- `invalidate_document_graph_evidence`: після `UPDATE`, для кожного рядка, у вихідному або локальному режимі; функція `public.invalidate_document_graph_evidence`

## graph_assertions

**Таблиця** `public.graph_assertions`. Зберігає твердження для окремих фрагментів із перевіреними межами цитат, джерелом, полярністю та областю дії.

Пов’язані інструменти: [`exp-graph_assertion_evidence`](../postgres-common-contracts/g.md#exp-graph_assertion_evidence), [`exp-resolve_graph_fact`](../postgres-common-contracts/r.md#exp-resolve_graph_fact), [`exp-extract_chunk_graph`](../postgres-common-contracts/e.md#exp-extract_chunk_graph).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `uuid` | так |  |
| `chunk_id` | `uuid` | так |  |
| `document_id` | `uuid` | так |  |
| `tenant_id` | `uuid` | так |  |
| `subject` | `text` | так |  |
| `predicate` | `text` | так |  |
| `object` | `text` | так |  |
| `polarity` | `text` | так |  |
| `temporal_scope` | `text` | так | Порожній рядок |
| `source_uri` | `text` | так |  |
| `source_revision` | `text` | так |  |
| `content_hash` | `text` | так |  |
| `evidence` | `text` | так |  |
| `evidence_start` | `integer` | так |  |
| `evidence_end` | `integer` | так |  |
| `model` | `text` | так |  |
| `prompt_version` | `text` | так |  |
| `validation_status` | `text` | так | `span_validated` |
| `created_at` | `timestamp with time zone` | так | Час початку транзакції |

**Обмеження:**
- `graph_assertions_check`: `CHECK ((evidence_end > evidence_start))`
- `graph_assertions_chunk_id_fkey`: `FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE`
- `graph_assertions_document_id_fkey`: `FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE`
- `graph_assertions_evidence_check`: `CHECK ((length(evidence) > 0))`
- `graph_assertions_evidence_start_check`: `CHECK ((evidence_start >= 0))`
- `graph_assertions_pkey`: `PRIMARY KEY (id)`
- `graph_assertions_polarity_check`: `CHECK ((polarity = ANY (ARRAY['positive'::text, 'negative'::text])))`

**Індекси:**
- `graph_assertions_chunk_idx`: `btree (chunk_id)`
- `graph_assertions_lookup_idx`: `btree (tenant_id, subject, predicate, object)`
- `graph_assertions_pkey`: унікальний, `btree (id)`

**Користувацькі тригери:**
- `retract_graph_assertion_projection`: до `DELETE`, для кожного рядка, у вихідному або локальному режимі; функція `public.retract_graph_assertion_projection`

## graph_entity_aliases

**Таблиця** `public.graph_entity_aliases`. Зберігає уривки, що підтверджують альтернативні назви сутності й допомагають знайти її основну назву.

Пов’язані інструменти: [`exp-graph_assertion_evidence`](../postgres-common-contracts/g.md#exp-graph_assertion_evidence), [`exp-resolve_graph_fact`](../postgres-common-contracts/r.md#exp-resolve_graph_fact).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `chunk_id` | `uuid` | так |  |
| `tenant_id` | `uuid` | так |  |
| `alias` | `text` | так |  |
| `canonical_name` | `text` | так |  |
| `entity_type` | `text` | так |  |

**Обмеження:**
- `graph_entity_aliases_chunk_id_fkey`: `FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE`
- `graph_entity_aliases_pkey`: `PRIMARY KEY (chunk_id, alias)`

**Індекси:**
- `graph_entity_alias_lookup_idx`: `btree (tenant_id, alias)`
- `graph_entity_aliases_pkey`: унікальний, `btree (chunk_id, alias)`

**Користувацькі тригери:** немає.

## graph_extractions

**Таблиця** `public.graph_extractions`. Для кожного фрагмента фіксує стан видобування даних, кількість спроб, модель, інструкцію для моделі та редакцію вмісту.

Пов’язані інструменти: [`exp-extract_chunk_graph`](../postgres-common-contracts/e.md#exp-extract_chunk_graph), [`exp-backfill_graph`](../postgres-common-contracts/b.md#exp-backfill_graph).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `chunk_id` | `uuid` | так |  |
| `content_hash` | `text` | так |  |
| `state` | `text` | так |  |
| `attempts` | `integer` | так | `0` |
| `model` | `text` | так |  |
| `prompt_version` | `text` | так |  |
| `error` | `text` | ні |  |
| `updated_at` | `timestamp with time zone` | так | Час початку транзакції |

**Обмеження:**
- `graph_extractions_chunk_id_fkey`: `FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE`
- `graph_extractions_pkey`: `PRIMARY KEY (chunk_id)`
- `graph_extractions_state_check`: `CHECK ((state = ANY (ARRAY['pending'::text, 'succeeded'::text, 'empty'::text, 'failed'::text, 'skipped'::text])))`

**Індекси:**
- `graph_extractions_pkey`: унікальний, `btree (chunk_id)`

**Користувацькі тригери:** немає.

## qa_cache

**Таблиця** `public.qa_cache`. Семантичний кеш запитань і відповідей, а не першоджерело доказів.

Пов’язані інструменти: [`exp-lookup_qa_cache`](../postgres-common-contracts/l.md#exp-lookup_qa_cache), [`exp-cache_answer`](../postgres-common-contracts/c.md#exp-cache_answer).

| Стовпець | Тип PostgreSQL | `NOT NULL` | Типове значення або спосіб формування |
|---|---|---|---|
| `id` | `uuid` | так | Випадковий UUID |
| `legacy_id` | `bigint` | ні |  |
| `tenant_id` | `uuid` | так | Спільний типовий UUID орендаря |
| `status` | `text` | так | `active` |
| `question` | `text` | так |  |
| `question_embedding` | `vector(1536)` | так |  |
| `answer` | `text` | так |  |
| `created_at` | `timestamp with time zone` | так | Час початку транзакції |

**Обмеження:**
- `qa_cache_legacy_id_key`: `UNIQUE (legacy_id)`
- `qa_cache_pkey`: `PRIMARY KEY (id)`
- `qa_cache_status_check`: `CHECK ((status = ANY (ARRAY['active'::text, 'archived'::text])))`

**Індекси:**
- `hybrid_qa_embedding_hnsw`: `hnsw (question_embedding vector_cosine_ops)`
- `hybrid_qa_tenant_status_idx`: `btree (tenant_id, status)`
- `qa_cache_legacy_id_key`: унікальний, `btree (legacy_id)`
- `qa_cache_pkey`: унікальний, `btree (id)`

**Користувацькі тригери:** немає.
