# Hybrid RAG database migration

`hybrid_rag.sql` creates the documented `public.documents`, `public.chunks`,
and `public.qa_cache` tables with 1536-dimensional vectors, tenant/status
filters, English full-text search, and cosine HNSW indexes. It leaves the
workstation's separate `rag_documents` and `rag_chunks` tables untouched.

These are schema migrations. Apply `hybrid_rag.sql`,
`rag_hybrid_extensions.sql`, `graph_assertions.sql`, `age_graphs.sql`, and
`005_performance_baselines.sql` in that order to the PostgreSQL database
selected for `postgres-common`; the MCP
server does not run DDL implicitly. Together they create the RAG corpus,
session-memory tables and views, evidence-backed facts, AGE graph labels, and
tenant-scoped performance baseline snapshots described by the unified relation
docs. Apply the new migration before calling `performance_baseline`; the MCP
server does not run DDL implicitly.
