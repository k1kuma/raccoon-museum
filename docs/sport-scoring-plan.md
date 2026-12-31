# Sport and scoring expansion plan

The first shared vocabulary lives in `museum_service/sports.py`, and the synthetic league
record stores a sport and scoring type independently. These are internal identifiers, not
Yahoo game IDs. Football has its existing synthetic build; basketball has a small, fictional
head-to-head points example with standings, completed sample history and records, not a full
museum or provider implementation. Existing demo leagues default to football; the current
Raccoons site and data are untouched. Invented
head-to-head category and rotisserie examples now exercise basketball, baseball and hockey;
their category definitions and results are fictional, not Yahoo compatibility claims.

## Onboarding

After Yahoo permission and secure sign-in are in place, discover leagues the signed-in member
is authorized to access, display sport and season with each league, and let them select one.
A separate sport step is unnecessary when discovery returns all sports; a sport filter can
help if the list is long. Verify whether Yahoo's discovery needs separate requests per game
or season rather than assuming one request returns everything. A member, not just a
commissioner, may start onboarding subject to provider terms and league visibility rules.
Identify duplicate connections and define how multiple members administer the same museum.

## Shared model

- Distinguish the long-lived museum league from provider league keys, season-specific keys,
  sport, season, competition periods, teams and manager identities. Persist provider IDs and
  provenance separately; never infer identity from a display name.
- Capture the scoring format and its season-specific rules. Head-to-head points, head-to-head
  categories and rotisserie need distinct results and standings models; category leagues may
  count individual categories or award one matchup win. Preserve ties, category direction,
  ratios, minimums, and provider tiebreaks rather than forcing results into football points.
- Model daily lineups, multi-day matchups, irregular schedules, playoffs, byes, and sport-
  specific availability. Scores may be missing, provisional, corrected or final. Persist raw
  provider data alongside normalized, versioned results and include import completeness.
- Define feature capabilities per format. For example, a points leaderboard and the current
  playoff simulator must not run against category or rotisserie results without a suitable
  implementation. Hide unsupported features and explain incomplete history.
- Preserve actual results. Consider era-adjusted points as an opt-in, separately labeled view
  only for comparable points-based seasons, with the baseline, calculation, exclusions and
  version shown. Never change wins; category comparisons need their own design. A separate
  per-league consolation setting must explicitly define which historical totals it affects.

## Delivery gates

1. Finish synthetic football onboarding and verify tenant isolation, identity and worker
   recovery before connecting a real second league. Keep the current museum on its existing
   deployment until a separately verified migration and rollback are ready.
2. Collect authorized, representative provider fixtures and document actual basketball,
   baseball and hockey formats and history availability. Design the versioned model and
   migrations against those fixtures, including football regression and unknown-format cases.
3. Extend the basketball standings example to a second sport and one explicitly supported scoring format end to end, with
   independent schedules, historical imports, feature gates, and cross-league access tests.
   Expand one scoring format at a time; validate results with league members before enabling it.
4. Add category and rotisserie calculations with sport-specific fixtures and edge cases; then
   add further sports using the same contracts. Test corrections, missing seasons, manager
   changes, ties, and partial imports. Measure refresh workload and Yahoo rate limits before
   scaling the service.

Real OAuth, provider permissions, storage/retention terms, secure tokens, privacy, and access
controls remain prerequisites, not features supplied by this local demo.
