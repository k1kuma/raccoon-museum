CREATE TABLE IF NOT EXISTS leagues (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    subject TEXT NOT NULL,
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    PRIMARY KEY (subject, league_id)
);
CREATE TABLE IF NOT EXISTS refresh_jobs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_refresh_per_league ON refresh_jobs (league_id)
    WHERE status IN ('queued', 'running');
CREATE TABLE IF NOT EXISTS snapshots (
    league_id BIGINT PRIMARY KEY REFERENCES leagues(id) ON DELETE CASCADE,
    job_id BIGINT NOT NULL REFERENCES refresh_jobs(id),
    data JSONB NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
