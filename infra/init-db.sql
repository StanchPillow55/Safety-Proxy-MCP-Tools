-- Safety-Proxy database schema
-- Partner A responsibility but included for completeness

CREATE TABLE IF NOT EXISTS decisions (
    id SERIAL PRIMARY KEY,
    ts TIMESTAMP NOT NULL DEFAULT NOW(),
    agent_id VARCHAR(255) NOT NULL,
    tool VARCHAR(255) NOT NULL,
    op VARCHAR(100) NOT NULL,
    allow BOOLEAN NOT NULL,
    rules_hit TEXT[],
    model_scores JSONB,
    latency_ms INTEGER,
    trace_id VARCHAR(64),
    span_id VARCHAR(32),
    policy_sha256 VARCHAR(64),
    args JSONB,
    user_ctx JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_decisions_ts ON decisions(ts);
CREATE INDEX idx_decisions_agent_id ON decisions(agent_id);
CREATE INDEX idx_decisions_tool ON decisions(tool);
CREATE INDEX idx_decisions_allow ON decisions(allow);
CREATE INDEX idx_decisions_trace_id ON decisions(trace_id);

-- Create view for recent denials
CREATE VIEW recent_denials AS
SELECT *
FROM decisions
WHERE allow = FALSE
ORDER BY ts DESC
LIMIT 100;
