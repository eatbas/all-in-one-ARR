"""Remindarr Telegram notifier: announce newly found unwatched episodes.

Runs at the end of every successful refresh, inside the refresh gate and after
the results and run state were stored (so it is never inside a database
transaction). While "Send Telegram notifications" is off it does nothing at
all: no Telegram call and no notify-table writes.

While it is on, each refresh reconciles the notify tables (see
:meth:`core.db_remindarr.RemindarrMixin.remindarr_notify_reconcile`): a series
seen for the first time is baselined silently, and only episodes found after
that are ``pending``. The pending episodes still unwatched are sent as one
message; a failed send keeps them pending for the next refresh. A
:class:`TelegramClientError` never escapes: the refresh's outcome, run state
and stored results are unaffected by Telegram.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.app_metrics import record_remindarr_notification
from core.clients.telegram import TelegramClientError
from core.logging import get_logger
from core.timefmt import utcnow_iso
from modules.remindarr.matching import order_groups
from modules.remindarr.models import ReminderEpisode, TrackedSeries
from modules.remindarr.telegram_message import build_message

if TYPE_CHECKING:  # pragma: no cover
    from core.context import AppContext

_log = get_logger("remindarr.notifier")


class RemindarrNotifier:
    """Sends Remindarr's per-refresh Telegram message for one app process."""

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx

    async def notify(
        self,
        tracked: list[TrackedSeries],
        reminders: list[ReminderEpisode],
        total_unwatched: int,
    ) -> None:
        """Reconcile notify state with one refresh and send what is new.

        ``tracked`` and ``reminders`` are the refresh's tracked series and
        unwatched episodes; ``total_unwatched`` is shown in the footer. With
        Telegram not configured the state is still reconciled, but nothing is
        sent and no error is recorded, so new episodes stay pending until a bot
        is set up.
        """
        if not self._ctx.settings_store.remindarr_settings()["notify_telegram"]:
            return
        pending_ids = set(
            self._ctx.db.remindarr_notify_reconcile(
                [series.series_id for series in tracked],
                [(episode.episode_id, episode.series_id) for episode in reminders],
                now=utcnow_iso(),
            )
        )
        if not pending_ids or not self._ctx.telegram.configured:
            return
        pending = [
            episode for episode in reminders if episode.episode_id in pending_ids
        ]
        text = build_message(_pending_groups(tracked, pending), total_unwatched)
        try:
            await self._ctx.telegram.send_message(text)
        except TelegramClientError as exc:
            self._record_failure(str(exc))
            return
        # Every pending episode is announced, including any the message
        # truncated into "…and N more episodes".
        self._ctx.db.remindarr_notify_mark_announced(sorted(pending_ids))
        self._record_sent(len(pending))

    def _record_failure(self, error: str) -> None:
        """Keep the episodes pending and log only the first failure of a streak."""
        previous = self._ctx.db.remindarr_notify_state()
        self._ctx.db.remindarr_set_notify_state(
            last_error=error, last_sent_at=previous["last_sent_at"]
        )
        record_remindarr_notification(status="error")
        _log.warning("Remindarr Telegram notification failed: %s", error)
        if previous["last_error"] is None:
            self._ctx.db.add_activity("Remindarr Telegram notification failed", error)

    def _record_sent(self, episode_count: int) -> None:
        """Clear the error, log recovery after a failure streak, and log the send."""
        previous = self._ctx.db.remindarr_notify_state()
        self._ctx.db.remindarr_set_notify_state(
            last_error=None, last_sent_at=utcnow_iso()
        )
        record_remindarr_notification(status="sent")
        detail = f"{episode_count} new episode(s)"
        if previous["last_error"] is not None:
            self._ctx.db.add_activity(
                "Remindarr Telegram notifications recovered", detail
            )
        self._ctx.db.add_activity("Remindarr Telegram notification sent", detail)


def _pending_groups(
    tracked: list[TrackedSeries], pending: list[ReminderEpisode]
) -> list[tuple[TrackedSeries, list[ReminderEpisode]]]:
    """Group the pending episodes under their series, in display order."""
    by_series: dict[int, list[ReminderEpisode]] = {}
    for episode in pending:
        by_series.setdefault(episode.series_id, []).append(episode)
    return order_groups(
        (series, by_series[series.series_id])
        for series in tracked
        if series.series_id in by_series
    )
