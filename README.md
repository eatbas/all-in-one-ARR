# All-in-One ARR

A small, self-hosted service that keeps a **Trakt list in sync with Seer**
and — the key part — optionally **removes an item from the Trakt list once Seer
reports it available** — or partially available (off by default; deletes the Trakt
entry and the Seer request, never the media files in Radarr/Sonarr). It also includes
**Bandwidth-Controllarr**, which can pause **SABnzbd** while **qBittorrent**
has active torrents and resume it when the torrents go idle (off by default).
It also includes **Findarr**, which can trigger bounded missing-media and
quality-cutoff searches in **Sonarr 4+** and **Radarr 6+** (off by default).
It also includes **Deletarr**, which scans mounted media folders for junk files
and deletes only explicitly selected current scan results under the configured
library roots.
It also includes **Languagarr**, which audits the real audio tracks of Sonarr
anime episode files, lists every file without a track in your target audio
language(s) (English by default), and
replaces them through bounded Sonarr searches or a reviewed
delete-and-search (searches off by default).
It also includes **Remindarr**, which lists the downloaded episodes of Sonarr
series carrying the tags you choose — or only the series you pick under a
tag — that you have not watched in **Plex** yet, newest first, with an
unwatched count on its menu entry (off by default; read-only towards Sonarr and
Plex). It can also post newly found episodes to a **Telegram** chat (off by
default).
**Watchedarr** lists watched Radarr movies from Plex and lets you move them
to an archive, a collection or another Radarr root after confirmation.
Its **Dashboard** is a read-only statistics page for every app it manages —
the modules plus Sonarr, Radarr, Seer, SABnzbd and qBittorrent — with headline
figures, one card per app, disk space, 7/30/90-day trends from daily snapshots,
and the recent activity feed.
It uses **official REST APIs only** (no scraping).

