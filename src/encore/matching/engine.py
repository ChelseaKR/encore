"""The matching engine: cache-first orchestration of search → score → persist (F2).

Flow per artist: an existing `encore.models.ArtistMatch` row of *any* status
short-circuits (the permanent cache — one MusicBrainz query per artist,
ever, unless a re-match is explicitly forced). On a miss, the engine searches
MusicBrainz, scores candidates (`encore.matching.scoring`), and persists
either an auto-match or a pending review-queue entry with the ranked
candidates serialized for display.

Privacy (no-outing lens): artist names and MBIDs are taste data — engine log
lines carry only opaque keys, statuses, and counts, proven by a
``no_outing``-marked test.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass

from encore.matching.mb import ArtistCandidate, MusicBrainzClient, MusicBrainzError
from encore.matching.scoring import (
    AMBIGUITY_MARGIN,
    AUTO_MATCH_THRESHOLD,
    ArtistHints,
    MatchDecision,
    break_tie,
    decide,
    decision_reason,
)
from encore.models import Artist, ArtistMatch
from encore.storage import Storage

__all__ = [
    "MAX_CREDIT_LOOKUPS",
    "MatchEngine",
    "MatchingReport",
    "candidates_from_json",
    "decide_with_plex_credits",
    "run_matching_pass",
]

logger = logging.getLogger(__name__)

# At most this many of an artist's Plex-matched releases are looked up to break
# a same-name tie: one MusicBrainz request each, and only for a tied artist.
MAX_CREDIT_LOOKUPS = 3
# MusicBrainz's "Various Artists" is credited on compilations; it identifies no one.
_VARIOUS_ARTISTS_MBID = "89ad4ac3-39f7-470e-963a-56509c546377"


def decide_with_plex_credits(
    hints: ArtistHints,
    candidates: list[ArtistCandidate],
    credits_for_release: Callable[[str], tuple[str, ...]],
    auto_threshold: float = AUTO_MATCH_THRESHOLD,
    ambiguity_margin: float = AMBIGUITY_MARGIN,
    use_plex_credits: bool = True,
) -> MatchDecision:
    """`decide`, then settle a same-name tie from the releases Plex matched.

    ``credits_for_release`` is only called for an ambiguous decision on an
    artist with Plex-matched releases, at most `MAX_CREDIT_LOOKUPS` times.
    The spike in `scripts/match_spike.py` calls this same function, so the
    measured rate is the production rule's rate.
    """
    decision = decide(hints, candidates, auto_threshold, ambiguity_margin)
    if (
        not use_plex_credits
        or not hints.album_release_mbids
        or decision_reason(decision, auto_threshold, ambiguity_margin) != "ambiguous"
    ):
        return decision
    credited: set[str] = set()
    for release in hints.album_release_mbids[:MAX_CREDIT_LOOKUPS]:
        credited.update(credits_for_release(release))
    credited.discard(_VARIOUS_ARTISTS_MBID)
    return break_tie(hints, decision, frozenset(credited), auto_threshold, ambiguity_margin)


@dataclass
class MatchingReport:
    """Counts from one matching pass (identifiers deliberately absent).

    The same shape `SyncReport` and `WatchReport` use: what INFO logging and
    the CLI are allowed to say about a run over taste data — counts, never
    names or MBIDs.
    """

    candidates: int = 0
    auto: int = 0
    pending: int = 0
    failed: int = 0


def run_matching_pass(storage: Storage, client: MusicBrainzClient) -> MatchingReport:
    """Match every synced-but-unmatched artist once; skip-don't-queue on failure.

    The one pass both `encore match` and the scheduled match job run, so the
    on-demand and automatic paths cannot drift. Per-artist failures are
    counted and skipped (risk R8 posture): one unreachable MusicBrainz must
    not wedge the pass for the artists after it — and because an artist with
    *any* existing decision is excluded by `Storage.list_unmatched_artists`,
    the next run retries exactly the failed ones and no one else.
    """
    report = MatchingReport()
    engine = MatchEngine(storage, client)
    for artist in storage.list_unmatched_artists():
        report.candidates += 1
        try:
            hints = ArtistHints(name=artist.name, album_release_mbids=_album_mbids(artist))
            row = engine.match_artist(artist.plex_rating_key, hints)
        except MusicBrainzError:
            # Counts only — no artist name, no key (no-outing lens).
            report.failed += 1
            continue
        if row.status == "auto":
            report.auto += 1
        else:
            report.pending += 1
    logger.info(
        "match pass: candidates=%d auto=%d pending=%d failed=%d",
        report.candidates,
        report.auto,
        report.pending,
        report.failed,
    )
    return report


def _album_mbids(artist: Artist) -> tuple[str, ...]:
    """Return the Plex-matched releases sync stored for this artist (empty when none)."""
    if not artist.album_mbids_json:
        return ()
    try:
        raw: object = json.loads(artist.album_mbids_json)
    except json.JSONDecodeError:
        return ()  # unreadable tie-break input: the tie goes to review, as before
    return tuple(m for m in raw if isinstance(m, str)) if isinstance(raw, list) else ()


def _candidates_to_json(decision: MatchDecision) -> str:
    """Serialize the ranked candidates for the review queue and for explain.

    The first six keys are what the review queue displays and have been
    stored since F2. The last three are the scorer's own inputs, added so
    `encore matches explain` can re-derive the breakdown offline and have it
    add up to the score recorded beside it. Without them the stored row held
    the *output* of the match and none of the evidence, and any later
    explanation would have been a plausible reconstruction rather than the
    real one. Still a JSON list, so `candidates_from_json` and every existing
    reader are unaffected.
    """
    return json.dumps(
        [
            {
                "mbid": candidate.mbid,
                "name": candidate.name,
                "score": round(score, 4),
                "type": candidate.artist_type,
                "country": candidate.country,
                "disambiguation": candidate.disambiguation,
                "mb_score": candidate.mb_score,
                "sort_name": candidate.sort_name,
                "aliases": list(candidate.aliases),
            }
            for candidate, score in decision.ranked
        ]
    )


def _hints_to_json(hints: ArtistHints) -> str:
    """Serialize the hints the scorer was given, for later explanation."""
    return json.dumps(
        {
            "name": hints.name,
            "guid_mbid": hints.guid_mbid,
            "type_hint": hints.type_hint,
            "country_hint": hints.country_hint,
            "album_release_mbids": list(hints.album_release_mbids),
        }
    )


def candidates_from_json(candidates_json: str | None) -> list[dict[str, object]]:
    """Deserialize a row's stored candidate list (empty when none recorded)."""
    if candidates_json is None:
        return []
    raw: object = json.loads(candidates_json)
    if not isinstance(raw, list):
        return []
    return [entry for entry in raw if isinstance(entry, dict)]


