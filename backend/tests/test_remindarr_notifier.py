"""Tests for modules.remindarr.notifier (Telegram notification rules)."""

from __future__ import annotations

import pytest

from core.app_metrics import remindarr_notifications_total
from core.clients.telegram import TelegramClientError
from core.db import Database
from modules.remindarr.models import ReminderEpisode, TrackedSeries
from modules.remindarr.notifier import RemindarrNotifier
from tests.conftest import StubSettingsStore, StubTelegram, make_ctx


def _series(series_id: int, latest: str | None = None) -> TrackedSeries:
    return TrackedSeries(
        series_id=series_id,
        series_title=f"Series {series_id}",
        series_slug=None,
        tvdb_id=series_id,
        plex_match="matched",
        episodes_not_in_plex=0,
        latest_added_at=latest,
    )


def _episode(episode_id: int, series_id: int, number: int) -> ReminderEpisode:
    return ReminderEpisode(
        episode_id=episode_id,
        series_id=series_id,
        episode_file_id=episode_id * 10,
        season_number=1,
        episode_number=number,
        title=f"Episode {number}",
        air_date_utc=None,
        added_at=None,
    )


class _Harness:
    """One notifier over a real database, a stub store and a stub bot."""

    def __init__(self, db: Database, *, notify: bool = True, configured: bool = True):
        self.store = StubSettingsStore(remindarr_settings={"notify_telegram": notify})
        self.telegram = StubTelegram(configured=configured)
        self.ctx = make_ctx(db=db, settings_store=self.store, telegram=self.telegram)
        self.notifier = RemindarrNotifier(self.ctx)

    async def refresh(
        self, tracked: list[TrackedSeries], reminders: list[ReminderEpisode]
    ) -> None:
        await self.notifier.notify(tracked, reminders, len(reminders))

    def activity(self) -> list[tuple[str, str]]:
        return [
            (row["action"], row["detail"]) for row in self.ctx.db.recent_activity(50)
        ][::-1]


def _value(status: str) -> float:
    return remindarr_notifications_total.labels(status)._value.get()


def _notify_row_count(db: Database) -> int:
    return db._conn.execute(
        "SELECT (SELECT COUNT(*) FROM remindarr_notify_series) + "
        "(SELECT COUNT(*) FROM remindarr_notify_episodes)"
    ).fetchone()[0]


@pytest.fixture
def harness(db: Database) -> _Harness:
    return _Harness(db)


async def test_off_makes_no_call_and_no_writes(db: Database) -> None:
    harness = _Harness(db, notify=False)
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    await harness.refresh([_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2)])
    assert harness.telegram.sent == []
    assert _notify_row_count(db) == 0
    assert harness.activity() == []


async def test_first_refresh_is_a_silent_baseline(harness: _Harness) -> None:
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    assert harness.telegram.sent == []
    assert harness.activity() == []


async def test_only_new_episodes_are_sent_on_the_next_refresh(
    harness: _Harness,
) -> None:
    before = _value("sent")
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    await harness.refresh([_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2)])
    assert harness.telegram.sent == [
        "🔔 New episodes to watch\n\n🎬 Series 1\n  ▶️ S01E02 — Episode 2\n\n"
        "📊 2 unwatched in total"
    ]
    assert harness.activity() == [
        ("Remindarr Telegram notification sent", "1 new episode(s)")
    ]
    assert _value("sent") == before + 1
    assert harness.ctx.db.remindarr_notify_state()["last_sent_at"] is not None
    # Nothing new on the following refresh.
    await harness.refresh([_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2)])
    assert len(harness.telegram.sent) == 1


async def test_message_groups_series_in_display_order(harness: _Harness) -> None:
    older = _series(1, "2026-11-01T00:00:00+00:00")
    newer = _series(2, "2026-11-02T00:00:00+00:00")
    await harness.refresh([older, newer], [])
    await harness.refresh(
        [older, newer], [_episode(11, 1, 1), _episode(21, 2, 1), _episode(22, 2, 2)]
    )
    message = harness.telegram.sent[0]
    assert message.index("🎬 Series 2") < message.index("🎬 Series 1")
    assert harness.activity()[-1] == (
        "Remindarr Telegram notification sent",
        "3 new episode(s)",
    )


async def test_series_added_to_the_selection_is_baselined(harness: _Harness) -> None:
    await harness.refresh([_series(1)], [])
    await harness.refresh([_series(1), _series(2)], [_episode(21, 2, 1)])
    assert harness.telegram.sent == []


async def test_episode_that_disappears_and_reappears_is_not_resent(
    harness: _Harness,
) -> None:
    await harness.refresh([_series(1)], [])
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    await harness.refresh([_series(1)], [])
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    assert len(harness.telegram.sent) == 1


async def test_failure_keeps_episodes_pending_and_logs_once_then_recovers(
    harness: _Harness,
) -> None:
    before_error = _value("error")
    await harness.refresh([_series(1)], [])
    harness.telegram.fail_with = TelegramClientError("Telegram rejected the bot token")
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    await harness.refresh([_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2)])
    assert harness.telegram.sent == []
    assert harness.activity() == [
        ("Remindarr Telegram notification failed", "Telegram rejected the bot token")
    ]
    assert _value("error") == before_error + 2
    assert harness.ctx.db.remindarr_notify_state()["last_error"] == (
        "Telegram rejected the bot token"
    )

    harness.telegram.fail_with = None
    await harness.refresh(
        [_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2), _episode(13, 1, 3)]
    )
    # The pending episodes and the new one go out together.
    assert len(harness.telegram.sent) == 1
    for label in ("S01E01", "S01E02", "S01E03"):
        assert label in harness.telegram.sent[0]
    assert harness.activity()[1:] == [
        ("Remindarr Telegram notifications recovered", "3 new episode(s)"),
        ("Remindarr Telegram notification sent", "3 new episode(s)"),
    ]
    assert harness.ctx.db.remindarr_notify_state()["last_error"] is None


async def test_pending_episode_watched_before_the_retry_is_not_sent(
    harness: _Harness,
) -> None:
    await harness.refresh([_series(1)], [])
    harness.telegram.fail_with = TelegramClientError("Connection to Telegram failed")
    await harness.refresh([_series(1)], [_episode(11, 1, 1), _episode(12, 1, 2)])
    harness.telegram.fail_with = None
    # Episode 11 was watched in the meantime.
    await harness.refresh([_series(1)], [_episode(12, 1, 2)])
    assert "S01E01" not in harness.telegram.sent[0]
    assert "S01E02" in harness.telegram.sent[0]


async def test_unconfigured_bot_keeps_episodes_pending_without_an_error(
    db: Database,
) -> None:
    harness = _Harness(db, configured=False)
    await harness.refresh([_series(1)], [])
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    assert harness.telegram.sent == []
    assert harness.activity() == []
    assert harness.ctx.db.remindarr_notify_state()["last_error"] is None
    # Once a bot is set up, the waiting episode is sent.
    harness.telegram.configured = True
    await harness.refresh([_series(1)], [_episode(11, 1, 1)])
    assert "S01E01" in harness.telegram.sent[0]


async def test_only_telegram_errors_are_caught(harness: _Harness) -> None:
    await harness.refresh([_series(1)], [])
    harness.telegram.fail_with = RuntimeError("bug")
    with pytest.raises(RuntimeError, match="bug"):
        await harness.refresh([_series(1)], [_episode(11, 1, 1)])
