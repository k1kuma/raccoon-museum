# Reusable agent prompts

Use these as starting points. Set the scope and schedule for the task, and adjust permissions explicitly. Repository guidance in `AGENTS.md` applies to each task.

## Weekly museum health review

> Review recent Raccoon Museum workflow runs and data freshness. Identify unresolved failures, whether later runs recovered, and any mismatch between the latest completed week and the site. Report evidence, impact, and the smallest sensible next action. If everything is healthy, say so briefly. Do not rerun workflows, modify files or secrets, or push changes.

The repository already has scheduled data, live-score, NFL-schedule, and failure-recovery workflows. Check those before proposing additional automation. A deployment triggered by a push does not itself prove the scheduled Yahoo import succeeded.

## Implement a scoped change

> Implement the requested change in this repository, preserving existing behavior outside its scope. Inspect the relevant code and current worktree first. Use synthetic data for tests, check the affected behavior and failure cases, and report what changed and how it was verified. Do not commit or push unless the task authorizes it.

For league-data work, verify isolation between leagues and distinguish live, finalized, and projected values. For interface work, check keyboard access, responsive layout, and loading or empty states as relevant.

## Quality review

> Review the specified changes for correctness, regressions, accessibility, and missing tests. Prioritize concrete findings with file locations and explain how each could affect users. Distinguish verified defects from risks that need further testing. Do not edit files or push changes unless asked.

## Multi-league compatibility check

> Check the proposed multi-league change against the current Raccoons league and at least one synthetic second league. Verify separate configuration, databases, manager mappings, live snapshots, logos, and generated output. Compare current-league results against a suitable baseline, identifying expected differences. Report what was tested and any remaining assumptions about Yahoo access or league rules.

Avoid putting credentials or private league data in fixtures. Automated scheduling, shared hosting, and commissioner authorization are separate concerns and should not be assumed to exist.
