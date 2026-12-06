"""Shared test fixtures and lightweight stubs."""

from __future__ import annotations

import copy
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from core.clients.tmdb import TmdbClient
from core.context import AppContext
from core.db import Database
from core.service_registry import BY_NAME, SERVICES, empty_values, masked_entry
from core.settings_modules import with_ignored_download
from core.settings_normalisers import (
    normalise_cleanarr_settings,
    normalise_languagarr_settings,
    normalise_remindarr_settings,
)
from core.settings_store import TrackedList
from core.status_checker import StatusChecker
from core.webhooks import WebhookRegistry


@pytest.fixture
def db() -> Database:
    """An initialised in-memory database."""
    database = Database(":memory:")
    database.init_db()
    yield database
    database.close()


# A recognisable fake v3 key: tests assert it never reaches a log line.
SYNTHETIC_TMDB_KEY = "synthetic-v3-tmdb-key-0000"


def failing_tmdb_client(status_code: int = 503) -> TmdbClient:
    """Return a real :class:`TmdbClient` whose every request gets ``status_code``.

    It is keyed with :data:`SYNTHETIC_TMDB_KEY` (a v3 key, so it travels as the
    ``api_key`` query parameter) and served by an in-process mock transport, so
    the client's real error path runs without network access.
    """
    transport = httpx.MockTransport(lambda _request: httpx.Response(status_code))
    return TmdbClient(
        api_key=SYNTHETIC_TMDB_KEY,
        http_client=httpx.AsyncClient(transport=transport),
    )


@contextmanager
def capture_logger(
    caplog: pytest.LogCaptureFixture, name: str, level: int = logging.WARNING
) -> Iterator[None]:
    """Capture ``name``'s records into ``caplog`` regardless of propagation.

    :func:`core.logging.configure_logging` stops the ``aio_arr`` tree from
    propagating to the root logger caplog listens on, so the capture handler
    is attached to the named logger directly for the duration of the block.
    """
    logger = logging.getLogger(name)
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(level, logger=name):
            yield
    finally:
        logger.removeHandler(caplog.handler)


class StubTrakt:
    """Minimal stand-in for :class:`TraktClient`."""

    def __init__(self, *, items: list[dict] | None = None, authenticated: bool = True):
        self._items = items or []
        self._authenticated = authenticated
        self.read_list_items = AsyncMock(return_value=self._items)
        self.remove_items = AsyncMock(return_value={"ok": True})
        self.add_items = AsyncMock(return_value={"added": {"movies": 1}})
        self.lookup_ids = AsyncMock(return_value={"trakt": 500, "tmdb": 100})
        self.get_trending = AsyncMock(return_value=[])
        self.get_popular = AsyncMock(return_value=[])
        self.search = AsyncMock(return_value=[])
        self.update_credentials = MagicMock()
        self.request_device_code = AsyncMock(
            return_value={
                "user_code": "ABCD-1234",
                "verification_url": "https://trakt.tv/activate",
                "device_code": "dev",
                "interval": 0,
                "expires_in": 600,
            }
        )
        self.poll_for_token = AsyncMock(return_value=True)
        self.get_user_lists = AsyncMock(return_value=[])
        self.get_list_summary = AsyncMock(
            return_value={
                "name": "My List",
                "slug": "my-list",
                "owner_user": "me",
                "item_count": 3,
            }
        )
        self.test_connection = AsyncMock(
            return_value={"ok": True, "detail": "Connected as me", "username": "me"}
        )
        self.aclose = AsyncMock()

    def is_authenticated(self) -> bool:
        return self._authenticated


