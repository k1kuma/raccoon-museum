# Data and privacy review

## Legacy public museum

A read-only schema review found the tracked SQLite database includes team names, manager
identifiers and nicknames, logo URLs, historical league/matchup results, roster/draft data,
transactions and metadata. The metadata keys are sample status, last ingest and source.
No dedicated credential column was found; this is not a complete secret scan or consent review.

The public repository also tracks the manager mapping and copied logos. GitHub history,
clones and deployed static files may contain historical copies. Removing a file from
the latest commit alone would not remove those copies.

**Do not delete, rewrite history, or remove the live database as housekeeping.** The
existing scheduled workflow publishes from that database and a removal could interrupt
the working museum. The maintainer should confirm permission to retain and publish
each data category, including identifying fields and logos, and review Yahoo's terms.
If any data needs removal, first agree on a private storage/migration and disclosure
plan, test parity on a private copy, and coordinate removal of published artifacts.

## Required boundary for new leagues

Use only synthetic data in development; never commit another league's data,
credentials, manager mapping, generated output or logos. The existing .gitignore
and CI tracked-file check preserve this distinction, including rejecting new SQLite files outside the legacy allowlist. Real-league access and retention
must be approved before a pilot. Define explicit viewing permissions and data
minimization; no public museum by default. Private storage, revocation, backup and
deletion are prerequisites for a hosted pilot.

## Visitor preference

The "Visiting as" selection is a display preference, not authentication. The first-party
cookie stores only the selected display ID, is scoped to the museum path, expires
after 180 days, and is cleared by choosing Just visiting. No tracking or third-party
request is added. The existing browser-local preference remains a fallback.
