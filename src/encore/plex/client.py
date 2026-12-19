"""The read-only Plex client wrapper (docs/adr/0007).

Two mechanical guarantees, both tested in `tests/test_plex_client.py`:

1. **Transport-level read-only.** Every HTTP request plexapi makes funnels
   through `ReadOnlySession.request`, which raises on any method other than
   GET/HEAD/OPTIONS. A bug (ours or plexapi's) that tries to write to Plex
   fails loudly before a byte leaves the process — the guarantee does not
   depend on this facade staying narrow.
2. **Facade-level narrowness.** `PlexMusicClient` exposes only the read
   operations F1 needs (list music libraries, list artists). It is the only
   module allowed to import ``plexapi``.

The Plex token is held by the underlying plexapi object; it never appears in
this module's ``repr`` output or log lines (OBS-11 — see
`tests/test_scheduler.py`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import requests
from plexapi.exceptions import PlexApiException, Unauthorized
from plexapi.server import PlexServer

__all__ = [
    "READ_METHODS",
    "PlexArtist",
    "PlexConnectionError",
    "PlexLibrary",
    "PlexMusicClient",
    "PlexWriteAttemptError",
    "ReadOnlySession",
]

logger = logging.getLogger(__name__)

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Plex's numeric type for artist items in a music library, and the section
# type string plexapi reports for music libraries.
_MUSIC_SECTION_TYPE = "artist"
_MBID_GUID_PREFIX = "mbid://"


class PlexWriteAttemptError(RuntimeError):
    """A code path attempted a mutating HTTP request against the Plex server.

    Encore never has a legitimate reason to write to Plex (docs/adr/0007;
    README non-goals) — this firing means a bug, and failing loudly here is
    the point of the transport guard.
    """


class PlexConnectionError(RuntimeError):
    """The Plex server could not be reached, or refused the stored token.

    The message names the server URL and the kind of failure only, never the
    token, so a caller can print it or record it in a heartbeat as is.
    """


class ReadOnlySession(requests.Session):
    """A ``requests.Session`` that refuses every non-read HTTP method.

    All of requests' verb helpers (``get``/``post``/``put``/...) funnel
    through `request`, so overriding it guards the whole session, including
    any call plexapi makes internally.
    """

    def request(
        self, method: str | bytes, url: str | bytes, *args: Any, **kwargs: Any
    ) -> requests.Response:
        """Send the request iff the method is GET/HEAD/OPTIONS; raise otherwise."""
        method_name = method.decode() if isinstance(method, bytes) else str(method)
        if method_name.upper() not in READ_METHODS:
            raise PlexWriteAttemptError(
                f"blocked a {method_name.upper()} request to the Plex server: encore's "
                "Plex access is read-only by design (docs/adr/0007). This is a bug — "
                "please report it."
            )
        return super().request(method, url, *args, **kwargs)


@dataclass(frozen=True)
class PlexLibrary:
    """A music library section on the Plex server."""

    key: str
    title: str


@dataclass(frozen=True)
class PlexArtist:
    """One artist entry as inventoried from a Plex music library."""

    rating_key: str
    name: str
    guid: str | None
    library_key: str
    # Lifetime plays reported by the server (F9 listening history). Zero
    # when absent: an unplayed or never-scrobbled artist must be
    # indistinguishable from "no history" so weighting degrades gracefully.
    play_count: int = 0


class PlexMusicClient:
    """Read-only facade over python-plexapi, scoped to music-library reads.

    The public surface deliberately contains no mutating verb — asserted by
    a test, not just convention (`tests/test_plex_client.py`).
    """

    def __init__(
        self,
        base_url: str,
        token: str,
        session: ReadOnlySession | None = None,
    ) -> None:
        """Connect to the Plex server at ``base_url`` with ``token``.

        ``session`` exists so contract tests can substitute a fixture-serving
        transport; it must still be a `ReadOnlySession` — there is no
        constructor path that yields a writable session.

        Raises:
            TypeError: ``session`` is not a `ReadOnlySession`.
            PlexConnectionError: the server was unreachable or refused the token.
        """
        if session is None:
            session = ReadOnlySession()
        if not isinstance(session, ReadOnlySession):
            raise TypeError(
                "PlexMusicClient only accepts a ReadOnlySession — the read-only "
                "guarantee (docs/adr/0007) is transport-level, not optional."
            )
        self._base_url = base_url
        # plexapi does not publish a typed constructor. Keep that untyped edge
        # explicit here; the facade converts every value into Encore's typed
        # dataclasses before it can reach the rest of the application.
        server_factory: Any = PlexServer
        try:
            self._server = server_factory(base_url, token=token, session=session)
        except Unauthorized as exc:
            raise PlexConnectionError(
                f"the Plex server at {base_url} refused the stored token; "
                "run `encore plex configure` again with a current one"
            ) from exc
        except (requests.exceptions.RequestException, PlexApiException) as exc:
            # A typo'd host or a server that is off used to reach the operator
            # as a raw requests traceback from `encore sync`.
            raise PlexConnectionError(
                f"could not reach the Plex server at {base_url} ({type(exc).__name__}); "
                "check that it is running and that this address works from where encore runs"
            ) from exc

    def __repr__(self) -> str:
        """Identify the client by server URL only — never the token (OBS-11)."""
        return f"PlexMusicClient(base_url={self._base_url!r})"

    @property
    def base_url(self) -> str:
        """The Plex server base URL this client talks to."""
        return self._base_url

    @property
    def machine_identifier(self) -> str | None:
        """Return the server's own public identifier, for Plex deep links (F4).

        Read from the server root document plexapi already fetched at connect
        time — no extra request, and a read either way. ``None`` when the
        server did not report one, which only costs F4 its deep-link line.
        """
        value = getattr(self._server, "machineIdentifier", None)
        return str(value) if value else None

    def music_libraries(self) -> list[PlexLibrary]:
        """Return the server's music (artist-typed) library sections."""
        sections = self._server.library.sections()
        return [
            PlexLibrary(key=str(section.key), title=str(section.title))
            for section in sections
            if str(section.type) == _MUSIC_SECTION_TYPE
        ]

    def artists(self, library_key: str) -> list[PlexArtist]:
        """Inventory every artist in the music library ``library_key``.

        plexapi pages through the section under the hood (100 items per
        container request), so a 1,000-artist library is one call here and
        ~10 HTTP GETs on the wire.

        Raises:
            ValueError: ``library_key`` is not a music library on this server.
        """
        section = self._server.library.sectionByID(int(library_key))
        if str(section.type) != _MUSIC_SECTION_TYPE:
            raise ValueError(
                f"Plex library {library_key} ({section.title!r}) is a "
                f"{section.type!r} library, not a music library"
            )
        items = section.all(libtype=_MUSIC_SECTION_TYPE)
        logger.debug("plex: library %s returned %d artist entries", library_key, len(items))
        artists: list[PlexArtist] = []
        for item in items:
            # plexapi auto-reloads a partially populated object when a normal
            # attribute lookup returns None. A missing GUID is valid, so read
            # the already parsed value directly and avoid an unnecessary
            # metadata request (or an offline-sync failure). Play counts are
            # the same shape: absent means zero, never a re-fetch.
            guid = vars(item).get("guid")
            raw_play_count = vars(item).get("viewCount")
            artists.append(
                PlexArtist(
                    rating_key=str(item.ratingKey),
                    name=str(item.title),
                    guid=str(guid) if guid else None,
                    library_key=library_key,
                    play_count=int(raw_play_count) if raw_play_count else 0,
                )
            )
        return artists

    def album_release_mbids(self, library_key: str) -> dict[str, tuple[str, ...]]:
        """Map each album artist's rating key to the MusicBrainz releases Plex matched.

        Plex's music agent records a matched album as an ``mbid://<release>``
        GUID. The matcher uses the artists credited on those releases to break
        a tie between same-name MusicBrainz artists, and never as a match on
        its own. One paged listing of the section's albums (GUIDs come
        included), so a 1,000-album library is about ten GETs.

        Raises:
            ValueError: ``library_key`` is not a music library on this server.
        """
        section = self._server.library.sectionByID(int(library_key))
        if str(section.type) != _MUSIC_SECTION_TYPE:
            raise ValueError(f"Plex library {library_key} is not a music library")
        found: dict[str, list[str]] = {}
        for album in section.all(libtype="album"):
            # Read the listing's own XML rather than `album.guids`: an album
            # with no GUIDs is valid, and plexapi answers an empty list
            # attribute by re-fetching the whole album, one request each.
            parent = vars(album).get("parentRatingKey")
            element = vars(album).get("_data")
            for guid in element.findall("Guid") if element is not None else []:
                value = str(guid.attrib.get("id") or "")
                if parent is not None and value.startswith(_MBID_GUID_PREFIX):
                    found.setdefault(str(parent), []).append(value[len(_MBID_GUID_PREFIX) :])
        return {key: tuple(sorted(set(mbids))) for key, mbids in found.items()}
