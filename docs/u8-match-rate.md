# U8: the auto-match rate on a real library

Measured 2026-12-19 (issues #45, #46). This is the M1 field measurement that
`docs/how-matching-decides.md` calls provisional.

## Result

**With the same-name tie-breaker: 99.0% auto-matched (407 of 411 artists). M1's
90% criterion is met.** Without it, the name-only rule auto-matched 84.4% (347 of
411). Both figures come from the same MusicBrainz answers; the tie-breaker run
made no new MusicBrainz request.

| | Name only | With the tie-breaker |
|---|---|---|
| Artists in the library (album artists) | 412 | 412 |
| Skipped as a compilation pseudo-artist ("Various Artists"), as `encore sync` does | 1 | 1 |
| Searched on MusicBrainz | 411 | 411 |
| Not searched | 0 | 0 |
| Auto-matched on an exact name, no tie | 347 | 347 |
| Auto-matched by the tie-breaker | 0 | 60 |
| Sent to the review queue | 64 | 4 |
| Wrong auto-matches (disagree with the reference) | 1 | 1 |

No auto-match came from an alias or a fuzzy name.

The tie-breaker (`tie-broken-by-plex-credit` in `docs/how-matching-decides.md`)
acts only when two or more candidates are inside the ambiguity margin. It looks
up who is credited on up to three of the MusicBrainz releases Plex's own agent
matched for the artist's albums, and auto-matches only if exactly one tied
candidate is credited and matches the name exactly or by alias. The thresholds
did not change.

## Were the auto-matches right?

Each artist was compared with a reference: the MusicBrainz artist credited on the
albums Plex's own agent had matched in this library. 405 of the 411 artists had
one. This is not a person checking each row (that is `encore matches audit` and
`encore matches score`).

| Auto-matches | Name only | With the tie-breaker |
|---|---|---|
| Agree with the reference | 342 | 402 |
| Disagree with the reference | 1 | 1 |
| No reference to compare with | 4 | 4 |

So 402 of the 403 auto-matches that could be checked agree (99.8%). The one
disagreement is the same artist in both runs: a single-word name shared by several
artists, where the reference was not among the eight candidates MusicBrainz
returned. The tie-breaker did not touch it, because it was not a tie.

**Read the 60 tie-broken agreements with care.** For those artists the reference
and the tie-breaker draw on the same evidence (who is credited on the releases
Plex matched), so their agreement shows the two are consistent, not that a second
opinion confirmed them. The reference counts credits on all of an artist's
releases; the tie-breaker reads at most three, so they could have differed, and
did not. A check that does not share that evidence: MusicBrainz's own search
ranking put the tie-breaker's choice first for 57 of the 60, and lower for 3. A
person reviewing a sample in `encore matches audit` is still the only independent
check.

## Why the other 4 went to review

| Reason | Name only | With the tie-breaker |
|---|---|---|
| Two or more candidates have exactly this name (the ambiguity margin) | 62 | 2 |
| No candidate has this exact name or alias | 1 | 1 |
| MusicBrainz returned no candidates | 1 | 1 |

When two MusicBrainz artists share a name exactly, their scores differ only by
MusicBrainz's own search score (at most 0.05), which is under the 0.03 ambiguity
margin in most cases. The tie-breaker settled 60 of those 62 ties. The 2 it left
have no Plex-matched release crediting any tied candidate; for both, the
reference was not among the candidates either, so a guess would have been wrong.

| Review-queue artists, with the tie-breaker | Artists |
|---|---|
| Reference was not among the candidates | 2 |
| No reference | 2 |

## What the thresholds change

The same candidates were re-decided offline at other settings, with the
tie-breaker on:

| Auto threshold | Ambiguity margin | Auto-matched | Disagree with reference |
|---|---|---|---|
| 0.80 to 0.95 | 0.03 or 0.05 | 407 | 1 |
| 0.80 to 0.95 | 0 | 409 | 4 |

The auto threshold makes no difference on this library, because every candidate
either matches the name exactly or scores well under 0.80. Removing the margin
would add 2 auto-matches and 3 wrong ones, because it resolves a tie by
MusicBrainz's search ranking alone. The thresholds in
`src/encore/matching/scoring.py` stay as they are.

Reading one release per tied artist, or every release, gives the same 407 as the
cap of three: on this library, the first Plex-matched release was enough.

## How it was measured, and how to rerun it

- The artist list came from a read-only snapshot of the library taken on
  2026-11-29 by the owner's local library-gap tool (artist names and Plex's own
  album matches). Nothing connected to the Plex server for this run, and no Plex
  token was read.
- `scripts/match_spike.py` runs the production search and
  `decide_with_plex_credits()` with the same hints `encore match` builds, and
  prints counts only. It refuses an
  input or cache file inside this repository, because a library's artist list is
  taste data (`docs/audits/dpia.md`).
- MusicBrainz was queried once per artist, one request every 2 seconds (slower
  than the 1 a second MetaBrainz allows, to honor the 2-second crawl delay in its
  robots.txt). The search service was shedding load that morning, so the run
  resumed from its cache across several passes.
- The tie-breaker run re-decided those cached candidates offline. The release
  credits came from the same 2026-11-29 snapshot (the library-gap tool had
  already looked up each of the 1,026 releases Plex matched), so it sent no
  request to MusicBrainz or Plex.

To rerun on another library, write a JSON list of `{"name": ...,
"reference_mbid": ..., "album_release_mbids": [...]}` outside the repository (the
reference may be `null`) and run:

    uv run python scripts/match_spike.py ARTISTS.json --cache CANDIDATES.json

Add `--offline` to re-decide from the cache without contacting MusicBrainz, and
`--release-credits CREDITS.json` (a JSON object from release MBID to the credited
artist MBIDs) to turn the tie-breaker on. Without it the spike measures the
name-only rule.
