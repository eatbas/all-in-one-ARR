"""Tests for Remindarr settings updates: merged-selection validation and the
serialised, retryable notifications-on transition.

Kept beside ``test_remindarr_engine.py`` (which covers refreshes) so neither
file grows past the size guidance.
"""

from __future__ import annotations

import asyncio
import sqlite3
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.remindarr_api import create_remindarr_router
from core.settings_normalisers import REMINDARR_TAG_IDS_MAX
from modules.remindarr import engine as engine_module
from modules.remindarr.engine import RemindarrService
from tests.conftest import StubSettingsStore, make_ctx
from tests.remindarr_fakes import PLEX_SERVICE, FakePlex, FakeSonarr

_NOW = "2026-12-06T10:00:00+00:00"


@pytest.fixture
def sonarr(monkeypatch) -> FakeSonarr:
    fake = FakeSonarr()
    monkeypatch.setattr(engine_module, "client_for", lambda _ctx: fake.client())
    return fake


def _service(db, **settings: Any) -> RemindarrService:
    store = StubSettingsStore(
        remindarr_settings={"enabled": True, **settings},
        services={"plex": dict(PLEX_SERVICE)},
    )
    return RemindarrService(
        make_ctx(db=db, settings_store=store, plex=FakePlex().client())
    )


# ---- merged-selection validation ----


@pytest.mark.parametrize(
    ("saved", "update", "message"),
    [
        # A pick under a tag that is already saved as fully selected.
        (
            {"tag_ids": [1], "series_picks": []},
            {"series_picks": [{"tag_id": 1, "series_ids": [1]}]},
            "both fully and partly selected: 1",
        ),
        # The reverse: a full tag over a saved pick of the same tag.
        (
            {"tag_ids": [], "series_picks": [{"tag_id": 1, "series_ids": [3]}]},
            {"tag_ids": [1]},
            "both fully and partly selected: 1",
        ),
        # A pick under a 51st tag while 50 full tags are saved.
        (
            {"tag_ids": list(range(1, REMINDARR_TAG_IDS_MAX + 1)), "series_picks": []},
            {"series_picks": [{"tag_id": 51, "series_ids": [1]}]},
            f"At most {REMINDARR_TAG_IDS_MAX} tags",
        ),
        # A 51st full tag while 50 picked tags are saved.
        (
            {
                "tag_ids": [],
                "series_picks": [
                    {"tag_id": tag_id, "series_ids": [1]}
                    for tag_id in range(1, REMINDARR_TAG_IDS_MAX + 1)
                ],
            },
            {"tag_ids": [51]},
            f"At most {REMINDARR_TAG_IDS_MAX} tags",
        ),
    ],
)
async def test_partial_update_breaking_the_saved_selection_is_rejected(
    db,
    sonarr: FakeSonarr,
    saved: dict[str, Any],
    update: dict[str, Any],
    message: str,
) -> None:
    service = _service(db, **saved)
    before = service.settings()
    with pytest.raises(ValueError, match=message):
        await service.update_settings(update)
    # Rejection preserves the settings and asks Sonarr nothing.
    assert service.settings() == before
    assert sonarr.paths == []


async def test_partial_update_that_keeps_the_selection_valid_is_saved(
    db, sonarr: FakeSonarr
) -> None:
    del sonarr
    service = _service(db, tag_ids=[1], series_picks=[])
    # Tag 2 is new and carried by series 6; tag 1 stays fully selected.
    settings = await service.update_settings(
        {"series_picks": [{"tag_id": 2, "series_ids": [6]}]}
    )
    assert settings["tag_ids"] == [1]
    assert settings["series_picks"] == [{"tag_id": 2, "series_ids": [6]}]


@pytest.mark.parametrize(
    ("saved", "body"),
    [
        ({"tag_ids": [1]}, {"series_picks": [{"tag_id": 1, "series_ids": [1]}]}),
        (
            {"tag_ids": [], "series_picks": [{"tag_id": 1, "series_ids": [3]}]},
            {"tag_ids": [1]},
        ),
    ],
)
def test_put_settings_rejects_a_partial_update_over_the_saved_selection(
    db, sonarr: FakeSonarr, saved: dict[str, Any], body: dict[str, Any]
) -> None:
    del sonarr
    service = _service(db, **saved)
    ctx = service._ctx
    ctx.remindarr_update_settings = service.update_settings
    app = FastAPI()
    app.include_router(create_remindarr_router(ctx))
    before = service.settings()
    resp = TestClient(app).put("/api/remindarr/settings", json=body)
    assert resp.status_code == 422
    assert "both fully and partly selected" in resp.json()["detail"]
    assert service.settings() == before