def _deep_merge(base: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    """Return ``base`` with the non-``None`` values of ``updates`` merged recursively."""
    merged = copy.deepcopy(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        elif value is not None:
            merged[key] = value
    return merged


class StubSettingsStore:
    """Minimal stand-in for :class:`SettingsStore` for module unit tests."""

    def __init__(
        self,
        *,
        lists: list[TrackedList] | None = None,
        client_id: str = "cid",
        client_secret: str = "secret",
        services: dict[str, dict[str, str]] | None = None,
        status_check_interval_seconds: int = 60,
        sync_interval_minutes: int = 15,
        auto_remove_when_available: bool = True,
        bandwidth_control_enabled: bool = False,
        bandwidth_check_interval_seconds: int = 15,
        bandwidth_sab_limit_enabled: bool = False,
        bandwidth_sab_limit_mbps: float = 5.0,
        trending_sync_interval_minutes: int = 1440,
        anime_ids_refresh_days: int = 3,
        rating_ttl_days: int = 7,
        omdb_daily_budget_per_key: int = 800,
        deletarr_movies_path: str = "/media/movies",
        deletarr_tv_path: str = "/media/tv",
        deletarr_use_arr_source: bool = False,
        languagarr_settings: dict[str, Any] | None = None,
        cleanarr_settings: dict[str, Any] | None = None,
        remindarr_settings: dict[str, Any] | None = None,
    ) -> None:
        # Defaults to True (unlike the real store, which seeds False) so the
        # availability-removal tests exercise the enabled path without having to opt
        # in; the off path is covered explicitly by passing auto_remove_when_available.
        self._auto_remove_when_available = auto_remove_when_available
        self._bandwidth_control_enabled = bandwidth_control_enabled
        self._bandwidth_check_interval_seconds = bandwidth_check_interval_seconds
        self._bandwidth_sab_limit_enabled = bandwidth_sab_limit_enabled
        self._bandwidth_sab_limit_mbps = bandwidth_sab_limit_mbps
        self._trending_sync_interval_minutes = trending_sync_interval_minutes
        self._anime_ids_refresh_days = anime_ids_refresh_days
        self._rating_ttl_days = rating_ttl_days
        self._omdb_daily_budget_per_key = omdb_daily_budget_per_key
        self._deletarr_settings = {
            "movies_path": deletarr_movies_path,
            "tv_path": deletarr_tv_path,
            "use_arr_source": deletarr_use_arr_source,
        }
        self._languagarr_settings = normalise_languagarr_settings(languagarr_settings)
        self._cleanarr_settings = normalise_cleanarr_settings(cleanarr_settings)
        self._remindarr_settings = normalise_remindarr_settings(remindarr_settings)
        self._findarr_settings = {
            "enabled": False,
            "interval_minutes": 30,
            "hourly_cap": 20,
            "queue_limit": -1,
            "command_sleep_seconds": 0,
            "state_reset_hours": 168,
            "apps": {
                "sonarr": {
                    "enabled": True,
                    "missing_limit": 5,
                    "upgrade_limit": 5,
                    "monitored_only": True,
                    "skip_future": True,
                    "missing_mode": "episodes",
                    "upgrade_mode": "episodes",
                },
                "radarr": {
                    "enabled": True,
                    "missing_limit": 5,
                    "upgrade_limit": 5,
                    "monitored_only": True,
                    "skip_future": True,
                },
            },
        }
        self._lists = (
            lists
            if lists is not None
            else [TrackedList(owner_user="me", slug="watchlist", name="watchlist")]
        )
        self._creds = (client_id, client_secret)
        self._status_check_interval_seconds = status_check_interval_seconds
        self._sync_interval_minutes = sync_interval_minutes
        # Start from a complete, descriptor-shaped baseline so every service is
        # present (masked_services iterates them all), then apply the legacy
        # defaults and any explicit override.
        self._services = {desc.name: dict(empty_values(desc)) for desc in SERVICES}
        self._services["seer"] = {"url": "http://js:5055", "api_key": "k"}
        self._services["sonarr"] = {"url": "http://sonarr:8989", "api_key": ""}
        if services is not None:
            self._services.update(services)

    def tracked_lists(self) -> list[TrackedList]:
        return list(self._lists)

    def owner_for(self, slug: str) -> str:
        for item in self._lists:
            if item.slug == slug:
                return item.owner_user
        return "me"

    def trakt_credentials(self) -> tuple[str, str]:
        return self._creds

    def service_fields(self, name: str) -> dict[str, str]:
        return dict(self._services[name])

    def service_connection(self, name: str) -> tuple[str, str]:
        entry = self._services[name]
        return (entry.get("url", ""), entry.get("api_key", ""))

    def update_service_fields(self, name: str, **fields: str | None) -> None:
        entry = self._services[name]
        for field in BY_NAME[name].fields:
            value = fields.get(field)
            if value is not None:
                entry[field] = value

    def update_service_connection(
        self, name: str, *, url: str | None = None, api_key: str | None = None
    ) -> None:
        self.update_service_fields(name, url=url, api_key=api_key)

    def status_check_interval_seconds(self) -> int:
        return self._status_check_interval_seconds

    def update_status_check_interval(self, seconds: int) -> int:
        if seconds not in {30, 45, 60}:
            seconds = 60
        self._status_check_interval_seconds = seconds
        return seconds

    def sync_interval_minutes(self) -> int:
        return self._sync_interval_minutes

    def update_sync_interval(self, minutes: int) -> int:
        if minutes not in {15, 30, 45, 60}:
            minutes = 15
        self._sync_interval_minutes = minutes
        return minutes

    def auto_remove_when_available(self) -> bool:
        return self._auto_remove_when_available

    def update_auto_remove_when_available(self, enabled: bool) -> bool:
        self._auto_remove_when_available = bool(enabled)
        return self._auto_remove_when_available

    def bandwidth_control_enabled(self) -> bool:
        return self._bandwidth_control_enabled

    def update_bandwidth_control_enabled(self, enabled: bool) -> bool:
        self._bandwidth_control_enabled = bool(enabled)
        return self._bandwidth_control_enabled

    def bandwidth_check_interval_seconds(self) -> int:
        return self._bandwidth_check_interval_seconds

    def update_bandwidth_check_interval(self, seconds: int) -> int:
        if seconds not in {10, 15, 30, 60}:
            seconds = 15
        self._bandwidth_check_interval_seconds = seconds
        return seconds

    def bandwidth_sab_limit_enabled(self) -> bool:
        return self._bandwidth_sab_limit_enabled

    def update_bandwidth_sab_limit_enabled(self, enabled: bool) -> bool:
        self._bandwidth_sab_limit_enabled = bool(enabled)
        return self._bandwidth_sab_limit_enabled

    def bandwidth_sab_limit_mbps(self) -> float:
        return self._bandwidth_sab_limit_mbps

    def update_bandwidth_sab_limit_mbps(self, mbps: float) -> float:
        self._bandwidth_sab_limit_mbps = round(max(0.1, min(float(mbps), 1024.0)), 2)
        return self._bandwidth_sab_limit_mbps

    def trending_sync_interval_minutes(self) -> int:
        return self._trending_sync_interval_minutes

    def update_trending_sync_interval(self, minutes: int) -> int:
        if minutes not in {1440, 2880, 4320}:
            minutes = 1440
        self._trending_sync_interval_minutes = minutes
        return minutes

    def anime_ids_refresh_days(self) -> int:
        return self._anime_ids_refresh_days

    def update_anime_ids_refresh_days(self, days: int) -> int:
        if days not in {1, 3, 5}:
            days = 3
        self._anime_ids_refresh_days = days
        return days

    def rating_ttl_days(self) -> int:
        return self._rating_ttl_days

    def update_rating_ttl_days(self, days: int) -> int:
        if days not in {5, 7, 10}:
            days = 7
        self._rating_ttl_days = days
        return days

    def omdb_daily_budget_per_key(self) -> int:
        return self._omdb_daily_budget_per_key

    def update_omdb_daily_budget_per_key(self, budget: int) -> int:
        budget = max(100, min(int(budget), 1000))
        self._omdb_daily_budget_per_key = budget
        return budget

    def findarr_settings(self) -> dict[str, Any]:
        return {
            **self._findarr_settings,
            "apps": {
                name: dict(settings)
                for name, settings in self._findarr_settings["apps"].items()
            },
        }

    def findarr_interval_minutes(self) -> int:
        return int(self._findarr_settings["interval_minutes"])

    def update_findarr_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        for key in (
            "enabled",
            "interval_minutes",
            "hourly_cap",
            "queue_limit",
            "command_sleep_seconds",
            "state_reset_hours",
        ):
            if key in updates and updates[key] is not None:
                self._findarr_settings[key] = updates[key]
        apps = updates.get("apps", {})
        if isinstance(apps, dict):
            for name, values in apps.items():
                if name in self._findarr_settings["apps"] and isinstance(values, dict):
                    self._findarr_settings["apps"][name].update(
                        {
                            key: value
                            for key, value in values.items()
                            if value is not None
                        }
                    )
        return self.findarr_settings()

    def deletarr_settings(self) -> dict[str, Any]:
        return dict(self._deletarr_settings)

    def update_deletarr_settings(
        self,
        *,
        movies_path: str | None = None,
        tv_path: str | None = None,
        use_arr_source: bool | None = None,
    ) -> dict[str, Any]:
        if movies_path is not None:
            self._deletarr_settings["movies_path"] = (
                movies_path.strip() or self._deletarr_settings["movies_path"]
            )
        if tv_path is not None:
            self._deletarr_settings["tv_path"] = (
                tv_path.strip() or self._deletarr_settings["tv_path"]
            )
        if use_arr_source is not None:
            self._deletarr_settings["use_arr_source"] = bool(use_arr_source)
        return self.deletarr_settings()

    def languagarr_settings(self) -> dict[str, Any]:
        return {
            **self._languagarr_settings,
            "quality_profile_names": list(
                self._languagarr_settings["quality_profile_names"]
            ),
            "target_audio_languages": list(
                self._languagarr_settings["target_audio_languages"]
            ),
        }

    def languagarr_interval_minutes(self) -> int:
        return int(self._languagarr_settings["interval_minutes"])

    def update_languagarr_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        merged = {**self._languagarr_settings}
        merged.update(
            {key: value for key, value in updates.items() if value is not None}
        )
        self._languagarr_settings = normalise_languagarr_settings(merged)
        return self.languagarr_settings()

    def cleanarr_settings(self) -> dict[str, Any]:
        return copy.deepcopy(self._cleanarr_settings)

    def cleanarr_interval_minutes(self) -> int:
        return int(self._cleanarr_settings["interval_minutes"])

    def update_cleanarr_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        self._cleanarr_settings = normalise_cleanarr_settings(
            _deep_merge(self._cleanarr_settings, updates)
        )
        return self.cleanarr_settings()

    def cleanarr_add_ignored_download(self, download_id: str) -> dict[str, Any]:
        self._cleanarr_settings = with_ignored_download(
            self._cleanarr_settings, download_id
        )
        return self.cleanarr_settings()

    def remindarr_settings(self) -> dict[str, Any]:
        return copy.deepcopy(self._remindarr_settings)

    def remindarr_interval_minutes(self) -> int:
        return int(self._remindarr_settings["interval_minutes"])

    def update_remindarr_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        merged = {**self._remindarr_settings}
        merged.update(
            {key: value for key, value in updates.items() if value is not None}
        )
        self._remindarr_settings = normalise_remindarr_settings(merged)
        return self.remindarr_settings()

    def masked_services(self) -> dict[str, dict[str, Any]]:
        return {
            desc.name: masked_entry(desc, self._services[desc.name])
            for desc in SERVICES
        }


class StubSeer:
    """Minimal stand-in for :class:`SeerClient`."""

    def __init__(
        self,
        *,
        status: int | None = None,
        request_id: int | None = 99,
        request_ids: list[int] | None = None,
    ):
        self.get_status = AsyncMock(return_value=status)
        self.get_request_ids = AsyncMock(return_value=request_ids or [])
        self.latest_request_declined = AsyncMock(return_value=False)
        self.create_request = AsyncMock(return_value=request_id)
        self.delete_request = AsyncMock(return_value=None)
        self.discover_trending = AsyncMock(return_value=[])
        self.discover_trending_buckets = AsyncMock(
            return_value={"movie": [], "show": []}
        )
        self.discover_popular = AsyncMock(return_value=[])
        self.discover_animation = AsyncMock(return_value=[])
        self.search = AsyncMock(return_value=[])
        self.search_animation = AsyncMock(return_value=[])
        self.update_credentials = MagicMock()
        self.test_connection = AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        )
        self.aclose = AsyncMock()


class StubArr:
    """Minimal stand-in for :class:`ArrClient` (Sonarr/Radarr)."""

    def __init__(self) -> None:
        self.update_credentials = MagicMock()
        self.test_connection = AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        )
        # Trending in-library matching lists the Arr library; default to empty.
        self.library_items = AsyncMock(return_value=[])
        self.aclose = AsyncMock()

    def connection_fields(self) -> dict[str, str]:
        return {"base_url": "http://arr", "api_key": "key"}


