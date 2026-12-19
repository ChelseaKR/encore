"""The U8 spike labels outcomes the way production decides them, and leaks nothing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from scripts import match_spike
from scripts.match_spike import Outcome, classify, summarize, sweep

from encore.matching.mb import ArtistCandidate


def _cand(mbid: str, name: str, score: int = 100, aliases: tuple[str, ...] = ()) -> ArtistCandidate:
    return ArtistCandidate(mbid=mbid, name=name, mb_score=score, aliases=aliases)


def test_exact_unique_name_auto_matches_and_agrees_with_reference() -> None:
    outcome = classify("Sentinel Band", [_cand("mb-1", "Sentinel Band")], "mb-1")
    assert outcome == Outcome("auto", "exact name", "agrees")


def test_auto_match_against_a_different_reference_is_counted_as_disagreeing() -> None:
    outcome = classify("Sentinel Band", [_cand("mb-1", "Sentinel Band")], "mb-2")
    assert outcome == Outcome("auto", "exact name", "disagrees")


def test_alias_match_is_labelled_alias() -> None:
    outcome = classify(
        "Sentinel Alias", [_cand("mb-1", "Other Name", aliases=("Sentinel Alias",))], None
    )
    assert outcome == Outcome("auto", "alias", "no reference")


def test_homonyms_go_to_review_as_a_near_tie() -> None:
    candidates = [_cand("mb-1", "Sentinel"), _cand("mb-2", "Sentinel", score=99)]
    outcome = classify("Sentinel", candidates, "mb-2")
    assert outcome == Outcome("pending", "near-tie: same-name artists", "reference ranked lower")


def test_fuzzy_only_name_goes_to_review() -> None:
    outcome = classify("Sentinel Bnad", [_cand("mb-1", "Sentinel Band")], "mb-1")
    assert outcome == Outcome("pending", "no exact or alias name", "reference ranked first")


def test_no_candidates_and_missing_reference_are_their_own_categories() -> None:
    assert classify("Sentinel", [], "mb-1") == Outcome(
        "pending", "no candidates", "reference not offered"
    )


def test_summary_counts_and_never_divides_by_zero() -> None:
    assert summarize([])["auto_rate"] is None
    report = summarize(
        [Outcome("auto", "exact name", "agrees"), Outcome("pending", "near-tie", "x")]
    )
    assert (report["auto"], report["pending"], report["auto_rate"]) == (1, 1, 0.5)


def test_sweep_lowering_the_margin_auto_matches_the_near_tie() -> None:
    twins = [_cand("mb-1", "Sentinel"), _cand("mb-2", "Sentinel", score=99)]
    rows: list[match_spike.Row] = [("Sentinel", twins, "mb-2", ())]
    by_pair = {(r["threshold"], r["margin"]): r for r in sweep(rows)}
    assert by_pair[(0.90, 0.03)]["auto"] == 0
    assert by_pair[(0.90, 0.0)] == {"threshold": 0.90, "margin": 0.0, "auto": 1, "disagrees": 1}


def test_the_spike_runs_the_production_tie_breaker_only_when_given_credits() -> None:
    twins = [_cand("mb-1", "Sentinel"), _cand("mb-2", "Sentinel", score=99)]

    def credits(release: str) -> tuple[str, ...]:
        return {"rel-1": ("mb-2",)}.get(release, ())

    on = classify("Sentinel", twins, "mb-2", album_releases=("rel-1",), credits=credits)
    assert on == Outcome("auto", "tie broken by Plex credit", "agrees")
    off = classify("Sentinel", twins, "mb-2", album_releases=("rel-1",))
    assert off.status == "pending"


def test_refuses_taste_data_inside_the_repository(tmp_path: Path) -> None:
    inside = match_spike.REPO_ROOT / "artists.json"
    with pytest.raises(SystemExit, match="outside the repository"):
        match_spike.main([str(inside), "--cache", str(tmp_path / "c.json"), "--offline"])


def test_offline_report_carries_counts_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    artists = tmp_path / "artists.json"
    artists.write_text(
        json.dumps(
            [
                {"name": "Sentinel Needle", "reference_mbid": "mb-needle"},
                {"name": "Various Artists", "reference_mbid": None},
                {"name": "Never Searched", "reference_mbid": None},
            ]
        )
    )
    cache = tmp_path / "cache.json"
    cache.write_text(
        json.dumps({"Sentinel Needle": [{"mbid": "mb-needle", "name": "Sentinel Needle"}]})
    )
    # 3, not 0: one artist is still unsearched, so a rerun has work to resume.
    assert match_spike.main([str(artists), "--cache", str(cache), "--offline"]) == 3
    out = capsys.readouterr().out
    assert "Sentinel" not in out and "mb-needle" not in out
    report = json.loads(out)
    assert (report["auto"], report["compilations_skipped"], report["not_searched"]) == (1, 1, 1)