class MatchEngine:
    """Matches artists to MusicBrainz identities and manages the review queue."""

    def __init__(
        self,
        storage: Storage,
        client: MusicBrainzClient,
        auto_threshold: float = AUTO_MATCH_THRESHOLD,
        ambiguity_margin: float = AMBIGUITY_MARGIN,
        use_plex_credits: bool = True,
    ) -> None:
        """Wire the engine to a storage layer and a MusicBrainz client."""
        self._storage = storage
        self._client = client
        self._auto_threshold = auto_threshold
        self._ambiguity_margin = ambiguity_margin
        self._use_plex_credits = use_plex_credits

    def match_artist(
        self,
        artist_key: str,
        hints: ArtistHints,
        force: bool = False,
    ) -> ArtistMatch:
        """Return the (cached or freshly decided) match for one artist.

        Any existing row is returned untouched unless ``force`` is true —
        ``force`` re-queries MusicBrainz and re-decides, which is the
        "re-run the match" half of manual re-matching (the "pin a specific
        MBID" half is `resolve`).
        """
        if not force:
            cached = self._storage.get_artist_match(artist_key)
            if cached is not None:
                logger.debug(
                    "match cache hit for artist_key=%s (status=%s)", artist_key, cached.status
                )
                return cached
        candidates = self._client.search_artists(hints.name)
        decision = decide_with_plex_credits(
            hints,
            candidates,
            # Late-bound: only a tied artist with Plex-matched releases reaches it.
            lambda release: self._client.release_artist_mbids(release),
            auto_threshold=self._auto_threshold,
            ambiguity_margin=self._ambiguity_margin,
            use_plex_credits=self._use_plex_credits,
        )
        row = self._persist_decision(artist_key, hints.name, decision, hints)
        logger.info(
            "match decided for artist_key=%s: status=%s from %d candidate(s)",
            artist_key,
            row.status,
            len(candidates),
        )
        return row

    def _persist_decision(
        self,
        artist_key: str,
        artist_name: str,
        decision: MatchDecision,
        hints: ArtistHints | None = None,
    ) -> ArtistMatch:
        """Write an auto or pending decision, with the evidence behind it."""
        chosen: ArtistCandidate | None = decision.chosen
        return self._storage.save_artist_match(
            artist_key=artist_key,
            artist_name=artist_name,
            status=decision.status,
            mbid=chosen.mbid if chosen is not None else None,
            confidence=decision.confidence,
            candidates_json=_candidates_to_json(decision),
            hints_json=None if hints is None else _hints_to_json(hints),
            decision_reason=decision_reason(decision, self._auto_threshold, self._ambiguity_margin),
        )

    def review_queue(self) -> list[ArtistMatch]:
        """Artists awaiting a human decision, oldest first."""
        return self._storage.list_review_queue()

    def resolve(self, artist_key: str, mbid: str) -> ArtistMatch:
        """Manually match to a specific MBID (review resolution or re-match)."""
        row = self._storage.resolve_artist_match(artist_key, mbid)
        logger.info("match resolved manually for artist_key=%s", artist_key)
        return row

    def skip(self, artist_key: str) -> ArtistMatch:
        """Deliberately leave an artist unmatched (no re-query on later syncs)."""
        row = self._storage.skip_artist_match(artist_key)
        logger.info("match skipped for artist_key=%s", artist_key)
        return row
