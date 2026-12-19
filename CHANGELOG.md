# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to
follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **`encore sync` answered an unreachable Plex server with a Python
  traceback.** A mistyped address or a server that was off reached the
  operator as a raw `requests` `ConnectionError` stack, found while testing
  `docs/run-it-daily.md` on 2026-12-19. Connecting now raises
  `PlexConnectionError`, whose message names the server address and the kind of
  failure and never the token: `encore sync` prints that one line and exits 1,
  a refused token says to run `encore plex configure` again, and the scheduled
  sync records the failure for `encore doctor` instead of letting it escape to
  APScheduler.
- **The container image did not contain the dependencies the project tests
  and the release SBOM lists.** The Dockerfile's build stage ran `pip install .`,
  which resolves `pyproject.toml`'s lower bounds against PyPI at build time and
  never reads `uv.lock`. Measured 2026-12-19, the image carried sqlalchemy
  2.1.10, uvicorn 0.58.0 and websockets 17.4 against older locked releases, so
  the tested environment, the SBOM `release.yml` generates from
  `uv sync --locked --no-dev`, and the shipped image were three different sets.
  The build stage now exports the lock with `uv export --locked --no-dev`,
  installs it with `pip install --require-hashes`, and installs encore itself
  with `--no-deps`; uv comes from its own digest-pinned image and stays out of
  the runtime stage. A rebuilt image's `pip freeze` now equals the lock exactly,
  except two Windows-only packages. `tests/test_published_claims.py` fails if
  any of those four properties is dropped.
- **Main went red while the repository sat archived, with no commit to blame.**
  Three things moved under it between 2026-10-21 and 2026-12-19. A watch-engine
  test dated its "upcoming" release 2026-12-01 against the real clock, so it
  stopped being upcoming on that day; it is now dated 60 days past today. The
  audit found advisories in `filelock` 3.29.5, `msgpack` 1.2.1 and `oauthlib`
  4.0.0 (dev and transitive dependencies), now 4.7.0, 1.2.4 and 4.0.1.
  ShellCheck 0.12 flagged `printf | grep -q` in `scripts/semgrep-test-gate.sh`
  (SC2337): under `pipefail`, `grep -q` can exit early and kill `printf` with
  SIGPIPE, so the "semgrep ran no unit tests" check could read clean exactly
  when the bad text was present. It now uses a here-string. The Semgrep `uvx`
  calls also pin `--python 3.12`, because on a host whose default interpreter
  is newer than any Semgrep wheel, uvx built Semgrep from source without its
  engine and the scan could not start.
- **The weekly full-history secret scan was red on two placeholder URLs, and
  the only built-in ways to clear it would have narrowed it.** PR #76 documented
  and tested the rule that a MusicBrainz base URL carrying userinfo is refused.
  It did that with two placeholder credential URLs, one in
  `docs/self-hosted-mirror.md` and one in `tests/test_endpoints.py`, and quoted
  one of them again in its own squash-commit message. TruffleHog's URI detector
  reported all of them from 2026-09-13 on: 7 unverified findings across `df7ada8`
  on main and `0bc6fff` on the unmerged `feat/self-hosted-mirror-endpoints`.
  Verification failed with "no such host" for each one, and none is a real
  credential. TruffleHog itself can narrow a scan only by detector, by path or
  by a starting commit. Excluding the URI detector stops the search for URL
  credentials in every file. A path exclusion stops scanning two files forever,
  and still leaves the commit-message finding red, because a commit message has
  no path. A scan base drops every commit before #76. So the scan now runs
  unfiltered and `scripts/trufflehog_gate.py` grades its JSON output against
  `.github/trufflehog-allowlist.toml`. An entry there is one detector, one full
  commit SHA, one path ("" for the commit message) and the SHA-256 of one
  matched value. A neighboring commit, file or value fails. So does a scan
  that errored, read zero chunks, or reports a verdict its output does not back.
  The tier (`verified,unknown,unverified`), the Lob-only detector exclusion and
  the TruffleHog version (3.95.8, now also pinned by digest) are unchanged. At
  HEAD, the doc example is now a `<user>:<password>@<host>` template. The test
  fixture, which needs a real password to prove the refusal never echoes it,
  carries TruffleHog's inline ignore tag, and a test counts every such tag in
  the repository.

- **The Stage 9 CVE gate graded a Docker layer cache instead of the tree, and
  blocked pushes CI would have accepted.** `make container-build` ran a plain
  `docker build`. On CI that is honest by accident: an ephemeral runner has no
  image store and no BuildKit layer cache, so `FROM python:3.12-slim` is resolved
  from the registry and the Dockerfile's `apt-get update && apt-get upgrade -y`
  runs against Debian's archive as it stands that minute. On a contributor's
  machine neither cache expires on the thing that moves — the tag resolves to
  whatever copy is already local, and the apt layer's cache key is (parent image
  id, command string), which a Debian security upload does not change. The layer
  is reused indefinitely and the scan grades a package set frozen at whenever the
  cache was filled.

  Measured 2026-09-13 on `df69b27`, one tree and two builds. Cached: a
  `debian 13.6` image, and `make container-scan` exit 1 on **12 fixed-available
  findings** — `perl-base` CVE-2026-13221, CVE-2026-42496 and CVE-2026-8376
  (CRITICAL), plus CVE-2026-42497, CVE-2026-48962, CVE-2026-57432, CVE-2026-57433
  (`perl-base`), CVE-2026-41992 (`gzip`), CVE-2026-86145 and CVE-2026-89161
  (`libpcre2-8-0`), CVE-2026-11822 and CVE-2026-11824 (`libsqlite3-0`).
  `--pull --no-cache`: `debian 13.7`, **0 findings**, exit 0. Same commit,
  opposite verdict — and the failing direction is the expensive one, because it
  stops a push over packages the shipped image would never have contained.

  `container-build` now passes `--pull --no-cache`. `--pull` alone does not close
  it: with the base tag's digest unchanged the apt layer still reports `CACHED`,
  measured the same day. A cold build costs ~14s here, and both flags are no-ops
  in CI, which has nothing to reuse — so this is the local gate being made to
  agree with the remote one, not a second implementation of it.

  `tests/test_published_claims.py` reads the flags back off the `container-build`
  recipe, so dropping either one fails the suite rather than quietly restoring a
  gate whose verdict tracks the age of a cache.

- **`docs/ROADMAP.md` §7 published a coverage percentage and a test count that
  nothing derived, and both were wrong.** The branch-coverage row's status cell
  read "Met (95.85% over 172 tests, covering F0-F4)". Measured 2026-09-09 on
  `89e676d`: `make cov` reports **92.78%** branch coverage over **694** collected
  tests. The percentage was stale *upward*, which is the direction that least
  looks like it needs attention, and the count was low by roughly a factor of
  four.

  The cell now states what enforces the floor — `pyproject.toml`'s `fail_under`
  and `make cov`'s `--cov-fail-under`, the same two sources the target column is
  already derived from — and publishes no measurement of its own. That is the
  cheaper of the two options #75 puts to the maintainer, and this repository has
  already measured the cost of the other one: a figure that moves on every commit
  and lives on one line of tracked prose is the collision that put `main` red in
  #73, and coverage churns far more often than a test-module count does. If §7
  should carry live values after all, the way in is a writer that runs the suite
  and a `--check` half that gates, not a number retyped into the row.

  `tests/test_published_claims.py` now holds the cell to that in both
  directions: no percentage and no test count, and the two enforcement points it
  names must be the two the build actually runs.

- **A release MusicBrainz has not dated was published to subscribers as
  `"first_release_date": ""`.** `docs/webhooks.md` promises that "a value the
  record does not have is `null`, not missing", and `notify/webhook.py`'s own
  docstring names reading absence as a value as "the defect class this project
  spends most of its tests on". Two absences reached the builder spelled as an
  empty string instead of `None`, and were passed through:
  `first_release_date`, which `matching/mb.py` sets to `""` whenever
  MusicBrainz publishes no date, and `artist_name`, whose lookup in
  `storage.list_event_views` ends in `.get(group.artist_mbid, "")`.

  An undated release group is an ordinary event, not an edge case:
  `watch/engine.py::_kind_for_unseen` raises `release.new` for one by design,
  and `RELEASE_EVENT_KINDS` says so in as many words. Measured on `origin/main`:
  a view with `first_release_date=""` produced `""` in the envelope, while the
  `channels test` fire sent `null` for the same key and `notify/render.py`
  printed "date not announced" — three spellings of one fact, one of them a
  value a subscriber's `date.fromisoformat` refuses and a template renders as a
  blank.

  Both keys are now `null` when empty. `test_absent_values_are_null_and_the_keys_stay`
  had exercised only the two absences already spelled `None` (`primary_type`,
  `links.plex`), so the two spelled `""` sat where that test could not reach
  them; the new tests cover both, assert the property over every leaf in the
  envelope rather than key by key, and pin the other direction — a real partial
  date and a real name are not coerced, and an empty `secondary_types` list
  stays `[]` because there it is a measurement ("MusicBrainz publishes none")
  rather than an absence. The published schema and `docs/webhooks.md` now say
  when the field is null.
- **A failed read was granting permission: a release-group whose secondary types could
  not be parsed cleared the type filter set to exclude it.**
  `ReleaseGroup.secondary_types_json` was read in four places with three behaviors.
  Channel routing (`Storage._routable_event`) and `encore settings simulate` caught
  `json.JSONDecodeError` and answered `()`; the upcoming-releases query and the events
  view called `json.loads` unguarded and raised on the same blob the other two tolerated.

  The `()` answer is the one that mattered. `ArtistWatchSettings.passes` ends in
  `all(tag in allow_secondary for tag in tags[1:])`, and `all(...)` over an empty
  sequence is `True` — so a group with no secondary types clears the secondary half of
  the filter on its primary type alone. A live album, a compilation or a remix whose
  stored types could not be read therefore passed a filter the user had set to keep
  exactly that out, and F10's whole point is that those defaults are quiet.

  `artistsettings.group_type_tags` had already written down the right posture for this:
  a type it cannot validate "survives as an opaque slug — [it] will never sit in a
  validated allowlist, which is exactly how an unrecognized future type stays
  conservative". An unreadable column is that case with less information, and it was
  taking the opposite path. One reader, `stored_secondary_types`, now serves all four
  call sites and answers with a slug no allowlist can contain, so an unreadable type set
  fails closed the way an unknown type does. The two unguarded sites stop raising:
  `encore feeds` and the iCal calendar no longer go down on one corrupt row.

  A stored empty list stays empty on purpose — `[]` is what an ordinary studio album
  records, and treating it as unreadable would suppress nearly everything. That boundary
  has its own test and its own control.