# ---- notifications-on transition ----


def _block_tag_reads(
    service: RemindarrService, monkeypatch: pytest.MonkeyPatch
) -> asyncio.Event:
    """Make Sonarr tag validation wait until the returned event is set."""
    release = asyncio.Event()

    async def slow_tags() -> list[dict[str, Any]]:
        await release.wait()
        return [{"id": 1, "label": "anime"}, {"id": 3, "label": "kids"}]

    monkeypatch.setattr(service, "tags", slow_tags)
    return release


async def _spin(rounds: int = 10) -> None:
    """Let every runnable task advance as far as it can."""
    for _ in range(rounds):
        await asyncio.sleep(0)


async def test_delayed_tag_save_cannot_reset_after_notifications_were_enabled(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(db, tag_ids=[1])
    release = _block_tag_reads(service, monkeypatch)
    # A tag-only save waits on Sonarr while another request enables sending.
    tag_save = asyncio.create_task(service.update_settings({"tag_ids": [1, 3]}))
    await _spin()
    enable = asyncio.create_task(service.update_settings({"notify_telegram": True}))
    await _spin()
    # The enable is serialised behind the save, so it has not been published.
    assert not enable.done()
    assert service.settings()["notify_telegram"] is False
    release.set()
    await asyncio.gather(tag_save, enable)
    assert service.settings()["tag_ids"] == [1, 3]
    assert service.settings()["notify_telegram"] is True
    # A refresh then finds a pending episode; a later delayed tag-only save
    # (the transition is already done) must keep it.
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    db.remindarr_notify_reconcile([1], [(11, 1), (12, 1)], now=_NOW)
    release.clear()
    later_save = asyncio.create_task(service.update_settings({"tag_ids": [3, 1]}))
    await _spin()
    release.set()
    await later_save
    assert db.remindarr_notify_reconcile([1], [(11, 1), (12, 1)], now=_NOW) == [12]


async def test_refresh_notification_waits_for_a_settings_update(
    db, sonarr: FakeSonarr, monkeypatch: pytest.MonkeyPatch
) -> None:
    del sonarr
    service = _service(db, tag_ids=[1])
    release = _block_tag_reads(service, monkeypatch)
    calls: list[int] = []

    async def record_notify(_tracked: Any, _reminders: Any, total: int) -> None:
        calls.append(total)

    monkeypatch.setattr(service._notifier, "notify", record_notify)
    save = asyncio.create_task(service.update_settings({"tag_ids": [1, 3]}))
    await _spin()
    refresh = asyncio.create_task(service.run_now())
    await _spin(200)
    # The refresh stored its results but waits for the save before notifying.
    assert db.remindarr_counts()["tracked_series"] > 0
    assert calls == []
    assert not refresh.done()
    release.set()
    await save
    summary = await refresh
    assert summary["status"] == "success"
    assert calls == [summary["unwatched"]]


async def test_failed_reset_keeps_notifications_off_so_a_retry_resets(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(db, tag_ids=[1])
    # Left over from an earlier period with notifications on: series 1 is
    # baselined with episode 11. Episode 12 arrived while they were off.
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    real_reset = db.remindarr_notify_reset

    def failing_reset() -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(db, "remindarr_notify_reset", failing_reset)
    with pytest.raises(sqlite3.OperationalError):
        await service.update_settings({"notify_telegram": True})
    # The flag was never published, so the retry still sees the transition.
    assert service.settings()["notify_telegram"] is False
    monkeypatch.setattr(db, "remindarr_notify_reset", real_reset)
    settings = await service.update_settings({"notify_telegram": True})
    assert settings["notify_telegram"] is True
    # The retry reset the state: the next refresh baselines 12 silently.
    assert db.remindarr_notify_reconcile([1], [(11, 1), (12, 1)], now=_NOW) == []