This is the plugin **core** plus seven modules, **`list_syncarr`**,
**`bandwidth_controllarr`**, **`findarr`**, **`cleanarr`**, **`deletarr`**,
**`languagarr`** and **`remindarr`**. Future modules
drop into `backend/modules/` and auto-load — see [Adding a module](#adding-a-module).

## How it works

1. Poll the configured Trakt list every `SYNC_INTERVAL_MIN` minutes and mirror
   each item into SQLite (storing **both** TMDB and TVDB ids).
2. For each item not already handled, check Seer; if it is not already
   requested/available, create a request. A title Seer does not keep a request for
   (for example, one with no TVDB id) or has declined stays *Synced* and is retried
   with an exponential back-off, from one hour up to one week, instead of on every
   poll.
3. (Your existing Seer → Radarr/Sonarr → download/import flow runs.)
4. On a later poll, once Seer reports the item **available** — or **partially
   available** (some episodes downloaded) — and **if auto-remove is enabled**, remove
   it from the Trakt list. Both the Trakt entry and the Seer request are deleted (the
   request id we stored, or one looked up from Seer when the request was made
   elsewhere); the media files in Radarr/Sonarr are never touched, so any in-progress
   download continues. A merely-requested item (pending/processing) is left on the
   list until it is at least partially available. Auto-remove is **off by default**,
   so removal is manual unless you switch it on (**List-Syncarr → Settings**).
5. Each poll also **refreshes the status of every tracked item against Seer** — even
   items that have since left their Trakt list — so a stored status never drifts: an
   item that became available while off-list is still relabelled (and auto-removed
   when enabled) instead of staying frozen.
6. Removal can also be triggered manually from the dashboard at any time: the
   per-item delete control on a poster, or **Delete availables**
   (**List-Syncarr → Lists**), which removes every tracked item Seer now
   reports as *Available*. (It sweeps only fully-available items; partially-available
   items are removed by the auto-remove poll when that is enabled.) Removed items stay
   recorded and can be shown in the list with the **Show removed** toggle.

## Architecture

```
backend/
  core/
    config.py        # typed env config (pydantic-settings), secret masking
    db.py            # SQLite schema + helpers (WAL, thread-safe)
    scheduler.py     # APScheduler 4 wrapper (interval + cron)
    webhooks.py      # single /webhook router; modules register handlers
    registry.py      # discovers & loads modules, calls setup()
    context.py       # AppContext shared with modules
    api.py           # dashboard JSON endpoints (/api/*)
    app.py           # FastAPI factory + lifespan wiring + SPA serving
    clients/
      trakt.py       # device auth, token refresh, list read/remove
      seer.py        # status check, create request
      arr_client.py  # outbound Radarr/Sonarr connection test
      plex.py        # read-only Plex Media Server client (X-Plex-Token header)
      telegram.py    # Telegram Bot API client (getMe, sendMessage); token never logged
  modules/
    list_syncarr/         # poll/request, availability-driven removal, reconcile
    bandwidth_controllarr/  # pause SABnzbd while qBittorrent has active torrents
    findarr/              # bounded Sonarr/Radarr missing and upgrade searches
    cleanarr/             # strike/remove stuck usenet downloads, SABnzbd tidying
    deletarr/             # reviewed junk-file scans and validated deletion
    languagarr/           # anime audio-language audit, search queue, reviewed delete
    remindarr/            # unwatched episodes of tagged Sonarr series, via Plex
  main.py            # entrypoint: `uvicorn main:app --app-dir backend`
  pyproject.toml     # packaging + pytest + coverage config
  tests/             # backend test suite (100% coverage)
frontend/            # React + TypeScript + Tailwind (Vite) dashboard
  src/
    features/        # one folder per feature: dashboard, list-syncarr, settings
    shared/          # cross-cutting UI primitives, layout, API client, hooks, utils
Dockerfile, docker-compose.yml, .env.example   # project root
```

> **Note:** the brief sketched a `aio-arr/` project folder; since a hyphenated
> name is not an importable Python package, the backend is exposed as the
> `core/` and `modules/` packages inside `backend/`, and the run target is
> `main:app` (run from the repository root with `--app-dir backend`).

## Configuration

All configuration is via environment variables (see `.env.example`). Copy it:

```bash
cp .env.example .env
```

| Variable | Default | Description |
| --- | --- | --- |
| `TRAKT_CLIENT_ID` | – | Trakt application client id (**required**) |
| `TRAKT_CLIENT_SECRET` | – | Trakt application client secret (**required**) |
| `SEER_URL` | – | Base URL of Seer (seeds the store; settable in the UI) |
| `SEER_API_KEY` | – | Seer API key (seeds the store; settable in the UI) |
| `SONARR_URL` | – | Base URL of Sonarr (seeds the store; settable in the UI) |
| `SONARR_API_KEY` | – | Sonarr API key (seeds the store; settable in the UI) |
| `RADARR_URL` | – | Base URL of Radarr (seeds the store; settable in the UI) |
| `RADARR_API_KEY` | – | Radarr API key (seeds the store; settable in the UI) |
| `TMDB_API_KEY` | – | TMDB v3 API key or v4 read-access token (seeds the store; settable in the UI) |
| `OMDB_API_KEY` | – | OMDb API key (seeds the store; settable in the UI) |
| `OMDB_API_KEY_2`..`_4` | – | Optional extra OMDb keys; lookups rotate to the next key when one hits its daily request limit, and the rating backfill budget scales with the key count (seed the store; settable in the UI) |
| `OMDB_DAILY_BUDGET_PER_KEY` | `800` | Daily OMDb request budget per key for the rating backfill, 100–1000 (seeds the store; settable in the Settings → OMDb tab) |
| `SABNZBD_URL` | – | Base URL of SABnzbd (seeds the store; settable in the UI) |
| `SABNZBD_API_KEY` | – | SABnzbd API key (seeds the store; settable in the UI) |
| `QBITTORRENT_URL` | – | Base URL of the qBittorrent WebUI (seeds the store; settable in the UI) |
| `QBITTORRENT_API_KEY` | – | qBittorrent WebUI API key, requires qBittorrent ≥ 5.2.0 (seeds the store; settable in the UI) |
| `PLEX_URL` | – | Base URL of Plex Media Server, e.g. `http://192.168.0.2:32400` (seeds the store; settable in the UI) |
| `PLEX_TOKEN` | – | Remindarr and Watchedarr read watch state for the account that owns this token. Sent only as the `X-Plex-Token` header, never in a URL (seeds the store; settable in the UI) |
| `WATCHEDARR_MOVIES_NEW` | `/data/media/movies/new` | Radarr root for new movies |
| `WATCHEDARR_ANIMATIONS_NEW` | `/data/media/movies/animations/new` | Radarr root for new animations |
| `TELEGRAM_BOT_TOKEN` | – | Bot token (from @BotFather) used for Remindarr's Telegram notifications. Never returned to the browser or logged (seeds the store; settable in the UI) |
| `TELEGRAM_CHAT_ID` | – | Chat the bot posts to: a numeric chat id (negative for groups) or an `@channel` username (seeds the store; settable in the UI) |
| `SYNC_INTERVAL_MIN` | `15` | Poll interval in minutes (seeds the store; settable in the UI) |
| `AUTO_REMOVE_WHEN_AVAILABLE` | `false` | Auto-remove items from their Trakt list once Seer reports them available or partially available; deletes the Trakt entry and the Seer request, never the media files (seeds the store, settable in the UI). The legacy `AUTO_REMOVE_ON_IMPORT` name is still accepted. |
| `BANDWIDTH_CONTROL_ENABLED` | `false` | Enable the Bandwidth-Controllarr loop (seeds the store; toggleable in the UI). Off by default so SABnzbd is never paused without opt-in. |
| `BANDWIDTH_CHECK_INTERVAL_SEC` | `15` | How often Bandwidth-Controllarr polls qBittorrent and SABnzbd, in seconds (seeds the store; settable in the UI). |
| `DELETARR_MOVIES_PATH` | `/media/movies` | Movies library root for Deletarr scans and deletion validation (seeds the store on first run only; settable in the Deletarr Settings tab). |
| `DELETARR_TV_PATH` | `/media/tv` | TV library root for Deletarr scans and deletion validation (seeds the store on first run only; settable in the Deletarr Settings tab). |
| `DELETARR_USE_ARR_SOURCE` | `true` | Use Radarr/Sonarr as the source of truth for which files belong on disk (falls back to the heuristic scan when unreachable). Seeds the store on first run only; toggleable in the Deletarr Settings tab. |
| `WEBHOOK_PORT` | `3223` | Port the service listens on |
| `TZ` | `Europe/Istanbul` | Timezone for the scheduler |
| `LOG_LEVEL` | `INFO` | Log level |
| `DB_PATH` | `data/aio-arr.db` | SQLite path (persist via volume) |
| `TOKEN_STORE_PATH` | `data/trakt_tokens.json` | Trakt token store (persist via volume) |
| `SETTINGS_STORE_PATH` | `data/app_settings.json` | UI-managed Trakt settings (persist via volume) |
| `POSTER_CACHE_PATH` | `data/posters` | On-disk poster thumbnail cache (persist via volume) |
| `POSTER_CACHE_TTL_DAYS` | `30` | Evict posters not served within this many days (must exceed the 7-day browser cache; `0` disables) |
| `POSTER_CACHE_MAX_MB` | `256` | Hard cap on total poster-cache size; oldest evicted first (`0` disables) |
| `POSTER_CACHE_CHURN_INTERVAL_MIN` | `360` | How often the poster-cache eviction job runs |

The Trakt credentials and list selection are **seeded** from these variables on
first start and then managed from the dashboard **Settings** page; the resolved
state is persisted to `SETTINGS_STORE_PATH` (chmod `0600`, inside the gitignored
`data/` volume). Trakt credentials are therefore optional in `.env`.

Create the Trakt application at <https://trakt.tv/oauth/applications> to obtain
the client id/secret.

## Running with Docker (recommended)

Prebuilt multi-arch images (`linux/amd64` + `linux/arm64`) are published to
Docker Hub at [`erenatbas/aio-arr`](https://hub.docker.com/r/erenatbas/aio-arr),
so most users never build from source.

### Quick start — pull the image

```bash
mkdir aio-arr && cd aio-arr
curl -fsSLO https://raw.githubusercontent.com/eatbas/all-in-one-ARR/main/docker-compose.yml
curl -fsSL  https://raw.githubusercontent.com/eatbas/all-in-one-ARR/main/.env.example -o .env
# edit .env — set at least TRAKT_CLIENT_ID / TRAKT_CLIENT_SECRET
docker compose up -d
```

The bundled `docker-compose.yml` references `erenatbas/aio-arr:latest`, so
`docker compose up -d` pulls the image; no local build is needed. The dashboard
is then at <http://localhost:3223/>, and the `./data` volume persists the SQLite
database and the Trakt token store across restarts. Pin a specific version with
`AIO_ARR_IMAGE=erenatbas/aio-arr:0.1.0 docker compose up -d`.

> **Prerequisite:** this quick start needs the published release — the
> `erenatbas/aio-arr` image on Docker Hub and these files on the `main` branch. If
> you cloned the repository instead, use **Build from source** below.

### Plain `docker run`

```bash
docker run -d --name aio-arr \
  -p 3223:3223 \
  --env-file .env \
  -v "$PWD/data:/app/data" \
  --restart unless-stopped \
  erenatbas/aio-arr:latest
```

### Build from source (developers)

```bash
cp .env.example .env   # then fill in the required values
docker compose -f docker-compose.yml -f docker-compose.build.yml up --build
```

### Image tags

| Tag | Meaning |
| --- | --- |
| `latest` | Newest release — the latest `vX.Y.Z` tag |
| `X.Y.Z` (e.g. `0.1.0`) | Immutable release, published from the `vX.Y.Z` git tag |
| `X.Y` (e.g. `0.1`) | Latest patch of that minor release |

Every tag is a multi-arch manifest covering `linux/amd64` and `linux/arm64`, so
the same reference runs on x86-64 NAS boxes, ARM boards, and Apple Silicon.

### Cleanarr download mounts

If you use **Cleanarr**'s malware deletion or orphan quarantine, mount
SABnzbd's completed folder read-write at the configured completed folder
(default `/downloads/complete`). The quarantine folder must be inside it, on the
same filesystem. Queue cleaning and the health checks need no mount.

### Deletarr media mounts

If you use **Deletarr** in Docker, mount your media libraries at the configured
container paths (defaults: `/media/movies` and `/media/tv`). Use read-write
mounts only when you intend to delete reviewed junk from the dashboard.

### Deploying on a NAS (Synology / QNAP / Portainer)

On a NAS the container runs as a fixed non-root user, so set `user:` to the
UID:GID that owns your `data` and media folders (find it with `id <nas-user>`).
Attach it to your existing media Docker network so the *arr services resolve by
container name. This single container replaces separate list-sync, Deletarr, and
bandwidth-control containers — all four modules share the one dashboard on 3223.

```yaml
services:
  aio-arr:
    image: erenatbas/aio-arr:latest
    container_name: aio-arr
    user: "1000:1000"                # UID:GID that owns ./data and the media dirs
    env_file: .env                   # TRAKT_* plus any other secrets
    environment:
      - TZ=Europe/Istanbul
      # Reach the *arr services by container name on your shared network:
      - SEER_URL=http://jellyseerr:5055
      - SONARR_URL=http://sonarr:8989
      - RADARR_URL=http://radarr:7878
    ports:
      - "3223:3223"
    volumes:
      - ./data:/app/data
      - /volume1/media/movies:/media/movies   # rw only if deleting junk
      - /volume1/media/tv:/media/tv
    networks:
      - media
    restart: unless-stopped

networks:
  media:
    external: true
```

Import this via Synology **Container Manager** / **Portainer**, or run
`docker compose up -d` over SSH. Everything else (service URLs, API keys) can also
be configured later from the dashboard **Settings** page instead of the
environment.

### Updating

```bash
docker compose pull && docker compose up -d
```

In Container Manager, re-pull the image and recreate the container. If you run
[Watchtower](https://containrrr.dev/watchtower/), label the service
`com.centurylinklabs.watchtower.enable=true` to update it automatically.

### How the images are built

Images are built and pushed automatically by GitHub Actions
(`.github/workflows/docker-publish.yml`) on every `vX.Y.Z` release tag; pushes to
`main` and pull requests run the checks but publish no image. Maintainers can
also publish a multi-arch image by hand:

```bash
docker buildx build --platform linux/amd64,linux/arm64 \
  -t erenatbas/aio-arr:0.1.0 -t erenatbas/aio-arr:latest --push .
```

### Cutting a release

Maintainers publish a release with `scripts/release.sh`. It reads the current
version from the latest `vX.Y.Z` git tag, bumps it, updates the version in
`backend/pyproject.toml` and `frontend/package.json` (the sidebar footer shows the
latter), commits, creates an annotated `vX.Y.Z` tag, and pushes `main` plus the
tag. The tag push publishes `erenatbas/aio-arr:X.Y.Z` (+ `X.Y`) and refreshes
`:latest`. The workflow now runs **only** on `vX.Y.Z` tags; commits to `main` and
pull requests no longer trigger it. After the tagged image is published
successfully, the workflow also creates a GitHub Release with automatically
generated release notes.

```bash
bash scripts/release.sh          # patch: 1.6.0 -> 1.6.1 (default)
bash scripts/release.sh minor    # 1.6.0 -> 1.7.0
bash scripts/release.sh major    # 1.6.0 -> 2.0.0
bash scripts/release.sh --dry-run minor   # preview only; changes nothing
```

The release must be cut from a clean `main` (override with `RELEASE_BRANCH`) and
prompts before pushing (`-y` to skip). Local tests and linters are not run during
`scripts/release.sh`; CI runs the full quality gate (Ruff lint + format, mypy,
Prettier, tests, and build) on the pushed tag before building and publishing the
Docker image, so a failing check blocks the release. Only `vX.Y.Z` tags trigger
the publish, so the `v` prefix is required; a mistaken tag can be removed with
`git tag -d vX.Y.Z && git push origin :refs/tags/vX.Y.Z`.

To backfill a GitHub Release for an existing tag, run the **Build and publish
Docker image** workflow manually in GitHub Actions and enter the tag (for example,
`v1.6.3`) in the required `release_tag` input. The workflow verifies that the tag
exists before creating the release, skips the checks and image build during a
backfill, and does nothing if that release already exists.

### One-time Trakt device authorisation

On first start (no saved token) the logs print a code and URL:

```
Trakt authorisation required: visit https://trakt.tv/activate and enter code ABCD-1234
```

Open the URL, sign in, and enter the code. The token is saved to
`TOKEN_STORE_PATH` (inside the `data/` volume) and refreshed automatically, so
you will not need to re-authorise on restart. The dashboard header shows
**Connected** once it succeeds.

### Dashboard statistics

The Dashboard (`/`) keeps the **Integrations** health grid at the top, then shows
headline figures, one statistics card per module or app, disk space per
Sonarr/Radarr mount, trend charts and the recent activity feed. It is read-only:
"Check now" for the integrations is its only control.

- **Live summary.** `GET /api/dashboard/summary` aggregates every source
  concurrently and the page polls it every 60 s while the tab is visible. Each
  source has its own cache lifetime — 900 s for Sonarr and Radarr, whose library
  endpoints scale with library size, and 55 s for everything else — its own lock,
  so concurrent requests share one upstream round, and an 8 s timeout.
- **Per-source states.** A card is *Not configured* when the service has no URL or
  API key (List-Syncarr: no tracked lists or Trakt not connected) and links to
  Settings; *Disabled* when its module is off; and *Offline* when the upstream call
  fails or times out. An offline card shows the values of its newest daily
  snapshot with a "stale since" time, the rest of the page keeps working, and the
  failure is cached for the same lifetime so a dead service is not retried on
  every poll.
- **Remindarr card.** Placed after Languagarr, it shows *Unwatched episodes* and
  *Series not found in Plex* from the stored results (it never starts a refresh).
  It is *Not configured* with "Plex is not connected." while Plex has no URL or
  token, and *Disabled* — with no figures — while Remindarr is off. When the last
  refresh failed, the figures stay and the card names the error.
- **Daily snapshots.** A `dashboard_snapshot` job stores every snapshot metric at
  **23:55 local time** (the container's `TZ`) under that day's date, and a
  catch-up snapshot runs at start-up when today has none yet. Re-running on the
  same day overwrites that day's values. Rows older than **365 days** are pruned.
  Only sources that answered normally are stored, so a stale value is never saved
  as a new day. Download speeds and active-download counts are live-only and never
  snapshotted.
- **Trends.** `GET /api/dashboard/history?days=7|30|90` returns one series per
  snapshot metric. Findarr's all-time search totals are returned as per-day
  increases (a day whose previous day is missing has no point); every other metric
  is plotted as stored; the "Module activity" chart includes Remindarr's
  unwatched episodes. Days without a snapshot are left as gaps in the charts. On
  a fresh install the charts say they are collecting data until the first snapshot
  exists.

### Settings page (recommended)

The dashboard **Settings** page is organised into tabs —
**General**, **Database**, **Trakt**, **Seer**, **Sonarr**, **Radarr**, **TMDB**,
**OMDb**, **SABnzbd**, **qBittorrent**, **Plex**, **Telegram** — and manages every connection without
touching `.env`. All values are persisted server-side in `SETTINGS_STORE_PATH`.

**General tab** (the default): the status-check interval and the
**light/dark/system** theme control (which mirrors the header).

**Database tab:** shows the on-disk size of the SQLite database (main file plus
WAL/SHM sidecars) and the poster cache, plus row counts for tracked items,
activity entries, and synced lists. It also provides danger-zone actions to
**clear the activity log**, **clear synced items & sync state**, or **clear the
poster cache** (which removes **all** cached posters — both list and Trending —
in one action). Credentials, Trakt tokens, and tracked-list configuration are
never deleted; clearing items only removes the mirrored rows — the next poll
rebuilds them. SQLite does not shrink the database file immediately after a
delete, so the reported size may not drop right away.

Notifications (toasts) appear **bottom-right** with a close (×) button and a bar
that drains over their ~3-second lifetime.

**Trakt tab:**

- **Credentials** – the Trakt client id is shown in the input so you can edit it
  directly; the secret is stored server-side and never shown again. Changes
  autosave after you stop typing. The connected account is always addressed as
  `me`.
- **Connect** – runs the device-auth flow from the browser: it shows the
  `trakt.tv/activate` code and polls until it reads **Connected**.
- **Test connection** – verifies the saved token against the Trakt account.
- **Your Trakt lists** – discovers every list on your account; tick the ones to
  sync (TV, Movies, Anime …).
- **Add by Trakt URL** – paste a list URL such as
  `https://trakt.tv/users/me/lists/anime` to add it. (Removal only works for
  lists your connected account owns.)

**Seer / Sonarr / Radarr / SABnzbd tabs:** each takes a **base URL** and an
**API key** and offers a **Test connection** button. The test validates the key
against the service's own endpoint (`/api/v1/auth/me` for Seer,
`/api/v3/system/status` for Sonarr/Radarr, and `mode=queue` for SABnzbd). The
base URL is shown in the input; the key is stored server-side and is never
returned in clear (the API only exposes whether a key is set). Edits autosave
after you stop typing.

**TMDB / OMDb tabs:** each takes only an **API key** (the base URL is the
service's fixed public endpoint) and offers a **Test connection** button. TMDB
accepts either a v3 API key or a v4 read-access token and is validated against
`/3/configuration`; OMDb is validated with a probe lookup. The key is stored
server-side and never returned in clear. Edits autosave after you stop typing.

**qBittorrent tab:** takes a **base URL** and a **WebUI API key** (generated in
qBittorrent's Web UI settings; requires qBittorrent ≥ 5.2.0) and offers a **Test
connection** button, which authenticates with an `Authorization: Bearer` header
and reads the application version. The base URL is shown in the input; the key
is stored server-side and never returned in clear (the API only exposes whether
a key is set). Edits autosave after you stop typing.

**Plex tab:** takes a **base URL** and an **X-Plex-Token** and offers a **Test
connection** button, which reads the server identity (`GET /`) and reports the
server name and version, or "Plex rejected the token" for a 401/403. The token
is stored in the service's API-key slot, sent only in the `X-Plex-Token`
request header (never in a query string or log), and never returned in clear.
Edits autosave after you stop typing. Plex also appears in the Dashboard's
Integrations grid.

**Telegram tab:** takes a **Bot token** and a **Chat id** (a numeric chat id,
negative for groups, or an `@channel` username; anything else is rejected with
`422`) and offers a **Send test message** button. The test checks the token with
`getMe` and then posts a real "✅ All-in-One ARR test message" to the chat, so
it reports either "Test message sent to chat …" or the reason Telegram gave
("Telegram rejected the bot token", "Telegram rejected the chat id: …", or a
rate-limit wait). The background status check only calls `getMe` and never
posts. The token is stored in the service's API-key slot, never returned in
clear, and never written to logs or activity entries. Edits autosave after you
stop typing; anything typed while a save is in flight is kept and saved next.
The test button stays disabled while an edit is unsaved or saving, so the test
always uses the chat id and token shown. Telegram also appears at the end of
the Dashboard's Integrations grid.

### Bandwidth-Controllarr page

The dashboard **Bandwidth-Controllarr** page (left menu) has two tabs:

- **Status** — live cards for qBittorrent and SABnzbd (download speed, active
downloads, queue size, and a **PAUSED/RESUMED** badge for SABnzbd), plus a
system-status banner that shows the last control check and turns red while
qBittorrent has active torrents. The page auto-refreshes every few seconds.
Beneath the cards sit two collapsible sections:
  - **Queue** — the qBittorrent and SABnzbd queues, each paged **5 rows at a
  time** with its own pager. The badges are cumulative: they count the whole
  queue, not the rows on screen. The backend returns at most 100 rows per
  downloader; a deeper queue is still counted honestly and the section says how
  many rows were withheld. SABnzbd exposes only a queue-wide speed and downloads
  jobs sequentially, so that speed is attributed to the one slot that is actually
  downloading — idle rows show `—`.
  - **Download history** — the 10 most recent completed downloads across both
  clients. It carries no count badge, being a fixed window.
- **Settings** — a **Check interval** selector (10, 15, 30, or 60 seconds) and
the **SABnzbd download limiter**: a toggle plus a decimal **MB/s** input (e.g.
`5` or `7.5`, accepted range 0.1–1024). While the limiter is on, SABnzbd's
download speed is capped via its `speedlimit` config call (the MB/s value is
sent as an absolute KB/s figure, so it does not depend on SABnzbd's configured
line speed), and the control loop re-applies the cap if SABnzbd loses it — for
example after a restart or a manual change in SABnzbd's own interface. Turning
the limiter off resets SABnzbd to 100 % of its line speed; while it stays off,
a limit set directly in SABnzbd is left alone. The value field commits on blur
or Enter. The master **Enable bandwidth control** switch lives on the Status
tab and is independent of the limiter. A link to the Prometheus metrics
endpoint (`/metrics`) is provided.

Connections are not configured on this page; configure **SABnzbd** and
**qBittorrent** in **Settings** first.

### Findarr page

The dashboard **Findarr** page (left menu) automates conservative search
commands for the already-configured **Sonarr** and **Radarr** connections:

- **Supported versions** — Sonarr `4+` and Radarr `6+`. Findarr checks
  `/api/v3/system/status` before sending search commands and reports older
  connected versions as unsupported.
- **Search modes** — missing media and upgrades for Sonarr and Radarr. The
  upgrade candidates are the Arr's *Cutoff Unmet* list **plus** every monitored
  file whose custom-format score is below its quality profile's
  `cutoffFormatScore`: the Arr's own list compares quality only, so a file that
  meets the quality cutoff but scores too low (for example a missing English
  audio track) would otherwise never be searched. Finding those reads each
  monitored Sonarr series' episodes (one request per series) and Radarr's movie
  files (one request per 100 movies) on every run that has upgrade capacity.
- **Sonarr search granularity** — the **Missing search mode** and **Upgrade
  mode** selectors choose how Sonarr content is searched: **Episodes** (one
  `EpisodeSearch` per episode), **Seasons** (one `SeasonSearch` per season —
  season packs, recommended for torrent users), or **Shows** (one `SeriesSearch`
  per series, upgrading a whole show at once). In Seasons/Shows mode the
  per-cycle limit and the counters apply to seasons/series rather than episodes.
  Radarr has no season/show concept, so these selectors are Sonarr-only.
- **Safety boundaries** — Findarr only triggers native Arr search commands. It
  does not delete media files, remove Seer requests, alter download clients, or
  change Trakt lists.
- **Safe defaults** — the master switch is off by default. Per-cycle limits, an
  hourly command cap, monitored-only filtering, skip-future filtering, an
  optional queue-size guard, and a **sleep duration** (seconds to wait between
  successive Arr search commands, `0` to disable) bound the side effects.
- **Search results** — sending a command only means the Arr *accepted* it, so a
  History row starts as **Sent**. On the next run Findarr reads each command back
  from the Arr and records what it did: **Grabbed** (a release was sent to the
  download client), **Nothing found**, **Error** (the command failed), or
  **Unknown** (the Arr no longer holds the command). Because the Arr drops a
  command's completion message once it is persisted, the result is read from the
  Arr's `grabbed` history events for the searched items during the command's run.
- **Retry backoff** — a searched item waits the **Retry delay (hours)** (default
  `168` = 7 days) before it can be searched again. Each consecutive search that
  finds nothing doubles its wait (1×, 2×, 4× … up to 30 days); a grab resets it.
  Fresh, never-searched items are picked before items whose delay has passed, and
  an item that leaves the wanted list loses its backoff, so it starts afresh if it
  returns. The Settings tab shows the **Next retry due** time and the **Longest
  delay**; an **Emergency reset** clears every delay at once. Resets only clear
  Findarr's own bookkeeping — media and Arr libraries are never touched.
- **History** — the **History** tab lists recent Findarr actions — resolving
  full Sonarr series titles (for example `Avatar: The Last Airbender (2024) -
  S01E06 - Masks`) rather than "Unknown series" — with the operation, the
  **Result**, item id, instance, and how long ago, plus an instance filter, a
  search box, a row-count selector, and a **Clear** control that empties the
  history log. Clearing history does not reset the retry backoff and does not
  lift the hourly cap: the cap counts a separate search log. Each history row
  captures its title at search time, so rows written before a title fix are
  **not** relabelled retroactively.
- **Status visibility** — once every wanted item is waiting out its retry delay,
  Findarr correctly goes quiet, so the Status cards are built to make that
  legible rather than look broken. Each card's headline is the **all-time**
  searches/upgrades tally, which is reset-proof and never collapses to `0`; a
  sub-line shows how many items the last run found wanted and how many are
  **waiting to retry**; a plain-language **activity** line states what the last
  run did (*Searched N*, *Caught up*, *Nothing wanted*, *Throttled*, or a
  connection error); and the panel header shows a **Next retry** countdown to
  the next item falling due. These figures reflect the most recent run, not a
  live Arr query.

Connections are not configured on this page; configure **Sonarr** and
**Radarr** in **Settings** first.

### Cleanarr page

The dashboard **Cleanarr** page (left menu, after Findarr) clears stuck and
failed **usenet** downloads from the Sonarr and Radarr queues and tidies
SABnzbd's completed folder. Its behaviour is modelled on
[Cleanuparr](https://github.com/Cleanuparr/Cleanuparr) (GPL-3.0) for a SABnzbd +
Sonarr + Radarr setup; it is a clean reimplementation and reuses no Cleanuparr
code.

- **Safe defaults** — Cleanarr is **disabled** and in **dry run** out of the
  box. In dry run it counts strikes and records in History what it *would*
  remove, delete or quarantine, but changes nothing. Malware deletion and orphan
  quarantine are **off** until you turn them on; queue cleaning is on under the
  main switch.
- **Strikes** — each run (every 10 minutes by default) gives one strike to every
  usenet download stuck in a **failed import** (`importBlocked`,
  `importFailed`, or `importPending` with a warning) or a **failed download**
  (its SABnzbd job failed, or the Arr marks it failed). A download is counted
  once per run however many queue records it has (Sonarr lists a season pack
  once per episode). A download that recovers or leaves the queue loses its
  strikes. If Sonarr or Radarr cannot be reached (or is not Sonarr 4+ /
  Radarr 6+), that app is skipped and its strikes are left unchanged. If
  SABnzbd's history cannot be read, existing failed-download strikes are frozen
  (neither added to, reclassified, cleared nor removed), and while a
  download's SABnzbd category is unknown, category ignore entries keep its
  strikes frozen rather than treating it as not ignored. A queue record
  without a usable ID cannot be removed, but its state and title still count
  for its download (an importing or ignored record protects it); when no
  failing record of a download has a usable ID, its strikes are frozen too.
  A download whose folder a record without a download ID points at is frozen
  as well, even while its own records look healthy, and while such a record
  points at any folder, a struck download missing from the queue keeps its
  strikes (that record may be all that is left of it). When a record can be
  tied to neither a download nor a folder (including an output path such as
  `/` that names no folder), or a queue read stops short, none of that app's
  strikes change in that run (nothing is added, cleared or removed) and the
  malware blocker is skipped. Each such hold is shown as a `queue_held`
  health warning and on the Queue tab.
- **Removal** — at **Max strikes** (default `3`, range 3–20) Cleanarr removes
  the item with
  `DELETE /api/v3/queue/{id}?removeFromClient=true&blocklist=true&skipRedownload=false`,
  so the Arr deletes the SABnzbd job, blocklists the release and searches again.
  At most **Removal cap** items (default `10`, range 1–50) are removed per run
  across both apps, oldest first; the rest keep their strikes for the next run.
  In dry run, downloads already reported as *Would remove* do not count towards
  the cap, so every download at the threshold is reported once. A `404` means
  the item was already gone. Any other error is logged and the strike is kept.
- **Import patterns** — failed imports are matched case-insensitively against
  plain-text patterns (not regular expressions) in the import messages and the
  title. In **Exclude** mode (default) a match exempts the item; the seeded
  patterns are `matched to series by ID`, `matched to movie by ID` and
  `Unable to determine if file is a sample`. In **Include** mode only matching
  items are struck.
- **Health checks** — read-only warnings when SABnzbd's unwanted-extension or
  encrypted-RAR action is not *Abort*, when its unwanted list lacks `.exe`,
  `.scr` or `.lnk`, and when an Arr has completed-download handling,
  redownload-failed or the SABnzbd client's remove-failed setting off. A
  setting that cannot be read is shown as *unknown*. Cleanarr never changes
  these settings.
- **Malware blocker** (opt-in) — deletes files with a blocked extension (the 18
  defaults are `.exe .scr .bat .cmd .com .pif .lnk .vbs .vbe .js .jse .wsf .jar
  .msi .ps1 .hta .cpl .reg`) from **completed** SABnzbd jobs that are still in a
  Sonarr/Radarr queue and not being imported. Media files are never touched.
  Every queue record of a download (one per episode) shares one job folder, so
  the download is judged as a whole: if any record is importing or ignored, the
  folder is left alone, even when that record has no usable ID. A download
  whose folder (its job folder or a record's output folder) a record without a
  download ID points at is never scanned, and the pass is
  skipped when a record can be tied to neither a download nor a folder, or when
  a queue read stops short.
- **Orphan quarantine** (opt-in) — moves entries in SABnzbd's completed folder
  that neither SABnzbd (queue or history) nor an Arr queue refers to, once they
  are older than **Minimum age** (default 24 hours), into the quarantine folder.
  Quarantined entries are named `<UTC time>__<original name>` and purged after
  **Keep in quarantine** (default 14 days). A queue or history record that
  Cleanarr cannot act on (for example one without a usable ID or download ID)
  still counts as a reference to its folder. The pass is skipped whenever any of those reads
  fails, when a record's folder cannot be read, or when SABnzbd's history is
  longer than the 20,000 jobs Cleanarr reads, so an outage or a truncated
  history never makes a folder look orphaned.
- **Ignore list** — download IDs, SABnzbd categories and title text that
  Cleanarr never strikes, removes, deletes, quarantines or purges. Orphans are
  matched by their name and by the categories of the category folder they sit
  in; quarantined entries by the name they had before the move and the category
  folder Cleanarr recorded when it moved them, so a category added to the list
  during retention still protects them. An expired entry with no recorded
  category folder (for example one placed there by hand) is kept while
  category entries exist, and the Status tab says so. The Queue tab's
  **Ignore** button adds a download ID; it is refused while a run is in
  progress and when the list already holds 500 download IDs.
- **Paths** — the **Completed folder** is where SABnzbd's completed folder is
  mounted in the aio-arr container; Cleanarr maps SABnzbd's own paths onto it.
  Mount it **read-write**, and keep the **Quarantine folder** inside it on the
  **same filesystem**: entries are moved with a rename and never copied between
  filesystems (a cross-device move is reported, not retried). Symlinks are never
  followed: a job, quarantine folder or any folder between it and the completed
  folder that is a symlink is refused, even when it points inside the completed
  folder. Without a resolvable mount, or with a symlinked quarantine folder, the
  file passes are skipped and the Status tab says why.
- **Tabs** — **Status** (switch, dry-run banner, connections, Run now, Clear
  strikes, strike counts and health checks), **Queue** (stuck items with their
  strikes and what the next run does), **History** (removals and file actions,
  kept for 30 days) and **Settings**.

#### Migrating from Cleanuparr

1. Enable Cleanarr with **dry run on** and let it run alongside Cleanuparr for a
   few days. Compare Cleanarr's *Would remove* History with Cleanuparr's strikes
   and removals.
2. Disable Cleanuparr's **Queue Cleaner**, **Malware Blocker** and orphan
   handling.
3. Turn Cleanarr's **dry run** off in **Cleanarr → Settings**.

> **Never run both live at once.** Two cleaners acting on the same queue race
> each other: one may remove an item the other is still striking.

Connections are not configured on this page; configure **Sonarr**, **Radarr**
and **SABnzbd** in **Settings** first.

### Deletarr page

The dashboard **Deletarr** page (left menu) scans mounted media folders for
reviewed junk candidates and deletes only what you explicitly confirm:

- **Libraries** — Movies and TV Shows have separate scan tabs. Each tab shows the
  current configured root as read-only context.
- **Settings** — the Deletarr Settings tab edits the Movies and TV library roots
  and the **Use Radarr and Sonarr as the source of truth** toggle. The path
  defaults are `/media/movies` and `/media/tv`, seeded from `DELETARR_MOVIES_PATH`
  and `DELETARR_TV_PATH` on first run; the toggle is seeded from
  `DELETARR_USE_ARR_SOURCE` (default on). Later changes are persisted in the
  settings store.
- **Source of truth** — with the toggle on and Radarr (movies) / Sonarr (TV)
  connected, Deletarr fetches the managed inventory (each title's on-disk folder
  and the files the app tracks). Results explicitly separate junk files and folders
  from untracked media such as videos, loose files, and whole folders the library
  manager does not know about. The scan-mode banner shows *Verified against
  Radarr/Sonarr* in this mode. When the matching app is unconfigured or unreachable
  it falls back to the heuristic scan and the banner explains why.
- **Read-only scans** — scans inspect filenames, folders, and sizes only. The
  heuristic fallback flags common sidecars, metadata that does not match the
  protected video, junk folders, duplicate or misplaced movie videos, and
  unexpected TV season content. Both scan modes also surface empty directory trees
  conservatively, without treating unreadable or symlinked content as empty.
- **Reviewed deletion** — scan candidates start unselected and are rendered with
  checkboxes in collapsible movie or TV groups. Junk and untracked-media sections
  have independent **Select all** controls, and deletion requires an explicit
  confirmation showing the selected count and reclaimable size.
- **Server-side safety** — the backend deletes only paths present in the current
  scan results for that library, and it revalidates each resolved path remains
  under the configured movies or TV root. Missing files and rejected paths are
  reported as failures rather than aborting the whole request.
- **Container paths** — when running in Docker, the media paths must be mounted
  into the container at the same paths Deletarr is configured to scan.

### Languagarr page

The dashboard **Languagarr** page (left menu) keeps Sonarr anime on **an audio
track in your target language(s)**. Configure **Sonarr** in **Settings** first.

- **Target languages** — checked in Settings (default **English**, at most 10).
  A file passes when it has a track in **any** checked language: with English
  and Turkish checked, `jpn/eng` and `jpn/tur` both pass, while `jpn` or
  `jpn/ger` fail. Languagarr only decides which files need replacing; Sonarr
  still picks the replacement release by its custom-format scores, so the
  quality profile must favour the same languages.
- **Rule** — the check reads Sonarr's `mediaInfo.audioLanguages` (the file's
  real audio tracks, not Sonarr's language label). Alternative spellings of a
  language count as the same one (`ger`/`deu`/`de`, `fre`/`fra`, `chi`/`zho`,
  `en`/`english`), and region tags fold to their language (`en-US`, `pt_BR`).
  `und`/`zxx`/`mis`/`mul` are ignored. Specials (season 0) are never audited,
  since OVAs, recaps and extras are rarely dubbed. Files with no
  audio-language data are listed as *Unknown audio* and never actioned.
- **Scope** — series on the Sonarr quality profiles checked in Settings (default
  `Anime`), regardless of series type. The checklist is read live from Sonarr; a
  checked profile Sonarr no longer has stays listed as *not in Sonarr* so it can
  be unchecked, because an unknown name stops the scan instead of being skipped. **Monitored series and episodes only**
  (on by default) skips unmonitored series and never searches unmonitored
  episodes: Sonarr runs API-triggered searches as manual ones, which bypass its
  own monitored check and would otherwise replace files you deliberately froze.
  A file whose episodes are all unmonitored (or that has no linked episode) is
  left out of the scan results entirely.
- **Review** — **Scan** lists the offending files grouped by series, with the
  audio tracks, Sonarr's custom-format score against the profile cutoff, and the
  recommended fix. Results live in memory (re-scan after a restart); the queue
  persists in SQLite. Each series (and each queue row) links to its Sonarr page
  so you can check the releases yourself; set **Sonarr link URL** in Settings to
  the address your browser uses (for example `http://192.168.0.2:8989`) when the
  Sonarr service URL is a Docker hostname such as `http://sonarr:8989`.
- **Queue search** (never destructive) — selected files are queued and the
  scheduled worker sends bounded Sonarr `EpisodeSearch` commands
  (`searches_per_run` every `interval_minutes`, default 10 per 60 minutes, off by
  default). Sonarr replaces a file only when it imports a release that scores
  higher, so the old file stays until a better one exists. Before each search the
  file, its series and (with monitored-only) its episodes are re-read from Sonarr;
  a row whose file was replaced, removed or is now compliant, whose series left the
  configured profiles or was unmonitored, or whose episodes were all unmonitored
  drops out of the queue instead of spending an indexer search. A searched file is
  not re-queued until `retry_after_hours` (default 168) has passed; a search Sonarr
  rejected (failed) can be queued again immediately. **Run a batch now**
  processes one batch on demand; **Scan and queue automatically** makes each
  worker run rescan and queue every file a search can fix.
- **Delete & search** (explicit, at most 25 files) — for files whose score already
  meets the profile cutoff, Sonarr never upgrades them on its own. After a
  confirmation, each file is re-read from Sonarr (still present, same path, still
  non-compliant, series still in scope), deleted **through Sonarr's API** and its
  episodes searched immediately. Sonarr deletes permanently unless its Recycle Bin
  is configured, and an episode stays missing if no compliant release exists.
- **Findarr overlap** — Findarr's upgrade mode also searches files below their
  profile's custom-format cutoff score, which includes many non-compliant anime
  files, so both may search the same episode (each with its own retry delay).
  Languagarr is still needed for files whose score already meets the cutoff,
  which no Arr search will replace; Findarr's *missing* mode searches episodes
  whose file Languagarr deleted.
- **Prevention** — Languagarr fixes what is already downloaded; reject new
  non-compliant releases with Sonarr custom formats (for example via Recyclarr),
  scoring non-English "DUAL" groups and foreign-dub markers below the profile's
  minimum score.
- **Quality ranking** — Sonarr compares quality before custom-format score, so a
  Japanese `Bluray-1080p` file is never replaced by an English `WEBDL-1080p`
  release, whatever its score ("Existing file on disk is of equal or higher
  preference"). Put the 1080p qualities (Bluray, WEB-DL, WEBRip, HDTV) in one
  quality group on the anime profile so the score decides; Sonarr's interactive
  search shows each release's rejection reason.

### Remindarr page

The dashboard **Remindarr** page (left menu) lists the downloaded episodes you
have not watched in Plex yet, from Sonarr series carrying the tags you choose.
Configure **Sonarr** (4+) and **Plex** in **Settings** first. Remindarr only
reads from Sonarr and Plex; it never changes either.

- **Tags** — check one or more Sonarr tags in **Remindarr → Settings**. The
  checklist is read live from Sonarr (at most 50). A series is tracked when it
  carries **any** checked tag. A newly checked tag Sonarr does not know is
  rejected (`422`); a saved tag Sonarr has since deleted stays listed as *not in
  Sonarr* so it can be unchecked, and simply matches no series.
- **Series under a tag** — the chevron beside a tag expands it to list the
  Sonarr series carrying that tag, in alphabetical order, 20 per page, with
  **Previous** and **Next** once there are more than 20, and an "N of M series
  selected" count across all pages. Unticking a series under a checked tag
  turns the tag into a *partial* selection (shown as a dash): only the ticked
  series are tracked, and series given that tag later are not added. Ticking
  the tag itself again tracks all of its series. A picked series that has since
  lost the tag stays listed as *(no longer tagged)* so it can be unticked; it
  is not tracked unless it carries the tag again. At most 50 tags (full and partial) and 500
  picked series can be selected.
- **Telegram notifications** — **Send Telegram notifications** (off by default)
  posts the episodes each refresh newly finds unwatched to the chat set in
  **Settings → Telegram**; only that bot posts. Switching it on, and every
  series that becomes tracked later, is a silent baseline: episodes already
  unwatched then are never announced, only ones found afterwards. One message
  per refresh lists the new episodes grouped by series (🔔 header, 🎬 series,
  ▶️ `S01E03 — title`, 📊 total unwatched). A message that fits Telegram's
  4096-character limit is sent whole; a longer one lists as many episodes as
  fit and ends with "…and N more episodes". A failed send leaves
  the episodes pending for the next refresh and never fails the refresh; an
  episode watched before it could be sent is dropped. Activity entries record
  each send, the first failure of a streak, and the recovery. If Telegram
  accepts a message but the reply is lost, the episodes are sent again on the
  next refresh. The setting shows "Telegram is not set up yet." while the bot
  token or chat id is missing.
- **Monitored only** (on by default) — unmonitored series and unmonitored
  episodes are skipped. Only episodes with a file in Sonarr count.
- **Matching** — each series is matched to every Plex TV show whose GUIDs carry
  its `tvdb://` id (Plex's modern agents), and each episode by season and episode
  number. An episode counts as watched when **any** matched Plex item has
  watched it, so a copy in a 4K library counts. A downloaded episode Plex does
  not list yet (not scanned, or numbered differently) is counted as *not in Plex
  yet* and never shown as unwatched.
- **Not found in Plex** — series without a TVDB id in Sonarr, or with no Plex
  show carrying that id, are listed separately with the reason. Shows on Plex's
  legacy TheTVDB agent (`com.plexapp.agents.thetvdb`) and anime on agents such as
  HAMA expose no `tvdb://` GUID and always land here. Absolute-numbered anime
  may also be numbered differently in Plex and Sonarr.
- **Whose watch state** — Plex reports watch state for the account that owns the
  X-Plex-Token, so an admin token does not reflect other household accounts.
- **Refresh** — a scheduled refresh runs every **Refresh interval** (15 minutes
  to 1 day, default 1 hour) and stores its results in SQLite; **Refresh now** runs
  one on demand. Scheduled and manual refreshes never overlap (`409` while one
  runs). A refresh reads every Plex TV show's GUIDs and the episodes of the
  matched tracked shows only, at most four requests at a time.
- **New today** — an episode whose Sonarr file was added on today's date in the
  container's local zone (`TZ`) is highlighted. This is worked out when the page
  loads, so the highlight clears after midnight without a refresh.
- **Stale results** — when a refresh fails (Sonarr or Plex unreachable, a
  rejected token, Sonarr older than 4, or Plex not connected), the previous
  results and badge are kept and an amber banner names the error and the time of
  the results shown. One activity entry is written when refreshing starts
  failing and one when it recovers; repeated failures are not logged again.
- **Disabled** (the default) — nothing is fetched: the scheduled refresh does
  nothing, **Refresh now** is unavailable, and the menu badge is hidden.
- **Badge** — the **Remindarr** menu entry shows the total unwatched count (a
  small count over the bell when the sidebar is collapsed). It reads the stored
  results once a minute, never Sonarr or Plex, and is hidden at zero, while
  disabled, or when the status request fails.

### Watchedarr page

**Watchedarr** shows downloaded Radarr movies watched by the owner of the
configured Plex token. The sidebar count and the Grid and Table views share a
queue. Use **Refresh** after watching a film or changing a library. The app also
checks every 15 minutes.

In **Settings**, connect Radarr and Plex. The two New root folders must also
be Plex movie library locations with identical paths. Watchedarr requires an
exact file path, a matching TMDB ID, and at least one Plex play. A missing or
ambiguous TMDB ID keeps the file out of the queue.

- **Archive** proposes the sibling `archive` folder. **Collection** replaces it
  when a different downloaded film with the same Radarr TMDB collection ID
  already lives in the sibling `collections` folder. The page names the match.
- **Move to** lists accessible Radarr roots and excludes the source. For a
  mixed selection, the smart shortcuts keep movies and animations separate.
  Choosing an explicit folder sends every selected film there. Review the
  paths before confirming. **Keep in New** cancels without hiding the film.
- **History** tracks each confirmed move. Radarr moves the files. Watchedarr
  checks the new Radarr file path, requests Plex scans of both locations and
  checks the destination for watched status. It never marks a film watched.
  Check Radarr or Plex directly if verification times out after 30 minutes.
  A move into the other New folder can appear in the queue again.

The app rechecks the selection and roots before sending any batch. A move
that Radarr accepts can still fail later. Review History before retrying an
interrupted request. Keep dashboard access restricted to trusted users who
may view the token owner's watch history and move library files.

### Trending page

The dashboard **Trending** page (left menu, directly below the Dashboard)
surfaces trending and popular **movies and TV shows** so you can add them to a
Trakt list without leaving the app. It is organised as **per-source tabs**:

- **Trakt / TMDB / Seer** — each tab shows that provider's own official
  trending/popular feed. A **Movies | Shows** toggle and a **Trending | Popular**
  toggle apply per tab. A **Hide available** switch filters out titles you already
  have — anything in Radarr/Sonarr (the green ones) or reported *Available* in Seer.
- **All | Animation** — the Trakt, TMDB and Seer tabs also have a **Genre**
  toggle, straight after Trending | Popular. **Animation** switches that tab's
  feed to animated movies or shows with **Japanese anime left out** (the Anime
  tab covers anime): TMDB and Seer drop titles whose original language is
  Japanese, and Trakt drops titles tagged `anime`. TMDB and Seer have no
  genre-filterable trending feed, so their Animation **Trending** list is the
  animation catalogue sorted by popularity (and **Popular** is sorted by vote
  count) — it differs from the All trending list. The toggle also filters
  search results to animation, so it stays usable while a query is set. It is
  **not remembered**: every visit starts on **All**. The Animation feeds are
  kept warm by the scheduled refresh like every other feed.
- **Search** — each tab also has a **search box**: type at least two characters
  and the grid swaps from the feed to live title-search results from that same
  source (Anime searches whichever sub-source is selected), with the usual
  rating/library overlays and add-to-list action. Clearing the box restores the
  feed. While a query is set the Trending | Popular toggle is greyed out (search
  has no such split).
- **Posters per row** — an adjustable density slider (5–11 posters per row on
  large screens) lets you trade caption legibility against how many titles fit on
  screen. The chosen density is persisted in browser `localStorage` and is shared
  across every Trending source tab, but it does not affect other pages.
- **Anime** — a dedicated tab with its own source toggle: **AniList** (the
  community's trending/popular feeds — no API key needed), plus anime-filtered
  **Trakt** and **TMDB** variants reusing those existing connections. AniList
  titles are matched to TMDB/TVDB/IMDb ids through a locally cached copy of
  Fribb's `anime-lists` mapping (refresh cadence configurable in Settings →
  General, under the `data/` volume; checked at start-up and hourly, with the
  download happening on the first check after the cadence elapses), so library
  rings and the add-to-list flow work as on every other tab. Ambiguous franchise mappings (one entry listing
  several films) are never guessed at — the app falls back to TMDB-based
  resolution for the rating and the Trakt add instead. A title too new to be
  mapped still renders with its AniList cover art, with adding disabled until
  the mapping catches up.
- **Open on the source** — each poster's **top-right** corner has a link to the
  title's dedicated page on its source: the Trakt page (by slug), the TMDB page,
  or — for Seer items — your configured Overseerr/Seer instance's media page.
- **IMDb rating overlay** — each card shows the title's **IMDb star and rating**
  in the poster's top-left corner, carried on the feed payload itself (IMDb has
  no official trending API, so it is an enrichment overlay, not a source).
  Ratings are persisted in the database and filled by a **budgeted background
  backfill** against **OMDb** — at most the configured per-key budget (default
  800, editable in **Settings → OMDb**) per configured API key per UTC day
  (lookups rotate to the next key when one hits its limit, see
  `OMDB_API_KEY_2`..`_4`), so the free-tier quota is never exhausted. The
  backfill runs at start-up and then hourly, so it resumes where it left off:
  whatever does not fit in today's budget is fetched on the following days,
  and a failed lookup is retried rather than remembered — only a definitive
  OMDb answer (including a genuine "no rating") is stored. Stored ratings are re-fetched
  on a configurable window (**Settings → General**: 5/7/10 days, default 7). A
  card simply omits the rating until the backfill has covered the title (or
  when none is available).
- **Library status (Seer tab)** — cards also show the item's Seer library status
  (Requested / Processing / Partial / Available) read from `mediaInfo`, so you can
  see what is already in your library. Items already mirrored in a tracked list
  show a **Tracked** badge on any tab.
- **Already in Sonarr/Radarr** — titles already present in **Radarr** (movies) or
  **Sonarr** (shows) are marked with a **thick green ring** and an **In library**
  badge on every tab. Movies match by TMDB id; shows match by TVDB id (or by TMDB
  id when Sonarr exposes one), so a show discovered on the TMDB/Seer tabs is matched
  when an id is resolvable. The Radarr/Sonarr libraries are listed at most once a
  minute (cached) and degrade silently when an Arr is unconfigured or unreachable.
- **Add to a Trakt list** — the **Add +** button in each poster's **bottom-right**
  corner adds the item to one of your **owned** synced lists and then triggers the
  **List-Syncarr** sync, which is what creates the Seer request through the normal
  pipeline (no separate request is made). Adding only targets lists your connected
  account owns (the watchlist and curated/official lists are excluded); if you have
  no owned list yet, add one in **Settings → List-Syncarr** first.

Connections are not configured on this page; configure **Trakt**, **TMDB**,
**Seer** and (for the rating overlay) **OMDb** in **Settings** first. A tab whose
source is unconfigured or unreachable simply shows an empty state rather than
breaking the page.

### Upgrading from the previous release

This release renames the connection service to **Seer** (environment variables
`SEER_URL`/`SEER_API_KEY`, database column `seer_request_id`). Upgrades are
handled automatically on startup: the database schema is migrated in place — the
`seer_request_id` column is added to an existing `items` table and any value
stored under the old `jellyseerr_request_id` column is carried forward — and the
settings file self-migrates. **No manual data wipe is required.**

Because the service itself was renamed, the Seer **URL and API key are not
carried over** from the old Jellyseerr entry; after upgrading, confirm or enter
them in **Settings → Seer** (or set `SEER_URL`/`SEER_API_KEY`). Fresh installs
are unaffected.

## Local development

Backend (run from the repository root so `.env`, `data/` and `frontend/dist`
resolve as they do in Docker):

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -e "./backend[dev]" -c backend/requirements.lock
uvicorn main:app --app-dir backend --reload --port 3223
```

Frontend (Vite dev server proxies `/api` and `/webhook` to port 3223; needs
Node 24.15 or newer within the 24 line, or Node 26 or newer — Node 25 is not
supported — and the Docker image builds the same lockfile with Node 26):

```bash
cd frontend
npm install
npm run dev
```

For a production-style single-origin run, build the frontend first
(`cd frontend && npm run build`), then start the backend **from the repository
root** (as in the Backend block above) so it resolves the bundle:

```bash
uvicorn main:app --app-dir backend --port 3223
```

The FastAPI app then serves `frontend/dist` at `/`.

Dependency maintenance is assessed with Python **3.14.11**, Node **26.15.1**
and its bundled npm **11.21.3**. Node **24.24.0** / npm **11.21.3** is also a
compatible local check environment. Python stays on the 3.14 line; 3.15 is a
separate interpreter migration. npm stays at the bundled 11.21.3; npm 12 is a
separate package-manager migration because it blocks dependency lifecycle
scripts unless they are explicitly allowed. TypeScript stays at **6.0.3**
because `typescript-eslint@8.76.0` requires TypeScript `>=4.8.4 <6.1.0`.
Dependabot therefore ignores TypeScript major and minor updates. APScheduler
stays at **4.0.0a6**; see Notes & limitations below. Prettier is pinned exactly
at **3.10.3**. jsdom's XML parser chain (`saxes` and `xmlchars`) comes from
archived upstream repositories; it is development-only (tests) and is tracked
for replacement through jsdom rather than overridden here.

Install the lock generator in the virtual environment and regenerate the universal
Python lock from the repository root with the assessed versions:

```bash
.venv/bin/python -m pip install pip==26.3.1 uv==0.14.0
.venv/bin/uv pip compile --refresh backend/pyproject.toml --all-extras --universal --prerelease explicit \
  --upgrade-package 'fastapi==0.168.3' \
  --upgrade-package 'starlette==1.11.2' \
  --upgrade-package 'uvicorn==0.58.0' \
  --upgrade-package 'prometheus-client==0.27.0' \
  --upgrade-package 'opentelemetry-api==1.46.2' \
  --upgrade-package 'pyyaml==6.0.5' \
  --upgrade-package 'ruff==0.17.8' \
  --upgrade-package 'mypy==2.5.0' \
  -o backend/requirements.lock
```

The output preserves other existing pins, including AnyIO 4.16.0; Starlette
1.11.2 stays a transitive FastAPI dependency. Without `--upgrade-package`
arguments the same command reproduces the committed lock byte for byte. Review
all lock changes and install the backend with its lock constraint after
regeneration. The isolated build backend is pinned separately in
`backend/pyproject.toml`. Dependabot's pip updates edit `backend/pyproject.toml`
only; they do not regenerate this universal lock, so a manifest-only pull request
still needs the command above and a review of the lock diff.

## Code quality

Formatting, linting, and static typing are automated and enforced in CI:

| Area | Tool | Responsibility |
| --- | --- | --- |
| Backend | [Ruff](https://docs.astral.sh/ruff/) | Linting **and** formatting **and** import sorting — one tool in place of Black + isort + Flake8. |
| Backend | [mypy](https://mypy-lang.org/) | Static type checking of `core/` and `modules/`. |
| Frontend | [ESLint](https://eslint.org/) | Linting (TypeScript + React-hooks rules). |
| Frontend | [Prettier](https://prettier.io/) | Formatting. `eslint-config-prettier` switches off the ESLint rules Prettier owns so the two never conflict. |

Configuration lives in `backend/pyproject.toml` (`[tool.ruff]`, `[tool.mypy]`),
`frontend/.prettierrc.json`, `frontend/.prettierignore`, and
`frontend/eslint.config.js`.

Run the checks the way CI does:

```bash
# Backend — from backend/, with the dev extras installed
ruff check .            # lint (add --fix to auto-fix)
ruff format --check .   # verify formatting (drop --check to write)
mypy                    # type check

# Frontend — from frontend/
npm run lint
npm run format:check    # verify formatting (npm run format to write)
npm run test:types
```

`bash scripts/check.sh` runs all of the above plus the test suites and build.

**Pre-commit hooks** (optional but recommended) run Ruff and Prettier before each
commit — see `.pre-commit-config.yaml`:

```bash
pip install pre-commit==4.7.0
pre-commit install
```

The whole tree was reformatted once when this toolchain was adopted. Record those
formatting-only commit SHAs in `.git-blame-ignore-revs`, then have `git blame`
skip them:

```bash
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

## Tests

Run the full local verification path from the repository root:

```bash
bash scripts/check.sh
```

This creates or reuses `.venv`, installs the backend with development extras,
runs the backend lint (Ruff), format check (Ruff) and type check (mypy) followed
by the coverage-gated test suite, regenerates the OpenAPI schema and frontend
types, checks that generated contract files are committed, then runs frontend
linting, the Prettier format check, type checking, tests, and the production
build.

The Python backend has **100% test coverage**, enforced in
`backend/pyproject.toml`:

```bash
pip install -e "./backend[dev]" -c backend/requirements.lock
cd backend && pytest   # runs with --cov-fail-under=100
```

Run the backend suite with the project virtual environment (Python 3.14+, as
created under Local development): the backend uses PEP 758 unparenthesised
`except` clauses (`except TypeError, ValueError:`), which older interpreters
reject at collection time with `SyntaxError: multiple exception types must be
parenthesized`.

Coverage spans Trakt list parsing, the TMDB/TVDB reverse mapping, and the Trakt
removal paths — sync availability-driven, manual, and reconcile — with mocked HTTP
clients.

The React frontend also has **100% test coverage** (Vitest + React Testing
Library on jsdom), enforced via a `thresholds: { 100: true }` gate in
`frontend/vite.config.ts`:

```bash
cd frontend
npm install
npm run test       # vitest run
npm run test:cov   # the same run with the 100% coverage gate
```

Coverage spans the typed API client, the TanStack Query hooks, the theme
provider, the layout and topbar, the feature pages (Dashboard, the List-Syncarr
tabs — Lists and Items — and Settings), the Dashboard's components (integrations,
headline figures, source cards, disk space, trend charts and the activity feed),
the route table, and the vendored UI primitives, including the Recharts-based
`chart` primitive (tests render charts through a fixed-size `ResponsiveContainer`
from `src/shared/test/recharts.tsx`). The single carve-out is `src/main.tsx` (the DOM bootstrap),
excluded from the coverage denominator as the direct analogue of the backend's
excluded `if __name__ == "__main__"` block.

Build the frontend to type-check it:

```bash
cd frontend && npm run build
```

The frontend API types are generated from FastAPI's OpenAPI schema. Regenerate
them after changing API request or response models:

```bash
.venv/bin/python scripts/export_openapi.py
cd frontend && npm run api:types
```

GitHub Actions runs the same backend and frontend gates before the Docker publish
job. Docker Hub login and image push are skipped on pull requests and run only
after both check jobs have passed.

## Endpoints

- `GET /health` – liveness probe.
- `GET /status` – item counts by status.
- `GET /api/status` – dashboard status (trakt_connected, counts).
- `GET /api/items[?status=&list=]` – tracked items, filterable by status and/or list.
- `GET /api/lists` – synced lists with item counts and last/next sync times.
- `GET /api/posters/{media_type}/{tmdb_id}[?imdb=]` – cached poster thumbnail
  (`media_type` is `movie` or `show`); resolved from TMDB, falling back to OMDb,
  and stored under `POSTER_CACHE_PATH` so each is fetched only once. The list and
  Trending pages share this one cache; a scheduled job evicts posters not served
  within `POSTER_CACHE_TTL_DAYS` and caps the cache at `POSTER_CACHE_MAX_MB`.
- `GET /api/activity` – recent meaningful app activity and sync outcomes from the last 15 days (a concise, human-friendly feed, not every read-only API call).
- `GET /api/dashboard/summary` – cached live dashboard statistics: headline
  figures (`kpis`), one entry per module or app (`sources`, each with a `state` of
  `ok`, `offline`, `not_configured` or `disabled`, labelled metrics, and
  `stale_since` when an offline source falls back to its last snapshot) and
  Sonarr/Radarr disk space (`disks`). Never fails because one upstream is down;
  `503` only when the dashboard service is not ready.
- `GET /api/dashboard/history?days=7|30|90` – daily-snapshot trends (default 30
  days): one series per snapshot metric with its `kind` (`gauge` as stored,
  `counter` as per-day increases). Any other `days` value returns `422`.
- `POST /api/sync` – trigger an immediate sync and wait for it to complete; returns `409` if a sync is already running.
- `GET /api/settings/trakt` – Trakt settings; the client id and URL/hint are
  returned in clear, the client secret is reduced to `client_secret_set`, and
  tracked lists are included.
- `PUT /api/settings/trakt` – update Trakt client id/secret/user.
- `POST /api/trakt/auth/start` – begin device authorisation; returns the code/URL.
- `GET /api/trakt/auth/status` – poll device-auth progress.
- `POST /api/trakt/test` – verify the saved Trakt token.
- `GET /api/trakt/lists` – discover the account's lists with selection state.
- `POST /api/trakt/lists` – add a list by `{ "url": … }` or `{ owner_user, slug }`.
- `DELETE /api/trakt/lists/{owner_user}/{slug}` – stop syncing a list.
- `GET /api/settings/services` – masked connection state for every service
  (seer, sonarr, radarr, tmdb, omdb, sabnzbd, qbittorrent, plex, telegram); each
  emits only its own fields, with secrets reduced to `<field>_set` booleans
  (Telegram: `{ api_key_set, chat_id }`).
- `PUT /api/settings/services/{name}` – update a service's fields
  `{ url?, api_key?, chat_id? }` (only the fields it declares apply, and the
  others are ignored; Plex's X-Plex-Token and Telegram's bot token go in
  `api_key`). A Telegram `chat_id` that is neither numeric nor an `@username`
  returns `422`.
- `POST /api/services/{name}/test` – test a service connection. For Telegram
  this sends a real test message to the saved chat.
- `GET /api/settings/database` – storage overview: DB size, poster cache size,
  and row counts for `items`, `activity`, and `list_state`.
- `POST /api/settings/database/clear-activity` – empty the activity log and
  return refreshed stats.
- `POST /api/settings/database/clear-items` – delete every tracked item and list
  sync state, preserving tracked-list configuration; returns refreshed stats.
- `POST /api/settings/database/clear-posters` – delete every cached poster
  thumbnail (list and Trending share one cache); returns refreshed stats. Stale
  posters are also evicted automatically by the scheduled churn job.
- `GET /api/bandwidth/status` – live Bandwidth-Controllarr state: enabled flag,
  control status, last-check timestamp, configured interval, the SABnzbd
  limiter settings (`sab_limit_enabled`, `sab_limit_mbps`), and current
  qBittorrent/SABnzbd stats (SABnzbd's stats include `speed_limit_mbps`, the
  limit it currently reports). `download_history` holds the 10 most recent
  completions; `queue` holds one group per downloader as
  `{ items, total }`, where `items` is capped at 100 rows and `total` is the
  uncapped queue depth (so the dashboard can page through `items` while still
  reporting the true count).
- `PUT /api/bandwidth/settings` – update
  `{ enabled?, check_interval_seconds?, sab_limit_enabled?, sab_limit_mbps? }`;
  persists the change, reschedules the control loop on interval change, applies
  or clears the SABnzbd speed limit on limiter change, and returns the updated
  state. `sab_limit_mbps` accepts decimals within 0.1–1024 MB/s.
- `GET /api/cleanarr/settings` / `PUT /api/cleanarr/settings` – Cleanarr settings
  `{ enabled, dry_run, interval_minutes, max_strikes, max_removals_per_run, queue,
  malware, orphans, paths, apps, ignore }`; nested sections merge field by field.
  Out-of-range values, an invalid extension, a relative path or a quarantine
  folder outside the completed folder return `422`, and a changed interval
  reschedules the job. `PUT` returns the status.
- `GET /api/cleanarr/status` – settings, running flag, last run, per-app
  connections, health warnings and strike counts.
- `GET /api/cleanarr/queue` – one row per stuck usenet download joined with its
  strikes (`reason`, `strikes`, `would_remove`, `ignored`, `excluded`), plus
  per-app `errors` and `held` maps (`held` explains why the queue read freezes
  downloads). Reads Sonarr, Radarr and SABnzbd live.
- `GET /api/cleanarr/history` – removals, file actions and dry-run reports,
  newest first (kept for 30 days).
- `POST /api/cleanarr/run` – run once now. `409` while a run is in progress;
  `{ status: "skipped" }` while Cleanarr is disabled.
- `POST /api/cleanarr/strikes/clear` – delete every strike; `409` during a run.
- `POST /api/cleanarr/ignore` – add `{ download_id }` (1–200 printable
  characters) to the ignore list and drop its strikes. `409` while a run is in
  progress; `422` when the ignore list is full (500 download IDs).
- `GET /api/deletarr/settings` – current Deletarr movies/TV library roots and the
  `use_arr_source` flag.
- `PUT /api/deletarr/settings` – update `{ movies_path?, tv_path?, use_arr_source? }`,
  persist them, and refresh the live Deletarr state.
- `GET /api/deletarr/status` – Deletarr settings plus per-library scan status,
  last scan timestamp, last error, scan mode (`arr`/`heuristic`), Arr availability,
  result count, and stats.
- `GET /api/deletarr/results?type=movies|tv` – current scan results for one
  Deletarr library, including the scan mode used.
- `POST /api/deletarr/scan` – run a read-only scan for `{ type }`; uses Radarr/Sonarr
  as the source of truth when connected, otherwise the heuristic scan. Returns `409`
  if another Deletarr operation is already running.
- `POST /api/deletarr/delete` – delete `{ type, paths }` after validating each
  path is a current scan result, resolves under that library root, and (for
  Arr-backed scans) is not a file the library manager now tracks.
- `GET /api/languagarr/settings` / `PUT /api/languagarr/settings` – Languagarr
  settings `{ enabled, interval_minutes, searches_per_run, retry_after_hours,
  auto_queue, monitored_only, quality_profile_names, target_audio_languages,
  sonarr_link_url }`;
  out-of-range values or a non-`http(s)` link URL return `422`, and a changed
  interval reschedules the worker.
- `GET /api/languagarr/languages` – the selectable target audio languages
  `[{ code, name }]`; an unknown code in a settings update returns `422`.
- `GET /api/languagarr/profiles` – Sonarr's quality profiles `[{ id, name }]`,
  sorted by name, for the Settings scope checklist; `502` when Sonarr is
  unreachable.
- `GET /api/languagarr/status` – settings, running flag, latest scan summary and
  queue counts.
- `GET /api/languagarr/results` – latest scan results (non-compliant and unknown
  files) joined with live queue status.
- `POST /api/languagarr/scan` – audit every in-scope Sonarr series. `409` while
  Languagarr is busy, `400` for an unknown profile name, `502` when Sonarr is
  unreachable or not Sonarr 4+.
- `POST /api/languagarr/enqueue` – queue `{ episode_file_ids }` (1–500 current
  scan results) for replacement searches.
- `POST /api/languagarr/delete` – `{ episode_file_ids, confirm: true }` (1–25):
  re-validate each file against Sonarr, delete it through Sonarr, then search its
  episodes.
- `GET /api/languagarr/queue`, `DELETE /api/languagarr/queue/pending`,
  `POST /api/languagarr/run` – inspect the queue, drop pending rows, or send one
  batch of searches now (`{ status, searched, failed, resolved }`, where
  `resolved` counts rows dropped because the file no longer needed a search).
- `GET /api/watchedarr` returns the queue, accessible roots and move history.
- `POST /api/watchedarr/refresh` refreshes the queue immediately.
- `POST /api/watchedarr/move` submits explicitly confirmed moves to Radarr.
- `GET /api/remindarr/settings` / `PUT /api/remindarr/settings` – Remindarr
  settings `{ enabled, interval_minutes, tag_ids, series_picks, monitored_only,
  notify_telegram }`, where `series_picks` is `[{ tag_id, series_ids }]` (the
  partly selected tags). The `PUT` returns the status. It returns `422` for
  out-of-range values (interval 15–1440, positive ids only), a pick tag listed
  twice or also in `tag_ids`, more than 50 distinct tags across `tag_ids` and
  `series_picks`, more than 500 picked series, or a newly added tag id or
  tag/series pair Sonarr does not know; `502` when Sonarr cannot be read to
  check them. The tag rules apply to the selection the update would save: a
  field left out keeps its saved value, so sending only `series_picks` with a
  tag that is saved in `tag_ids` (or the reverse) also returns `422` and changes
  nothing. A changed interval reschedules the refresh, and switching
  `notify_telegram` on starts a fresh silent baseline (a failed reset leaves it
  off, so the request can be retried).
- `GET /api/remindarr/tags` – Sonarr's tags `[{ id, label }]`, sorted by label,
  for the Settings checklist; `502` when Sonarr is unreachable.
- `GET /api/remindarr/series` – Sonarr's series `[{ id, title, tag_ids }]` for
  the expandable tag panels, sorted by title; `502` when Sonarr is unreachable.
- `GET /api/remindarr/status` – settings, running flag, `plex_configured`,
  `telegram_configured` (bot token and chat id both set), the
  last success / attempt / error, `stale`, the selected tag ids Sonarr no longer
  reported (`missing_tag_ids`) and the stored counts (`unwatched`,
  `series_with_unwatched`, `tracked_series`, `unmatched_series`). Reads SQLite
  only.
- `GET /api/remindarr/results` – the stored results: series with unwatched
  episodes (newest first, each episode with `new_today` computed per request)
  and the series not found in Plex with their reason.
- `POST /api/remindarr/run` – refresh now and return the counts;
  `{ status: "disabled" }` without any upstream call while disabled, `409` while
  a refresh runs, `502` when Sonarr or Plex fails (the stored results are kept).
- `GET /metrics` – Prometheus-compatible text exposition. Existing
  Bandwidth-Controllarr gauges are preserved (`bw_qbit_*`, `bw_sab_*`,
  `bw_check_status`), and application-wide `aio_arr_*` metrics cover sync runs,
  integration health, scheduled jobs, Findarr activity, Deletarr scans /
  deletions, Languagarr scans, non-compliant file counts, searches and
  deletions, Cleanarr runs, strikes, removals (`live`/`dry_run`), file
  actions and health warnings (`aio_arr_cleanarr_*`), and Remindarr refreshes
  by outcome (`aio_arr_remindarr_runs_total{status="success"|"error"|"skipped"}`)
  with the stored unwatched-episode and unmatched-series counts
  (`aio_arr_remindarr_unwatched_episodes`, `aio_arr_remindarr_unmatched_series`),
  plus Telegram notifications by outcome
  (`aio_arr_remindarr_notifications_total{status="sent"|"error"}`).
  The integration-health series include `plex` and `telegram`.
- `GET /api/trending?source=&media=&category=[&window=]` – normalised trending or
  popular items for the Trending page. `source` is
  `trakt|tmdb|seer|trakt-anime|tmdb-anime|anilist|trakt-animation|tmdb-animation|seer-animation`
  (the `*-animation` sources are the Animation genre view, anime excluded),
  `media` is `movie|show`, `category` is `trending|popular`, and `window`
  (`day|week`, TMDB only) defaults to `week` — the endpoint still accepts it,
  but the UI no longer exposes a time-window control. A failing/unconfigured
  source degrades to `[]`.
- `GET /api/trending/search?source=&media=&query=` – live title search on one
  discovery source (the same `source` values as `GET /api/trending`; the
  `*-animation` sources keep only animated, non-anime titles), returning the
  same normalised item shape (overlays included) as `GET /api/trending`.
  `query` needs at least two characters; results are never persisted in the
  scheduled snapshot, and a failing source degrades to `[]`.
- `GET /api/trending/rating?imdb=` *or* `?media=&tmdb=` – compat single-item
  lookup of `{ imdb_rating, imdb_votes }`, served from the persistent rating
  store the scheduled backfill fills (no live OMDb/TMDB call). The dashboard now
  reads `imdb_rating` straight off `GET /api/trending`; this route remains for
  pre-deploy cached bundles.
- `POST /api/trending/add` – add `{ media_type, owner_user, slug, tmdb?, imdb?,
  trakt?, tvdb?, title? }` to an owned Trakt list and trigger a sync; returns
  `{ status: "added" | "added_pending_sync" }`.

## Adding a module

1. Create `backend/modules/<name>/__init__.py` exposing
   `setup(scheduler, app, ctx)` (sync or async).
2. Use `ctx` for the shared clients, database and config; register scheduled
   jobs via `scheduler.add_interval` / `scheduler.add_cron`, and webhook
   handlers via `ctx.webhooks.register(subpath, handler)`.
3. Call `ctx.db.add_activity(action, detail)` for meaningful user-visible state
   changes and failures, using concise human-friendly text. Avoid secrets, raw
   credential values, full API response dumps, and low-signal polling noise.
4. Drop the folder in `backend/modules/` — `backend/core/registry.py` auto-loads
   it on start-up.

### Frontend: adding a menu or component

- Add a shadcn component: `cd frontend && npx shadcn@4.24.1 add <component>`.
- Add a menu/route: extend the nav config in
  `frontend/src/shared/layout/nav-config.tsx` and add a route in
  `frontend/src/App.tsx` (feature pages live under `frontend/src/features/<name>/`).

## Notes & limitations

- The dashboard **List-Syncarr → Lists** tab is collapsible: each synced list
  shows its item count, a relative *last synced* time and a *next sync*
  countdown, and expands to a poster grid of its items (title + request/
  availability status). A **Posters per row** slider (5–11 posters per row on
  large screens) adjusts the grid density and the size of every overlay control;
  the choice is persisted in browser `localStorage` independently of the Trending
  page. Posters are resolved from TMDB (falling back to OMDb) and cached on disk
  under `POSTER_CACHE_PATH`, so each is downloaded only once. The *next sync*
  time is derived from the last poll plus `SYNC_INTERVAL_MIN` (an approximation,
  since the pre-release APScheduler wrapper does not expose a next-fire time).
- The dashboard **List-Syncarr → Settings** tab manages sync behaviour: the
  **sync interval** (how often Trakt is polled) and the **remove from Trakt when
  available** toggle (off by default — when off, items leave a Trakt list only via
  the manual delete controls in the **Lists** tab). Both are persisted server-side
  and applied live.
- Single Uvicorn worker by design: the scheduler runs in-process and SQLite
  uses WAL with a process-level lock. Multi-worker deployment is out of scope.
- APScheduler is deliberately held at **4.0.0a6**, an alpha affected by
  [GHSA-9cfw-f3f9-7mm7](https://osv.dev/vulnerability/GHSA-9cfw-f3f9-7mm7)
  (also PYSEC-2026-282). There is no published fixed 4.x release; stable 3.x
  does not support the wrapper's API. The current default `MemoryDataStore`
  and `LocalEventBroker` keep jobs/events in-process without deserialisation.
  A scheduler regression test guards these defaults. Persistent/external
  stores or serializers require a separate security review; this boundary
  does not make the affected package patched. Scheduler integration remains
  isolated behind `backend/core/scheduler.py`.
- **Prometheus metrics:** `/metrics` exposes the legacy `bw_*` Bandwidth-
  Controllarr gauges plus `aio_arr_sync_*`, `aio_arr_service_*`,
  `aio_arr_scheduler_*`, `aio_arr_findarr_*`, and `aio_arr_deletarr_*` families.
  Labels are deliberately bounded to stable values such as service, status, app,
  mode, library, trigger, and job id.
- **Bandwidth-Controllarr** is off by default. When enabled, it polls
  qBittorrent and SABnzbd every `BANDWIDTH_CHECK_INTERVAL_SEC` seconds; if
  qBittorrent has active torrents, SABnzbd is paused, and resumed once the
  torrents go idle. Disabling the switch resumes SABnzbd if it had been paused
  by the loop. The independent SABnzbd download limiter is likewise off by
  default and is UI-owned (no environment variable); its enabled flag and MB/s
  value persist in the settings store and the loop re-asserts the cap on drift.
  All control state is persisted in `SETTINGS_STORE_PATH`; the Prometheus
  metrics at `/metrics` use the same gauge names as the standalone source tool.
