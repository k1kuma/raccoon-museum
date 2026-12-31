# Local multi-league prototype

This is a sample-only experiment alongside the existing museum. It does not read the
Raccoons database, call Yahoo, publish a site, or change the scheduled workflows. The API
and worker use a separate PostgreSQL database; the existing museum still uses SQLite.

This is **not production-ready authentication**. The API accepts locally configured demo
bearer tokens; anyone with a token can act as its mapped demo subject. Keep the service on
localhost, do not use real credentials or private data, and do not expose it to the internet.
Real OAuth, secure session/token storage, production access controls, durable auditability,
and Yahoo approval must be designed before a real-league pilot.

## Setup

Create a dedicated PostgreSQL database whose name ends in `_demo`. Never point this prototype
at a real league's database. For example, on an existing local PostgreSQL server:

```sh
createdb museum_local_demo
```

From the repository root, install the normal and prototype dependencies in a virtual environment:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-service.txt
```

Set a PostgreSQL connection string for the dedicated database and configure two **demo-only**
tokens. Adapt the connection string to your local PostgreSQL installation. These sample tokens
are intentionally public examples and must never protect real data.

```sh
export MUSEUM_SERVICE_DATABASE_URL='postgresql://localhost/museum_local_demo'
export MUSEUM_DEMO_TOKENS='{"sample-token-one-1234567890":"demo-owner-one","sample-token-two-1234567890":"demo-owner-two"}'
.venv/bin/python -m museum_service.setup
```

The setup command creates two demo leagues and maps each to a different demo owner. It is
safe to repeat in the dedicated demo database.

League reads and existing-league mutations require separate, restricted PostgreSQL logins.
For the isolated demo database, a schema owner can provision the roles and grants below; adapt
the schema name if it is not `public`. Configure local login authentication using PostgreSQL's
normal tools, then set `MUSEUM_LEAGUE_READER_DATABASE_URL` and
`MUSEUM_LEAGUE_WRITER_DATABASE_URL` to their respective connections. Never use production data.

```sql
CREATE ROLE museum_demo_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE museum_demo_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO museum_demo_reader, museum_demo_writer;
GRANT SELECT ON leagues, memberships, league_owners, refresh_jobs, snapshots TO museum_demo_reader;
GRANT SELECT ON leagues, memberships, league_owners, refresh_jobs TO museum_demo_writer;
GRANT UPDATE (include_consolation) ON leagues TO museum_demo_writer;
GRANT INSERT (subject, league_id, role), DELETE ON memberships TO museum_demo_writer;
GRANT INSERT (league_id) ON refresh_jobs TO museum_demo_writer;
GRANT INSERT (league_id, actor, action, target) ON demo_audit_events TO museum_demo_writer;
GRANT USAGE ON SEQUENCE refresh_jobs_id_seq, demo_audit_events_id_seq TO museum_demo_writer;
```

Do not grant ownership, bypass privileges, extra table privileges, or membership in privileged
roles. The service checks its role and RLS and refuses access if they are missing or overprivileged.
Tests provision and remove temporary roles. New sample-league creation still uses the separate
schema-owner connection; production provisioning and the worker need their own restricted designs.

Start the API and worker in separate terminals, with the same database environment:

```sh
.venv/bin/uvicorn museum_service.api:app --host 127.0.0.1 --port 8000
```

```sh
.venv/bin/python -m museum_service.worker
```

Open [the local sample onboarding](http://127.0.0.1:8000/demo/onboarding), enter one of
the demo tokens above, and select an accessible fictional league. You can create a second
sample league to exercise the picker. Its first build is queued for the worker. The token
is held only in the page's memory and is not Yahoo authentication. Football supports the existing
sample build; basketball points and the category/rotisserie examples for basketball, baseball,
and hockey are fictional demonstrations, not complete museums or Yahoo rules. See the
[sport and scoring plan](sport-scoring-plan.md).

For example, list the first owner's league and queue a sample refresh:

```sh
curl -H 'Authorization: Bearer sample-token-one-1234567890' http://127.0.0.1:8000/leagues
curl -X POST -H 'Authorization: Bearer sample-token-one-1234567890' http://127.0.0.1:8000/leagues/demo-one/refresh
curl -H 'Authorization: Bearer sample-token-one-1234567890' http://127.0.0.1:8000/leagues/demo-one/jobs
curl -H 'Authorization: Bearer sample-token-one-1234567890' http://127.0.0.1:8000/leagues/demo-one/snapshot
```

Use the second token with `demo-two`. The API returns 404 for another owner's league, including
its jobs and snapshots. A worker claims queued jobs through PostgreSQL, generates a synthetic
SQLite league in a temporary directory using the existing statistics engine, and atomically
stores the finished JSON snapshot and success state. A failed job records a sanitized error and
leaves the last successful snapshot available. Only one queued/running job per league is allowed.

To try the first onboarding step, create a **synthetic** league for the first demo owner:

```sh
curl -X POST -H 'Authorization: Bearer sample-token-one-1234567890' -H 'Content-Type: application/json' \
  -d '{"slug":"my-sample","name":"My Sample League"}' http://127.0.0.1:8000/demo/leagues
