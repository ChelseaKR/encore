"""The same-name tie-breaker: Plex's album matches settle a tie, never a name alone."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from pytest_httpx import HTTPXMock

from encore.matching.engine import (
    MAX_CREDIT_LOOKUPS,
    MatchEngine,
    decide_with_plex_credits,
    run_matching_pass,
)
from encore.matching.explain import explain_match
from encore.matching.mb import ArtistCandidate, MusicBrainzClient, RateLimiter
from encore.matching.scoring import ArtistHints, break_tie, decide, decision_reason
from encore.models import Artist
from encore.storage import Storage

VARIOUS = "89ad4ac3-39f7-470e-963a-56509c546377"
TWINS = [
    ArtistCandidate(mbid="mb-twin-a", name="Sentinel Twin", mb_score=100),
    ArtistCandidate(mbid="mb-twin-b", name="Sentinel Twin", mb_score=99),
    ArtistCandidate(mbid="mb-other", name="Sentinel Twins Tribute", mb_score=60),
]


def _hints(*releases: str) -> ArtistHints:
    return ArtistHints(name="Sentinel Twin", album_release_mbids=releases)


def _credits(
    table: dict[str, tuple[str, ...]], calls: list[str] | None = None
) -> Callable[[str], tuple[str, ...]]:
    def lookup(release: str) -> tuple[str, ...]:
        if calls is not None:
            calls.append(release)
        return table.get(release, ())

    return lookup


def test_without_credits_a_same_name_tie_goes_to_review() -> None:
    decision = decide(_hints(), TWINS)
    assert (decision.status, decision_reason(decision)) == ("pending", "ambiguous")


def test_a_credit_for_exactly_one_tied_candidate_settles_it() -> None:
    decision = decide_with_plex_credits(_hints("rel-1"), TWINS, _credits({"rel-1": ("mb-twin-b",)}))
    assert decision.status == "auto"
    assert decision.chosen is not None and decision.chosen.mbid == "mb-twin-b"
    assert decision_reason(decision) == "tie-broken-by-plex-credit"


def test_negative_control_tie_breaker_off_sends_the_same_tie_back_to_review() -> None:
    decision = decide_with_plex_credits(
        _hints("rel-1"), TWINS, _credits({"rel-1": ("mb-twin-b",)}), use_plex_credits=False
    )
    assert (decision.status, decision_reason(decision)) == ("pending", "ambiguous")


@pytest.mark.parametrize(
    "credited",
    [
        ("mb-somebody-else",),  # disagrees with every candidate
        ("mb-twin-a", "mb-twin-b"),  # credits both twins: still a tie
        ("mb-other",),  # credits a candidate outside the tie, with a fuzzy name
        (VARIOUS,),  # a compilation credit identifies no one
        (),  # the release credits nobody (or MusicBrainz no longer has it)
    ],
)
def test_a_credit_that_does_not_single_out_one_tied_candidate_is_not_a_guess(
    credited: tuple[str, ...],
) -> None:
    decision = decide_with_plex_credits(_hints("rel-1"), TWINS, _credits({"rel-1": credited}))
    assert decision.status == "pending"
    assert decision.chosen is None


def test_a_credit_never_rescues_a_name_mismatch() -> None:
    fuzzy = [
        ArtistCandidate(mbid="mb-near-a", name="Sentinel Twine", mb_score=100),
        ArtistCandidate(mbid="mb-near-b", name="Sentinel Twine", mb_score=99),
    ]
    decision = decide(_hints("rel-1"), fuzzy)
    assert decision_reason(decision) == "below-threshold"
    assert break_tie(_hints("rel-1"), decision, frozenset({"mb-near-a"})) == decision


def test_lookups_happen_only_for_a_tie_and_are_capped() -> None:
    calls: list[str] = []
    releases = tuple(f"rel-{i}" for i in range(MAX_CREDIT_LOOKUPS + 2))
    unique = [ArtistCandidate(mbid="mb-solo", name="Sentinel Twin", mb_score=100)]
    assert decide_with_plex_credits(_hints(*releases), unique, _credits({}, calls)).status == "auto"
    assert calls == []  # not tied: no MusicBrainz lookup at all
    decide_with_plex_credits(_hints(*releases), TWINS, _credits({}, calls))
    assert calls == list(releases[:MAX_CREDIT_LOOKUPS])


def test_release_lookup_reads_credits_and_treats_a_missing_release_as_no_credit(
    httpx_mock: HTTPXMock,
) -> None:
    client = MusicBrainzClient(rate_limiter=RateLimiter(min_interval=0), sleep=lambda _s: None)
    httpx_mock.add_response(
        json={
            "artist-credit": [
                {"artist": {"id": "mb-twin-b"}},
                {"artist": {"id": "mb-guest"}},
                {"artist": {"id": "mb-twin-b"}},
            ]
        }
    )
    httpx_mock.add_response(status_code=404, json={"error": "Not Found"})
    assert client.release_artist_mbids("rel-1") == ("mb-twin-b", "mb-guest")
    assert client.release_artist_mbids("rel-gone") == ()
    first = httpx_mock.get_requests()[0]
    assert first.url.path.endswith("/release/rel-1")
    assert first.url.params["inc"] == "artist-credits"
    client.close()


class _FakeClient:
    def __init__(self, credits: dict[str, tuple[str, ...]]) -> None:
        self.credits = credits
        self.lookups: list[str] = []

    def search_artists(self, name: str, limit: int = 8) -> list[ArtistCandidate]:
        return list(TWINS)

    def release_artist_mbids(self, release: str) -> tuple[str, ...]:
        self.lookups.append(release)
        return self.credits.get(release, ())


def test_the_matching_pass_uses_the_releases_sync_stored_and_explain_says_why(
    tmp_path: Path,
) -> None:
    storage = Storage(tmp_path)
    with storage.session() as session:
        session.add(
            Artist(
                plex_rating_key="key-twin",
                name="Sentinel Twin",
                library_key="1",
                album_mbids_json=json.dumps(["rel-1"]),
            )
        )
        session.add(Artist(plex_rating_key="key-bare", name="Sentinel Twin", library_key="1"))
        session.commit()
    client = _FakeClient({"rel-1": ("mb-twin-a",)})
    report = run_matching_pass(storage, client)  # type: ignore[arg-type]
    assert (report.auto, report.pending) == (1, 1)  # no stored releases: review, as before
    assert client.lookups == ["rel-1"]
    row = storage.get_artist_match("key-twin")
    assert row is not None and (row.status, row.mbid) == ("auto", "mb-twin-a")
    explanation = explain_match(row)
    assert explanation.reason == "tie-broken-by-plex-credit"
    assert "credited on an album release Plex had already matched" in explanation.deciding
    off = MatchEngine(storage, client, use_plex_credits=False)  # type: ignore[arg-type]
    assert off.match_artist("key-twin", _hints("rel-1"), force=True).status == "pending"
    storage.close()


def test_a_credit_never_picks_a_fuzzy_name_even_when_hints_lift_it_into_the_tie() -> None:
    # Hints lift a fuzzy "Sentinel Twins" (about 0.93) to within the margin of an
    # exact "Sentinel Twin" whose type contradicts (0.95). Both clear 0.90.
    hints = ArtistHints(
        name="Sentinel Twin", type_hint="Group", country_hint="US", album_release_mbids=("r",)
    )
    exact = ArtistCandidate(
        mbid="mb-exact", name="Sentinel Twin", mb_score=100, artist_type="Person"
    )
    fuzzy = ArtistCandidate(
        mbid="mb-fuzzy", name="Sentinel Twins", mb_score=100, artist_type="Group", country="US"
    )
    decision = decide(hints, [exact, fuzzy])
    assert decision_reason(decision) == "ambiguous"
    assert break_tie(hints, decision, frozenset({"mb-fuzzy"})) == decision
