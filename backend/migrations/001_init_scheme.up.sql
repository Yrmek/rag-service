-- migrations/001_init_scheme.up.sql

CREATE TABLE sessions (
    id UUID PRIMARY KEY,
    test_results JSONB DEFAULT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE messages (
    id SERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL,
    content TEXT NOT NULL,
    search_query TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roadmap_dates (
    id SERIAL PRIMARY KEY,
    event_date DATE NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE admission_scores_yearly (
    id SERIAL PRIMARY KEY,
    year SMALLINT NOT NULL,
    program VARCHAR(255) NOT NULL,
    budget_min SMALLINT,
    paid_min SMALLINT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT admission_scores_yearly_year_program_key UNIQUE (year, program)
);

CREATE TABLE admission_scores_snapshots (
    id SERIAL PRIMARY KEY,
    year SMALLINT NOT NULL,
    program VARCHAR(255) NOT NULL,
    budget_min SMALLINT,
    paid_min SMALLINT,
    recorded_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE question_clusters (
    id SERIAL PRIMARY KEY,
    label TEXT NOT NULL,
    count INTEGER DEFAULT 1,
    last_seen TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    status TEXT DEFAULT 'open'
);

CREATE TABLE unanswered_questions (
    id SERIAL PRIMARY KEY,
    session_id TEXT,
    query TEXT NOT NULL,
    rewritten TEXT,
    rag_score DOUBLE PRECISION,
    route TEXT,
    rag_subs JSONB,
    web_subs JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    status TEXT DEFAULT 'new',
    cluster_id INTEGER REFERENCES question_clusters(id) ON DELETE SET NULL
);

CREATE INDEX idx_messages_session_id ON messages (session_id);
CREATE INDEX idx_snapshots_year_program_recorded ON admission_scores_snapshots (year, program, recorded_at);
CREATE INDEX idx_unanswered_cluster_id ON unanswered_questions (cluster_id);
CREATE INDEX idx_unanswered_status_created_at ON unanswered_questions (status, created_at DESC);


SELECT setval('admission_scores_yearly_id_seq', (SELECT MAX(id) FROM admission_scores_yearly));