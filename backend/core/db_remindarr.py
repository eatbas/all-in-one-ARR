"""Remindarr results and run-state persistence.

Mixed into :class:`core.db.Database`, which owns the SQLite connection and the
process-level lock. A refresh replaces both result tables in one transaction,
so a failed or partial run can never leave the page with a half-written set:
readers see either the previous results or the new ones.

The run state (last success, last attempt, last error and the selected tags
Sonarr no longer reported) is a small JSON document kept in ``app_state`` under
:data:`RUN_STATE_KEY` rather than a single-row table.

Telegram notification bookkeeping lives in ``remindarr_notify_series`` (the
tracked series already baselined) and ``remindarr_notify_episodes`` (each
unwatched episode's ``announced`` or ``pending`` state), reconciled in one
transaction by :meth:`RemindarrMixin.remindarr_notify_reconcile`. The notify
state (last send error and last send time) is a JSON document under
:data:`NOTIFY_STATE_KEY`.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

RUN_STATE_KEY = "remindarr_run_state"
NOTIFY_STATE_KEY = "remindarr_notify_state"

_SERIES_COLUMNS = (
    "series_id",
    "series_title",
    "series_slug",
    "tvdb_id",
    "plex_match",
    "episodes_not_in_plex",
    "latest_added_at",
)
_EPISODE_COLUMNS = (
    "episode_id",
    "series_id",
    "episode_file_id",
    "season_number",
    "episode_number",
    "title",
    "air_date_utc",
    "added_at",
)


def _empty_run_state() -> dict[str, Any]:
    """Return the run state of a module that has never refreshed."""
    return {
        "last_success_at": None,
        "last_attempt_at": None,
        "last_error": None,
        "missing_tag_ids": [],
    }


def _empty_notify_state() -> dict[str, str | None]:
    """Return the notify state before any Telegram send was attempted."""
    return {"last_error": None, "last_sent_at": None}


def _load_json_object(raw: str | None) -> dict[str, Any] | None:
    """Parse a stored JSON object; a missing, corrupt or non-object value is ``None``."""
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _optional_text(value: Any) -> str | None:
    """Return ``value`` when it is a string, else ``None``."""
    return value if isinstance(value, str) else None


def _tag_id_list(value: Any) -> list[int]:
    """Return the positive integer entries of a JSON list (bools excluded)."""
    if not isinstance(value, list):
        return []
    return [
        entry
        for entry in value
        if isinstance(entry, int) and not isinstance(entry, bool) and entry > 0
    ]


def _insert_sql(table: str, columns: tuple[str, ...]) -> str:
    """Build a parameterised ``INSERT`` for fixed, trusted column names."""
    placeholders = ", ".join("?" for _ in columns)
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"


class RemindarrMixin:
    """``remindarr_*`` helpers; requires ``_conn``, ``_lock`` and ``app_state_*``."""

    _conn: sqlite3.Connection
    _lock: threading.Lock

    if TYPE_CHECKING:  # pragma: no cover

        def app_state_get(self, key: str) -> str | None: ...

        def app_state_set(self, key: str, value: str) -> None: ...

    @contextmanager
    def _write_transaction(self) -> Iterator[sqlite3.Connection]:
        """Hold the lock for one write transaction, committed or rolled back.

        The ``COMMIT`` itself is inside the rollback handling: if it fails, the
        transaction is rolled back before the error is re-raised, so the shared
        connection is never left inside an open transaction whose changes a
        later, unrelated commit could persist.
        """
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def remindarr_replace_results(
        self,
        series_rows: Iterable[dict[str, Any]],
        episode_rows: Iterable[dict[str, Any]],
    ) -> None:
        """Replace every stored series and episode row in one transaction.

        Each row is a dict keyed by the table's column names. Any error rolls
        the transaction back and re-raises, leaving the previous results intact.
        """
        series_values = [
            tuple(row[column] for column in _SERIES_COLUMNS) for row in series_rows
        ]
        episode_values = [
            tuple(row[column] for column in _EPISODE_COLUMNS) for row in episode_rows
        ]
        with self._write_transaction() as conn:
            conn.execute("DELETE FROM remindarr_episodes")
            conn.execute("DELETE FROM remindarr_series")
            conn.executemany(
                _insert_sql("remindarr_series", _SERIES_COLUMNS), series_values
            )
            conn.executemany(
                _insert_sql("remindarr_episodes", _EPISODE_COLUMNS), episode_values
            )

    def remindarr_series_rows(self) -> list[dict[str, Any]]:
        """Return every stored tracked-series row, ordered by series id."""
        rows = self._conn.execute(
            f"SELECT {', '.join(_SERIES_COLUMNS)} FROM remindarr_series "
            "ORDER BY series_id"
        ).fetchall()
        return [dict(row) for row in rows]

    def remindarr_episode_rows(self) -> list[dict[str, Any]]:
        """Return every stored unwatched-episode row, ordered by episode id."""
        rows = self._conn.execute(
            f"SELECT {', '.join(_EPISODE_COLUMNS)} FROM remindarr_episodes "
            "ORDER BY episode_id"
        ).fetchall()
        return [dict(row) for row in rows]

    def remindarr_counts(self) -> dict[str, int]:
        """Return the stored unwatched-episode and series counts.

        ``series_with_unwatched`` counts the series that have at least one
        unwatched episode (the page's series groups).
        """
        episodes = self._conn.execute(
            "SELECT COUNT(*) AS unwatched, "
            "COUNT(DISTINCT series_id) AS series_with_unwatched "
            "FROM remindarr_episodes"
        ).fetchone()
        series = self._conn.execute(
            "SELECT COUNT(*) AS tracked, "
            "COALESCE(SUM(plex_match != 'matched'), 0) AS unmatched "
            "FROM remindarr_series"
        ).fetchone()
        return {
            "unwatched": int(episodes["unwatched"]),
            "series_with_unwatched": int(episodes["series_with_unwatched"]),
            "tracked_series": int(series["tracked"]),
            "unmatched_series": int(series["unmatched"]),
        }

    def remindarr_run_state(self) -> dict[str, Any]:
        """Return the persisted run state; a missing or corrupt value reads as empty."""
        state = _empty_run_state()
        data = _load_json_object(self.app_state_get(RUN_STATE_KEY))
        if data is None:
            return state
        for key in ("last_success_at", "last_attempt_at", "last_error"):
            state[key] = _optional_text(data.get(key))
        state["missing_tag_ids"] = _tag_id_list(data.get("missing_tag_ids"))
        return state

    def remindarr_set_run_state(
        self,
        *,
        last_success_at: str | None,
        last_attempt_at: str | None,
        last_error: str | None,
        missing_tag_ids: list[int],
    ) -> None:
        """Persist the full run state (every field is written each time)."""
        self.app_state_set(
            RUN_STATE_KEY,
            json.dumps(
                {
                    "last_success_at": last_success_at,
                    "last_attempt_at": last_attempt_at,
                    "last_error": last_error,
                    "missing_tag_ids": list(missing_tag_ids),
                }
            ),
        )

    # ---- Telegram notifications ----

    def remindarr_notify_reconcile(
        self,
        tracked_series_ids: Iterable[int],
        unwatched: Iterable[tuple[int, int]],
        *,
        now: str,
    ) -> list[int]:
        """Reconcile the notify tables with one refresh and return pending ids.

        ``unwatched`` holds the refresh's ``(episode_id, series_id)`` pairs. In
        one transaction (rolled back and re-raised on any error, including a
        failed commit):

        1. rows of series no longer tracked are deleted, so a series that
           returns later is baselined again;
        2. tracked series not yet baselined are recorded, and their current
           unwatched episodes are stored as ``announced`` (silent baseline);
        3. unseen unwatched episodes of already baselined series are stored as
           ``pending``;
        4. ``pending`` rows whose episode is no longer unwatched (watched or
           deleted before it could be sent) are deleted;
        5. ``announced`` rows of tracked series are kept even when the episode
           is no longer unwatched, so a reappearing episode is not re-sent.

        Returns the ids of the ``pending`` episodes, every one of which is in
        ``unwatched``, ordered by episode id.
        """
        tracked = set(tracked_series_ids)
        current = dict(unwatched)
        with self._write_transaction() as conn:
            known = self._notify_ids("SELECT series_id FROM remindarr_notify_series")
            stored_series = self._notify_ids(
                "SELECT DISTINCT series_id FROM remindarr_notify_episodes"
            )
            gone = [(series_id,) for series_id in (known | stored_series) - tracked]
            conn.executemany(
                "DELETE FROM remindarr_notify_episodes WHERE series_id=?", gone
            )
            conn.executemany(
                "DELETE FROM remindarr_notify_series WHERE series_id=?", gone
            )
            baseline = tracked - known
            conn.executemany(
                "INSERT INTO remindarr_notify_series (series_id, baselined_at) "
                "VALUES (?, ?)",
                [(series_id, now) for series_id in sorted(baseline)],
            )
            conn.executemany(
                "INSERT OR IGNORE INTO remindarr_notify_episodes "
                "(episode_id, series_id, state, first_seen_at) VALUES (?, ?, ?, ?)",
                [
                    (
                        episode_id,
                        series_id,
                        "announced" if series_id in baseline else "pending",
                        now,
                    )
                    for episode_id, series_id in sorted(current.items())
                    if series_id in tracked
                ],
            )
            pending = self._notify_ids(
                "SELECT episode_id FROM remindarr_notify_episodes WHERE state='pending'"
            )
            conn.executemany(
                "DELETE FROM remindarr_notify_episodes WHERE episode_id=?",
                [(episode_id,) for episode_id in pending if episode_id not in current],
            )
        return sorted(episode_id for episode_id in pending if episode_id in current)

    def _notify_ids(self, sql: str) -> set[int]:
        """Return the integer first column of a fixed, trusted ``SELECT``."""
        return {int(row[0]) for row in self._conn.execute(sql).fetchall()}

    def remindarr_notify_mark_announced(self, episode_ids: Iterable[int]) -> None:
        """Mark ``pending`` episodes as ``announced`` after a successful send."""
        values = [(episode_id,) for episode_id in episode_ids]
        with self._write_transaction() as conn:
            conn.executemany(
                "UPDATE remindarr_notify_episodes SET state='announced' "
                "WHERE episode_id=? AND state='pending'",
                values,
            )

    def remindarr_notify_reset(self) -> None:
        """Forget every baseline, episode state and the notify state.

        Called when notifications are switched on, so the next refresh
        baselines everything silently and a new failure streak is logged.
        """
        with self._write_transaction() as conn:
            conn.execute("DELETE FROM remindarr_notify_episodes")
            conn.execute("DELETE FROM remindarr_notify_series")
            conn.execute("DELETE FROM app_state WHERE key=?", (NOTIFY_STATE_KEY,))

    def remindarr_notify_state(self) -> dict[str, str | None]:
        """Return the notify state; a missing or corrupt value reads as empty."""
        state = _empty_notify_state()
        data = _load_json_object(self.app_state_get(NOTIFY_STATE_KEY))
        if data is None:
            return state
        for key in state:
            state[key] = _optional_text(data.get(key))
        return state

    def remindarr_set_notify_state(
        self, *, last_error: str | None, last_sent_at: str | None
    ) -> None:
        """Persist the full notify state (both fields are written each time)."""
        self.app_state_set(
            NOTIFY_STATE_KEY,
            json.dumps({"last_error": last_error, "last_sent_at": last_sent_at}),
        )
