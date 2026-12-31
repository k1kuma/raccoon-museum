# Dependency security review — 2026-12-30

## Subsequent parser update

Main now includes the parser dependency update from commit `0853b68`. A fresh local
`npm ci` after that update reports zero npm audit vulnerabilities. The figures and
outstanding parser constraints below describe the earlier review and are retained as
historical context. Confirm GitHub's alert reevaluation and the deployment status separately;
the local audit does not prove either.

## Main maintenance release and framework upgrade

The initial GitHub Dependabot review found 28 npm advisory instances (1 critical, 8 high,
15 moderate, 4 low). The conservative maintenance release deployed successfully and GitHub
closed the fflate alert. The framework update has now been merged locally into `main`,
with release validation still pending. The two sets of dependency versions are shown below:

| Change | Prior deployed maintenance | Merged framework update |
| --- | --- | --- |
| Astro | 5.18.2 (unchanged) | 7.5.4 |
| Image service | Explicit static/no-op configuration | Explicit static/no-op configuration |
| Preact / integration | 11.3.0 / 6.1.7 | 11.3.0 / 6.1.7 |
| Satori / fflate | 0.67.1 / 0.7.5 | 0.67.2 / 0.7.5 |
| Sharp | 0.34.5 | 0.35.6 |
| Zod | 3.25.76 | 4.6.7 |
| Vite | 6.4.6 | 8.4.6 |
| Original advisory instances expected out of affected ranges | 1 | 19 |
| Full application release validation for combined changes | Pending | Pending |

The critical Astro image-processing advisory (#14) is mitigated by removing the unnecessary
native optimization path from the site's configuration, but was **not patched in the prior deployed
lockfile**. The static/no-op setting is defense in depth; do not dismiss the advisory on that
basis. The merged framework lockfile updates the affected dependencies, but its full application
release validation is outstanding. Do not deploy it without that validation.

## Passing routine updates

- Dependabot PR #15's exact npm dependency manifest and lockfile also contain the fflate
  patch from PR #9. Avoid merging their overlapping lockfiles independently.
- PRs #7, #10, #11: update pytest to >=9.2.0, lxml to >=6.2.1, PyYAML to >=6.0.5.
- PRs #6, #8, #17: update GitHub Actions setup-python, setup-node and checkout to v7.
  Only action version references change; workflow schedules, deployment targets and behavior
  remain unchanged. Each of the above PRs had passing test and service-prototype CI at review.

## Verification

- Clean installation of the conservative npm lockfile in an isolated directory succeeded.
- Two focused regression tests passed: explicit static/no-op image configuration and a
  generic Preact prerender fixture. No real league or generated data was used.
- Updated Python packages installed in a temporary directory. All 29 targeted historical
  archive/identity/PostgreSQL tests passed. Workflow YAML parsed successfully.
- Conservative npm audit: 1 critical, 5 high, 6 moderate, 1 low package-level findings.
  These counts include affected ancestors and differ from GitHub advisory instances.
- The framework update also has a successful clean dependency install and the two focused
  checks; its audit has 0 critical, 2 high, 7 moderate package-level findings. The candidate
  requires Node 22.23.4 or later; verify CI runner compatibility before release.
- Full application build, end-to-end checks and deployment verification of the combined
  maintenance changes are not claimed. Existing Dependabot PR CI is a useful but separate
  signal. Monitor main CI following the push.

## Historical frontend release check

The merged lockfile has now passed the historical-only frontend build and HTTP smoke test
(`site/test/historical-frontend.test.mjs`). It copies the real Champions and Archives page
templates into a temporary Astro project, provides fictional finalized standings, and removes
the live component and unrelated navigation from the temporary layout only. It does not
rewrite the real site or generate real league records. All four historical routes return
HTTP 200 with expected content and an unknown route returns 404. All eight Node tests pass
(including visitor preferences and the separate prerender regression). A fresh local npm
audit reports 0 critical, 2 high and 7 moderate package-level findings. GitHub still reports
27 open alerts against the deployed lockfile. This is not an end-to-end browser test or
validation of every route in the existing application.

## Remaining work

| Priority | Original alerts | Status |
| --- | --- | --- |
| P0 | Astro critical #14 | Mitigated by no-op image service; dependency patched in the local merged lockfile; deployed version still affected |
| P1 | Other Astro advisories, Sharp, Zod | Merged locally; release validation needed |
| P1 | domutils #27–28 | Still outstanding even in candidate; patched version 4.1.0 |
| P2 | domutils #23–26, css-what #20–22 | Still outstanding even in candidate; CSS What patched version 8.1.0 |
| P2 | fflate #11 | Patched in conservative lockfile; wait for GitHub alert reevaluation |
| P3 | esbuild #3 | Candidate removes affected dependency |

The remaining parser constraints are from Astro → SVGO 4.1.0 → CSS Select 6 and
CSS What 7, and Astro Preact integration → Preact preset → vite-prerender-plugin →
node-html-parser 6 → CSS Select 5. Both CSS Select lines resolve to DOM Utils 3.2.2;
upgrading to the patched major releases is beyond the parent dependency ranges. Do not
force incompatible overrides or downgrade Astro based on npm audit's automatic suggestion.
Track compatible upstream versions.

Original Dependabot advisory closure can only be confirmed by GitHub reevaluation after
main is pushed. Do not dismiss alerts or merge overlapping stale PRs merely to clear the
queue. Reconcile PRs that have been superseded once GitHub recognizes the updated manifests.

References: [Dependabot alerts](https://github.com/k1kuma/raccoon-museum/security/dependabot),
[critical alert #14](https://github.com/k1kuma/raccoon-museum/security/dependabot/14),
[Astro image service](https://docs.astro.build/en/guides/images/),
[Vite SSR dependency settings](https://vite.dev/config/ssr-options).