class FakeDeletarrArr:
    """Canned-response stand-in for :class:`DeletarrArrClient`.

    Returns fixed movie/series/episode payloads without any HTTP; add an endpoint
    name to ``fail`` to make that call raise :class:`DeletarrArrError`, so manifest
    fallbacks can be exercised.
    """

    def __init__(
        self,
        *,
        movies: list[dict] | None = None,
        series: list[dict] | None = None,
        episode_files: dict[int, list[dict]] | None = None,
        root_folders: list[dict] | None = None,
        fail: tuple[str, ...] = (),
    ) -> None:
        self._movies = movies or []
        self._series = series or []
        self._episode_files = episode_files or {}
        self._root_folders = root_folders or []
        self._fail: set[str] = set(fail)
        self.closed = False

    def _maybe_fail(self, key: str) -> None:
        from modules.deletarr.arr_source import DeletarrArrError

        if key in self._fail:
            raise DeletarrArrError(f"boom:{key}")

    async def movies(self) -> list[dict]:
        self._maybe_fail("movies")
        return list(self._movies)

    async def series(self) -> list[dict]:
        self._maybe_fail("series")
        return list(self._series)

    async def episode_files(self, series_id: int) -> list[dict]:
        self._maybe_fail("episode_files")
        return list(self._episode_files.get(series_id, []))

    async def root_folders(self) -> list[dict]:
        self._maybe_fail("root_folders")
        return list(self._root_folders)

    async def aclose(self) -> None:
        self.closed = True


