# Agent guidance

## Project

- This is a Yahoo fantasy football museum: Python ingests league data and generates JSON; Astro and Preact render the site. See `README.md` for the data pipeline and current workflows.
- Keep the existing Raccoons league and its scheduled refresh working. Additional leagues must use their own configuration, database, credentials, live data, logos, and generated output. Do not assume all leagues share its scoring or playoff rules.
- Prefer the Yahoo API. Preserve the existing scrape fallback where it already exists; do not add new scraping or bypass access restrictions. Do not expose cookies, OAuth tokens, secrets, or private league data in code, logs, tests, or commits.

## Implementation

- Inspect the relevant code and worktree before editing; preserve unrelated changes. Follow the existing Python, Astro, Preact, and CSS conventions and avoid unnecessary dependencies.
- Keep finalized records separate from live or projected data. Label estimates and incomplete data accurately, and avoid replacing known-good data with incomplete results.
- Keep the site responsive, keyboard accessible, and readable. Maintain focus states, meaningful labels, and reduced-motion support where applicable.
- Use sample or synthetic league data for tests. Do not run commands that overwrite the user's database, live data, manager mappings, or generated site data merely to test a change.

## Verification

- Match checks to the change. For Python or data logic, use `.venv/bin/python -m pytest -q` when the virtual environment is available; add regression coverage for behavior changes and failure paths.
- For site changes, use `npm --prefix site run build`. For interactive or visual changes, check the affected interactions and mobile layout when practical; a successful build alone does not verify behavior.
- CI runs the Python tests, generates sample data and statistics, and builds the site. Its sample/stat commands use default paths: locally, use temporary paths or an isolated checkout so real generated data is not overwritten. Report checks not run and their reason.

## Git and automation

- When asked to commit, use a concise 3–4 word message and Matt Kikuchi's Git identity (`Matt Kikuchi <mattkikuchi@hotmail.com>`). Do not add co-author trailers or another author. Push only when authorized for the task, and inspect remote changes before integrating them.
- Existing GitHub workflows already refresh data, update live scores and schedules, and handle certain failures. Diagnose the current state before adding or running overlapping automation.
- Reusable, optional task prompts are in `docs/agent-prompts.md`; they do not authorize actions on their own.