- **A corrupt evidence column explained as "this artist has never been matched".**
  `encore matches explain` opens with a rule in bold — *what was not recorded is
  reported as not recorded* — and its own reader broke it. `_stored_candidates`
  returned `[]` for a `candidates_json` that failed to parse, which is the same value
  an artist that has never been through the matcher produces. Downstream, that row
  reported `evidence: none`, rendered "candidates: none stored — this artist has never
  been matched", and gave the operator the deciding sentence "No candidate was stored,
  so the decision cannot be attributed to one." All three are claims about the
  *matcher*, made about a row where the matcher had run and written its evidence. The
  same collapse applied to a `candidates_json` holding the wrong shape, and to a
  corrupt `hints_json`, which reported as "the hints ... were not recorded on this row".

  It did not stop at the display. `audit_record` wrote `candidate_count: 0` for such a
  row into the sheet `encore matches audit` produces, and that sheet is the input to
  M1's ≥90% auto-match precision measurement (issue #46). `matching/audit.py` is
  scrupulous in the other direction — it refuses to score a line it cannot read and
  reports each refusal by line number — so the writer was manufacturing readable lines
  out of unreadable rows and handing them to a reader built to reject exactly that.

  Absent, unreadable and present are now three states. `EVIDENCE_UNREADABLE` is
  reported with a note naming what could not be read, the deciding sentence says the
  evidence is unreadable instead of attributing the decision to nothing, the text
  report distinguishes "stored, and unreadable" from "none stored", and an unreadable
  row's `candidate_count` is `null` rather than `0`. A stored empty list deliberately
  stays *absent*: `[]` is the recorded finding that MusicBrainz returned nothing, and
  calling it unreadable would be the same defect pointed the other way.

