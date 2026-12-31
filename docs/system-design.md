# Fantasy Football Museum — system design decisions

A portfolio-oriented architecture case study for the Fantasy Football Museum. This document
explains the engineering decisions behind a working single-league historical museum and an
incremental, sample-only systems experiment for a multi-tenant archive.
It distinguishes deployed capability, locally verified prototypes, and proposed work.

## Executive summary

The project started as a single-league historical museum: preserve league history and turn
structured records into browseable exhibits. The architecture favors a low-operational-cost
static site with a batch data pipeline. As the project evolved, a second question emerged:
can the historical archive be reused for multiple leagues without making the existing league
re-onboard or risking its data and availability?

The approach is an incremental migration, not a rewrite: isolate league configuration, retain
the original deployment, define a small versioned archival contract, validate migration with
synthetic data, and introduce identity and tenant boundaries before a private pilot.

## Scope and status

| Capability | Status |
| --- | --- |
| Python ingestion/statistics pipeline and Astro/Preact static presentation | Existing deployment |
| SQLite storage and generated JSON exhibits | Existing deployment |
| Scheduled batch publication, cached historical fetches | Existing deployment |
| Browser-local visitor display preference | Existing deployment; not authentication |
| League-specific configuration, paths and data boundaries | Implemented |
| FastAPI and PostgreSQL sample archive | Locally verified prototype |
| Pre-provisioned reference archive with explicit membership | Locally verified prototype |
| Versioned historical migration and full final-season standings | Locally verified using synthetic data |
| Archive-only PostgreSQL row-level read isolation | Verified with a restricted disposable role |
| Managed identity adapter and separate read-only archive API | Implemented; mock-provider tested |
| League selection and fictional multi-sport scoring examples | Local sample prototype only |
| League membership, restricted reads and existing-league writes | RLS-tested locally; provisioning and worker writes remain privileged |
| Managed identity scopes for sample league reads and refresh requests | Separate sample API; mock-provider tested |
| Leased worker recovery and synthetic PostgreSQL backup/restore | Locally tested; no production recovery guarantees |
| Real identity-provider connection, actual legacy data import, tenant administration | Not implemented/deployed |

## Architecture

### Current museum — batch publication

```mermaid
flowchart LR
    A[Authorized source data] --> B[Python ingestion]
    B --> C[(SQLite historical records)]
    C --> D[Statistics and exhibit generation]
    D --> E[Versioned site outputs]
    E --> F[Astro static build]
    F --> G[GitHub Pages]
    H[GitHub Actions] --> B
```

A relatively small dataset and mostly read-oriented usage make a static publication model
appropriate. Precomputation removes the need to run a request-time application server for every
visitor. The primary trade-off is freshness: publication depends on a successful batch run.
Historical records are independent of transient in-progress information, and the last successful
build remains available when a publication attempt fails.

### Historical archive — migration target prototype

```mermaid
flowchart LR
    A[Isolated synthetic SQLite copy] --> B[Read-only projection and validation]
    B --> C[(PostgreSQL archive and membership tables)]
    D[Managed identity provider] --> E[Standalone FastAPI archive reader]
    E --> F[Restricted reader role and RLS]
    F --> C
    G[Trusted provisioning process] --> C
```

The diagram shows the target identity connection; its provider is not yet configured. The
archive API mounts only historical read routes. It is intentionally separate from onboarding,
refresh processing, and unrelated capabilities in the original museum and demo service.

### Multi-league demo — local synthetic service

```mermaid
flowchart LR
    A[Demo user or mock identity] --> B[Sample league API]
    B --> C[Restricted reader and writer roles]
    C --> D[(Demo PostgreSQL: leagues, memberships, jobs, snapshots)]
    E[Privileged sample provisioning and worker] --> D
    E --> F[Fictional sport and scoring fixtures]
    G[Disposable backup and restore rehearsal] -.-> D
```

