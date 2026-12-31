# Museum roadmap

Current baseline: the existing Raccoons museum remains the reference deployment.
The four isolation stages (configuration, independent paths, refreshes and compatibility)
are implemented; the FastAPI/PostgreSQL sample-only prototype and synthetic onboarding
are implemented. See [prototype notes](multi-league-prototype.md), including limitations.

## P3 — outstanding plans

- [x] Add a local synthetic league picker and shared sport/scoring identifiers. See the
  [sport and scoring plan](sport-scoring-plan.md) for the remaining cross-sport work.
- [x] Rehearse demo owner/viewer membership, restricted league reads, bounded worker lease
  recovery and a synthetic basketball standings example. These remain local prototypes.
- [x] Require restricted demo league reads, add sample action audits, worker heartbeats and
  bounded transient retries, sample consolation settings, category/rotisserie fixtures, and
  a synthetic transaction rollback test. These do not establish production readiness.
- [x] Rehearse RLS-restricted existing-league writes, managed identity scopes and sample
  membership checks, worker-process crash recovery, and disposable PostgreSQL backup/restore.
- [ ] Confirm Yahoo's multi-league authorization, historical retention, attribution and
  permitted distribution; owner has contacted Yahoo and is awaiting an answer. Keep
  other leagues sample-only in the meantime.
- [ ] Document privacy/visibility expectations for the legacy public museum and agree
  on a migration from Git-tracked data to private storage before handling other leagues.
- [ ] Harden the synthetic prototype before a private pilot: choose and integrate production
  identity; isolate and review provisioning and worker writes; add independently protected
  durable audits, production monitoring, alerting and measured worker recovery.
- [ ] Once approval and privacy gates are met, evaluate league-member onboarding with
  authorized provider login and accessible league selection; a league ID alone is not
  proof of access. Separate sign-in identity from authorization to read league data.
- [x] Create a synthetic, pre-provisioned reference archive that bypasses onboarding.
  See [reference tenant migration](reference-tenant-migration.md) for the migration gates
  and proposed account/governance model.
- [x] Validate the isolated historical archive in PostgreSQL and rehearse a read-only
  synthetic SQLite historical import, with read-back and conflict checks.
- [x] Extend the synthetic archive to full finalized standings and verify archive-only
  PostgreSQL row-level read isolation with a restricted role.
- [x] Add a mock-tested, managed-identity adapter for the standalone sample historical archive
  and document system design decisions for the portfolio.
- [ ] Choose a production identity provider and review archive account provisioning,
  membership management and audited platform administrator exceptions.
- [ ] Review a limited private historical-museum pilot using approved data, with manual
  onboarding, measured refresh workload and a rollback plan. Keep current museum unchanged.
- [ ] Refresh the existing [season recap plan](season-recap-plan.md) against the implemented
  Wrapped interface; verify finalized data, accessibility, sharing behavior and privacy.
- [ ] Re-evaluate [analytics plan](analytics-plan.md) only after a privacy review. Prefer
  aggregate, minimally identifying usage data; do not enable tracking/replay until reviewed.
- [ ] Maintain the read-only weekly health review. Add narrowly scoped dependency and
  accessibility reviews only where useful; do not duplicate production schedules.
- [x] Enable Dependabot vulnerability alerts, security updates and default CodeQL analysis.
- [x] Review initial Dependabot scan findings and dependency update PRs.
- [x] Prepare conservative dependency maintenance and mitigate the unused native image path.
- [x] Merge the major-framework security upgrade locally.
- [ ] Verify deployment and GitHub alert reevaluation after the framework and parser updates.
  See [dependency security review](dependency-security.md) for the local audit results.
- [ ] Decide on repository license after maintainer review.

## Architecture guardrails

Keep Python statistics modules and Astro/Preact presentation. The existing static
deployment and SQLite data remain unchanged until an explicit migration is verified.
PostgreSQL and the background-job prototype operate only on synthetic sample data.
Use versioned, validated snapshots and independent league contexts. Preserve last-good
results on failures, and require isolation and recovery tests before any hosted change.
