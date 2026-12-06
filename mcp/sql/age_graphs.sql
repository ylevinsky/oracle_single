-- Apache AGE knowledge and session graph schemas from the unified spec.
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';

DO $$
BEGIN
    IF to_regnamespace('rag_knowledge_graph') IS NULL THEN
        PERFORM ag_catalog.create_graph('rag_knowledge_graph');
    END IF;
    IF to_regnamespace('session_graph') IS NULL THEN
        PERFORM ag_catalog.create_graph('session_graph');
    END IF;
END $$;

DO $$
DECLARE label text;
BEGIN
    FOREACH label IN ARRAY ARRAY['DocumentNode', 'ChunkNode', 'EntityNode'] LOOP
        IF to_regclass(format('%I.%I', 'rag_knowledge_graph', label)) IS NULL THEN
            PERFORM ag_catalog.create_vlabel('rag_knowledge_graph', label);
        END IF;
    END LOOP;
    FOREACH label IN ARRAY ARRAY['HAS_CHUNK', 'MENTIONS', 'CONNECTED_TO'] LOOP
        IF to_regclass(format('%I.%I', 'rag_knowledge_graph', label)) IS NULL THEN
            PERFORM ag_catalog.create_elabel('rag_knowledge_graph', label);
        END IF;
    END LOOP;
    FOREACH label IN ARRAY ARRAY['Session', 'Turn', 'Action', 'Failure', 'Improvement', 'RagDocument'] LOOP
        IF to_regclass(format('%I.%I', 'session_graph', label)) IS NULL THEN
            PERFORM ag_catalog.create_vlabel('session_graph', label);
        END IF;
    END LOOP;
    FOREACH label IN ARRAY ARRAY['HAS_TURN', 'INVOKED', 'PRODUCED', 'FIXED_BY', 'LESSON_IN', 'SAME_SIGNATURE'] LOOP
        IF to_regclass(format('%I.%I', 'session_graph', label)) IS NULL THEN
            PERFORM ag_catalog.create_elabel('session_graph', label);
        END IF;
    END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS rag_knowledge_entity_name_trgm_idx
    ON rag_knowledge_graph."EntityNode" USING gin (((properties::jsonb ->> 'name')) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS rag_knowledge_entity_props_gin
    ON rag_knowledge_graph."EntityNode" USING gin (properties);
CREATE INDEX IF NOT EXISTS rag_knowledge_chunk_props_gin
    ON rag_knowledge_graph."ChunkNode" USING gin (properties);
CREATE INDEX IF NOT EXISTS rag_knowledge_document_props_gin
    ON rag_knowledge_graph."DocumentNode" USING gin (properties);
CREATE INDEX IF NOT EXISTS rag_knowledge_connected_to_start_id_idx
    ON rag_knowledge_graph."CONNECTED_TO" (start_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_connected_to_end_id_idx
    ON rag_knowledge_graph."CONNECTED_TO" (end_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_connected_to_props_gin
    ON rag_knowledge_graph."CONNECTED_TO" USING gin (properties);
CREATE INDEX IF NOT EXISTS rag_knowledge_has_chunk_start_id_idx
    ON rag_knowledge_graph."HAS_CHUNK" (start_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_has_chunk_end_id_idx
    ON rag_knowledge_graph."HAS_CHUNK" (end_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_has_chunk_props_gin
    ON rag_knowledge_graph."HAS_CHUNK" USING gin (properties);
CREATE INDEX IF NOT EXISTS rag_knowledge_mentions_start_id_idx
    ON rag_knowledge_graph."MENTIONS" (start_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_mentions_end_id_idx
    ON rag_knowledge_graph."MENTIONS" (end_id);
CREATE INDEX IF NOT EXISTS rag_knowledge_mentions_props_gin
    ON rag_knowledge_graph."MENTIONS" USING gin (properties);

CREATE INDEX IF NOT EXISTS session_graph_session_props_gin ON session_graph."Session" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_turn_props_gin ON session_graph."Turn" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_action_props_gin ON session_graph."Action" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_failure_props_gin ON session_graph."Failure" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_improvement_props_gin ON session_graph."Improvement" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_ragdocument_props_gin ON session_graph."RagDocument" USING gin (properties);
CREATE INDEX IF NOT EXISTS session_graph_hasturn_start_id_idx ON session_graph."HAS_TURN" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_hasturn_end_id_idx ON session_graph."HAS_TURN" (end_id);
CREATE INDEX IF NOT EXISTS session_graph_invoked_start_id_idx ON session_graph."INVOKED" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_invoked_end_id_idx ON session_graph."INVOKED" (end_id);
CREATE INDEX IF NOT EXISTS session_graph_produced_start_id_idx ON session_graph."PRODUCED" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_produced_end_id_idx ON session_graph."PRODUCED" (end_id);
CREATE INDEX IF NOT EXISTS session_graph_fixed_by_start_id_idx ON session_graph."FIXED_BY" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_fixed_by_end_id_idx ON session_graph."FIXED_BY" (end_id);
CREATE INDEX IF NOT EXISTS session_graph_lesson_in_start_id_idx ON session_graph."LESSON_IN" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_lesson_in_end_id_idx ON session_graph."LESSON_IN" (end_id);
CREATE INDEX IF NOT EXISTS session_graph_same_signature_start_id_idx ON session_graph."SAME_SIGNATURE" (start_id);
CREATE INDEX IF NOT EXISTS session_graph_same_signature_end_id_idx ON session_graph."SAME_SIGNATURE" (end_id);
