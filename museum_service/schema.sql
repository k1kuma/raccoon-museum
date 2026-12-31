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
ALTER TABLE leagues ADD COLUMN IF NOT EXISTS include_consolation BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS memberships (
    subject TEXT NOT NULL,
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'owner' CHECK (role IN ('owner', 'viewer')),
    PRIMARY KEY (subject, league_id)
);
ALTER TABLE memberships ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'owner' CHECK (role IN ('owner', 'viewer'));
CREATE TABLE IF NOT EXISTS league_owners (
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    PRIMARY KEY (league_id, subject),
    FOREIGN KEY (subject, league_id) REFERENCES memberships(subject, league_id) ON DELETE CASCADE
);
-- Backfill the already provisioned demo owners; never create a membership here.
INSERT INTO league_owners (league_id, subject)
    SELECT league_id, subject FROM memberships WHERE role = 'owner' ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS refresh_jobs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    heartbeat_at TIMESTAMPTZ
);
ALTER TABLE refresh_jobs ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE refresh_jobs ADD COLUMN IF NOT EXISTS lease_token UUID;
ALTER TABLE refresh_jobs ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ;
ALTER TABLE refresh_jobs ADD COLUMN IF NOT EXISTS available_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE refresh_jobs ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS one_active_refresh_per_league ON refresh_jobs (league_id)
    WHERE status IN ('queued', 'running');
CREATE TABLE IF NOT EXISTS snapshots (
    league_id BIGINT PRIMARY KEY REFERENCES leagues(id) ON DELETE CASCADE,
    job_id BIGINT NOT NULL REFERENCES refresh_jobs(id),
    data JSONB NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS demo_audit_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    league_id BIGINT NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Restricted readers see only their own membership and associated demo data.
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE league_owners ENABLE ROW LEVEL SECURITY;
ALTER TABLE leagues ENABLE ROW LEVEL SECURITY;
ALTER TABLE refresh_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE snapshots ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS memberships_read ON memberships;
CREATE POLICY memberships_read ON memberships FOR SELECT
    USING (subject = current_setting('museum.league_subject', true) OR EXISTS
        (SELECT 1 FROM league_owners o WHERE o.league_id = memberships.league_id));
DROP POLICY IF EXISTS league_owners_read ON league_owners;
CREATE POLICY league_owners_read ON league_owners FOR SELECT
    USING (subject = current_setting('museum.league_subject', true));
DROP POLICY IF EXISTS leagues_read ON leagues;
CREATE POLICY leagues_read ON leagues FOR SELECT USING (EXISTS
    (SELECT 1 FROM memberships m WHERE m.league_id = leagues.id));
DROP POLICY IF EXISTS refresh_jobs_read ON refresh_jobs;
CREATE POLICY refresh_jobs_read ON refresh_jobs FOR SELECT USING (EXISTS
    (SELECT 1 FROM memberships m WHERE m.league_id = refresh_jobs.league_id));
DROP POLICY IF EXISTS snapshots_read ON snapshots;
CREATE POLICY snapshots_read ON snapshots FOR SELECT USING (EXISTS
    (SELECT 1 FROM memberships m WHERE m.league_id = snapshots.league_id));
DROP POLICY IF EXISTS leagues_owner_update ON leagues;
CREATE POLICY leagues_owner_update ON leagues FOR UPDATE USING (EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = leagues.id)) WITH CHECK (EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = leagues.id));
DROP POLICY IF EXISTS memberships_owner_insert ON memberships;
CREATE POLICY memberships_owner_insert ON memberships FOR INSERT WITH CHECK (role = 'viewer' AND EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = memberships.league_id));
DROP POLICY IF EXISTS memberships_owner_delete ON memberships;
CREATE POLICY memberships_owner_delete ON memberships FOR DELETE USING (role = 'viewer' AND EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = memberships.league_id));
DROP POLICY IF EXISTS refresh_jobs_owner_insert ON refresh_jobs;
CREATE POLICY refresh_jobs_owner_insert ON refresh_jobs FOR INSERT WITH CHECK (EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = refresh_jobs.league_id));
ALTER TABLE demo_audit_events ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS demo_audit_owner_insert ON demo_audit_events;
CREATE POLICY demo_audit_owner_insert ON demo_audit_events FOR INSERT WITH CHECK (
    actor = current_setting('museum.league_subject', true) AND EXISTS
    (SELECT 1 FROM league_owners o WHERE o.league_id = demo_audit_events.league_id));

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
