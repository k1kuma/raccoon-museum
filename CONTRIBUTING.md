# Contributing

Read [AGENTS.md](AGENTS.md) for coding conventions, data isolation, tests and Git rules.
Use [the roadmap](docs/roadmap.md) to choose a scoped change. Keep unrelated changes separate.

- Use synthetic data or an isolated temporary copy when testing. Never commit credentials,
  private league data, or generated snapshots.
- Run Python tests and frontend tests/build before opening a PR. Use the dedicated demo
  PostgreSQL database for integration tests; see [prototype instructions](docs/multi-league-prototype.md).
- Include a short description, verification evidence, and known limitations.
- Review dependency updates before merging; do not auto-merge changes.
- Report security concerns privately via [SECURITY.md](SECURITY.md).
- Preserve the running museum and published historical records; changes to public
  visibility, data retention or deployment require explicit maintainer review.

No open-source license has been selected. Public visibility does not by itself grant
permission to redistribute source or third-party data/assets.
