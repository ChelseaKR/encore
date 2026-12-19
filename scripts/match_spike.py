"""U8 validation spike: measure the auto-match rate on a real library (issue #45, #46).

Runs the production matcher (`MusicBrainzClient.search_artists` +
`decide_with_plex_credits`, with the hints `run_matching_pass` builds) over a list
of artist names and prints aggregate counts only. No artist name, MBID or title is ever printed, because a
library's artist list is taste data (docs/audits/dpia.md §4).

Input is a JSON list of ``{"name": str, "reference_mbid": str | null,
"album_release_mbids": [str]}``. The reference is an independent opinion of the
right artist, for example the artist credited on the albums Plex's own agent
matched; where it exists the spike also reports how often an auto-match agrees
with it. ``--release-credits`` is a JSON object mapping a release MBID to the
artist MBIDs credited on it, so the same-name tie-breaker runs offline; without
it the tie-breaker is off and the spike measures the name-only rule.

Raw MusicBrainz candidates are cached in ``--cache`` so the threshold sweep can be
rerun offline. The input and the cache hold taste data, so both must live outside
this repository; the script refuses a path inside it.

Usage: uv run python scripts/match_spike.py ARTISTS.json --cache CANDIDATES.json
       [--release-credits CREDITS.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from encore import __version__
from encore.matching.engine import decide_with_plex_credits
from encore.matching.mb import ArtistCandidate, MusicBrainzClient, MusicBrainzError, RateLimiter
from encore.matching.scoring import (
    _ALIAS_SCORE,
    AMBIGUITY_MARGIN,
    AUTO_MATCH_THRESHOLD,
    ArtistHints,
    MatchDecision,
    _name_component,
    decision_reason,
    score_candidate,
)
from encore.sync import is_compilation_artist

REPO_ROOT = Path(__file__).resolve().parent.parent
# encore's own name and version with no contact handle. (A distinct
# "encore-match-spike/1.0" agent was answered 503 on every request, 2026-12-19,
# while this one was answered 200.)
SPIKE_USER_AGENT = f"encore/{__version__} (self-hosted music library tool)"
# Slower than the 1 request a second MetaBrainz allows: musicbrainz.org/robots.txt
# asks for a 2-second crawl delay, and a one-off spike can afford to honor it.
SPIKE_INTERVAL_SECONDS = 2.0
MAX_BUSY_IN_A_ROW = 3
SWEEP_THRESHOLDS = (0.80, 0.85, 0.90, 0.95)
SWEEP_MARGINS = (0.0, 0.03, 0.05)


@dataclass(frozen=True)
class Outcome:
    """How one artist fared, in categories that carry no identifying data."""

    status: str  # "auto" | "pending"
    reason: str  # why it landed there
    agreement: str  # versus the reference


def classify(
    name: str,
    candidates: list[ArtistCandidate],
    reference: str | None,
    threshold: float = AUTO_MATCH_THRESHOLD,
    margin: float = AMBIGUITY_MARGIN,
    album_releases: tuple[str, ...] = (),
    credits: Callable[[str], tuple[str, ...]] | None = None,
) -> Outcome:
    """Decide one artist the way production does and label the result."""
    hints = ArtistHints(name=name, album_release_mbids=album_releases)
    decision = decide_with_plex_credits(
        hints,
        candidates,
        credits or (lambda _release: ()),
        auto_threshold=threshold,
        ambiguity_margin=margin,
        use_plex_credits=credits is not None,
    )
    if decision.status == "auto" and decision.chosen is not None:
        best = _name_component(name, decision.chosen)
        reason = "exact name" if best == 1.0 else "alias" if best >= _ALIAS_SCORE else "fuzzy"
        if decision_reason(decision, threshold, margin) == "tie-broken-by-plex-credit":
            reason = "tie broken by Plex credit"
        if reference is None:
            agreement = "no reference"
        else:
            agreement = "agrees" if decision.chosen.mbid == reference else "disagrees"
        return Outcome("auto", reason, agreement)
    return Outcome(
        "pending", _pending_reason(hints, candidates, threshold), _rank(decision, reference)
    )


def _pending_reason(hints: ArtistHints, candidates: list[ArtistCandidate], threshold: float) -> str:
    if not candidates:
        return "no candidates"
    scores = sorted((score_candidate(hints, c) for c in candidates), reverse=True)
    if scores[0] >= threshold:
        same_name = sum(1 for c in candidates if _name_component(hints.name, c) >= _ALIAS_SCORE)
        return "near-tie: same-name artists" if same_name > 1 else "near-tie: other"
    return "no exact or alias name"


def _rank(decision: MatchDecision, reference: str | None) -> str:
    if reference is None:
        return "no reference"
    ranked = [candidate.mbid for candidate, _ in decision.ranked]
    if ranked[:1] == [reference]:
        return "reference ranked first"
    if reference in ranked:
        return "reference ranked lower"
    return "reference not offered"


def summarize(outcomes: list[Outcome]) -> dict[str, object]:
    """Aggregate counts; every value is a count, never an identifier."""
    total = len(outcomes)
    auto = [o for o in outcomes if o.status == "auto"]
    pending = [o for o in outcomes if o.status == "pending"]
    return {
        "artists": total,
        "auto": len(auto),
        "pending": len(pending),
        "auto_rate": round(len(auto) / total, 4) if total else None,
        "auto_by_reason": dict(Counter(o.reason for o in auto)),
        "auto_vs_reference": dict(Counter(o.agreement for o in auto)),
        "pending_by_reason": dict(Counter(o.reason for o in pending)),
        "pending_vs_reference": dict(Counter(o.agreement for o in pending)),
    }


Row = tuple[str, list[ArtistCandidate], str | None, tuple[str, ...]]


def sweep(
    rows: Sequence[Row], credits: Callable[[str], tuple[str, ...]] | None = None
) -> list[dict[str, object]]:
    """Re-decide every artist at each threshold/margin pair, offline."""
    results: list[dict[str, object]] = []
    for threshold in SWEEP_THRESHOLDS:
        for margin in SWEEP_MARGINS:
            outcomes = [classify(n, c, r, threshold, margin, a, credits) for n, c, r, a in rows]
            auto = [o for o in outcomes if o.status == "auto"]
            results.append(
                {
                    "threshold": threshold,
                    "margin": margin,
                    "auto": len(auto),
                    "disagrees": sum(1 for o in auto if o.agreement == "disagrees"),
                }
            )
    return results


def _outside_repo(path: Path) -> Path:
    resolved = path.resolve()
    if resolved.is_relative_to(REPO_ROOT):
        raise SystemExit(f"refusing {path}: taste data must live outside the repository")
    return resolved


def _load_cache(path: Path) -> dict[str, list[ArtistCandidate]]:
    if not path.exists():
        return {}
    raw: dict[str, list[dict[str, object]]] = json.loads(path.read_text(encoding="utf-8"))
    return {
        name: [
            ArtistCandidate(**{**c, "aliases": tuple(c.get("aliases") or ())})  # type: ignore[arg-type]
            for c in cands
        ]
        for name, cands in raw.items()
    }


def _save_cache(path: Path, cache: dict[str, list[ArtistCandidate]]) -> None:
    data = {name: [asdict(c) for c in cands] for name, cands in cache.items()}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _fill_cache(
    client: MusicBrainzClient,
    names: list[str],
    cache: dict[str, list[ArtistCandidate]],
    cache_path: Path,
) -> None:
    """Search every uncached name; stop early while MusicBrainz is refusing.

    Each failure has already been retried by the client. Several in a row
    means the server is shedding load, and pressing on would only add to it,
    so the pass ends and a later rerun resumes from the cache.
    """
    busy_in_a_row = 0
    for done, name in enumerate(names, 1):
        if name in cache:
            continue
        try:
            cache[name] = client.search_artists(name)
        except MusicBrainzError:
            busy_in_a_row += 1
            if busy_in_a_row >= MAX_BUSY_IN_A_ROW:
                print("MusicBrainz is busy; stopping this pass", file=sys.stderr)
                return
            continue
        busy_in_a_row = 0
        if done % 25 == 0:
            _save_cache(cache_path, cache)
            print(f"searched {done}/{len(names)}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Run the spike and print the aggregate report as JSON."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("artists", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="use only cached candidates")
    parser.add_argument("--release-credits", type=Path, help="release MBID -> credited artists")
    args = parser.parse_args(argv)
    artists = json.loads(_outside_repo(args.artists).read_text(encoding="utf-8"))
    cache_path = _outside_repo(args.cache)
    cache = _load_cache(cache_path)
    entries = [a for a in artists if not is_compilation_artist(a["name"])]
    client = (
        None
        if args.offline
        else MusicBrainzClient(rate_limiter=RateLimiter(min_interval=SPIKE_INTERVAL_SECONDS))
    )
    if client is not None:
        client._client.headers["User-Agent"] = SPIKE_USER_AGENT
    if client is not None:
        try:
            _fill_cache(client, [e["name"] for e in entries], cache, cache_path)
        finally:
            _save_cache(cache_path, cache)
            client.close()
    rows: list[Row] = [
        (
            e["name"],
            cache[e["name"]],
            e.get("reference_mbid"),
            tuple(e.get("album_release_mbids", ())),
        )
        for e in entries
        if e["name"] in cache
    ]
    credits = None
    if args.release_credits is not None:
        table = json.loads(_outside_repo(args.release_credits).read_text(encoding="utf-8"))
        credits = lambda release: tuple(table.get(release, ()))  # noqa: E731
    report = summarize(
        [classify(n, c, r, album_releases=a, credits=credits) for n, c, r, a in rows]
    )
    report["compilations_skipped"] = len(artists) - len(entries)
    report["not_searched"] = len(entries) - len(rows)
    report["tie_breaker"] = "on" if credits is not None else "off"
    report["sweep"] = sweep(rows, credits)
    print(json.dumps(report, indent=2))
    # Nonzero while any artist is still unsearched, so a rerun can resume.
    return 0 if report["not_searched"] == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
