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