class StubService:
    """Minimal stand-in for the simple connection-test clients.

    Covers TMDB/OMDb/SABnzbd/qBittorrent/Plex, which share the
    ``update_credentials``/``test_connection``/``aclose`` contract. The
    Bandwidth-Controllarr methods are included so control-loop tests can use
    the generic stub when they do not care about specific client behaviour.
    """

    def __init__(self) -> None:
        self.update_credentials = MagicMock()
        self.test_connection = AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        )
        # TMDB trending/discovery/search + external-id resolution (Trending
        # feature); OMDb rating overlay. Harmless extra attributes on the other
        # simple-service stubs. get_trending/get_popular/search also cover the
        # AniList client's contract.
        self.get_trending = AsyncMock(return_value=[])
        self.get_popular = AsyncMock(return_value=[])
        self.get_anime_trending = AsyncMock(return_value=[])
        self.get_anime_popular = AsyncMock(return_value=[])
        self.get_animation_trending = AsyncMock(return_value=[])
        self.get_animation_popular = AsyncMock(return_value=[])
        self.search = AsyncMock(return_value=[])
        self.search_anime = AsyncMock(return_value=[])
        self.search_animation = AsyncMock(return_value=[])
        self.fetch_external_ids = AsyncMock(return_value=None)
        self.fetch_rating = AsyncMock(
            return_value={"imdb_rating": None, "imdb_votes": None}
        )
        self.key_count = MagicMock(return_value=1)
        self.get_stats = AsyncMock(
            return_value={
                "online": True,
                "speed_mbps": 0,
                "active_downloads": 0,
                "queue_size": 0,
            }
        )
        self.pause = AsyncMock(return_value=True)
        self.resume = AsyncMock(return_value=True)
        self.set_speed_limit = AsyncMock(return_value=True)
        self.aclose = AsyncMock()