This is an isolation experiment, not the deployed site. RLS scopes league reads and existing-
league mutations; the trusted backend assigns the database subject. The worker and new-league
provisioning still use the schema-owner connection. Successful sample actions are recorded in
transactional audit rows that the restricted writer cannot read or change, but the logs are not
independently protected or a production audit solution. The worker uses renewable leases, fencing,
bounded retries for classified errors, and retains the last successful snapshot. Identity-provider
connections, real account management, least-privilege provisioning and worker access, monitoring,
and production backup/restore remain unimplemented. Basketball history and category/rotisserie
examples are invented data, not evidence of support for actual provider scoring rules.

## Architecture decision records

### ADR-001 — Batch-generated site rather than request-time rendering

**Status:** Implemented in the existing museum.

**Context:** The original product is read-heavy, with historical exhibits changing in batches.

**Decision:** Generate JSON from SQLite and build static pages with Astro. Publish the build
through the existing GitHub Actions workflow.

**Alternatives:** A server-rendered application with database queries per request; a client-side
application fetching an API for all views.

**Trade-offs:** Simple hosting and reproducible builds versus batch freshness and build-time
cost. As personalized/private features become important, a separate authenticated API becomes
necessary rather than exposing private data in static assets.

### ADR-002 — Keep the existing deployment operational during migration

**Status:** Implemented as a migration constraint; production cutover not performed.

**Decision:** Introduce the service alongside the working site. Isolate tenant configuration,
credentials, storage and outputs. Preserve the original URL and deployment until approved
historical parity, security, and rollback have been demonstrated.

**Trade-offs:** Temporary duplication and maintenance overhead versus reducing migration risk.
The repository contains both the established static museum and the service prototype during
this period; the prototype is not a replacement in production.

### ADR-003 — PostgreSQL for historical archive tenancy

**Status:** Locally verified with PostgreSQL.

**Decision:** Store tenant records and membership relationships in dedicated archive tables.
Keep the provisioning path separate from read operations. Reuse the existing Python stack
rather than introduce a second backend language.

**Alternatives:** One SQLite file per tenant; a shared SQLite database; a document store.

**Trade-offs:** PostgreSQL introduces database operations, migrations and access-role management,
but provides transactional writes, relationships and row-level policy enforcement. No scale
benchmark or production availability claim is made.

### ADR-004 — Versioned, minimized historical snapshots rather than copying the entire source

**Status:** Implemented and tested with synthetic records.

**Decision:** Read a synthetic SQLite copy in read-only mode, validate completeness of finalized
seasons, and publish a versioned JSON snapshot transactionally. Version 1 includes season
champion and runner-up; version 2 adds every finalized rank and team name. Keep unfinished
seasons, personal identifiers and unrelated attributes out of the archive. Preserve v1 results
when rehearsing v2, reject conflicting imports, and treat identical retries as no-ops.

**Trade-offs:** JSONB makes the small read-oriented contract flexible and portable, but larger
or independently editable historical datasets may warrant normalized tables. That choice should
follow the approved record scope and measured access patterns, not premature optimization.

### ADR-005 — Grandfather the reference tenant

**Status:** Synthetic pre-provisioning implemented; actual league migration pending.

**Decision:** Provision the reference archive and its initial owner through a trusted setup
process instead of requiring the existing league to onboard again. Do not equate a display
preference or existing league identifier with a verified account or access right.

**Trade-offs:** A controlled administrative path reduces friction and preserves continuity, but
requires explicit membership assignment rather than assuming authorization from legacy usage.

### ADR-006 — Separate identity, membership and data authorization

**Status:** Archive-only adapter implemented and mock-tested; provider selection pending.

**Decision:** Prefer a managed provider over a custom password system. The archive prototype
implements OAuth token introspection (RFC 7662) for providers supporting the required claims.
Accept only an active access token for the configured issuer, audience and archive-read scope,
within its validity period. Derive a namespaced membership key from verified issuer and subject,
not email, display name or caller-supplied role. Keep provider credentials on the backend.
No demo-token fallback or automatic membership enrollment exists in the standalone read API.

