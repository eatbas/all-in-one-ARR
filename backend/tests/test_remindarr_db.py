"""Tests for Remindarr persistence (core.db_remindarr)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

import pytest

from core.db import Database
from core.db_remindarr import NOTIFY_STATE_KEY, RUN_STATE_KEY


def _series(series_id: int, **overrides: Any) -> dict[str, Any]:
    row = {
        "series_id": series_id,
        "series_title": f"Series {series_id}",
        "series_slug": f"series-{series_id}",
        "tvdb_id": 1000 + series_id,
        "plex_match": "matched",
        "episodes_not_in_plex": 0,
        "latest_added_at": "2026-11-20T10:00:00+00:00",
    }
    row.update(overrides)
    return row


def _episode(episode_id: int, series_id: int, **overrides: Any) -> dict[str, Any]:
    row = {
        "episode_id": episode_id,
        "series_id": series_id,
        "episode_file_id": episode_id * 10,
        "season_number": 1,
        "episode_number": episode_id,
        "title": f"Episode {episode_id}",
        "air_date_utc": "2026-11-19T00:00:00+00:00",
        "added_at": "2026-11-20T10:00:00+00:00",
    }
    row.update(overrides)
    return row


def test_empty_database_reads_as_empty(db: Database) -> None:
    assert db.remindarr_series_rows() == []
    assert db.remindarr_episode_rows() == []
    assert db.remindarr_counts() == {
        "unwatched": 0,
        "series_with_unwatched": 0,
        "tracked_series": 0,
        "unmatched_series": 0,
    }


def test_replace_results_swaps_the_whole_set(db: Database) -> None:
    db.remindarr_replace_results(
        [_series(1), _series(2, plex_match="no_tvdb_id", tvdb_id=None)],
        [_episode(11, 1), _episode(12, 1)],
    )
    assert [row["series_id"] for row in db.remindarr_series_rows()] == [1, 2]
    assert db.remindarr_series_rows()[1]["tvdb_id"] is None
    assert db.remindarr_episode_rows()[0] == _episode(11, 1)
    assert db.remindarr_counts() == {
        "unwatched": 2,
        "series_with_unwatched": 1,
        "tracked_series": 2,
        "unmatched_series": 1,
    }

    db.remindarr_replace_results([_series(3, plex_match="not_in_plex")], [])
    assert [row["series_id"] for row in db.remindarr_series_rows()] == [3]
    assert db.remindarr_episode_rows() == []
    assert db.remindarr_counts() == {
        "unwatched": 0,
        "series_with_unwatched": 0,
        "tracked_series": 1,
        "unmatched_series": 1,
    }


def test_failed_replace_rolls_back_and_keeps_old_rows(db: Database) -> None:
    db.remindarr_replace_results([_series(1)], [_episode(11, 1)])
    # The CHECK constraint rejects the bad series after the deletes ran.
    with pytest.raises(sqlite3.IntegrityError):
        db.remindarr_replace_results(
            [_series(5), _series(6, plex_match="bogus")], [_episode(51, 5)]
        )
    assert [row["series_id"] for row in db.remindarr_series_rows()] == [1]
    assert [row["episode_id"] for row in db.remindarr_episode_rows()] == [11]
    # The connection is still usable after the rollback.
    db.remindarr_replace_results([_series(2)], [])
    assert [row["series_id"] for row in db.remindarr_series_rows()] == [2]


def test_episode_rows_require_their_series(db: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.remindarr_replace_results([_series(1)], [_episode(21, 2)])
    assert db.remindarr_series_rows() == []


def test_run_state_defaults_and_round_trips(db: Database) -> None:
    assert db.remindarr_run_state() == {
        "last_success_at": None,
        "last_attempt_at": None,
        "last_error": None,
        "missing_tag_ids": [],
    }
    db.remindarr_set_run_state(
        last_success_at="2026-11-21T09:00:00+00:00",
        last_attempt_at="2026-11-21T10:00:00+00:00",
        last_error="Plex rejected the token",
        missing_tag_ids=[7],
    )
    assert db.remindarr_run_state() == {
        "last_success_at": "2026-11-21T09:00:00+00:00",
        "last_attempt_at": "2026-11-21T10:00:00+00:00",
        "last_error": "Plex rejected the token",
        "missing_tag_ids": [7],
    }


@pytest.mark.parametrize(
    "raw",
    ["{not json", "[1, 2]", '"text"'],
)
def test_corrupt_run_state_reads_as_empty(db: Database, raw: str) -> None:
    db.app_state_set(RUN_STATE_KEY, raw)
    assert db.remindarr_run_state()["last_success_at"] is None
    assert db.remindarr_run_state()["missing_tag_ids"] == []


def test_run_state_ignores_mistyped_fields(db: Database) -> None:
    db.app_state_set(
        RUN_STATE_KEY,
        '{"last_success_at": 5, "last_error": "boom", '
        '"missing_tag_ids": [3, true, "4", 0, 9]}',
    )
    assert db.remindarr_run_state() == {
        "last_success_at": None,
        "last_attempt_at": None,
        "last_error": "boom",
        "missing_tag_ids": [3, 9],
    }
    db.app_state_set(RUN_STATE_KEY, '{"missing_tag_ids": "3"}')
    assert db.remindarr_run_state()["missing_tag_ids"] == []


# ---- Telegram notification state ----

_NOW = "2026-12-06T10:00:00+00:00"
_LATER = "2026-12-06T11:00:00+00:00"


def _notify_rows(db: Database) -> dict[int, tuple[int, str]]:
    rows = db._conn.execute(
        "SELECT episode_id, series_id, state FROM remindarr_notify_episodes"
    ).fetchall()
    return {row["episode_id"]: (row["series_id"], row["state"]) for row in rows}


def _baselined(db: Database) -> set[int]:
    rows = db._conn.execute("SELECT series_id FROM remindarr_notify_series").fetchall()
    return {row["series_id"] for row in rows}


def test_reconcile_baselines_new_series_silently(db: Database) -> None:
    pending = db.remindarr_notify_reconcile([1, 2], [(11, 1), (12, 1)], now=_NOW)
    assert pending == []
    # Series 2 has nothing unwatched but is baselined all the same.
    assert _baselined(db) == {1, 2}
    assert _notify_rows(db) == {11: (1, "announced"), 12: (1, "announced")}


def test_reconcile_marks_only_new_episodes_of_known_series_pending(
    db: Database,
) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    pending = db.remindarr_notify_reconcile([1], [(11, 1), (13, 1)], now=_LATER)
    assert pending == [13]
    assert _notify_rows(db) == {11: (1, "announced"), 13: (1, "pending")}
    # A further refresh returns the same still-pending episode.
    assert db.remindarr_notify_reconcile([1], [(11, 1), (13, 1)], now=_LATER) == [13]


def test_reconcile_baselines_a_series_added_to_the_selection(db: Database) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    pending = db.remindarr_notify_reconcile(
        [1, 2], [(11, 1), (21, 2), (22, 2)], now=_LATER
    )
    assert pending == []
    assert _notify_rows(db)[21] == (2, "announced")


def test_reconcile_forgets_untracked_series_so_they_are_baselined_again(
    db: Database,
) -> None:
    db.remindarr_notify_reconcile([1, 2], [(11, 1), (21, 2)], now=_NOW)
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_LATER)
    assert _baselined(db) == {1}
    assert 21 not in _notify_rows(db)
    # When series 2 returns, its backlog is baselined, not sent.
    assert db.remindarr_notify_reconcile([1, 2], [(11, 1), (21, 2)], now=_LATER) == []
    assert _notify_rows(db)[21] == (2, "announced")


def test_reconcile_drops_pending_episodes_watched_before_they_were_sent(
    db: Database,
) -> None:
    db.remindarr_notify_reconcile([1], [], now=_NOW)
    assert db.remindarr_notify_reconcile([1], [(13, 1)], now=_NOW) == [13]
    assert db.remindarr_notify_reconcile([1], [], now=_LATER) == []
    assert _notify_rows(db) == {}


def test_reconcile_keeps_announced_episodes_so_they_are_not_resent(
    db: Database,
) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    # The episode disappears (watched, then unwatched again) and reappears.
    db.remindarr_notify_reconcile([1], [], now=_LATER)
    assert _notify_rows(db) == {11: (1, "announced")}
    assert db.remindarr_notify_reconcile([1], [(11, 1)], now=_LATER) == []


def test_reconcile_ignores_episodes_of_untracked_series(db: Database) -> None:
    assert db.remindarr_notify_reconcile([1], [(31, 3)], now=_NOW) == []
    assert _notify_rows(db) == {}


def test_failed_reconcile_rolls_back(db: Database) -> None:
    db.remindarr_notify_reconcile([1, 2], [(21, 2)], now=_NOW)
    # The deletes for untracked series 2 run, then an unbindable episode id
    # fails the insert: nothing may be left half-applied.
    with pytest.raises(sqlite3.Error):
        db.remindarr_notify_reconcile([1], [((9,), 1)], now=_LATER)  # type: ignore[list-item]
    assert _baselined(db) == {1, 2}
    assert _notify_rows(db) == {21: (2, "announced")}


def test_mark_announced_updates_only_pending_rows(db: Database) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    db.remindarr_notify_reconcile([1], [(11, 1), (12, 1), (13, 1)], now=_NOW)
    db.remindarr_notify_mark_announced([12, 11, 99])
    assert _notify_rows(db) == {
        11: (1, "announced"),
        12: (1, "announced"),
        13: (1, "pending"),
    }


def test_failed_mark_announced_rolls_back(db: Database) -> None:
    db.remindarr_notify_reconcile([1], [], now=_NOW)
    db.remindarr_notify_reconcile([1], [(12, 1), (13, 1)], now=_NOW)
    with pytest.raises(sqlite3.Error):
        db.remindarr_notify_mark_announced([12, (13,)])  # type: ignore[list-item]
    assert _notify_rows(db) == {12: (1, "pending"), 13: (1, "pending")}


def test_reset_clears_baselines_episodes_and_state(db: Database) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    db.remindarr_set_notify_state(last_error="boom", last_sent_at=_NOW)
    db.remindarr_notify_reset()
    assert _baselined(db) == set()
    assert _notify_rows(db) == {}
    assert db.remindarr_notify_state() == {"last_error": None, "last_sent_at": None}


class _FailingConnection:
    """Delegates to a real connection but fails statements containing ``marker``."""

    def __init__(self, conn: sqlite3.Connection, marker: str) -> None:
        self._conn = conn
        self._marker = marker

    def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
        if self._marker in sql:
            raise sqlite3.OperationalError("simulated failure")
        return self._conn.execute(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


def test_failed_reset_rolls_back(db: Database) -> None:
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    real = db._conn
    db._conn = _FailingConnection(real, "DELETE FROM app_state")  # type: ignore[assignment]
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.remindarr_notify_reset()
    finally:
        db._conn = real
    assert _baselined(db) == {1}
    assert _notify_rows(db) == {11: (1, "announced")}


class _FailingCommitConnection:
    """Delegates to a real connection but makes ``commit()`` fail."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def commit(self) -> None:
        raise sqlite3.OperationalError("simulated commit failure")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


