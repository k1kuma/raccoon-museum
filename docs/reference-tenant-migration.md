# Reference tenant migration

## Decision

Treat the existing league as the first pre-provisioned historical archive tenant once
permission and privacy requirements are resolved. No member should be required to repeat
onboarding solely because the archival data moves. Preserve the existing deployment and
its URL until the historical archive is verified; do not assume the current site's full
feature set is included in the archive migration.

The local prototype provides a separate synthetic archive with the slug
`raccoons-reference`. It is a rehearsal, not a real tenant or a production import. Its
read-only historical record contract is intentionally separate from generated snapshots,
live data, projections and refresh processing. The existing visitor preference remains
presentation state, not proof of identity, membership, or authority.

## Account and governance design (not yet implemented)

| Role | Scope | Historical archive responsibility |
| --- | --- | --- |
| Platform administrator | Service | Provision tenants, manage service configuration and resolve access issues |
| League owner | Assigned league | Manage membership and approve historical archive publication |
| Editor | Assigned league | Propose permitted historical record corrections |
| Viewer | Assigned league | Read permitted archive records |

The platform administrator should be provisioned explicitly through a trusted deployment
process after production authentication is implemented, not via self-service signup,
a cookie, a caller-provided role, or a demo token. The maintainer is the intended first
platform administrator. Normal requests should remain tenant-scoped; exceptional access
or overrides require explicit selection of the tenant, a reason, authorization checks and
a durable audit record. Keep an audit trail of actor, target, action, time, reason and result.
Do not expose credentials or private record contents in audit logs. Require stronger
verification for privileged changes and a documented recovery/revocation path. A platform
administrator is not automatically authorized to obtain provider data or bypass consent.

An initial production role model must have tests for privilege escalation, revoked
membership, cross-tenant access, and administrative audit records before deployment.

## Migration gates

The local import now has a transactional rollback test: a synthetic membership-write failure
leaves the pre-existing archive unchanged and does not create the new archive. This verifies one
failure boundary, not a production cutover. A separate disposable PostgreSQL test now dumps and
restores sample league records and verifies that RLS remains enabled; it is not a production backup
or routing rehearsal. For a future approved
cutover, keep the old deployment serving traffic, take and restore-test a backup, import into an
isolated target, compare records and permissions, and switch only after checks pass. On failure,
stop the new importer, keep or restore the prior routing, investigate against the isolated target,
and verify the original deployment and backup before retrying. Record each decision and outcome.

- [x] Establish a synthetic reference-archive tenant with an explicit owner and no onboarding
  or refresh dependency.
- [x] Execute archive integration tests in an isolated PostgreSQL test environment.
- [x] Rehearse a finalized-season SQLite-to-PostgreSQL import using synthetic records;
  validate read-back parity, membership isolation, repeatability and conflict rejection.
- [ ] Obtain provider approval and confirm historical retention, access and privacy expectations.
- [x] Extend the synthetic archive export contract to include complete final standings (v2);
  preserve the v1 archive and verify import parity.
- [x] Verify archive-only PostgreSQL row-level security with a separate restricted reader role,
  including unfiltered queries, revocation and rejection of an owner connection.
- [ ] Confirm the permitted actual historical export contract and validate complete finalized
  records against an approved isolated copy. Do not import live or projected data.
- [ ] Implement reviewed production authentication and database-enforced tenant isolation;
  provision and audit platform administrator and tenant memberships.
- [ ] Rehearse private archival read-only deployment in parallel, check historical parity,
  accessibility, existing visitor preferences and URL compatibility. The cookie must never
  confer authorization or expose a private tenant.
- [ ] Agree on a cutover and rollback plan for the historical archive. Back up the approved
  data, validate rollback before switching traffic, and preserve the existing deployment
  until explicitly authorized to replace it.

## Historical import rehearsal

The importer reads an explicitly selected synthetic museum SQLite copy with `mode=ro` and
requires its existing `meta.is_sample` marker to be `1`. This marker is a development
safety check, not evidence of consent; never change it to bypass the restriction. The
version 1 archive projection includes only the year, champion and runner-up for seasons
marked finished with a complete final ranking. It rejects missing or inconsistent
finalized records and excludes unfinished seasons, personal identifiers, live information
and unrelated records. It does not copy the full SQLite database or generated site outputs.

The import uses a separate fixed rehearsal slug (`raccoons-reference-import`) and an
initial demo owner membership, created atomically. It verifies the stored JSON against
the extracted payload before commit. Identical retries are no-ops; a different payload
is rejected without replacing the previous result. Revoked memberships are not restored
on retry. This is an immutable rehearsal, not a production correction or update interface.

