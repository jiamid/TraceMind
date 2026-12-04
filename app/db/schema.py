ANALYSIS_CONVERSATIONS = """
    CREATE TABLE IF NOT EXISTS analysis_conversations (
        id UUID PRIMARY KEY,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        title TEXT,
        request JSONB NOT NULL,
        events JSONB NOT NULL DEFAULT '[]'::jsonb,
        model_history JSONB NOT NULL DEFAULT '[]'::jsonb
    )
"""

HISTORICAL_ANOMALIES = """
    CREATE TABLE IF NOT EXISTS historical_anomalies (
        id UUID PRIMARY KEY,
        conversation_id UUID REFERENCES analysis_conversations(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        logs JSONB NOT NULL DEFAULT '[]'::jsonb,
        repository_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
        repositories JSONB NOT NULL DEFAULT '[]'::jsonb,
        status VARCHAR(20) NOT NULL DEFAULT 'unfixed',
        last_checked_at TIMESTAMPTZ,
        check_summary TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
"""