class StubTelegram:
    """Stand-in for :class:`core.clients.telegram.TelegramClient`.

    Records every message passed to ``send_message`` in ``sent``; set
    ``fail_with`` to a :class:`TelegramClientError` to make sends fail.
    ``status_probe`` never sends, mirroring the real client.
    """

    def __init__(self, *, configured: bool = True) -> None:
        self.configured = configured
        self.sent: list[str] = []
        self.fail_with: Exception | None = None
        self.update_credentials = MagicMock()
        self.status_probe = AsyncMock(
            return_value={"ok": True, "detail": "Connected to Telegram bot @bot"}
        )
        self.test_connection = AsyncMock(
            return_value={"ok": True, "detail": "Test message sent to chat 42."}
        )
        self.aclose = AsyncMock()

    async def send_message(self, text: str) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(text)


class StubAnimeIds:
    """Pass-through stand-in for :class:`core.anime_ids.AnimeIdMap`.

    ``enrich`` returns the rows untouched, so trending tests exercise the
    dispatch wiring without any mapping file or download.
    """

    def __init__(self) -> None:
        async def _passthrough(rows: list[dict]) -> list[dict]:
            return rows

        self.enrich = AsyncMock(side_effect=_passthrough)
        self.ensure_fresh = AsyncMock()
        self.update_refresh_days = MagicMock()
        self.aclose = AsyncMock()


