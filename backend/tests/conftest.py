"""Shared test fixtures and lightweight stubs."""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, ClassVar
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx
import pytest
from fastapi.dependencies import models as fastapi_models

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


@pytest.fixture(autouse=True)
def _release_routes() -> Iterator[None]:
    """Make FastAPI forget a test's route functions when the test ends.

    FastAPI remembers up to 4,096 route functions per process, and each test
    route holds its context. Without this, every context stays in memory until
    the run ends, and each garbage collection takes longer.
    """
    yield
    for helper in vars(fastapi_models).values():
        clear = getattr(helper, "cache_clear", None)
        if callable(clear):
            clear()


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


class _LazyMocks:
    """Base of the stubs: builds each mock of ``_mocks`` when it is first used.

    A context holds a dozen stubs with about 160 mocks, and a test uses a few
    of them. Building all of them took half of the suite's test time.
    """

    _mocks: ClassVar[dict[str, Callable[[], Mock]]] = {}

    def __getattr__(self, name: str) -> Any:
        build = self._mocks.get(name)
        if build is None:
            raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")
        # setdefault is atomic: two threads that ask at once get the same mock.
        return self.__dict__.setdefault(name, build())


class StubTrakt(_LazyMocks):
    """Minimal stand-in for :class:`TraktClient`."""

    _mocks = {
        "remove_items": lambda: AsyncMock(return_value={"ok": True}),
        "add_items": lambda: AsyncMock(return_value={"added": {"movies": 1}}),
        "lookup_ids": lambda: AsyncMock(return_value={"trakt": 500, "tmdb": 100}),
        "get_trending": lambda: AsyncMock(return_value=[]),
        "get_popular": lambda: AsyncMock(return_value=[]),
        "search": lambda: AsyncMock(return_value=[]),
        "update_credentials": MagicMock,
        "request_device_code": lambda: AsyncMock(
            return_value={
                "user_code": "ABCD-1234",
                "verification_url": "https://trakt.tv/activate",
                "device_code": "dev",
                "interval": 0,
                "expires_in": 600,
            }
        ),
        "poll_for_token": lambda: AsyncMock(return_value=True),
        "get_user_lists": lambda: AsyncMock(return_value=[]),
        "get_list_summary": lambda: AsyncMock(
            return_value={
                "name": "My List",
                "slug": "my-list",
                "owner_user": "me",
                "item_count": 3,
            }
        ),
        "test_connection": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Connected as me", "username": "me"}
        ),
        "aclose": AsyncMock,
    }

    def __init__(self, *, items: list[dict] | None = None, authenticated: bool = True):
        self._items = items or []
        self._authenticated = authenticated
        self.read_list_items = AsyncMock(return_value=self._items)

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


class StubSeer(_LazyMocks):
    """Minimal stand-in for :class:`SeerClient`."""

    _mocks = {
        "latest_request_declined": lambda: AsyncMock(return_value=False),
        "delete_request": lambda: AsyncMock(return_value=None),
        "discover_trending_buckets": lambda: AsyncMock(
            return_value={"movie": [], "show": []}
        ),
        "discover_popular": lambda: AsyncMock(return_value=[]),
        "discover_animation": lambda: AsyncMock(return_value=[]),
        "search": lambda: AsyncMock(return_value=[]),
        "search_animation": lambda: AsyncMock(return_value=[]),
        "update_credentials": MagicMock,
        "test_connection": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        ),
        "aclose": AsyncMock,
    }

    def __init__(
        self,
        *,
        status: int | None = None,
        request_id: int | None = 99,
        request_ids: list[int] | None = None,
    ):
        self.get_status = AsyncMock(return_value=status)
        self.get_request_ids = AsyncMock(return_value=request_ids or [])
        self.create_request = AsyncMock(return_value=request_id)