For an isolated synthetic source, run a dry-run first (no PostgreSQL writes), then select
a dedicated `_demo` database and explicitly apply:

```sh
.venv/bin/python -m museum_service.historical_import /path/to/synthetic-copy.sqlite
export MUSEUM_SERVICE_DATABASE_URL='postgresql://localhost/museum_archive_rehearsal_demo'
.venv/bin/python -m museum_service.historical_import /path/to/synthetic-copy.sqlite --apply
```

Create the dedicated database first if it does not exist. The imported archive is readable
through the existing authenticated `/archives/raccoons-reference-import` route by the demo
reference owner. Never point the importer at a real source or production database.

The local rehearsal used a fixture with two finalized seasons and one unfinished season;
PostgreSQL stored exactly two historical records, one membership and no refresh jobs.
The test database uses isolated temporary schemas. The local rehearsal database contains
only sample records and can be removed separately from the existing museum.

No real data import, account creation, production deployment, or routing change is part
of the current prototype.

## Version 2 — finalized standings

The version 2 synthetic contract adds `standings` to each finished season: an ordered
list of `{rank, team}` entries. Every rank from 1 through the expected team count must
exist exactly once, and every team name must be nonblank. No identifiers, score projections,
live results or unrelated rows are exported. The v1 contract remains the default, unchanged.

```sh
.venv/bin/python -m museum_service.historical_import /path/to/synthetic-copy.sqlite --schema-version 2
.venv/bin/python -m museum_service.historical_import /path/to/synthetic-copy.sqlite --schema-version 2 --apply
```

Version 2 uses `raccoons-reference-import-v2`, separate from the v1 rehearsal. The local
rehearsal verified two finalized seasons with three teams each (six standings entries),
left the v1 archive intact, and created zero refresh jobs. This does not imply parity with
real Raccoons data, whose approved scope remains undecided.

## Archive database access boundary

The archive tables now have PostgreSQL SELECT policies based on a transaction-local,
backend-authenticated subject. The optional `MUSEUM_ARCHIVE_READER_DATABASE_URL` configures
a separate reader connection for archive routes only. Its database must be demo-only,
RLS must be active on both tables for that role, and it must not hold write privileges on
either table. The reader transaction is read-only. The provisioning role remains separate
and the schema owner intentionally bypasses RLS for provisioning.

A maintainer must arrange a non-owner, non-superuser, non-BYPASSRLS login with only the
required schema usage and archive SELECT privileges; the setup command does not create
cluster-wide login roles. Verify that no inherited roles or public grants expand access.
The configured reader is only for the trusted application backend, never for end users: an
SQL client holding that credential could set the subject directly. Never let request
headers, cookies, signup metadata or unverified claims set this session variable.
Without the reader DSN, the existing local demo fallback uses application membership checks
only. Neither mode is production authentication. Do not expose either on the internet.

PostgreSQL integration tests use a disposable login with the least privileges needed to
read the test schema, verify that direct unfiltered SELECTs reveal only authorized rows,
verify that unset context reveals no rows, reject writes and an owner DSN, and test live
membership revocation. The test drops its temporary role and schema.

## Production identity decision

Before adding real accounts, choose an identity provider and verify its login and token
validation requirements. Store memberships against a stable verified identity (issuer
plus subject), not a mutable email address, cookie or display name. Provision the initial
platform administrator out of band after verification. Keep normal archive reads
tenant-scoped, require an explicit authorization path for administrative exceptions, and
review audit storage and access revocation before exposing any override. No real platform
admin or production account has been created.

The standalone `museum_service.archive_api:app` now rehearses that boundary using a
managed-provider token introspection adapter. Only a provider supporting authenticated
RFC 7662 introspection with configured issuer, audience, expiry, subject, Bearer token
type and `archive:read` scope is compatible. Configure `MUSEUM_ARCHIVE_IDP_ISSUER`,
`MUSEUM_ARCHIVE_IDP_AUDIENCE`, `MUSEUM_ARCHIVE_IDP_INTROSPECTION_URL`,
`MUSEUM_ARCHIVE_IDP_CLIENT_ID`, `MUSEUM_ARCHIVE_IDP_CLIENT_SECRET` and the restricted
`MUSEUM_ARCHIVE_READER_DATABASE_URL` only in a protected local rehearsal environment.
No provider is selected or connected, and no login UI or auto-enrollment exists.
The adapter has mock-provider tests and the separate read API has a PostgreSQL identity
membership rehearsal. A real provider integration and security review remain gates.
See [system design decisions](system-design.md) for the architecture case study.
