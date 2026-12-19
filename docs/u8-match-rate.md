# U8: the auto-match rate on a real library

Measured 2026-12-19 (issues #45, #46). This is the M1 field measurement that
`docs/how-matching-decides.md` calls provisional.

## Result

**84.4% auto-matched (347 of 411 artists). M1's 90% criterion is not met.**

| | Artists |
|---|---|
| Artists in the library (album artists) | 412 |
| Skipped as a compilation pseudo-artist ("Various Artists"), as `encore sync` does | 1 |
| Searched on MusicBrainz | 411 |
| Not searched | 0 |
| Auto-matched | 347 |
| Sent to the review queue | 64 |

Every auto-match was on an exact name. None came from an alias or a fuzzy name.

## Were the auto-matches right?

Each artist was compared with an independent reference: the MusicBrainz artist
credited on the albums Plex's own agent had matched in this library. 405 of the
411 artists had one. This is not a person checking each row (that is
`encore matches audit` and `encore matches score`), but it is a second opinion
that does not come from encore's matcher.

| Auto-matches | Artists |
|---|---|
| Agree with the reference | 342 |
| Disagree with the reference | 1 |
| No reference to compare with | 4 |

So 342 of the 343 auto-matches that could be checked agree (99.7%). The one
disagreement is a single-word name shared by several artists; encore's pick and
the reference are different people, and the reference was not among the eight
candidates MusicBrainz returned.

## Why the other 64 went to review

| Reason | Artists |
|---|---|
| Two or more candidates have exactly this name (the ambiguity margin) | 62 |
| No candidate has this exact name or alias | 1 |
| MusicBrainz returned no candidates | 1 |

The review queue is almost entirely same-name artists. When two MusicBrainz
artists share a name exactly, their scores differ only by MusicBrainz's own search
score (at most 0.05), which is under the 0.03 ambiguity margin in most cases, so
encore asks instead of guessing. Against the reference:

| Review-queue artists | Artists |
|---|---|
| Reference is encore's top-ranked candidate | 57 |
| Reference is a lower-ranked candidate | 3 |
| Reference was not among the candidates | 2 |
| No reference | 2 |

## What the thresholds change

The same candidates were re-decided offline at other settings:

| Auto threshold | Ambiguity margin | Auto-matched | Disagree with reference |
|---|---|---|---|
| 0.80 to 0.95 | 0.03 or 0.05 | 347 | 1 |
| 0.80 to 0.95 | 0 | 409 | 4 |

The auto threshold makes no difference on this library, because every candidate
either matches the name exactly or scores well under 0.80. The margin is what
decides. Removing it would reach 99.5% auto-matched, but it would resolve
same-name artists by MusicBrainz's search ranking alone and quadruple the wrong
matches. The thresholds in `src/encore/matching/scoring.py` stay as they are.

What would close the gap is a better tie-breaker for same-name artists, not a
lower bar. Plex already knows the MusicBrainz release of many albums in a
library; the artist credited on those releases is the reference used above, and
it picks the right candidate for 57 of the 62 same-name ties. Using it is a
feature decision, not a threshold change.

## How it was measured, and how to rerun it

- The artist list came from a read-only snapshot of the library taken on
  2026-11-29 by the owner's local library-gap tool (artist names and Plex's own
  album matches). Nothing connected to the Plex server for this run, and no Plex
  token was read.
- `scripts/match_spike.py` runs the production search and `decide()` with the
  same name-only hints `encore match` uses, and prints counts only. It refuses an
  input or cache file inside this repository, because a library's artist list is
  taste data (`docs/audits/dpia.md`).
- MusicBrainz was queried once per artist, one request every 2 seconds (slower
  than the 1 a second MetaBrainz allows, to honor the 2-second crawl delay in its
  robots.txt). The search service was shedding load that morning, so the run
  resumed from its cache across several passes.

To rerun on another library, write a JSON list of `{"name": ..., "reference_mbid":
...}` outside the repository (the reference may be `null`) and run:

    uv run python scripts/match_spike.py ARTISTS.json --cache CANDIDATES.json

Add `--offline` to re-decide from the cache without contacting MusicBrainz.