```

The endpoint creates the league, assigns its owner and queues its first synthetic refresh in
one transaction. It does not accept a Yahoo league ID or connect to Yahoo. For real onboarding,
the intended flow is Yahoo OAuth authorization followed by a selection from accessible leagues;
a league ID could be an optional lookup, subject to Yahoo approval and access checks.

Demo owners can add or remove a configured demo subject as a viewer through
`POST /demo/leagues/{slug}/members` (JSON `{"subject":"demo-owner-two"}`) and
`DELETE /demo/leagues/{slug}/members/{subject}`. Viewers can read, but cannot refresh or manage
membership. This is a local authorization exercise, not real account provisioning or invitations.

Workers claim jobs with a 15-minute lease and renew it while working. If a worker disappears,
another worker reclaims the job, up to three claims. A fencing token prevents an expired worker
from publishing over a newer result. Explicitly classified temporary errors are retried with
bounded exponential backoff; unknown errors fail immediately. Exhausted jobs preserve the last
successful snapshot. The jobs endpoint reports attempts, heartbeat and next eligible time; this
is basic visibility, not production monitoring or alerting. Workload and recovery tests remain.

Restricted role policies enforce league membership for reads and owner permissions for existing-
league settings, viewer memberships and refresh requests. The write role can append audit events,
but cannot read, modify or delete them. Successful actions generate transactional local audit
records; denied actions, independently protected durable audit storage and production account
management remain. The trusted application sets the database subject and must protect its role
credentials: RLS is not a defense against a compromised backend that can impersonate subjects.
There is no distributed scheduler, live scores, production web UI, or real Yahoo import. A
production implementation needs independent write roles and controls, security review and auditing.

`museum_service.league_api:app` is a separate sample-only identity rehearsal. It has no demo-token
fallback or onboarding endpoint. It requires independently configured `MUSEUM_LEAGUE_IDP_*`
introspection settings, `league:read` or `league:write` scope, an explicitly provisioned membership,
and the restricted database roles above. Provider compatibility is mock-tested only; production
identity provider selection, account lifecycle, invitations, enrollment and security review remain.

The basketball points fixture supports an owner-only consolation setting; changes apply to the
next build and the snapshot records which setting it used. Era-adjusted points remain unimplemented.
Historical sample import validation can show progress with `--progress`; it reports validated seasons,
not an import completed successfully. See [migration notes](reference-tenant-migration.md).

## Integration tests

Create a separate `museum_test_demo` database and install `requirements-dev.txt`. The integration
test creates and removes its own temporary schema inside that database. It refuses any other
database name. Without `MUSEUM_SERVICE_TEST_DSN`, these tests are skipped.

```sh
createdb museum_test_demo
MUSEUM_SERVICE_TEST_DSN='postgresql://localhost/museum_test_demo' .venv/bin/python -m pytest -q tests/test_service.py
```

`tests/test_demo_backup.py` additionally creates two uniquely named disposable databases,
dumps and restores synthetic data, and compares the restored records and RLS setting. PostgreSQL
client tools must be on `PATH` or `MUSEUM_POSTGRES_BIN` must point to their directory. It refuses
to run without the dedicated `museum_test_demo` connection. This does not validate production
backup permissions, data, recovery objectives, routing or operational procedures.

## Pre-provisioned historical reference archive

The Raccoons reference archive is a separate, **fictional** historical fixture. It models
skipping onboarding: a maintainer provisions it once, assigns an initial owner and can then
read it immediately without a provider login or refresh job. It is deliberately not a copy
of the existing museum, does not contain real league records, and cannot invoke the refresh
worker. The archive uses separate tables and the `/archives` namespace, so the existing
sample leagues and refresh behavior are unchanged.

In the dedicated demo database, configure a demo-only token mapped to
`reference-archive-owner` alongside any existing demo tokens, then run:

```sh
.venv/bin/python -m museum_service.reference_archive
```

This initializes the schema and creates the archive and owner in one transaction. Repeating
it does not replace records or restore removed memberships. With the API running locally:

```sh
curl -H 'Authorization: Bearer YOUR_DEMO_REFERENCE_TOKEN' http://127.0.0.1:8000/archives
curl -H 'Authorization: Bearer YOUR_DEMO_REFERENCE_TOKEN' http://127.0.0.1:8000/archives/raccoons-reference
```

Only members may read an archive, and non-members receive 404. No archive creation,
editing or refresh endpoint is exposed. The response has a versioned payload and contains
only fictional, finalized season champions and runners-up. The demo token is not a real
account or a production administrator credential.

See [reference tenant migration](reference-tenant-migration.md) for the historical-only
migration and future account/governance decisions.

For the separate SQLite-to-PostgreSQL synthetic import rehearsal, see the
[historical import runbook](reference-tenant-migration.md#historical-import-rehearsal).

The historical archive also supports a version 2 finalized-standings rehearsal and an
optional [restricted PostgreSQL reader](reference-tenant-migration.md#archive-database-access-boundary).
Demo credentials and the owner-connection fallback remain local-only.
