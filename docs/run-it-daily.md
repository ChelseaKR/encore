# Run encore daily, before the setup wizard exists

The onboarding wizard (F6) is not built yet, so encore has no setup screen. Everything it
needs can still be set up from the command line, inside the container. This page is that
setup, start to finish. Each command below was run against a fresh install on 2026-12-19,
using a placeholder Plex address and a local test channel.

You need Docker with Compose, a Plex Media Server with a music library, and a Plex token
(Plex's support article "Finding an authentication token / X-Plex-Token" shows where to
find one). Encore only reads from Plex. Its Plex connection refuses anything but reads
before a request leaves the container (`docs/adr/0007-read-only-plex-client.md`).

## 1. Start it

From a checkout of this repository:

```sh
docker compose up -d --build
curl -s http://127.0.0.1:8321/livez
```

`compose.yaml` keeps your data in the `encore-data` volume and listens on this machine
only. Encore has no sign-in until F6, so publish the port to your network only if a feed
reader or calendar elsewhere needs the feed URLs.

## 2. Connect Plex

```sh
docker compose exec encore encore plex configure --base-url http://192.168.1.20:32400
```

Use your Plex server's address as the container sees it. `localhost` inside the container
is the container itself; on Docker Desktop, `http://host.docker.internal:32400` reaches a
Plex server running on the same machine. The command asks for the token without echoing
it, and stores it encrypted. Add `--library KEY` (repeatable) to watch only some music
libraries; without it, encore syncs all of them.

Then restart once:

```sh
docker compose restart encore
```

The daily Plex sync only starts when the server boots with a Plex connection already
stored. Without the restart, nothing syncs on its own until the next restart.

## 3. The first run, by hand

Every scheduled job waits one full interval before its first run, so a restart loop can't
flood Plex or MusicBrainz. Do the first round yourself:

```sh
docker compose exec encore encore sync          # read the artist list from Plex
docker compose exec encore encore match         # match artists to MusicBrainz, 1 request a second
docker compose exec encore encore matches list  # the artists encore was not sure about
docker compose exec encore encore watch         # first poll: records each discography
```

Matching takes about one second per artist, so a 400-artist library takes about seven
minutes. Artists that are not matched with confidence wait in the review queue. Settle
each one with `encore matches resolve` or `encore matches skip`, and see why encore chose
what it chose with `encore matches explain` (README, "Why did it match that?").

The first `watch` stays quiet on purpose. It records every existing release, and only
releases dated in the future become alerts (`docs/adr/0011`). From then on, anything new
is an alert.

## 4. Get alerts

```sh
docker compose exec encore encore channels add --name phone
docker compose exec encore encore channels test --name phone
```

`channels add` asks for an Apprise URL, such as `ntfys://ntfy.sh/your-topic` or a
`mailto://` address (Apprise's own documentation lists every service), and stores it
encrypted. `--mode digest --digest-hours 24` sends one daily summary instead of one
message per release. For a signed JSON webhook instead, see `docs/webhooks.md`.

For a feed reader or a calendar:

```sh
docker compose exec encore encore feeds show
```

Anyone with those URLs can see the artists in your library. `encore feeds rotate`
replaces them.

## 5. Day to day

Once Plex is connected, the server runs these on its own:

| Job | Default interval | Setting |
|---|---|---|
| Plex sync | 24 hours | `ENCORE_SYNC_INTERVAL_HOURS` |
| MusicBrainz matching of new artists | 24 hours | `ENCORE_MATCH_INTERVAL_HOURS` |
| Release watch | 24 hours | `ENCORE_WATCH_INTERVAL_HOURS` |
| Alert delivery | 15 minutes | `ENCORE_NOTIFY_INTERVAL_MINUTES` |
| Recommendations | 7 days | `ENCORE_REC_INTERVAL_HOURS` |

`docker compose exec encore encore doctor` reports, for each job, whether it has run and
whether its last run worked. A job that has never run is reported as never run, not as
healthy. `encore events` lists recent releases even when no channel is set up.

Back up the whole `/data` volume, database and key file together; the README section
"Back up and restore `/data`" has the commands. To update, pull this repository and run
`docker compose up -d --build` again.
