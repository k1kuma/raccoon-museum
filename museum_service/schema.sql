CREATE TABLE IF NOT EXISTS leagues (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name TEXT NOT NULL,
    sport TEXT NOT NULL DEFAULT 'football',
    scoring_type TEXT NOT NULL DEFAULT 'head_to_head_points'
);
-- Upgrade existing synthetic demo databases without changing their football data.
ALTER TABLE leagues ADD COLUMN IF NOT EXISTS sport TEXT NOT NULL DEFAULT 'football';
ALTER TABLE leagues ADD COLUMN IF NOT EXISTS scoring_type TEXT NOT NULL DEFAULT 'head_to_head_points';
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

-- Historical archives have no refresh jobs and are independent of demo onboarding.
CREATE TABLE IF NOT EXISTS archive_tenants (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name TEXT NOT NULL,
    historical_data JSONB NOT NULL,
    provisioned_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS archive_memberships (
    subject TEXT NOT NULL,
    archive_id BIGINT NOT NULL REFERENCES archive_tenants(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'viewer')),
    PRIMARY KEY (subject, archive_id)
);

-- Read policies for a dedicated non-owner, SELECT-only archive API role.
-- The trusted backend sets this subject transaction-locally after authentication.
-- The schema owner remains a separate provisioning role and bypasses RLS by design.
ALTER TABLE archive_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE archive_tenants ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS archive_memberships_read ON archive_memberships;
CREATE POLICY archive_memberships_read ON archive_memberships FOR SELECT
    USING (subject = current_setting('museum.archive_subject', true));
DROP POLICY IF EXISTS archive_tenants_read ON archive_tenants;
CREATE POLICY archive_tenants_read ON archive_tenants FOR SELECT
    USING (EXISTS (SELECT 1 FROM archive_memberships m
                   WHERE m.archive_id = archive_tenants.id
                     AND m.subject = current_setting('museum.archive_subject', true)));
