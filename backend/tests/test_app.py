"""Tests for core.app (factory, lifespan, static serving, device auth)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from core import app as app_mod
from core import dashboard_sources, dashboard_sync
from core.app import (
    _maybe_start_device_auth,
    _mount_frontend,
    _start_poster_churn,
    build_context,
    create_app,
)
from core.config import Settings
from core.dashboard import DashboardService
from core.db import Database
from tests.conftest import StubSeer, StubSettingsStore, StubTrakt, make_ctx

_SECRETS = {
    "TRAKT_CLIENT_ID": "cid",
    "TRAKT_CLIENT_SECRET": "secret",
    "SEER_URL": "http://js:5055",
    "SEER_API_KEY": "key",
}


@pytest.fixture
def _env(monkeypatch):
    for key, value in _SECRETS.items():
        monkeypatch.setenv(key, value)


def _stub_ctx(authenticated: bool, *, dashboard: bool = False) -> object:
    database = Database(":memory:")
    database.init_db()
    ctx = make_ctx(
        db=database,
        trakt=StubTrakt(authenticated=authenticated),
        seer=StubSeer(),
    )
    if dashboard:
        ctx.dashboard = DashboardService(ctx)
    return ctx


async def test_build_context_real(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        DB_PATH=str(tmp_path / "db.sqlite"),
        TOKEN_STORE_PATH=str(tmp_path / "tok.json"),
        SETTINGS_STORE_PATH=str(tmp_path / "settings.json"),
        **_SECRETS,
    )
    ctx = build_context(settings)
    try:
        assert ctx.trakt.is_authenticated() is False  # no token file
        assert ctx.db.counts_by_status()["synced"] == 0
        # Lists are not seeded from the environment; they start empty and are
        # chosen from the dashboard.
        assert ctx.settings_store.tracked_lists() == []
        # The new connection-test clients are constructed alongside the existing ones.
        assert ctx.tmdb is not None
        assert ctx.omdb is not None
        assert ctx.sabnzbd is not None
        assert ctx.qbittorrent is not None
        # Plex is built from the settings store's (empty) Plex connection.
        assert ctx.plex is not None
        assert ctx.plex.configured is False
        # Telegram is built from the store's (empty) bot token and chat id.
        assert ctx.telegram.configured is False
        # The poster cache is wired from the TMDB/OMDb clients.
        assert ctx.poster_cache is not None
        # The AniList client and the anime id map back the anilist source.
        assert ctx.anilist is not None
        assert ctx.anime_ids is not None
        # The dashboard statistics service is held on the context.
        assert isinstance(ctx.dashboard, DashboardService)
    finally:
        # Release every resource the real context opened (clients + DB).
        for client in (
            ctx.trakt,
            ctx.seer,
            ctx.sonarr,
            ctx.radarr,
            ctx.tmdb,
            ctx.omdb,
            ctx.anilist,
            ctx.anime_ids,
            ctx.sabnzbd,
            ctx.qbittorrent,
            ctx.plex,
            ctx.telegram,
        ):
            await client.aclose()
        ctx.db.close()


def test_lifespan_authenticated_placeholder_frontend(
    _env, monkeypatch, tmp_path
) -> None:
    ctx = _stub_ctx(authenticated=True, dashboard=True)
    # No sources: the boot snapshot and summary run without any upstream call.
    monkeypatch.setattr(dashboard_sources, "SOURCES", ())
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", tmp_path / "missing")

    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}
        # Dashboard router is reachable and its daily snapshot is scheduled.
        assert client.get("/api/dashboard/summary").status_code == 200
        cron_ids = [
            call.kwargs["id"] for call in ctx.scheduler.add_cron.await_args_list
        ]
        assert "dashboard_snapshot" in cron_ids
        assert client.get("/status").json()["synced"] == 0
        assert client.get("/api/status").status_code == 200
        # Prometheus metrics are mounted before the SPA catch-all.
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "bw_qbit_active_count" in metrics.text
        assert "bw_sab_active_count" in metrics.text
        assert "bw_check_status" in metrics.text
        assert "aio_arr_sync_runs_total" in metrics.text
        assert "aio_arr_service_status" in metrics.text
        assert "aio_arr_scheduler_job_runs_total" in metrics.text
        assert "aio_arr_findarr_runs_total" in metrics.text
        assert "aio_arr_deletarr_scans_total" in metrics.text
        assert "aio_arr_remindarr_runs_total" in metrics.text
        assert "aio_arr_remindarr_unwatched_episodes" in metrics.text
        assert "aio_arr_remindarr_notifications_total" in metrics.text
        # Bandwidth router is reachable through the assembled app.
        assert client.get("/api/bandwidth/status").status_code == 200
        # Deletarr router is registered through the assembled app.
        assert client.get("/api/deletarr/settings").status_code == 200
        # Remindarr's router is registered and its module loaded at start-up.
        assert client.get("/api/remindarr/settings").status_code == 200
        assert client.get("/api/remindarr/status").status_code == 200
        # Placeholder served at root.
        assert "All-in-One ARR" in client.get("/").text

    ctx.scheduler.stop.assert_awaited()
    ctx.trakt.aclose.assert_awaited()
    ctx.seer.aclose.assert_awaited()
    ctx.tmdb.aclose.assert_awaited()
    ctx.omdb.aclose.assert_awaited()
    ctx.anilist.aclose.assert_awaited()
    ctx.anime_ids.aclose.assert_awaited()
    ctx.sabnzbd.aclose.assert_awaited()
    ctx.qbittorrent.aclose.assert_awaited()
    ctx.plex.aclose.assert_awaited()
    ctx.telegram.aclose.assert_awaited()


def test_lifespan_stops_boot_snapshot_before_closing_resources(
    _env, monkeypatch, tmp_path, caplog
) -> None:
    ctx = _stub_ctx(authenticated=True, dashboard=True)
    events: list[str] = []

    async def hanging_collector(_ctx: object) -> object:
        events.append("collecting")
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("cancelled")
            raise
        raise AssertionError("unreachable")  # pragma: no cover

    spec = dashboard_sources.SourceSpec(
        "seer", "Seer", hanging_collector, 55, "/settings"
    )
    monkeypatch.setattr(dashboard_sources, "SOURCES", (spec,))
    close_db = ctx.db.close

    def recording_close() -> None:
        events.append("db closed")
        close_db()

    monkeypatch.setattr(ctx.db, "close", recording_close)
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", tmp_path / "missing")

    with caplog.at_level(logging.ERROR), TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        # The boot snapshot runs on the app's loop thread; wait until it collects.
        deadline = time.monotonic() + 5
        while "collecting" not in events and time.monotonic() < deadline:
            time.sleep(0.01)
        assert events == ["collecting"]

    # Shutdown cancelled the snapshot before the database closed, so it never
    # wrote to (or failed on) a closed connection.
    assert events == ["collecting", "cancelled", "db closed"]
    assert "dashboard boot snapshot raised an exception" not in caplog.text
    assert not dashboard_sync._SNAPSHOT_TASKS
    assert dashboard_sync._dashboard_sync.ctx is None


def test_openapi_includes_frontend_api_routes(_env, monkeypatch, tmp_path) -> None:
    ctx = _stub_ctx(authenticated=True)
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", tmp_path / "missing")

    schema = create_app().openapi()

    for path in (
        "/api/status",
        "/api/items",
        "/api/lists",
        "/api/activity",
        "/api/settings/trakt",
        "/api/trakt/auth/start",
        "/api/trakt/auth/status",
        "/api/trakt/lists",
        "/api/settings/services",
        "/api/status/services",
        "/api/settings/general",
        "/api/settings/database",
        "/api/bandwidth/status",
        "/api/deletarr/status",
        "/api/deletarr/results",
        "/api/findarr/status",
        "/api/cleanarr/status",
        "/api/cleanarr/queue",
        "/api/remindarr/status",
        "/api/watchedarr",
        "/api/watchedarr/move",
        "/api/remindarr/results",
        "/api/remindarr/settings",
        "/api/remindarr/tags",
        "/api/remindarr/run",
        "/api/trending",
        "/api/trending/rating",
        "/api/trending/add",
        "/api/dashboard/summary",
        "/api/dashboard/history",
    ):
        assert path in schema["paths"]


def test_every_documented_route_is_reachable_through_the_app(
    _env, monkeypatch, tmp_path
) -> None:
    """A router skipped by mistake would return 404 instead of 405 for PROPFIND."""
    ctx = _stub_ctx(authenticated=True)
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", tmp_path / "missing")

    app = create_app()
    client = TestClient(app)
    try:
        unexpected: dict[str, int] = {}
        for path in app.openapi()["paths"]:
            url = re.sub(r"\{[^}]+\}", "1", path)
            response = client.request("PROPFIND", url)
            if response.status_code != 405:
                unexpected[path] = response.status_code

        assert not unexpected
        assert client.request("PROPFIND", "/api/does-not-exist").status_code == 404
    finally:
        client.close()
        ctx.db.close()


def test_lifespan_serves_built_frontend(_env, monkeypatch, tmp_path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>built spa</html>")

    ctx = _stub_ctx(authenticated=True)
    # No id map configured: shutdown must skip its aclose without erroring.
    ctx.anime_ids = None
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", dist)

    with TestClient(create_app()) as client:
        assert "built spa" in client.get("/").text
        assert "built spa" in client.get("/findarr").text
        assert "built spa" in client.get("/deletarr").text
        assert "built spa" in client.get("/cleanarr").text
        # A hard refresh on the Remindarr page is served by the SPA.
        assert "built spa" in client.get("/remindarr").text
        assert "built spa" in client.get("/watchedarr").text
        # The Trending page's SPA route is served so a hard refresh on /trending works.
        assert "built spa" in client.get("/trending").text
        assert client.get("/api/status").status_code == 200


def test_lifespan_unauthenticated_spawns_device_auth(
    _env, monkeypatch, tmp_path
) -> None:
    ctx = _stub_ctx(authenticated=False)
    monkeypatch.setattr(app_mod, "build_context", lambda settings: ctx)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", tmp_path / "missing")

    spawned = {"called": False}

    async def fake_auth(_ctx):
        spawned["called"] = True

    monkeypatch.setattr(app_mod, "_maybe_start_device_auth", fake_auth)

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200

    assert spawned["called"] is True


async def test_maybe_start_device_auth_starts_when_unauthenticated(
    db, monkeypatch
) -> None:
    ctx = make_ctx(db=db, trakt=StubTrakt(authenticated=False))
    started = AsyncMock()
    monkeypatch.setattr(app_mod, "start_device_auth", started)
    await _maybe_start_device_auth(ctx)
    started.assert_awaited_once_with(ctx)


async def test_maybe_start_device_auth_skips_when_authenticated(
    db, monkeypatch
) -> None:
    ctx = make_ctx(db=db, trakt=StubTrakt(authenticated=True))
    started = AsyncMock()
    monkeypatch.setattr(app_mod, "start_device_auth", started)
    await _maybe_start_device_auth(ctx)
    started.assert_not_awaited()


async def test_maybe_start_device_auth_skips_without_credentials(
    db, monkeypatch
) -> None:
    ctx = make_ctx(
        db=db,
        trakt=StubTrakt(authenticated=False),
        settings_store=StubSettingsStore(client_id=""),
    )
    started = AsyncMock()
    monkeypatch.setattr(app_mod, "start_device_auth", started)
    await _maybe_start_device_auth(ctx)
    started.assert_not_awaited()


async def test_maybe_start_device_auth_swallows_errors(db, monkeypatch) -> None:
    ctx = make_ctx(db=db, trakt=StubTrakt(authenticated=False))
    monkeypatch.setattr(
        app_mod, "start_device_auth", AsyncMock(side_effect=RuntimeError("net down"))
    )
    await _maybe_start_device_auth(ctx)  # caught, does not raise


async def test_start_poster_churn_schedules_interval(db) -> None:
    ctx = make_ctx(db=db)
    poster_cache = MagicMock()
    poster_cache.evict = MagicMock(return_value=None)
    ctx.poster_cache = poster_cache
    settings = Settings(
        _env_file=None,
        POSTER_CACHE_TTL_DAYS=10,
        POSTER_CACHE_MAX_MB=2,
        POSTER_CACHE_CHURN_INTERVAL_MIN=90,
        **_SECRETS,
    )
    await _start_poster_churn(ctx, settings)

    ctx.scheduler.add_interval.assert_awaited_once()
    call = ctx.scheduler.add_interval.await_args
    assert call.kwargs["id"] == "poster_cache_churn"
    assert call.kwargs["minutes"] == 90
    # The registered coroutine evicts with the settings-derived bounds (TTL in
    # days → seconds, cap in MB → bytes).
    job = call.args[0]
    await job()
    poster_cache.evict.assert_called_once_with(
        max_age_seconds=10 * 86_400, max_total_bytes=2 * 1024 * 1024
    )


async def test_start_poster_churn_skips_without_cache(db) -> None:
    ctx = make_ctx(db=db)
    ctx.poster_cache = None
    settings = Settings(_env_file=None, **_SECRETS)
    await _start_poster_churn(ctx, settings)
    ctx.scheduler.add_interval.assert_not_awaited()


async def test_start_poster_churn_warns_on_low_ttl(db, monkeypatch) -> None:
    # A TTL within the 7-day browser poster cache risks evicting actively-viewed
    # posters, so start-up warns — but still schedules the job.
    ctx = make_ctx(db=db)
    ctx.poster_cache = MagicMock()
    monkeypatch.setattr(app_mod, "_log", MagicMock())
    settings = Settings(_env_file=None, POSTER_CACHE_TTL_DAYS=3, **_SECRETS)
    await _start_poster_churn(ctx, settings)
    app_mod._log.warning.assert_called_once()
    ctx.scheduler.add_interval.assert_awaited_once()


def test_mount_frontend_present(tmp_path, monkeypatch) -> None:
    from fastapi import FastAPI

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("x")
    monkeypatch.setattr(app_mod, "FRONTEND_DIST", dist)
    app = FastAPI()
    _mount_frontend(app)
    assert any(getattr(r, "name", "") == "spa" for r in app.routes)