_WRITERS: dict[str, Callable[[Database], object]] = {
    "replace_results": lambda db: db.remindarr_replace_results(
        [_series(5)], [_episode(51, 5)]
    ),
    # Baselines series 2 and adds episode 13 as pending.
    "reconcile": lambda db: db.remindarr_notify_reconcile(
        [1, 2], [(11, 1), (12, 1), (13, 1), (21, 2)], now=_LATER
    ),
    "mark_announced": lambda db: db.remindarr_notify_mark_announced([12]),
    "reset": lambda db: db.remindarr_notify_reset(),
}


def _remindarr_snapshot(db: Database) -> tuple[Any, ...]:
    return (
        _notify_rows(db),
        _baselined(db),
        db.remindarr_series_rows(),
        db.remindarr_episode_rows(),
    )


@pytest.mark.parametrize("writer", sorted(_WRITERS))
def test_failed_commit_rolls_back_so_a_later_write_cannot_persist_it(
    db: Database, writer: str
) -> None:
    db.remindarr_replace_results([_series(1)], [_episode(11, 1)])
    db.remindarr_notify_reconcile([1], [(11, 1)], now=_NOW)
    db.remindarr_notify_reconcile([1], [(11, 1), (12, 1)], now=_NOW)
    before = _remindarr_snapshot(db)
    real = db._conn
    db._conn = _FailingCommitConnection(real)  # type: ignore[assignment]
    try:
        with pytest.raises(sqlite3.OperationalError, match="commit failure"):
            _WRITERS[writer](db)
    finally:
        db._conn = real
    # The failed transaction was rolled back, not left open on the shared
    # connection, so the next successful commit cannot persist its changes.
    assert not real.in_transaction
    db.remindarr_set_notify_state(last_error=None, last_sent_at=_LATER)
    assert _remindarr_snapshot(db) == before


def test_notify_state_defaults_and_round_trips(db: Database) -> None:
    assert db.remindarr_notify_state() == {"last_error": None, "last_sent_at": None}
    db.remindarr_set_notify_state(
        last_error="Telegram rejected the bot token", last_sent_at=_NOW
    )
    assert db.remindarr_notify_state() == {
        "last_error": "Telegram rejected the bot token",
        "last_sent_at": _NOW,
    }


@pytest.mark.parametrize("raw", ["{not json", "[1, 2]", '{"last_error": 5}'])
def test_corrupt_notify_state_reads_as_empty(db: Database, raw: str) -> None:
    db.app_state_set(NOTIFY_STATE_KEY, raw)
    assert db.remindarr_notify_state() == {"last_error": None, "last_sent_at": None}