**Trade-offs:** A managed provider reduces custom authentication work, but introduces a dependency
on provider availability and compatibility. The current rehearsal does not cache introspection
results, so each read has an additional network dependency. Provider-specific integration,
identity lifecycle, failure handling and sign-in UX remain to be verified. Not every OIDC
provider offers the chosen introspection contract; choose a compatible provider or use its
reviewed access-token verification integration instead.

### ADR-007 — Defense-in-depth tenant isolation

**Status:** Verified in an isolated PostgreSQL test environment.

**Decision:** Apply membership filtering in the API and RLS on archive tables. Use a dedicated
non-owner, non-BYPASSRLS, SELECT-only database role and a transaction-scoped authenticated subject.
The standalone API fails closed if no restricted reader is configured. Provisioning uses a
separate database role. Ordinary users cannot set the database subject, create roles or bypass
membership via headers or cookies. Unauthenticated direct queries under the restricted test
role return no archive rows when no subject context is provided.

**Trade-offs:** RLS adds defense against missing tenant predicates, not immunity to a compromised
backend. The backend is trusted to set the subject; its database credential must remain private.
Review inherited privileges and production deployment configuration before real data is served.

### ADR-008 — Explicit platform administration, not universal implicit access

**Status:** Proposed; no global admin account or override API has been created.

**Decision:** Separate platform administrator from league owner/editor/viewer roles. Provision
administrator identity out of band after verification; keep ordinary reads tenant-scoped.
Exceptional access or membership overrides should require a specified tenant, authorization,
reason and durable audit record. Administrative authority does not override provider consent.

**Trade-offs:** More governance and audit work versus traceability, least privilege and easier
revocation. The prototype only implements archive owner/viewer membership for reading; editor
and platform admin workflows remain future work.

## Reliability and testing strategy

- Use a synthetic source and isolated test schema; do not modify the real league database to test migration.
- Validate schema version, complete final rankings, and truthful sample labeling before import.
- Import records and initial membership in one transaction; read back before commit.
- Preserve last-good immutable rehearsal results on conflict; identical retries are no-ops.
- Integration-test membership isolation, revocation, RLS with unfiltered queries, and restricted-reader configuration.
- Mock provider responses for active/inactive tokens, issuer/audience mismatches, expiry, scope and stable subject mapping.
- Track provider integration, production threat modeling, backup/restore, operational monitoring and performance testing as outstanding; do not claim an SLA or production-grade security review.

The local v2 rehearsal imported two finalized sample seasons with six standings entries and no
refresh jobs. This demonstrates the migration mechanism, not real-league parity or capacity.

## Interview talking points

1. **Why static first?** Match infrastructure to a read-heavy, batch-updated historical product instead of immediately paying for a full-time backend.
2. **Why incremental migration?** Preserve a working deployment and validate a narrow, reversible service boundary before switching traffic.
3. **Why distinguish identity from membership?** A valid user identity proves who made a request, not what league records that user may access.
4. **Why database isolation as well as API filtering?** Reduce the impact of a forgotten tenant filter, while retaining an explicitly trusted backend boundary.
5. **What would you do differently at higher scale?** Measure build latency, request latency, database load and tenant sizes before selecting caching, normalization or horizontal scaling.
6. **What is deliberately unfinished?** Provider compatibility, approved historical data scope, actual account provisioning, audit workflows, private-pilot validation and production cutover.

## Related documentation

- [Repository roadmap](roadmap.md)
- [Sample service prototype](multi-league-prototype.md)
- [Reference tenant migration](reference-tenant-migration.md)
- [Data and privacy review](data-privacy.md)
- [Repository security policy](../SECURITY.md)
- [OAuth 2.0 Token Introspection (RFC 7662)](https://www.rfc-editor.org/rfc/rfc7662.html)
