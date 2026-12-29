# Security policy

The maintained version is the current default branch. The public museum is a historical
league exhibit; the multi-league service is a local, synthetic-data prototype and not
approved for internet deployment.

## Reporting an issue

Use the repository's [private vulnerability reporting](https://github.com/k1kuma/raccoon-museum/security/advisories/new)
to report security concerns. Include affected components, safe reproduction steps using
sample data, and expected versus observed behavior. Never include live credentials,
OAuth tokens, session cookies, private league data, or exploit details in a public issue.

Please avoid accessing other leagues, testing against other users' data, or disrupting
the live museum. Maintainers review reports and coordinate disclosure after remediation;
there is no guaranteed response SLA.

## Automated review

GitHub Dependabot alerts and security-update pull requests, secret scanning/push
protection, and default CodeQL analysis are enabled. Review findings and changes before
merging; automated scans do not establish that the project is secure.

## Data boundaries

The existing public museum's historical data is a legacy exception. New league data and
credentials must remain private by default. See [data and privacy review](docs/data-privacy.md).