class StubArr(_LazyMocks):
    """Minimal stand-in for :class:`ArrClient` (Sonarr/Radarr)."""

    _mocks = {
        "update_credentials": MagicMock,
        "test_connection": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        ),
        # Trending in-library matching lists the Arr library; default to empty.
        "library_items": lambda: AsyncMock(return_value=[]),
        "aclose": AsyncMock,
    }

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


_STUB_CLIENT_STATS = {
    "online": True,
    "speed_mbps": 0,
    "active_downloads": 0,
    "queue_size": 0,
}


class StubService(_LazyMocks):
    """Minimal stand-in for the simple connection-test clients.

    Covers TMDB/OMDb/SABnzbd/qBittorrent/Plex, which share the
    ``update_credentials``/``test_connection``/``aclose`` contract. The
    Bandwidth-Controllarr methods are included so control-loop tests can use
    the generic stub when they do not care about specific client behaviour.
    """

    _mocks = {
        "update_credentials": MagicMock,
        "test_connection": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Connected"}
        ),
        # TMDB trending/discovery/search + external-id resolution (Trending
        # feature); OMDb rating overlay. Harmless extra attributes on the other
        # simple-service stubs. get_trending/get_popular/search also cover the
        # AniList client's contract.
        "get_trending": lambda: AsyncMock(return_value=[]),
        "get_popular": lambda: AsyncMock(return_value=[]),
        "get_anime_trending": lambda: AsyncMock(return_value=[]),
        "get_anime_popular": lambda: AsyncMock(return_value=[]),
        "get_animation_trending": lambda: AsyncMock(return_value=[]),
        "get_animation_popular": lambda: AsyncMock(return_value=[]),
        "search": lambda: AsyncMock(return_value=[]),
        "search_anime": lambda: AsyncMock(return_value=[]),
        "search_animation": lambda: AsyncMock(return_value=[]),
        "fetch_external_ids": lambda: AsyncMock(return_value=None),
        "fetch_rating": lambda: AsyncMock(
            return_value={"imdb_rating": None, "imdb_votes": None}
        ),
        "key_count": lambda: MagicMock(return_value=1),
        "get_stats": lambda: AsyncMock(return_value=dict(_STUB_CLIENT_STATS)),
        "get_status_snapshot": lambda: AsyncMock(
            return_value={
                "stats": dict(_STUB_CLIENT_STATS),
                "activity": {"queue": [], "queue_total": 0, "history": []},
            }
        ),
        "pause": lambda: AsyncMock(return_value=True),
        "resume": lambda: AsyncMock(return_value=True),
        "set_speed_limit": lambda: AsyncMock(return_value=True),
        "aclose": AsyncMock,
    }


class StubTelegram(_LazyMocks):
    """Stand-in for :class:`core.clients.telegram.TelegramClient`.

    Records every message passed to ``send_message`` in ``sent``; set
    ``fail_with`` to a :class:`TelegramClientError` to make sends fail.
    ``status_probe`` never sends, mirroring the real client.
    """

    _mocks = {
        "update_credentials": MagicMock,
        "status_probe": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Connected to Telegram bot @bot"}
        ),
        "test_connection": lambda: AsyncMock(
            return_value={"ok": True, "detail": "Test message sent to chat 42."}
        ),
        "aclose": AsyncMock,
    }

    def __init__(self, *, configured: bool = True) -> None:
        self.configured = configured
        self.sent: list[str] = []
        self.fail_with: Exception | None = None

    async def send_message(self, text: str) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(text)


async def _passthrough(rows: list[dict]) -> list[dict]:
    """Return the trending rows unchanged."""
    return rows


class StubAnimeIds(_LazyMocks):
    """Pass-through stand-in for :class:`core.anime_ids.AnimeIdMap`.

    ``enrich`` returns the rows untouched, so trending tests exercise the
    dispatch wiring without any mapping file or download.
    """

    _mocks = {
        "enrich": lambda: AsyncMock(side_effect=_passthrough),
        "ensure_fresh": AsyncMock,
        "update_refresh_days": MagicMock,
        "aclose": AsyncMock,
    }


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