def make_ctx(
    *,
    db: Database,
    trakt: Any | None = None,
    seer: Any | None = None,
    sonarr: Any | None = None,
    radarr: Any | None = None,
    tmdb: Any | None = None,
    omdb: Any | None = None,
    anilist: Any | None = None,
    anime_ids: Any | None = None,
    sabnzbd: Any | None = None,
    qbittorrent: Any | None = None,
    plex: Any | None = None,
    telegram: Any | None = None,
    settings: Any | None = None,
    settings_store: Any | None = None,
) -> AppContext:
    """Build an :class:`AppContext` wired with stubs for unit tests."""
    scheduler = AsyncMock()
    ctx = AppContext(
        settings=settings or _StubSettings(),
        db=db,
        trakt=trakt or StubTrakt(),
        seer=seer or StubSeer(),
        sonarr=sonarr or StubArr(),
        radarr=radarr or StubArr(),
        tmdb=tmdb or StubService(),
        omdb=omdb or StubService(),
        anilist=anilist or StubService(),
        sabnzbd=sabnzbd or StubService(),
        qbittorrent=qbittorrent or StubService(),
        plex=plex or StubService(),
        telegram=telegram or StubTelegram(),
        scheduler=scheduler,
        webhooks=WebhookRegistry(),
        settings_store=settings_store or StubSettingsStore(),
    )
    ctx.status_checker = StatusChecker(ctx)
    ctx.anime_ids = anime_ids or StubAnimeIds()
    return ctx


class _StubSettings:
    """A tiny settings object exposing only what modules read."""

    SYNC_INTERVAL_MIN = 15


@pytest.fixture
def make_context():
    """Expose :func:`make_ctx` as a fixture."""
    return make_ctx