- **Every CodeQL analysis was being deleted with the runner that produced it.**
  `codeql.yml` carried `upload: never`, with the comment "no GHAS code scanning on this
  private repo". Both halves of that premise had expired. `encore` is public — ADR 0010's
  own 2026-08-29 correction records the flip — and code scanning is free on public
  repositories. Confirmed against the API: `GET /repos/ChelseaKR/encore/code-scanning/alerts`
  answers `404 "no analysis found"`, which is what an *available* code-scanning setup with
  nothing uploaded returns; a repository without it answers `403`. So the setting was not a
  constraint being respected, it was ten weeks of analyzes written to a runner and thrown
  away: no alert, no history, no dismissal record, nothing to compare a new finding against.
  The second stale claim in the same header — "the account-wide Actions budget block still
  prevents jobs from starting" — is contradicted by this workflow's own green runs on `main`.

  `upload: always`, with `security-events: write` scoped to the analyze job. **The in-run
  gate stays**, and that is the half worth stating: a code-scanning alert records a finding,
  it does not fail a build. Dropping the failing step "because we have alerts now" would
  make CodeQL advisory and nothing in the repository would say so.

  Four gates in `tests/test_published_claims.py` now hold the posture: a step that reads the
  SARIF and exits non-zero still exists; uploading carries the permission that makes it
  possible (and `upload: never` does not carry it); a missing analysis cannot read as a
  clean one; and `docs/ROADMAP.md` §7's CodeQL row must quote the workflow's own `upload:`
  value, so the published claim cannot drift from the config again.

  The gating step was hardened while it was open. It globbed `codeql-results/*.sarif`
  straight into `jq`; with `nullglob` on, an empty match would leave `jq -s` with no file
  arguments, and `jq -s` with no arguments reads stdin and answers **0** — a missing
  analysis scored as a clean one. Measured in all three states (no SARIF, empty SARIF, one
  finding). The glob is now checked before it is used.

  §7's Scorecard row was corrected in the same pass: it read "requires a public repo;
  deferred to the public/private flip", and that precondition is met. Scorecard is not
  blocked on visibility any more; it is simply unbuilt, and wiring it involves a
  publication decision (issue #52) rather than a mechanical one.

- **The release workflow built the GHCR image and threw it away.** `release.yml`'s
  container half ran `docker build -t ghcr.io/chelseakr/encore:${TAG} .`, CVE-scanned
  the result with Trivy, and ended. There was no `docker login`, no `docker push`, and
  no `packages: write` anywhere in the file — grepped for all three, none present. The
  image existed only on the runner and was discarded with it.

  M4's first exit criterion is "v0.1.0 published to GHCR" (`docs/ROADMAP.md` §8). That
  criterion was not reachable by running the workflow named for it: the run would go
  green, attach the wheel, sdist, SBOM and checksums to a GitHub release, and publish
  nothing to any registry. A green release run reads as a met criterion, which is the
  worst available way for this to be wrong. Issue #50.

  The push now happens **after** the Trivy gate, on the same local tag, with no
  intervening `docker build`, so the image users pull is the image that was scanned
  rather than a second build of the same Dockerfile. `packages: write` is scoped to
  that one job; `verify-at-tag` and `publish-release` stay read-only. The published
  digest is written to the run's step summary so a release can cite what was actually
  pushed.

  The scan step records the local id of the image it passed and the push step refuses
  to publish anything else. That comparison spans the two steps deliberately. The first
  draft of it did not: it captured the id inside the push step, immediately before
  `docker push`, and compared it immediately after — and `docker push` does not change
  a local image id, so the comparison could not fail. Measured against a throwaway
  registry: with a second `docker build` re-pointing the tag between scan and push, the
  original check exits **0** on the substituted image and the spanning check exits
  **1**. A check that reads as provenance and asserts nothing is worse than none,
  because it is what gets cited.

  The push step also counts `RepoDigests` before indexing it. The digest is empty until
  the first successful push, so indexing it blind fails with a Go template error after
  the image is already public — and a release must never cite a digest that is not one.

  Nothing read `release.yml`, which is why nothing caught this. Four gates in
  `tests/test_published_claims.py` now do: the workflow pushes and authenticates; the
  scan sits between the build and the push and nothing rebuilds in between; the push
  step checks the scan's recorded id *before* pushing; and only the publishing job may
  write packages. The controls: reverting `release.yml` to `origin/main` — which
  restores the original defect exactly — fails three of the four, and each of deleting
  the push, pushing before the scan, rebuilding between scan and push, and dropping
  `packages: write` fails at least one. Each sabotage was confirmed landed by a changed
  `git hash-object`, and the file restored to a byte-identical hash afterwards.

### Added

- **Same-name artists are matched from the albums Plex already matched.** When
  two or more MusicBrainz artists share a name inside the ambiguity margin,
  `encore match` now looks up who is credited on up to three of the MusicBrainz
  releases Plex's own agent matched for that artist's albums. If exactly one
  tied candidate is credited, matches the name exactly or by alias, and clears
  0.90 on its own score, it is auto-matched with the new reason
  `tie-broken-by-plex-credit`, which `encore matches explain` spells out.
  Anything else (no credit, a credit for none of the tied candidates, credits
  for two) stays in review. The thresholds did not change, a name alone still
  never auto-matches, and the lookups happen only for a tie. `encore sync` now
  stores each artist's Plex-matched releases (schema v15) from one paged read
  of the album list. On the U8 library this took the auto-match rate from 84.4%
  to 99.0% (407 of 411) with the same one wrong auto-match, so M1's last exit
  criterion is met (`docs/u8-match-rate.md`).

- **A way to run encore every day before the setup wizard exists.**
  `compose.yaml` runs the image with its data in a named volume, listening on
  the local machine only, and `docs/run-it-daily.md` walks through connecting
  Plex, the one restart the sync scheduler needs, the first sync, match, review
  and watch by hand, alert channels, feeds, and what then runs on its own. Each
  command was run against a fresh container on 2026-12-19.
- **The U8 validation spike ran on a real library: 84.4% auto-matched, short of
  M1's 90%.** `scripts/match_spike.py` runs the production search and decision
  over an artist list and prints counts only (it refuses taste-data files inside
  the repository). On a 411-artist library, 347 artists auto-matched, all on an
  exact name, and 342 of the 343 that could be checked agreed with an
  independent reference (the artist credited on albums Plex had matched). 62 of
  the 64 review-queue artists share an exact name with another MusicBrainz
  artist. No auto threshold from 0.80 to 0.95 changes the result; dropping the
  ambiguity margin would auto-match 409 but quadruple the wrong matches, so the
  thresholds stay. Results and method: `docs/u8-match-rate.md`.
- **Signed outbound webhooks, with a versioned event schema.** The README's non-goals
  drew the line here in terms — "At most: standard outbound webhooks on new-release
  events so *other* tools can subscribe" — and nothing had built it. Apprise's generic
  `json://` target already reaches a URL, but what it sends is the *notification*: a
  title and a body of prose, with no schema, no event type, no MBIDs and no signature.
  A Home Assistant automation or an n8n flow cannot subscribe to that; it can only
  scrape English that is free to change in any release, and it has no way to tell an
  Encore request from anything else that finds the URL. (#56)

  `encore channels add --kind webhook` prompts for a URL and a signing secret, both
  hidden and both encrypted at rest under the same scheme as the Plex token
  (ADR-0008). Every release event then POSTs a documented envelope —
  `schema_version`, `event_type`, `event_id`, `occurred_at`, the artist, the release
  group and links — with `X-Encore-Event` for routing and
  `X-Encore-Signature: t=<unix>,v1=<hex>` over `"<t>." + body`. The shape is pinned by
  `docs/webhook-event-v1.schema.json` and explained, with a verifier, in
  `docs/webhooks.md`; a test asserts the committed schema and the builder cannot drift
  apart, and runs the documented verifier against a real signed request so the recipe
  cannot rot.

  **Three decisions the tests hold, not the prose.** The body is canonical — sorted
  keys, compact separators, UTF-8 — because a signature over JSON means nothing if the
  bytes signed can vary with key insertion order; the same envelope built in a
  different order must produce the same bytes. The timestamp is *inside* the signed
  material, so a captured request cannot be replayed under a fresh one. And every key
  is present on every event, with `null` for a value the record does not have: a
  subscriber that has to tell "no cover art" from "this build stopped sending the key"
  is reading absence as a value, which is the defect class this project spends most of
  its tests on. `first_release_date` stays MusicBrainz's partial date verbatim for the
  same reason padding is refused in the human text.

  **A webhook is an ordinary channel.** Routing, per-artist filters, muting, the
  bounded backoff and the terminal `failed` state are the delivery engine's and are
  inherited rather than reimplemented — a muted artist's event creates no webhook
  delivery at all, and a 500 backs off and then goes terminal with its status recorded
  in `encore channels list`. One difference, and it is packaging rather than timing: a
  `digest` artist or a digest-mode channel still *waits* for the window, but when it
  opens each event goes as its own signed request. A rollup to a machine is one
  request whose failure would leave several deliveries ambiguous, and this project
  promises no duplicate deliveries.

  **Two things are refused rather than defaulted.** A webhook channel with no signing
  secret cannot be created, and a channel row that reaches that state some other way
  is skipped with a logged reason rather than sent unsigned — an unsigned webhook
  looks exactly like a working one until somebody else finds the URL. And an Apprise
  channel may not carry a secret, because that would put a credential on disk for
  something that never signs anything.

  Schema v14 adds `channels.kind` (defaulting to `apprise`, so an existing database
  migrates to exactly the behavior it had) and `channels.secret_cipher`. The new
  ciphertext column is registered with `encore backup`'s key-pairing probes, which is
  a gate this repository already had and which caught its own omission.

- **`encore settings simulate` — what a policy change would have cost, before you make it.**
  F10's defaults are quiet by design and opting into EPs or singles is one command, but
  the cost of that command was invisible until a week of alerts had landed. This replays
  what encore already recorded through a proposed policy and prints what would have been
  delivered, per channel, by artist, by release type and by day, with the ten noisiest
  artists named. `--diff` lists only the observations whose outcome moves; `--json` emits
  the same figures. Offline, deterministic, socket-guarded by test. (#58)

  **It replays release-groups, not the event log, and that distinction is the feature.**
  Type filters gate event *creation*, not delivery (`src/encore/watch/engine.py`): a group
  whose type is not opted in is recorded and raises no event at all. So under an
  albums-only policy no single ever became an event, and the obvious implementation —
  replaying `events` — would report "widening to singles: +0" and be wrong by exactly the
  amount the operator asked about. An absence, rendered as a measurement, in answer to the
  one question the command exists for. The corpus is therefore `release_groups`, which the
  diff engine records exactly and on purpose so that "a later opt-in starts from truth";
  the event log is still read, as ground truth for what did happen.
  `test_widening_to_singles_finds_the_singles_that_never_became_events` fails outright
  against an event-log implementation.

  **The blind spot is named rather than papered over.** An artist's first poll is silent
  under every policy (ADR-0011), so a back catalog first seen inside the simulated window
  cannot be replayed at all. Rather than guess at a tolerance for "which rows belong to the
  baseline poll", the test is exact: an artist whose earliest recorded group falls inside
  the window was baselined inside it, and its observations are excluded and counted, with
  the reason printed. Days on which nothing at all was recorded are counted too — a missed
  watch run is not a quiet day — as are observations the reconstruction cannot explain
  (allowed by the policy in force, post-baseline, and yet carrying no event).

  **The simulation shares the delivery path's own predicates rather than restating them**,
  in the same order: type filter, then muting, then channel age, then routing, then the
  priority/cadence split. A release excluded by type is reported as filtered even when its
  artist is muted, because muting never got a say about it — telling the operator that
  un-muting would bring it back would be false. The anchor test builds its fixture through
  `watch_artist` and `Storage.ensure_deliveries` and requires the replay of today's policy
  to reproduce the delivery rows that path actually created.

  Six negative controls, each confirmed present in the source before running and reverted
  byte-identically after: replaying the event log instead of the group rows, treating a
  baselined-in-window artist as ordinary, checking muting before the type filter, dropping
  a zero-delivery channel from the table, ignoring the channel-age rule, and hiding the
  quiet-day count. Two of them initially failed to go red — the tests did not cover those
  behaviors — which is what negative controls are for; the missing tests were added and
  all six now fail as they should.

  `Storage.effective_watch_settings_for_mbids` gains an optional `defaults` argument so the
  simulator can resolve a *proposed* global layer through the same code delivery resolves
  the stored one. No other caller passes it, and every layering rule is unchanged: a
  simulation that resolved policy differently from delivery would be measuring its own
  reimplementation.

- **`encore matches score` — the audit sheet, read back.** `encore matches audit`
  writes the sample sheet the U8 validation spike needs (issue #46) and nothing
  read it. The only path from that sheet to M1's "≥90% auto-match on the reference
  library" ran through arithmetic done by hand, and a published figure nobody can
  re-derive from the artifact is exactly the kind of number this repository has had
  to withdraw elsewhere. `encore matches score --in audit.jsonl` reads the sheet,
  tallies it by decision status, and reports the rate.

  It is strict in three specific places, each of which is a way to publish an
  absence as a measurement. **An unlabeled row is not a data point:** `correct:
  null` means nobody has looked yet, so it enters neither the numerator nor the
  denominator, and the report states how many there were rather than quietly
  shrinking the sample. **A rate over a partly-labeled sheet is not printed at
  all** unless `--partial` asks for it by name, and then it carries its own gap
  and an explicit note that it is not the U8 figure. **A label that is not a
  boolean is refused by line number, not coerced** — `"correct": "yes"` is truthy
  in Python and would have scored as a correct match; so would `1`, and `""` would
  have scored as a wrong one. Unparseable lines, non-objects and unknown decision
  statuses are refused the same way and counted, and any refusal exits non-zero,
  because a scorer that reads three quarters of a sheet and exits 0 is a check
  that cannot fail on the input problem it exists to catch.

  **Precision and coverage are reported as two figures, not one.** ADR-0006 and
  `docs/ROADMAP.md` §7 both ask for auto-match *precision* — of the decisions the
  matcher made without asking, how many were right — and only `auto` rows enter
  that denominator; folding in `manual`, `pending` or `skipped` rows would move
  the number without measuring anything. "How many artists auto-matched at all"
  is a genuinely useful second figure and is labeled as coverage.

  Six negative controls were run against the guards rather than only asserted:
  coercing a non-boolean label by truthiness, counting unlabeled rows in the
  denominator, publishing a rate over an incomplete sheet, letting an empty tally
  claim to be complete, summing every status into the auto denominator, and
  accepting an unknown status. Each was applied to the source, confirmed present
  in the file, run red, and restored byte-identically.

  Nothing here decides whether the criterion is met. The library, the labeling
  pass, and the call that follows it — rebalance the threshold or freeze it —
  stay with the maintainer, per `docs/adr/0006`.

- **The doc audit names what it could not see.** `scripts/doc_audit.py` enumerates
  git-tracked files on purpose (`9f8ba81`: a filesystem walk let an untracked scratch
  note move the counts, so `--check` disagreed with itself across two checkouts of the
  same commit). The cost of that fix is that a *newly added* test module or document is
  invisible until `git add`, so `make docs-audit-check` prints OK over a tree it cannot
  see all of, and the failure it was going to produce arrives later, at push. That is
  the papercut recorded in #73, and reporting green over an incomplete view is the shape
  this repository treats as its worst case. It now lists those files on stderr, as a
  note and not a finding: the exit status is still 0, because the inventory is still
  correct for the commit, and nothing reaches the rendered block. `--exclude-standard`
  honors `.gitignore`, so build artifacts are out by construction rather than by a
  hand-maintained list. Two tests hold both directions — the note fires and names the
  file while `render()` stays byte-identical, and a clean tree gets no note, because a
  warning that always prints is a warning nobody reads.

  This does **not** address #73's main finding, the merge-order collapse that turned two
  green PRs into a red `main`; that issue's three options are deliberately left open.

- **`encore channels route` — each channel subscribes to a slice of events.**
  Fan-out was all-or-nothing: every enabled channel got every deliverable
  event, so a loud phone channel and a quiet email digest could not coexist
  without muting artists globally. F10 gave artists priority tiers precisely so
  heavy-rotation favorites could break through; this is the channel-side half
  of that design. A route may name `priority`, `primary_types`,
  `secondary_types`, `library_keys`, `artist_keys` and `sources`; the rule is
  evaluated after F10 has decided an event is deliverable and before fan-out,
  so a routed-away event is never materialized for that channel. Feeds are
  unaffected — routing, like muting, suppresses deliveries only (ADR-0012).

  **An absent key means "all", so an unrouted channel behaves exactly as it did
  before this existed.** `ChannelRoute()` is the identity predicate and a
  migrated database gets `route_json = NULL`, which is today's fan-out. A test
  walks every route key and fails if one is parsed but not honored — a filter
  the schema accepts and the predicate ignores is a rule that lies.

  **A rule that could never match is refused when it is written.** An unknown
  library key, release type, priority tier or source is rejected by name at
  `channels route` time rather than delivering nothing forever. That includes
  `imported`: it is #55's watchlist source and nothing writes it yet, so
  accepting it would wire a channel to a source that can never match. An
  explicitly empty list is refused too — `[]` reads as "none of them", and
  `encore channels disable` says that reversibly.

  A stored route that has become unreadable widens to "everything" with a
  warning rather than silencing the channel: a filter is a narrowing rule, and
  turning one into an outage because it stopped parsing is the wrong direction
  to fail. Schema v13. (#65)

- **`encore export` and `encore import` — watch state as a portable,
  secret-free document.** `encore backup` (#53) is a byte-level copy of one
  install, restorable only by the same build. This is the other half: a
  cross-version, human-readable, diffable JSON description of what an install
  *watches and prefers* — every artist with its per-artist override, the global
  defaults, recommendation dismissals and promotions, and channel names and
  modes. Someone rebuilding on new hardware, or sharing a watch policy with a
  friend, uses it. `import` takes `--dry-run` and
  `--strategy keep-local|prefer-file`.

  **Secrets are structurally absent**, and the exclusion list is an allow-list
  because here the risk is including something rather than omitting it. That
  list leaves out `NotificationChannel.last_error` by name, which is the
  non-obvious one: `notify/engine.py` records `error=str(exc)` on a failed
  send, an Apprise URL is a credential, and an Apprise exception can quote the
  URL it failed on. A field that usually holds a harmless message and
  occasionally holds a credential is a credential field. `import` refuses a
  document that has grown a secret-bearing key at all, by name and wherever it
  appears.

  **Absence is exported as absence.** An artist with no per-artist override
  exports no override — not a copy of today's resolved defaults, which would
  pin every artist to the current policy and silently stop a later change to
  the defaults from applying. An unconfigured install exports a small document,
  not a dump of built-ins.

  A channel cannot be imported, and the plan says so rather than skipping the
  section quietly: the Apprise URL *is* the channel, it is deliberately not in
  the document, and an operator moving to new hardware must not believe their
  notifications came with them. Artists this install has never synced are
  reported the same way, with the reason. (#54)

- **`encore backup` and `encore restore` — one consistent, verified snapshot of
  `/data`.** The README described backup as a manual procedure with two sharp
  edges it documented itself: a live copy of `encore.db` alone can capture a
  torn WAL, and a database copied without its companion Fernet key is
  unrecoverable by design (ADR-0008). `backup` takes the database through
  SQLite's online-backup API, so the copy is a single consistent image taken
  while the schedulers keep writing, and packs `encore.db`, `encore.key` and a
  `manifest.json` — schema version, Encore version, SHA-256 of each file — into
  one tar with deterministic headers.

  `restore` verifies the manifest, the digests and the key/database pairing
  against a staging copy *before* it writes anything, so a corrupt, truncated,
  altered or mismatched archive leaves the operator's data directory exactly as
  it was. It refuses a non-empty target without `--force`, refuses an archive
  whose schema is newer than the running build, rejects an archive carrying any
  member outside the fixed three, and runs the forward migrations on open so an
  older archive lands usable rather than merely present.

  The pairing check is tri-state on purpose. It is proved by decrypting a stored
  ciphertext, and an install that was never configured has none — so that case
  reports `skipped` with the reason, never `ok`. Reporting an untested pairing as
  verified would be absence rendered as a value in the one place an operator is
  relying on the answer. Two tests hold the tri-state open, and two more pin the
  probe list against the schema's `*_cipher` columns in both directions, because
  a probe that silently stopped resolving would turn the check into a permanent
  `skipped` that nothing would notice. (#53)

- **`encore matches explain` — the evidence behind any match decision, and
  `encore matches audit` for reviewing them in bulk.** The review queue said
  *that* a match was uncertain, never why, and a wrong auto-match (the #32
  GUID-boost class) stayed invisible until a wrong release alert arrived.
  `explain --artist-key KEY` now prints the hints the scorer was given, every
  candidate with its score decomposed into five named terms — `name`,
  `mb_prior`, `type_hint`, `country_hint`, `guid_boost` — each with the reason
  it has that value, and one sentence naming what decided the outcome. `--json`
  emits the same document. Nothing re-queries MusicBrainz: it is a reading of
  what is on disk.

  The terms are re-derived independently of the scorer and their sum is held
  against `score_candidate` over every fixture, because an explanation that
  does not add up to the number beside it is a story about a different
  computation — and it reads as authoritative while being wrong. That
  invariant caught a real defect while it was being written: `decide` ranks and
  applies the ambiguity margin on the **raw** score, but what is stored is
  `min(raw, 1.0)`, so two candidates that both cap at 1.0 are stored as a tie
  and were not one. The first draft reported a homonym pair as "0.000 behind"
  for a decision the matcher made on 0.004; the gap is now taken from the raw
  score, and falls back to the stored one only with a note saying so.

  What the row does not record is reported as not recorded. An artist that has
  never been through the matcher explains as "never matched", not as an empty
  score table. A decision written before the evidence columns existed says its
  breakdown cannot be re-derived, and its recorded scores still stand. `reason:
  unrecorded` is deliberately not a fifth outcome — it means the row cannot
  say.

  `encore matches audit --out audit.jsonl` writes one JSON object per decision
  with an empty `correct` column for a human to fill in. It includes
  auto-matches rather than only the review queue, because a wrong auto-match is
  exactly what the sample exists to find. That file is the sample sheet the U8
  validation spike (#45, #46) needs to turn M1's "≥90% auto-match" exit
  criterion into a measured number.

  `docs/how-matching-decides.md` explains the terms and thresholds, and every
  figure on it is derived from `scoring.py` by a test — moving a constant
  without updating the page fails the build.

- **Match decisions now record their own evidence (schema v12).** The stored
  row held the *output* of a match and none of the inputs: not the hints, and
  not the scorer's own fields on each candidate (`mb_score`, `sort_name`,
  `aliases`). A breakdown computed from what was there would not have summed to
  the recorded score. `artist_matches` gains `hints_json` and `decision_reason`,
  and the stored candidate list gains the three scorer inputs — still a JSON
  list, so every existing reader is unaffected. `resolve` and `skip` re-save a
  row without re-scoring and no longer blank the evidence the original decision
  recorded.


- **`encore doctor` — one offline answer to "what is wrong with this install".**
  A self-hoster whose alerts went quiet had `encore channels list`, `/readyz`,
  and logs that deliberately carry no artist names: three partial views of three
  different things, and no single answer. `encore doctor [--data-dir]
  [--check-upstream] [--json]` runs a fixed checklist over the data directory,
  the key file's mode and ownership, SQLite's own `integrity_check` and journal
  mode, the schema version, the Plex credential's presence and decryptability,
  the review queue, channel health, the delivery queue, and each background
  job's heartbeat. It exits 0/1/2 for pass/warn/fail so it works as a container
  healthcheck, and it opens no socket at all unless `--check-upstream` is
  passed. `--json` emits a document whose shape is pinned by
  `docs/doctor-schema.json` and is byte-stable across runs on unchanged state.

  Three properties are held by tests rather than by prose, and each was watched
  to fail against a deliberate sabotage. It **opens no socket** by default —
  checked by running the whole checklist with `socket` replaced by something
  that raises, with a negative control proving the block actually intercepts.
  It **never prints a secret**: the Plex token, the feed token and an Apprise
  URL are checked for presence and decryptability, never rendered — and because
  `notify/engine.py` stores `error=str(exc)` and an Apprise URL *is* a
  credential (`ntfy://user:pass@…`), a stored error is scrubbed of anything
  URL-shaped before it is shown. And a check that **could not run says so**: the
  MusicBrainz rate-limit counter lives on an in-process singleton in the running
  server, so a separate CLI process cannot read it, and it is reported as
  `skipped` with that reason rather than as a comfortable `0`. `skipped`
  contributes nothing to the exit code.

- **Background jobs now record a heartbeat (schema v11).** `/readyz` could only
  see the scheduler objects in its own process, so nothing could tell a job that
  had been failing nightly from one that was never started, and nothing outside
  the server could tell either. `scheduler_heartbeats` holds one row per job
  with its last start, last success, last failure and consecutive-failure count.
  A job that has never run has no row, and `encore doctor` reports that absence
  as "never" rather than inventing a zero-aged success. Writing a heartbeat can
  never break a job: a failure to record is logged and dropped, and an exception
  from the job itself is recorded and re-raised unchanged. The runners that
  deliberately swallow their own errors to keep the scheduler alive now mark the
  run as failed rather than letting a caught `SyncError` read as a success.

### Fixed

- **`make security` could not fail on a dependency advisory, and on `main` it was
  auditing Enthought's package as this project.** The dependency step was a bare
  `uv run pip-audit` over the installed environment. Without `--strict`, a
  distribution pip-audit cannot resolve is *skipped* with a note and the exit code
  stays 0, so a step whose one job is to fail on findings had a path to green that
  did not depend on them. The installed environment also includes this project's
  own editable distribution, and pip-audit resolves a distribution by asking PyPI
  about its name and version. Measured on a copy of `main`, where the distribution
  was still named `encore` 0.1.0: no skip row, `Auditing encore (0.1.0)`, "No
  known vulnerabilities found". PyPI answers 200 for `encore/0.1.0` because
  Enthought published `encore` 0.1 and PEP 440 reads `0.1.0` as the same version;
  the gate was asking whether a stranger's release has advisories, and was green
  because that answer happens to be no. Under the corrected name `encore-plex`
  (above) the same lookup 404s, so adding `--strict` alone fails the gate for the
  wrong reason.

  `make security` now depends on a new `make audit`, which audits the locked
  third-party set exported from `uv.lock`: `uv export --locked --no-emit-project`
  with the same selectors as `make install`, then `pip-audit --strict
  --require-hashes`. This project is never looked up, and every one of the 80 real
  dependencies fails closed, hashes included. Same shape as chalkline's
  `make audit`. Proven able to fail: a scratch copy with `jinja2==3.1.3` pinned
  exits 1 with four advisories (PYSEC-2026-1471, -1472, -1474, -1475). CI calls
  `make security` by name, so no workflow changed.

- **The distribution name was Enthought's, and `__version__` was reading it.**
  `pyproject.toml` declared `name = "encore"`. That name has belonged to Enthought,
  Inc. on PyPI since long before this project — `encore` 0.8.0, "Low-level core
  modules for building Python applications"
  (<http://docs.enthought.com/encore/>) — so `make wheel` was building an artifact
  that could never be published, and any install instruction written around the
  name would have sent a reader to Enthought's package. The distribution is now
  `encore-plex`, verified free on PyPI (HTTP 404 from the JSON API, 2026-09-01),
  following the descriptive-suffix pattern this portfolio already uses for the same
  collision class (`gauntlet-evals`, `cairn-assistant`, `nearmiss-safety`,
  `plumbline-eval`). Nothing has been published to or claimed on PyPI; this is a
  source-only correction.

  The collision was not purely latent. `src/encore/__init__.py` single-sources
  `__version__` from installed distribution metadata via `version("encore")` — the
  *distribution* name, not the import name — so in any environment that also had
  Enthought's `encore` installed, this project would have reported `0.8.0` as its
  own version, in `/healthz`, in logs, and in the MusicBrainz User-Agent this
  project is required to identify itself with. It now reads `version("encore-plex")`.

  The import package stays `src/encore/`, and so do the console script, the
  container entrypoint, `OTEL_SERVICE_NAME`, the `encore-data` volume, the
  `ghcr.io/chelseakr/encore` image and the project's own name. A distribution name
  and an import name are allowed to differ, and only the distribution collided.

- **The README's install command named an image that does not exist.** The
  Quickstart's runnable block was `docker run … ghcr.io/chelseakr/encore`. The
  surrounding prose did say the GHCR image publishes at M4, but the command inside
  the fence is the part a reader copies, and it fails: `ghcr.io/chelseakr/encore`
  is unpublished (`gh api users/ChelseaKR/packages/container/encore` → 404, and an
  anonymous registry pull is denied). The block now runs `docker build -t encore .`
  followed by `docker run … encore`, which works today, and keeps the GHCR line as
  a commented-out note of what it becomes at M4.

- **The roadmap sent readers to a directory that is in no repository, and
  quietly failed to notice when the pointer count went to zero (issue #22).**
  `docs/ROADMAP.md` made seven references to an earlier planning corpus and
  `docs/RESPONSIBLE-TECH-AUDITS.md` three more — a plain local directory on one
  machine, not a git repository, not a submodule, never in this repository's
  history. Two were load-bearing: §3 delegated the F1–F14 feature plan, and §8
  said the M0–M4 exit criteria were "specified in full" elsewhere, which meant
  the criteria deciding whether a milestone is done were not reviewable in the
  repository claiming to have met them. Both documents are now at zero
  references and are pinned there, resolved per document rather than in bulk:

  - **§3 reconstructs F0–F14 from the tree.** Every row, including the four
    parked ones, cites the committed file it was read off — F11 from the
    responsible-tech data inventory, F12 from ADR-0007 and the Definition of
    Done, F13 from ADR-0005's relaxation rule, F14 from ADR-0009. The first
    draft of this section asserted that F11–F13 were "not named anywhere in
    this repository"; they are, and
    `tests/test_external_refs_gate.py::test_every_feature_row_is_backed_by_the_file_it_cites`
    exists because writing down what a document *lacks* is exactly as
    falsifiable, and exactly as capable of being wrong, as writing down what it
    has. What genuinely did not survive is the *ranking*: the ordering rationale
    and the cut list are not reconstructible, and the section says so instead of
    implying it is a prioritization.
  - **§4 is relabeled a premise, not research.** Its market claim — no free
    tool combines Plex-native sync, release alerts and recommendations without
    being built around downloading — rested entirely on an unpublished scan, so
    its per-claim verification statuses and its `2026-07-05` currency stamp
    could not be checked from a clone. A verification status nobody can check is
    a claim, not a finding. The section now records what was believed and by
    when, and claims nothing about whether it still holds.
  - **§8 owns the exit criteria** rather than deferring to a fuller copy
    elsewhere, and §1, §2, §6, §10, §11 and the audits' threat model either
    carry their content or say plainly it is not published here. Nothing was
    invented to fill a gap.

  The ratchet itself had a blind spot in the direction it protects: `_scan`
  `continue`d the moment a file's count hit zero, so a ledger entry left at its
  old ceiling was never reported, and an entry for a file git no longer tracks
  was never visited at all. Either one silently pre-authorizes references nobody
  reviewed. The gate now reports both, and immediately caught a ceiling for
  `docs/plans/improvement-plan.md`, a file that has never been committed.
  Absence of an entry already means zero, so the fix is always to delete the
  line — asserted, along with "no entry is written as 0".

  Remaining under #22, and left deliberately: 29 references in the ADR set, the
  Definition of Done, `docs/I18N.md`, this file, and six source docstrings.
  Those are dated records citing the draft they were reasoned from, which is a
  different disposition question from a live document telling a reader to go
  and open it.

- **The anti-drift doc audit was itself a source of drift: it counted untracked
  files.** Adding the test module above surfaced it. `scripts/doc_audit.py`
  enumerated with `ROOT.rglob("*.md")` and `Path.glob`, so a contributor's
  untracked scratch note under `docs/` joined the inventory and moved
  "Hand-authored docs" and "other docs" — on that machine only. CI regenerates
  from a clean checkout, so `make docs-audit-check` disagreed with itself across
  two checkouts of the *same commit*, in the one gate whose whole purpose is
  byte-equality with what the commit produces. `EXCLUDED_DIR_NAMES` was the
  hand-maintained defense and could only ever list the build artifacts someone
  had already been bitten by; an arbitrary untracked file was never in reach.

  `tests/test_doc_audit.py::test_every_authored_doc_is_tracked_by_git` had
  asserted this invariant since #41, and it was **red on this working tree**
  before the change — a genuine failure that only appears when someone keeps a
  local note, which is why it survived review. Every collector now enumerates
  from `git ls-files` and fails closed when git cannot answer, rather than
  falling back to a walk that silently resumes answering the different question.
  `test_a_stray_untracked_markdown_file_cannot_move_the_counts` plants one and
  proves `render()` is byte-identical, so the invariant no longer depends on the
  developer's disk being tidy. The module docstring's "identical tree, identical
  bytes" is corrected to identical *commit*, which is the property `--check`
  actually needs.

- **The pass above fixed five documents that overclaimed `make verify`/CI
  equivalence. One sentence survived it.** The README's CI/CD row still read
  "`make verify` is the literal command CI and `release.yml` run, not a parallel
  reimplementation". `grep -rn "make verify" .github/workflows/*.yml` finds
  `run: make verify` at exactly one line, `release.yml:121`; `ci.yml` does not
  run it and says so itself in its own header comment. Nor is the difference
  only a split for `fetch-depth: 0`: `ci.yml` reaches ten of the twelve targets
  `verify` composes and never `todo-gate` or `external-refs`, which therefore
  run in local `make verify` and at the tag but not on a pull request; and it
  runs one gate with no Makefile target at all, `zizmor` over the workflows. The
  row now states both asymmetries. `tests/test_published_claims.py` derives them
  from the workflows and the Makefile rather than trusting the sentence: it
  fails if a workflow other than the one the README names runs the literal
  command, if the set of targets `ci.yml` omits stops matching the set the
  README lists, or if CI ever runs a target `make verify` does not compose.
  (Whether `todo-gate` and `external-refs` should join `ci.yml` is a separate
  decision; this change reports the gap rather than closing it.)

- **The README's status line was four features stale, and nothing in the repo
  could tell it.** It read "F0 … F5 landed; F6 onboarding wizard remains",
  accurate the day it was written and wrong from #27 onward: `git log` shows F10
  (#27), F9 (#28), F7 (#29) and F8 (#30) all merged 2026-08-22,
  `src/encore/recommend/` and `src/encore/artistsettings.py` ship with tests,
  `encore recommend` and `encore recommendations` are registered CLI commands,
  and this file documents all four. F6 does genuinely remain — every occurrence
  of "wizard" under `src/` is a forward reference — so the correction is
  downward on M3, not upward on M2. The enumeration is gone rather than
  corrected, because a corrected copy goes stale one merge later: feature status
  lives in `docs/ROADMAP.md` §1 and §8 and in this file, the README points
  there, and a test fails if a bare feature id reappears in the status block.
  The architecture tree, the README's other hand-maintained list, gained the two
  modules it never grew (`metrics.py`, `artistsettings.py`), lost the `[M3]`
  marker that made `recommend/` read as future work, and is now derived from
  `src/encore/`. `docs/ROADMAP.md` §8's M3 row, which still read as untouched,
  records what landed and which exit criteria stay unmeasurable until F6 brings
  the first rendered UI.

- **The merge gate now contains the stage that has actually been failing.**
  `ci.yml`'s Stage 9 (docker build, Trivy CVE scan, `/livez` bring-up) existed
  only in the workflow: no Makefile target built or scanned a container, and
  Trivy's severity/exit-code/ignore-unfixed lived as `trivy-action` inputs.
  Five documents nonetheless stated that `make verify` is the CI gate with no
  drifted second implementation. It was not, and the gap was the expensive one:
  Trivy accounts for eight of the last twenty CI failures, so the single stage
  with a real failure history was the one a contributor could not run —
  `make verify` reported "all gates green" on trees CI then rejected on a real
  HIGH CVE. Stage 9 is now `make container-build`/`container-scan`/
  `container-bringup`, composed as `make container-verify`, called by both
  `ci.yml` and `release.yml`, and included in `make verify`. It fails closed
  when `docker` or `trivy` is missing rather than skipping.

- **The lockfile control could not fail (CQ-09).** `make install` ran
  `uv sync --frozen`, which installs straight from `uv.lock` without reading
  `pyproject.toml` and therefore exits 0 on a lock that no longer satisfies the
  manifest; no `uv lock --check` existed anywhere. Measured: a dependency added
  to `pyproject.toml` and absent from `uv.lock` gives `--frozen` exit 0 and
  `--locked` exit 1. Now `--locked`.

- **The custom Semgrep rule's self-test passed with no tests.**
  `semgrep test .semgrep-rules` prints `No unit tests found` as a warning and
  **exits 0**, so deleting the rule's test file — or adding a second rule and
  forgetting one — left `make security` green while proving nothing about the
  repo's only bespoke SAST rule, the one backing the no-secrets-in-logs promise.
  `scripts/semgrep-test-gate.sh` now requires every rule file to have a sibling
  test file and refuses a run that reports no tests.

- **The secret scan could not see an uncommitted secret.** `make security` ran
  `gitleaks detect --source .`, which scans git *history*; a live-shaped AWS key
  sitting in the working tree gave exit 0. CI was covered (it scans a committed
  tree at `fetch-depth: 0`), but the local gate a contributor runs *before*
  committing — the last moment the secret can be stopped — was not, and the
  pre-commit hook only helps if it was installed. A `--no-git` working-tree scan
  now runs alongside the history scan.

- **Gate code is now gated.** `scripts/`, which holds the todo-gate, i18n-check,
  SLO-validator, and the two new gates, was neither linted nor type-checked, and
  no shell script was shellchecked. `make lint` now covers `scripts` with ruff
  and `shellcheck scripts/*.sh`; mypy's scope includes it.

- **A Plex GUID could rescue a near-miss name mismatch past the auto-match
  threshold (#32).** `scoring.py` documented that the +0.15 GUID boost "cannot
  rescue a name mismatch", but the boost was added *after* the fuzzy ceiling,
  so any fuzzy ratio above ~0.882 auto-matched on the GUID alone — a
  one-character difference, a tribute band, or any close-but-wrong entry a
  mis-tagged Plex GUID points at. The existing test paired Radiohead with
  *Coldplay*, so unrelated that it passed either way. The boost now applies only
  where the name component already reached exact or exact-alias, and the fixture
  battery carries the near-miss case.

- **The release-type filter was silently bypassed for promoted artists (#33).**
  `effective_watch_settings_for_mbids` omitted any MBID with no live Plex owner,
  which is precisely what an F8-promoted recommendation is, and `watch_artist`
  read that absence as "no restriction". Every EP, single, live album and
  compilation from a promoted artist fired a real notification while the same
  release from an owned artist was correctly filtered. Unowned identities now
  resolve to the global defaults, so "quiet by default" means the same thing for
  discovered and owned music.

- **The iCal feed showed releases RSS and notifications suppressed (#34).** The
  type filter is enforced at event-creation time, which RSS inherits for free;
  the calendar reads `release_groups` directly — deliberately, so a date change
  moves an entry instead of duplicating it — and so bypassed the filter. A user
  who kept the albums-only default still got singles and EPs on their calendar.
  `list_upcoming_releases` now applies the same policy. Muting is deliberately
  still not applied there: muting suppresses deliveries only.

- **The roadmap said two different things about M1 (#21).** §1 called M1
  complete while §7 and §8 recorded its ≥90% field auto-match criterion as
  unmet. All three now say the same thing: M1 is feature-complete with the U8
  validation spike outstanding, so the auto-match thresholds remain provisional.

### Added

- **A ratchet on references to paths outside the repository (#22).** 39
  committed references point at a sibling planning directory that is not a git
  repository and never has been (issue #22 names it); they resolve to nothing
  for anyone who clones encore, and the two most load-bearing — the M0–M4 exit
  criteria and the F1–F14 feature plan — would go public with the repo at M4. Retiring them is a
  per-document decision for the maintainer; `make external-refs` meanwhile makes
  `.external-refs.yml` a ceiling, so the count can fall freely but cannot grow
  without a deliberate, reviewable edit.

- **`encore match` and `encore matches` close the F2 CLI gap.** The matching
  engine (`MatchEngine`) and the review-queue storage methods have existed
  since F2 landed, but nothing in the shipped CLI or scheduler ever called
  them — the F2 CHANGELOG entry said so plainly ("nothing calls the engine
  on a schedule until F1's sync loop integrates it"), and until now that
  integration didn't exist anywhere, CLI included. A freshly synced library
  had no path from `encore sync` to a populated `artist_matches` table, so
  `encore watch` always saw zero watched artists. `encore match` runs one
  on-demand matching pass over synced-but-unmatched artists (skip-don't-queue
  on a per-artist MusicBrainz failure, same posture as `encore watch`);
  `encore matches list` shows the review queue with its ranked candidates,
  and `encore matches resolve`/`skip` decide them. A scheduled match job
  (parity with sync/watch/notify) remains open — this closes the on-demand
  path, not the automatic one.

- **Release publication now has a trusted-main control plane.** A read-only
  verifier checks an existing SSH-signed stable tag, signer, main ancestry,
  package version, changelog, and the full gate. The exact verified commit
  produces distributions, SBOM, provenance, and a scanned image; a separate
  checkout-free publisher rechecks the tag object before creating the release.

### Added

- **RED metrics for the HTTP surface — the observability debt, paid
  (OBS-11).** Every request is observed into a thread-safe in-process
  registry (Rate, Errors, Duration count/sum/max) and exposed at
  `/metrics` in Prometheus text format, dependency-free. Labels are
  **route templates, never raw paths** — feed URLs embed a capability
  token in the path, so unmatched requests aggregate under one opaque
  `unmatched` label and a regression test pins that a token-bearing
  request leaves nothing but the template behind. `/metrics` carries no
  taste data (templates, methods, statuses only) and is unauthenticated
  by design on the localhost default bind.
- **Promoted recommendations join the watched library (M3/F8).** Promoting
  a candidate (`encore recommendations promote --mbid …`) is the explicit
  opt-in: its MBID joins the release-watch pool, so its new releases and
  future-dated announcements flow through the same event → channel →
  feed pipeline as owned music, rendered with the candidate's name even
  though it has no Plex row (the calendar includes it too). Dismissing —
  or dismissing after promoting — removes it from the pool again. A
  dismissed or untouched candidate is never watched: discovery stays
  strictly opt-in, capped at exactly the artists you chose.
- **Similar-artist recommendations with visible provenance (M3/F7).** A
  weekly refresh (`$ENCORE_REC_INTERVAL_HOURS`, default 168; fifth
  scheduler with its `/readyz` heartbeat) seeds ListenBrainz labs'
  similar-artists dataset from the watched library — batched fifty MBIDs
  per polite request, scores aggregated across seeds and **weighted by F9
  listening history** (an all-zero play history degrades to unweighted
  seeding). Every candidate carries provenance: which owned artists
  produced it and what each contributed, rendered as "similar to X, Y"
  in `encore recommendations list`. `dismiss` pins a candidate out of all
  future refreshes; `promote` marks it for F8's discovery watch. Owned
  artists are never candidates. The intelligence is MetaBrainz's open
  dataset — no ML in-process, ADR-0009 stays true.
- **Listening-history weighting (M3/F9).** The sync now reads each
  artist's lifetime play count from the Plex server it already talks to
  (read-only, no extra requests — `viewCount` rides the inventory
  response) and stores it per artist (`encore artists list` shows plays
  and the normalized 0–1 listening weight). The most-played artist weighs
  1.0; an unplayed or history-less library weighs all-zero, which is the
  documented degrade-to-unweighted signal downstream consumers (the F7
  rec seeder) check for. Deliberately *not* done here: auto-boosting
  notification priority from play counts would be silent magic — F10's
  explicit `--priority instant` tier is the way an artist breaks a digest
  window, and the weighting stays visible and explainable instead.
- **Per-artist and global watch settings — release types, muting, priority
  (M3/F10).** The noise-control keystone, resolved in one new policy layer
  (`encore.artistsettings`) that every consumer shares. **Types:** a
  release-group reaches you only when its MusicBrainz type tags are all
  opted in — albums-only by default (`encore settings default-types` to
  change globally; `encore artists settings --allow-primary/--allow-secondary`
  per artist). A live album needs both `album` and `live`; an unknown
  future MusicBrainz tag blocks conservatively rather than spraying noise.
  **Muting:** `--mute`, `--mute-until YYYY-MM-DD`, or `--unmute` suppresses
  deliveries while events stay recorded — un-muting never replays what it
  silenced (suppressed events settle without a send). **Priority:**
  `--priority instant` breaks digest windows; `digest` waits even on
  instant channels; normal follows each channel's mode. Filtered releases
  still land in `release_groups` so the diff stays exact, counted as
  `filtered=` in watch output; flipping a filter on starts from today,
  never from yesterday's back catalog.
- **A scheduled matching job closes the F2 automatic-path gap.** The F2
  CLI entry above closed the on-demand path and said plainly that "a
  scheduled match job (parity with sync/watch/notify) remains open." It is
  open no longer. A fourth scheduler runs the same `run_matching_pass` as
  `encore match` — one shared pass, so the manual and automatic paths
  cannot drift — over the synced-but-unmatched backlog, daily by default
  (`$ENCORE_MATCH_INTERVAL_HOURS`; `<= 0` disables). No credential gate
  (MusicBrainz is keyless) and no steady-state cost: an artist with *any*
  decision is excluded from the backlog, so a fully matched library costs
  zero outbound requests, while an artist whose pass failed keeps no
  decision and is retried — alone — by the next cycle. `/readyz` carries
  the heartbeat check for all four schedulers.
- Give the pre-UI Accessibility N/A state an explicit reason in the standards
  register so automated conformance does not accept an unexplained exemption.
- **F5 standing feeds — RSS + iCal behind a capability URL (M2, 2026-08-04).**
  `src/encore/feeds/` gives the release radar two subscribe-once surfaces: an
  RSS 2.0 feed of release events (`/feeds/<token>/releases.xml`, newest 100,
  items rendered by the same translated F4 renderer notifications use, with
  the event id as a stable non-permalink `guid` and MusicBrainz's public
  release-group page as the item link) and an iCal feed of upcoming release
  dates (`/feeds/<token>/upcoming.ics`) — announced releases land in the
  user's actual calendar as all-day, `TRANSP:TRANSPARENT` entries whose `UID`
  is the release-group MBID, so a date change *moves* the entry instead of
  duplicating it. Both surfaces share F4's type label
  (`release_type_label`, lifted out of the notification renderer), so a live
  record reads as "Album (Live)" on the calendar and in the feed rather than
  drifting into a plain "Album" on one of them. The feeds are taste data, so the URL is the auth
  (docs/adr/0013): an unguessable token, minted lazily by `encore feeds show`,
  **Fernet-encrypted at rest** like the Plex token (migration v6), compared in
  constant time, revocable at a stroke with `encore feeds rotate`. Every
  unauthorized shape — wrong token, no token minted, storage not open, a key
  that no longer decrypts, a method other than `GET`/`HEAD`, a trailing slash
  — is the byte-identical bare 404 a nonexistent route returns, pinned probe
  by probe by `no_outing` tests against the sentinel artist. Making that true
  rather than merely intended cost three FastAPI defaults: the app publishes
  **no OpenAPI schema, no `/docs` and no `/redoc`** (all three were handing an
  unauthenticated caller the exact gated URL template), answers a feed-path
  method mismatch with 404 instead of `405 + Allow`, and does not redirect
  trailing slashes. Both feeds send `Cache-Control: private, no-store`. The
  calendar **never invents a day**: only
  day-precision MusicBrainz dates (from today forward, watched artists only)
  become VEVENTs; `2027` and `2027-03` announcements stay in the RSS feed
  verbatim. RFC 5545 mechanics (TEXT escaping, 75-octet folding, CRLF) are
  hand-rolled and pinned by tests rather than imported.

  RFC 5545 escaping covers **every control character the TEXT production
  forbids**, not just `\n`: a title carrying `\r\n` used to emit a bare CR
  inside a content line, which any parser that splits on lone CRs — Python's
  own `str.splitlines`, for one — reads as an injected line.

  Scope honesty: **no real reader or calendar client has subscribed yet** —
  feed shape is proven against the RFCs' rules offline, and "Google Calendar
  accepts this" joins the live-service items in the M2 exit soak. The token
  travels in the URL, so whatever the operator puts in front of encore — a
  reverse proxy, the reader's own history — may see it (docs/adr/0013
  §consequences). Encore's own logs never do, and neither does the server it
  ships: `encore serve` runs uvicorn with `access_log=False`, because
  otherwise every feed poll wrote the capability URL to `docker logs` for
  good. Proven by a `no_secrets_in_logs` test that drives a **real running
  uvicorn** and carries a positive control, the previous one having inspected
  a stream the access log never reaches. One token gates both feeds;
  per-subscriber tokens are out of scope at this size.

- **F4 notifications — Apprise fan-out (M2, 2026-08-01).** `src/encore/notify/`
  turns the events F3 records into messages a human receives. Channels are
  Apprise destinations (ntfy, Discord, email, Telegram, Pushover, and the
  generic webhook that stays the published answer to "wire it to my
  downloader"), stored in a new `channels` table with the **URL Fernet-encrypted
  at rest** — an Apprise URL is a credential, and a raw-bytes test proves the
  plaintext never reaches the database file. Fan-out is a materialized
  `deliveries` queue, one row per (event, channel), so a Discord success and an
  email backoff are independent facts rather than one flag on the event
  (docs/adr/0012, migration v5). Failures **retry with bounded exponential
  backoff** (5/10/20/40 minutes, then terminal) and land on the channel row, so
  `encore channels list` shows a dying webhook instead of silence. Two cadences:
  instant (one notification per event) and digest (a rollup per
  `digest_interval_hours`, capped in length, where a digest of one renders as a
  plain notification). Notifications carry every field the plan asks for —
  artist, title, primary+secondary type, MusicBrainz's partial date verbatim,
  a Cover Art Archive link, and an `app.plex.tv` deep link built from the machine
  identifier the sync now learns read-only. Adding a channel **never replays
  history**: only events newer than the channel fan out to it, the
  don't-flood-on-first-contact rule ADR-0011 applies to artists, applied to
  destinations. A third scheduler (`notify-deliver`,
  `$ENCORE_NOTIFY_INTERVAL_MINUTES`, default 15 minutes, coalescing) runs the
  cycle and joins the `/readyz` scheduler checks; `encore notify` runs it on
  demand; `encore channels add|list|remove|enable|disable|test` manages
  destinations, reading the URL from a hidden prompt or stdin and never printing
  it back.
- **The in-app feed, as `encore events` (F4).** The always-works fallback for
  when every channel is broken. It is deliberately a **CLI surface, not an HTTP
  route**: the feed is pure taste data, encore has no authentication until F6
  sets the admin password, and an unauthenticated `/events` on a published
  container port is exactly the household-observer harm the no-outing lens
  exists to prevent (docs/adr/0012, residual-risk RR-04).
- **The i18n seam is live (I18N-02, 2026-08-01).** F4's notification text is the
  project's first user-facing string, so `src/encore/i18n.py` ships with it
  rather than after it: `_()`/`_n()` with named `%(placeholder)s` substitutions,
  catalogs under `src/encore/locales/`, and a committed extraction template
  gated by `make i18n-check` in `make verify` and CI (I18N gate G2-lite). A
  pseudolocale test compiles a catalog at runtime and asserts the renderer picks
  it up — without it, "the seam exists" would be unfalsifiable. Still
  English-only; G7/G6/G5/G3 stay deferred with reasons in `docs/I18N.md`.

  Scope honesty: **no message has been delivered to a real service.** Every path
  is proven offline against a `NotificationSender` seam plus the real Apprise URL
  parser, but "Discord accepted this" needs a Discord webhook and is recorded as
  an open manual gate in `docs/ROADMAP.md` §7, to be closed during the M2 exit
  soak. Cover-art URLs are constructed, never verified — checking would cost a
  request per event, and the link 404s when the archive has no art. Rendering is
  transport-neutral text: no Discord embeds, ntfy priority headers, or HTML
  email. Notification *filtering* (albums-only defaults, per-artist mutes) is
  F10 at M3, so a digest's only volume control today is its length cap. The
  `deliveries` queue is never pruned; retention lands with F15 at M4. RSS and
  iCal feeds (F5) and the onboarding wizard (F6) are still ahead in M2.

- **F3 release watching (M2, 2026-07-31).** `src/encore/watch/`: the MusicBrainz
  release-group poller and diff engine (docs/adr/0001 + new docs/adr/0011).
  The WS/2 client gains a paginated `browse_release_groups` that draws from the
  **same process-global 1 req/s rate limiter** as F2's search — one MetaBrainz
  budget, never two (encore-plans/04's load-bearing math), with `Retry-After`
  honored and a defensive per-artist page cap. New `release_groups` + `events`
  tables (migration v4) record the diff: first poll of an artist **baselines
  the back catalog silently** (no notification flood on day one); after that,
  unseen groups become `new` events, future-dated groups become `upcoming`
  (announcements pierce the baseline — they feed the F5 calendar), and revised
  first-release dates become `date_changed`. Reissues/edition-adds of a seen
  group can never re-alert, by construction. Watched artists = matched
  (`auto`/`manual`) AND still present in Plex — tombstoned artists unwatch on
  the next cycle (F1 acceptance). A second background scheduler (`mb-watch`,
  `$ENCORE_WATCH_INTERVAL_HOURS`, default daily, first run one interval out,
  coalesce-after-downtime — skip-don't-queue, risk R8) runs the cycle;
  `encore watch` runs it on demand; `/readyz` now includes the promised
  scheduler check (a started-then-dead scheduler is unready; disabled/idle is
  not). Per-artist MetaBrainz failures are counted and skipped, never queued.
  `no_outing` marker tests pin that artist names, MBIDs, and release titles
  never reach a log line at any level. Scope honesty: events are recorded, not
  yet delivered (F4 Apprise fan-out and F5 feeds are next); cover-art capture
  (Cover Art Archive) lands with F4's rendering, so no `cover_url` column yet;
  polling is sequential under the shared limiter rather than staggered across
  the day — the limiter, not stagger, is the politeness guarantee; the
  24h-soak / zero-rate-limit-violation acceptance needs a real deployment.

- **F2 MusicBrainz identity matching + review queue (M1, 2026-07-17).**
  `src/encore/matching/`: a polite MusicBrainz WS/2 search client (descriptive
  User-Agent, process-global 1 req/s rate limiter that F3 must reuse,
  `Retry-After` honored with bounded retries, Lucene escaping); a confidence
  scorer (normalized-name exact > alias > bounded fuzzy, MB-score prior,
  type/country hints, Plex-GUID MBID as a bounded score boost only — never a
  review skip); and a cache-first engine that auto-matches at or above the
  threshold and queues everything else for review. Decisions persist in a new
  `artist_matches` table (migration v3) as a permanent cache — one MB query
  per artist unless a re-match is forced — with manual resolve/re-match/skip
  always available. A 22-case known-nasty fixture battery (homonyms,
  diacritics, aliases, typos, tribute traps, one-album artists, empty
  results) gates ≥95% correct terminal decisions and zero wrong auto-matches
  in CI; `no_outing`/`no_secrets_in_logs` marker tests prove artist names,
  MBIDs, and the Plex token never reach a log line or an outbound MB request
  (httpx request-URL logging is deliberately suppressed for this reason).
  Scope honesty: thresholds are provisional until the real-library validation
  spike (roadmap U8) freezes them; the fixture payloads are synthetic
  WS/2-shaped documents, not live recordings; there is no review UI yet (the
  ≤3-clicks fix flow is M2) and nothing calls the engine on a schedule until
  F1's sync loop integrates it.

- **F1 Plex library sync (M1, 2026-07-17).** A read-only Plex adapter
  (`src/encore/plex/`, docs/adr/0007) wraps python-plexapi behind two mechanical
  guarantees: a transport-level `ReadOnlySession` that raises on any HTTP method
  other than GET/HEAD/OPTIONS before a byte leaves the process, and a facade
  whose public surface is asserted by test to contain no mutating operation.
  `encore plex configure` stores the server URL + token (token prompted or piped,
  never a CLI flag) and an optional multi-library selection; `encore sync` runs
  the on-demand inventory (`src/encore/sync.py`): upsert on the Plex rating key,
  tombstone artists that disappear (row kept, artist unwatched), resurrect them
  when they return, and skip "Various Artists" compilation pseudo-artists. A
  background scheduler (`src/encore/scheduler.py`, APScheduler) re-syncs daily by
  default (`$ENCORE_SYNC_INTERVAL_HOURS`; disabled when no Plex connection is
  configured; first run one interval out so restart loops never hammer Plex).
  Contract tests run against recorded-shape Plex XML fixtures including
  pagination, so a plexapi upgrade that changes endpoints or attributes fails in
  CI, not in an install. CI stage 8 (responsible-tech guards) is now an explicit
  blocking step: `make responsible` runs the `read_only_plex`,
  `no_secrets_in_logs`, and `no_outing` marker tests (the no-outing battery
  grows with the F4/F5 egress surfaces at M2). Scope honesty: no MusicBrainz
  matching yet (F2) — synced artists are stored unmatched; nothing is watched or
  notified yet (F3-F5).

- **Semgrep is now a blocking merge/release gate (SEC-07/SEC-02).** The pinned
  CLI scans `p/default`, `p/python`, and a repository rule that rejects passing
  token/secret/password/credential/taste fields to Python log calls. It runs
  inside `make security`, so local, CI, and tag verification share one command;
  inline `nosemgrep` suppressions are disabled, the custom rule has a regression
  fixture, and `.semgrep-waivers.yml` is committed with no waivers.

- **F0 storage & secrets layer (M1, 2026-07-11).** SQLite (WAL) via SQLModel in a
  single data directory (`src/encore/storage.py`), with ordered forward
  migrations tracked in `PRAGMA user_version`; a Fernet key file created 0600
  beside the database encrypting secret-bearing columns at rest
  (`src/encore/secretstore.py`, docs/adr/0008) — proven by a test that greps
  the raw database bytes for the plaintext token; the `settings` singleton
  table holding the Plex base URL + encrypted token (`src/encore/models.py`).
  `encore serve --data-dir` is back and wired for real this time (explicit
  flag > `$ENCORE_DATA_DIR` > `./data`), the Dockerfile `CMD` passes
  `--data-dir /data` again, and `/readyz` performs an actual database probe
  instead of returning a literal. Scope honesty: no Plex sync, matching, or
  scheduler yet — this is the prerequisite layer F1/F2 build on.

- **Gate top-ups (2026-07-09).** `make verify` grew four gates: `osv-scanner`
  against `uv.lock` as the second dependency-scan engine beside pip-audit
  (SEC-11/13, roadmap B5); `make slo-check` schema-validating `slos/*.yaml`
  against the Observability Standard §4 shape (OBS-14, B6 part 1 —
  `scripts/validate_slos.py`); `make citation-check` (pinned `cffconvert
  --validate`, DOC-08, B10); and `make wheel` (`uv build`, CQ-10, B7 — the
  container is no longer the only build artifact). `release.yml`'s
  `verify-at-tag` now also refuses to release a tag whose `CHANGELOG.md` lacks
  a matching `## [X.Y.Z]` section (REL-10, B11). ruff's pydocstyle (`D`, pep257
  convention) joined the lint gate (CQ-31, B9). `PyYAML`/`types-PyYAML` added
  to the dev dependency group for the SLO validator.

- **Project scaffolding (M0).** Apache-2.0 license, standards conformance from day
  zero (CI-fetch of the portfolio's private `portfolio-standards`, pinned to
  `v1.0.1`), ADRs 0000–0008, `docs/ROADMAP.md` metrics ledger,
  `docs/RESPONSIBLE-TECH-AUDITS.md`, `docs/I18N.md`, a CI gate covering format,
  lint, strict typing, tests with coverage, dependency + secret scanning, and
  CodeQL, plus a health-check-only FastAPI app and Dockerfile as the empty
  src-layout package the gate runs against.
- **Conformance remediation (2026-07-05).** `docs/audits/dpia.md` (a real M0 DPIA,
  not a placeholder); ADR-0009 (AI-Evaluation N/A) and ADR-0010 (branch-protection
  posture) plus `docs/adr/template.md`; `.github/PULL_REQUEST_TEMPLATE.md`;
  Harden-Runner (audit mode) on every workflow; zizmor workflow-SAST job; CodeQL's
  `actions` language pack; a weekly full-history TruffleHog scan
  (`.github/workflows/trufflehog.yml`); a real Trivy container-CVE scan on every
  build (`ci.yml` Stage 9) and at release (`release.yml`); a container bring-up +
  `/livez` check in CI; `scripts/todo-gate.sh` (`make todo-gate`) enforcing an
  issue or milestone reference on every `TODO`/`FIXME`/`HACK`; ruff `C90`
  (max-complexity 10) and `TD`/`PGH` rules; `pytest --import-mode=importlib`;
  `OTEL_SERVICE_NAME` in the Dockerfile.
- **Standards conformance re-check** against the 2026-07-05 portfolio audit
  landed as `audit-2026-07-05/encore-REMEDIATION.md`'s dated status markers and
  execution log — see that file for the full per-item accounting.

### Security

- **The image takes Debian's published security updates at build time
  (2026-08-26).** The runtime stage now runs `apt-get upgrade` before dropping
  to the non-root user. `python:3.12-slim` is rebuilt on its own cadence, so
  between a Debian security upload and the next base-image push the tag ships
  packages Debian has already fixed — and because Trivy runs with
  `--ignore-unfixed`, exactly those packages are what turns the SEC-28
  Container CVE scan red. It first went red on `main` on 2026-08-22 with 36
  HIGH findings across the `util-linux` binaries
  (CVE-2026-53612/53613/53614/53615, `mount` TOCTOU and a SUID
  nosuid/noexec bypass) and stayed red for four days. Deliberately not a
  hand-listed set of packages: by 2026-08-26 the base image had picked
  util-linux up on its own and openssl CVE-2026-14456 (QUIC unbounded memory
  growth, HIGH) had taken its place, so a list pinned to the CVE of the week
  is stale before it merges. The image runs as `encore` (uid 10001) exactly
  as before; the Python layer is untouched and stays pinned by `uv.lock`.

- **`cryptography` raised to `>=50,<51` (2026-08-04).** The locked 49.0.0 picked
  up GHSA-g6cj-pr64-35w5 (CVSS 8.2, High) after the 2026-08-01 CI run, so both
  `pip-audit` and `osv-scanner` — and therefore `make verify` and CI — were red
  on `main` before this branch touched anything. The floor moved to 50 rather
  than the ceiling merely widening, because everything below it is the
  vulnerable range. This is the library that encrypts the Plex token, Apprise
  URLs, and now the feed token, so it is not a bump to defer. Lock updated with
  `--upgrade-package cryptography`; nothing else moved.

### Changed

- **Portfolio standards pin moved from v3.0.0 to v3.0.1 (2026-10-02).**
  `.standards-version` and the `ref:` in `.github/workflows/standards.yml` move
  together. v3.0.1 is a patch release: re-verified freshness stamps, text
  corrections and tooling fixes, with no control, threshold or gate changed.
- **Portfolio standards pin moved from v1.0.1 to v3.0.0 (2026-10-02).**
  `.standards-version` and the `ref:` in `.github/workflows/standards.yml` move
  together. Under v1.0.1 the freshness gate failed: four standards (CI/CD, Code
  Quality, Quality & Metrics and the Responsible-Tech Framework) were last
  verified 2026-06-21, 103 days earlier, past their 92-day cadence. v3.0.0
  carries the re-verified texts and its freshness gate passes.
- **`CITATION.cff` no longer records a `date-released` for 0.1.0.** No tag names
  0.1.0, and v3.0.0's DOC-08 check fails a release date on an unreleased
  version. This returns the file to the undated state the 2026-07-14 audit
  entry describes; the date is set when the first release is tagged.
- **Audit truth-up for the F5 surface (2026-08-04).** `docs/audits/residual-risk.md`
  activates RR-06 (feed tokens are live bearer credentials) and adds RR-07
  (one token means all-or-nothing revocation); the DPIA inventory gains the
  encrypted feed token and a feed-*content* row naming cloud feed readers and
  calendar providers as recipients; the threat model records the feeds as the
  first inbound surface returning library content; and `docs/ROADMAP.md` §1
  finally says M2 rather than M1, with the a11y rows explaining why a feed
  document is not an a11y surface and the SLO row marking the RED-metrics debt
  due now that HTTP routes exist.
- **Standards audit remediation (2026-07-14).** Raised the declared mypy floor to
  `>=1.18`, restored automatic CodeQL scans on every `main` update plus a weekly
  schedule, and aligned the README/i18n declarations with the canonical standards
  names and reason-bearing N/A syntax. `CITATION.cff` remains deliberately undated
  until the first real tag; CFF 1.2.0 defines `date-released` as optional.
- `SECURITY.md` now leads with the email reporting channel: GitHub private
  vulnerability reporting is non-functional on a private free-plan repo
  (DOC-09, B13) — reorder back when the repo flips public. Its phantom
  `tests/fixtures/` reference now points at `tests/` until real fixture trees
  land with F1.
- `codeql.yml` scans automatically again (push to `main` + weekly + manual
  dispatch) with SARIF findings gated in-run because private-repo upload is
  unavailable without GHAS. GitHub Actions jobs remain externally blocked by the
  account budget; the configured controls are preserved rather than weakened.
  `docs/ROADMAP.md`'s §7 ledger states the real trigger state and §11 gained an
  explicit `### Observability` subheading (OBS-21, B12).
- CI (`ci.yml`) and the release gate (`release.yml`) now install via
  `uv sync --frozen` and run the actual `make` targets (`make install`,
  `make lint`, `make type`, `make cov`, `make security`, and — for
  `release.yml`'s `verify-at-tag` — the literal `make verify`), instead of a
  hand-copied `pip install -e ".[dev]"` that floated free of `uv.lock` and
  quietly drifted from what `make verify` actually runs (CQ-09, CICD-27).
  `release.yml`'s `verify-at-tag` job now runs the security stage
  (pip-audit + gitleaks) it previously omitted entirely (REL-14, SEC-11).
- Dev dependencies moved from `[project.optional-dependencies].dev` to PEP 735
  `[dependency-groups].dev` (CQ-27); install accordingly with
  `uv sync --frozen --all-extras --group dev` (`make install`).
- `__version__` (and the value `FastAPI(version=...)` reports) is now derived via
  `importlib.metadata.version("encore")` instead of being hand-copied in
  `src/encore/__init__.py` and `src/encore/app.py` separately (REL-02).
- README's standards-conformance table no longer states present-tense claims for
  things that don't exist yet (structured JSON logs, day-one i18n catalog
  infra, an unqualified accessibility "✅") — each now names its actual M0 state
  and activation milestone (DOC-14).

### Fixed

- Storage now fails closed when an existing database has no companion Fernet
  key instead of silently minting an unusable replacement. Existing key files
  must be regular, non-symlink paths with no group/other permissions, and a
  concurrent first-start process reuses the exclusive-create winner or reports
  a clear recovery error. CodeQL no longer requests `security-events: write`
  while SARIF upload is disabled, and the DPIA now correctly distinguishes the
  plaintext Plex base URL from the encrypted token. Backup documentation now
  requires a stopped, consistent copy of the complete `/data` fileset and states
  explicitly that a whole-volume backup contains the decryption key and must be
  protected as secret material.

- README/`docs/ROADMAP.md` pointed at `docs/audits/dpia.md`, which did not exist;
  the file is now a real, if narrow, M0 DPIA rather than a corrected-away claim.
- `docs/RESPONSIBLE-TECH-AUDITS.md` §F claimed "CI itself runs with
  deny-by-default egress" with no egress control configured anywhere; Harden-Runner
  (audit mode) is now wired into all four workflows, and the claim is worded to
  match reality (audit, not yet enforcing).
- `.github/workflows/standards.yml` referenced a `.standards-version` file that
  didn't exist; it's now committed and holds the same tag the workflow fetches.
- `release.yml`'s `# TODO ... Trivy` comment had fooled the portfolio's Tier-1
  conformance checker into crediting a container scan that didn't exist
  (`container_cve_scan: pass`, a false green). A real, SHA-pinned
  `aquasecurity/trivy-action` step now runs on every container build.
- `src/encore/cli.py`'s `--data-dir` flag was parsed but never used, while the
  Dockerfile's `CMD` passed it anyway; the flag is dropped until M1's storage
  layer gives it something to do, and the Dockerfile no longer passes it.

[Unreleased]: https://github.com/ChelseaKR/encore/commits/main
