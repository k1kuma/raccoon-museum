# Local multi-league prototype

This is a sample-only experiment alongside the existing museum. It does not read the
Raccoons database, call Yahoo, publish a site, or change the scheduled workflows. The API
and worker use a separate PostgreSQL database; the existing museum still uses SQLite.

This is **not production-ready authentication**. The API accepts locally configured demo
bearer tokens; anyone with a token can act as its mapped demo subject. Keep the service on
localhost, do not use real credentials or private data, and do not expose it to the internet.
Real OAuth, secure session/token storage, access controls, auditability, job leases/recovery,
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
is held only in the page's memory and is not Yahoo authentication. Only football with
head-to-head points can be built; see the [sport and scoring plan](sport-scoring-plan.md).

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

This prototype does not yet recover a `running` job if a worker is killed, nor does it have a
distributed scheduler, live scores, a production web UI, or a real Yahoo import. A production implementation
needs worker leases/retries, stronger database-enforced tenant isolation, and end-to-end security
review. Membership checks here are application-level demonstration checks, not a security audit.

## Integration tests

Create a separate `museum_test_demo` database and install `requirements-dev.txt`. The integration
test creates and removes its own temporary schema inside that database. It refuses any other
database name. Without `MUSEUM_SERVICE_TEST_DSN`, these tests are skipped.

```sh
createdb museum_test_demo
MUSEUM_SERVICE_TEST_DSN='postgresql://localhost/museum_test_demo' .venv/bin/python -m pytest -q tests/test_service.py
```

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
