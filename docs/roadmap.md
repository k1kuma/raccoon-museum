# Museum roadmap

Current baseline: the existing Raccoons museum remains the reference deployment.
The four isolation stages (configuration, independent paths, refreshes and compatibility)
are implemented; the FastAPI/PostgreSQL sample-only prototype and synthetic onboarding
are implemented. See [prototype notes](multi-league-prototype.md), including limitations.

## P3 — outstanding plans

- [ ] Confirm Yahoo's multi-league authorization, historical retention, attribution and
  permitted distribution; owner has contacted Yahoo and is awaiting an answer. Keep
  other leagues sample-only in the meantime.
- [ ] Document privacy/visibility expectations for the legacy public museum and agree
  on a migration from Git-tracked data to private storage before handling other leagues.
- [ ] Harden the synthetic prototype before a private pilot: replace demo authentication
  with reviewed access controls, prove isolation at the database and application layers,
  add job recovery/leases, retry bounds, auditing, and safe snapshot publication.
- [ ] Once approval and privacy gates are met, evaluate league-member onboarding with
  authorized provider login and accessible league selection; a league ID alone is not
  proof of access. Separate sign-in identity from authorization to read league data.
- [ ] Review a limited private historical-museum pilot using approved data, with manual
  onboarding, measured refresh workload and a rollback plan. Keep current museum unchanged.
- [ ] Refresh the existing [season recap plan](season-recap-plan.md) against the implemented
  Wrapped interface; verify finalized data, accessibility, sharing behavior and privacy.
- [ ] Re-evaluate [analytics plan](analytics-plan.md) only after a privacy review. Prefer
  aggregate, minimally identifying usage data; do not enable tracking/replay until reviewed.
- [ ] Maintain the read-only weekly health review. Add narrowly scoped dependency and
  accessibility reviews only where useful; do not duplicate production schedules.
- [x] Enable Dependabot vulnerability alerts, security updates and default CodeQL analysis.
- [ ] Review initial scan findings and dependency update PRs.
- [ ] Decide on repository license after maintainer review.

## Architecture guardrails

Keep Python statistics modules and Astro/Preact presentation. The existing static
deployment and SQLite data remain unchanged until an explicit migration is verified.
PostgreSQL and the background-job prototype operate only on synthetic sample data.
Use versioned, validated snapshots and independent league contexts. Preserve last-good
results on failures, and require isolation and recovery tests before any hosted change.
