"""Contract tests for the read-only Plex client (F1, risk R3).

These run against recorded-shape fixtures (`tests/plex_fixtures.py`), so a
plexapi upgrade that changes endpoints, pagination, or attribute names fails
here instead of in a user's install.
"""

from __future__ import annotations

from typing import Any, cast

import pytest
import requests

from encore.plex import (
    PlexArtist,
    PlexConnectionError,
    PlexMusicClient,
    PlexWriteAttemptError,
    ReadOnlySession,
)
from tests.plex_fixtures import (
    FakeAlbum,
    FakeArtist,
    FakeLibrary,
    make_client_session,
    make_plain_writable_session,
)

pytestmark = pytest.mark.read_only_plex


def _music_and_movies() -> list[FakeLibrary]:
    return [
        FakeLibrary(
            key="1",
            title="Music",
            artists=[
                FakeArtist(rating_key="101", name="Boards of Canada"),
                FakeArtist(rating_key="102", name="Kate Bush", guid=None),
            ],
        ),
        FakeLibrary(key="2", title="Movies", type="movie"),
        FakeLibrary(key="3", title="Vinyl Rips", artists=[FakeArtist("301", "Autechre")]),
    ]


def test_music_libraries_filters_to_artist_sections() -> None:
    session, base_url = make_client_session(_music_and_movies())
    client = PlexMusicClient(base_url, "fixture-token", session=session)
    libraries = client.music_libraries()
    assert [(lib.key, lib.title) for lib in libraries] == [("1", "Music"), ("3", "Vinyl Rips")]


def test_artists_parses_fixture_attributes() -> None:
    session, base_url = make_client_session(_music_and_movies())
    client = PlexMusicClient(base_url, "fixture-token", session=session)
    artists = client.artists("1")
    assert artists == [
        PlexArtist(
            rating_key="101",
            name="Boards of Canada",
            guid="plex://artist/000000000000000000000000",
            library_key="1",
        ),
        PlexArtist(rating_key="102", name="Kate Bush", guid=None, library_key="1"),
    ]
    assert not any("/library/metadata/102" in url for _, url in session.calls)


def test_artists_rejects_non_music_library() -> None:
    session, base_url = make_client_session(_music_and_movies())
    client = PlexMusicClient(base_url, "fixture-token", session=session)
    with pytest.raises(ValueError, match="not a music library"):
        client.artists("2")


def test_thousand_artist_library_inventoried_in_one_call() -> None:
    # Roadmap F1 acceptance: a 1,000-artist library is inventoried in one run.
    # plexapi pages via X-Plex-Container-* headers under the hood.
    big = FakeLibrary(
        key="1",
        title="Music",
        artists=[FakeArtist(rating_key=str(1000 + i), name=f"Artist {i:04d}") for i in range(1000)],
    )
    session, base_url = make_client_session([big])
    client = PlexMusicClient(base_url, "fixture-token", session=session)
    artists = client.artists("1")
    assert len(artists) == 1000
    assert len({a.rating_key for a in artists}) == 1000
    page_calls = [url for _, url in session.calls if "/library/sections/1/all" in url]
    assert len(page_calls) == 10  # 100-item containers — the recorded plexapi behavior


def test_repr_and_base_url_never_expose_the_token() -> None:
    session, base_url = make_client_session(_music_and_movies())
    client = PlexMusicClient(base_url, "fixture-token-needle-77", session=session)
    assert "fixture-token-needle-77" not in repr(client)
    assert client.base_url == base_url


def test_transport_blocks_mutating_methods_before_network_io() -> None:
    session = ReadOnlySession()
    with pytest.raises(PlexWriteAttemptError, match="blocked a POST request"):
        session.post("http://plex.invalid/library/metadata/1")


def test_client_rejects_a_writable_session() -> None:
    with pytest.raises(TypeError, match="only accepts a ReadOnlySession"):
        PlexMusicClient(
            "http://plex.invalid:32400",
            "fixture-token",
            session=cast(ReadOnlySession, make_plain_writable_session()),
        )


def test_client_facade_exposes_no_mutating_operation() -> None:
    public_names = {name for name in dir(PlexMusicClient) if not name.startswith("_")}
    # machine_identifier joined the facade with F4 (Plex deep links in
    # notifications). It is a read of a value plexapi already holds — the
    # facade still exposes no verb that could write to Plex.
    # album_release_mbids is one more paged read (the same-name tie-breaker's input).
    assert public_names == {
        "album_release_mbids",
        "artists",
        "base_url",
        "machine_identifier",
        "music_libraries",
    }


def test_album_release_mbids_reads_plex_matches_in_one_listing_without_reloads() -> None:
    library = FakeLibrary(
        key="1",
        title="Music",
        artists=[FakeArtist("101", "Sentinel Band")],
        albums=[
            FakeAlbum("201", "101", "Matched", "rel-b"),
            FakeAlbum("202", "101", "Unmatched"),
            FakeAlbum("203", "101", "Also matched", "rel-a"),
            FakeAlbum("204", "102", "Other artist", "rel-c"),
        ],
    )
    session, base_url = make_client_session([library])
    client = PlexMusicClient(base_url, "fixture-token", session=session)
    assert client.album_release_mbids("1") == {"101": ("rel-a", "rel-b"), "102": ("rel-c",)}
    # One album page and no per-album re-fetch (an empty GUID list must not reload).
    assert [url for _, url in session.calls if "/all" in url] == [
        "http://plex.test:32400/library/sections/1/all?includeGuids=1&type=9"
    ]
    assert not [url for _, url in session.calls if "/library/metadata/" in url]
    assert all(method == "GET" for method, _ in session.calls)


class _UnreachableSession(ReadOnlySession):
    def request(self, method: str | bytes, url: str | bytes, *args: Any, **kwargs: Any) -> Any:
        raise requests.exceptions.ConnectionError("fixture: name or service not known")


class _UnauthorizedSession(ReadOnlySession):
    def request(self, method: str | bytes, url: str | bytes, *args: Any, **kwargs: Any) -> Any:
        response = requests.Response()
        response.status_code = 401
        response.url = str(url)
        response._content = b"<html>401 Unauthorized</html>"
        return response


def test_an_unreachable_server_is_a_plain_error_not_a_traceback() -> None:
    with pytest.raises(PlexConnectionError, match="could not reach the Plex server") as info:
        PlexMusicClient(
            "http://plex.invalid:32400", "token-needle-unreachable", session=_UnreachableSession()
        )
    assert "token-needle-unreachable" not in str(info.value)
    assert "ConnectionError" in str(info.value)


def test_a_refused_token_says_to_configure_again() -> None:
    with pytest.raises(PlexConnectionError, match="refused the stored token") as info:
        PlexMusicClient(
            "http://plex.test:32400", "token-needle-refused", session=_UnauthorizedSession()
        )
    assert "token-needle-refused" not in str(info.value)
