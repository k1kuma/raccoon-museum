# Dependency security review — 2026-12-30

## Status

Local remediation candidate on `security/dependabot-remediation`, based on the latest
remote `main` at review time. No deployment, merge, push, or alert dismissal has occurred.
The live site still has all 28 open GitHub Dependabot alerts at the time of review.

## P0/P1 remediation candidate

| Package | Before | Candidate | Original advisory coverage |
| --- | --- | --- | --- |
| Astro | 5.18.2 | 7.5.4 | 13 alerts (including critical #14) |
| Sharp | 0.34.5 | 0.35.6 | 3 high alerts |
| Zod | 3.25.76 | 4.6.7 | 1 high alert |
| esbuild | 0.27.7 / 0.25.12 | Removed by dependency upgrade | 1 low alert |
| fflate | 0.7.3 | 0.7.5 | 1 moderate alert |
| Vite | 6.4.6 | 8.4.6 | Ancestor/framework compatibility update |

The lockfile candidate combines the relevant portions of Dependabot PRs #16, #14, #13,
#9 and #15 rather than trying to merge overlapping lockfile changes independently. The
candidate would take 19 of the 28 original advisory instances out of their affected version
ranges. GitHub can only confirm closure after a validated update reaches the default branch.

The critical Astro alert involves the default native image optimization service. The
museum config now explicitly declares static output and Astro's no-op image service. This
reduces unnecessary image-processing exposure and is defense in depth, not a substitute for
a patched dependency. The known Preact compatibility regression was reproduced in an
isolated generic fixture. The Vite `prerender` environment needs its own `noExternal` rule
for the compatibility-transformed packages; the existing `ssr` rule remains unchanged.

## Verification and limitation

- Clean npm installation of the candidate lockfile in a temporary directory succeeded.
- Two focused dependency tests passed (static/no-op image config and isolated Preact
  prerender with the dependency compatibility rule), using Node 24.18.0.
- Candidate npm audit: 0 critical, 2 high, 7 moderate, 0 low package-level findings.
  npm audit's package-level aggregation is different from GitHub's advisory-instance count.
- The existing CI configuration selects Node 22; the candidate Astro release requires
  Node 22.23.4 or newer. Verify the runner's resolved version before accepting a full build.
- The full application build and end-to-end checks have not been run for the candidate.
  No live/generated data or real league data was used. This is a local dependency-security
  candidate only, not a verified production repair. Do not merge until release checks pass.

## Remaining original advisories

| Package | Candidate | Advisories | First patched version | Status |
| --- | --- | --- | --- | --- |
| domutils | 3.2.2 | #23–28 (2 high, 4 moderate) | 4.1.0 | Outstanding |
| css-what | 6.2.2 / 7.0.0 | #20–22 (3 moderate) | 8.1.0 | Outstanding |

The remaining packages are pulled through two chains:

- Astro → SVGO 4.1.0 → CSS Select 6 and CSS What 7.
- Astro Preact integration → Preact preset → vite-prerender-plugin → node-html-parser 6 → CSS Select 5.

Both CSS Select lines currently resolve to DOM Utils 3.2.2. The patched DOM Utils and CSS
What releases are major upgrades beyond the supported ranges of the current parents.
Avoid `npm audit fix --force`, manual lockfile fabrication or indiscriminate overrides;
re-evaluate compatible upstream versions and their security advisories before proceeding.

## Next actions

1. Keep the unvalidated candidate separate from production; independently review the full
   release checks in an approved environment, then recheck GitHub's alerts after release.
2. Prioritize the remaining two high DOM Utils advisories and track compatible parent
   updates; do not dismiss them just because the site is static.
3. Review routine Python and GitHub Actions Dependabot PRs separately. They are not part
   of the original 28 npm alerts. No dependency PR was merged during this review.
4. Re-run npm audit and Dependabot review as versions and upstream dependencies change.

References: [Dependabot alerts](https://github.com/k1kuma/raccoon-museum/security/dependabot),
[critical Astro alert #14](https://github.com/k1kuma/raccoon-museum/security/dependabot/14),
[Astro image service docs](https://docs.astro.build/en/guides/images/),
[Vite SSR dependency options](https://vite.dev/config/ssr-options).
