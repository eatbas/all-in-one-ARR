"""Prometheus metrics shared across All-in-One ARR features."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from time import perf_counter, time

from prometheus_client import Counter, Gauge, Histogram

sync_runs_total = Counter(
    "aio_arr_sync_runs_total",
    "List-Syncarr runs by trigger and outcome",
    ("trigger", "status"),
)
sync_run_duration_seconds = Histogram(
    "aio_arr_sync_run_duration_seconds",
    "List-Syncarr run duration in seconds",
    ("trigger", "status"),
)
sync_last_success_timestamp_seconds = Gauge(
    "aio_arr_sync_last_success_timestamp_seconds",
    "Unix timestamp of the last successful List-Syncarr run",
)

service_status = Gauge(
    "aio_arr_service_status",
    "Integration health status: 1 for OK, 0 for failing or unknown",
    ("service",),
)
service_last_check_timestamp_seconds = Gauge(
    "aio_arr_service_last_check_timestamp_seconds",
    "Unix timestamp of the last integration health check",
    ("service",),
)

scheduler_job_runs_total = Counter(
    "aio_arr_scheduler_job_runs_total",
    "Scheduled job executions by job id and outcome",
    ("job_id", "status"),
)
scheduler_job_last_run_timestamp_seconds = Gauge(
    "aio_arr_scheduler_job_last_run_timestamp_seconds",
    "Unix timestamp of the last scheduled job execution",
    ("job_id", "status"),
)
scheduler_job_duration_seconds = Histogram(
    "aio_arr_scheduler_job_duration_seconds",
    "Scheduled job execution duration in seconds",
    ("job_id", "status"),
)

findarr_runs_total = Counter(
    "aio_arr_findarr_runs_total",
    "Findarr runs by app scope and outcome",
    ("app", "status"),
)
findarr_searches_total = Counter(
    "aio_arr_findarr_searches_total",
    "Findarr search commands by app, mode, and outcome",
    ("app", "mode", "status"),
)
findarr_search_outcomes_total = Counter(
    "aio_arr_findarr_search_outcomes_total",
    "Resolved Findarr search outcomes reported by Sonarr/Radarr",
    ("app", "mode", "outcome"),
)
findarr_hourly_capacity_remaining = Gauge(
    "aio_arr_findarr_hourly_capacity_remaining",
    "Remaining Findarr search capacity in the current hour",
)

deletarr_scans_total = Counter(
    "aio_arr_deletarr_scans_total",
    "Deletarr scans by library, scan mode, and outcome",
    ("library", "mode", "status"),
)
deletarr_scan_results = Gauge(
    "aio_arr_deletarr_scan_results",
    "Number of Deletarr scan candidates by library and scan mode",
    ("library", "mode"),
)
deletarr_deleted_items_total = Counter(
    "aio_arr_deletarr_deleted_items_total",
    "Deletarr deletion results by library and outcome",
    ("library", "status"),
)
deletarr_freed_bytes_total = Counter(
    "aio_arr_deletarr_freed_bytes_total",
    "Bytes freed by Deletarr deletions",
    ("library",),
)

languagarr_scans_total = Counter(
    "aio_arr_languagarr_scans_total",
    "Languagarr anime audio scans by outcome",
    ("status",),
)
languagarr_noncompliant_files = Gauge(
    "aio_arr_languagarr_noncompliant_files",
    "Anime episode files without a target-language audio track, by verdict",
    ("verdict",),
)
languagarr_searches_total = Counter(
    "aio_arr_languagarr_searches_total",
    "Languagarr replacement searches by outcome",
    ("status",),
)
languagarr_deletes_total = Counter(
    "aio_arr_languagarr_deletes_total",
    "Languagarr reviewed episode-file deletions by outcome",
    ("status",),
)

cleanarr_runs_total = Counter(
    "aio_arr_cleanarr_runs_total",
    "Cleanarr runs by outcome",
    ("status",),
)
cleanarr_strikes_total = Counter(
    "aio_arr_cleanarr_strikes_total",
    "Strikes Cleanarr gave stuck Sonarr/Radarr queue items, by reason",
    ("app", "reason"),
)
cleanarr_removals_total = Counter(
    "aio_arr_cleanarr_removals_total",
    "Cleanarr queue removals (live) and would-be removals (dry run)",
    ("app", "reason", "mode"),
)
cleanarr_file_actions_total = Counter(
    "aio_arr_cleanarr_file_actions_total",
    "Cleanarr malware deletions, quarantine moves and purges",
    ("action", "mode"),
)
cleanarr_health_warnings = Gauge(
    "aio_arr_cleanarr_health_warnings",
    "Cleanarr health warnings from the last run",
)

remindarr_runs_total = Counter(
    "aio_arr_remindarr_runs_total",
    "Remindarr refreshes by outcome",
    ("status",),
)
remindarr_unwatched_episodes = Gauge(
    "aio_arr_remindarr_unwatched_episodes",
    "Downloaded episodes of tagged Sonarr series the Plex token owner has not watched",
)
remindarr_unmatched_series = Gauge(
    "aio_arr_remindarr_unmatched_series",
    "Tagged Sonarr series Remindarr could not match to a Plex show",
)
remindarr_notifications_total = Counter(
    "aio_arr_remindarr_notifications_total",
    "Remindarr Telegram notification sends by outcome",
    ("status",),
)

# Closed Remindarr run outcomes: ``skipped`` is a run while disabled.
REMINDARR_RUN_STATUSES = ("success", "error", "skipped")
# Closed Remindarr Telegram notification outcomes.
REMINDARR_NOTIFICATION_STATUSES = ("sent", "error")

# Closed Cleanarr label values, initialised so dashboards see zero series.
CLEANARR_RUN_STATUSES = ("completed", "skipped", "error")
CLEANARR_APPS = ("sonarr", "radarr")
CLEANARR_REASONS = ("failed_import", "failed_download")
CLEANARR_MODES = ("live", "dry_run")
CLEANARR_FILE_ACTIONS = ("malware_delete", "quarantine", "purge")


def initialise_metrics() -> None:
    """Initialise known low-cardinality metric label sets."""
    for trigger in ("scheduled", "manual"):
        for status in ("success", "error", "skipped"):
            sync_runs_total.labels(trigger, status)
            sync_run_duration_seconds.labels(trigger, status)
    for service in (
        "trakt",
        "seer",
        "sonarr",
        "radarr",
        "tmdb",
        "omdb",
        "sabnzbd",
        "qbittorrent",
        "plex",
        "telegram",
    ):
        service_status.labels(service).set(0)
        service_last_check_timestamp_seconds.labels(service).set(0)
    for job_id in (
        "list_syncarr_poll",
        "bandwidth_control",
        "findarr_poll",
        "languagarr_poll",
        "cleanarr_poll",
        "remindarr_poll",
        "trending_sync",
        "poster_cache_churn",
    ):
        for status in ("success", "error"):
            scheduler_job_runs_total.labels(job_id, status)
            scheduler_job_last_run_timestamp_seconds.labels(job_id, status).set(0)
            scheduler_job_duration_seconds.labels(job_id, status)
    for app in ("all", "sonarr", "radarr"):
        for status in ("completed", "skipped", "error"):
            findarr_runs_total.labels(app, status)
    for app in ("sonarr", "radarr"):
        for mode in ("missing", "upgrade"):
            for status in ("success", "error"):
                findarr_searches_total.labels(app, mode, status)
            for outcome in ("grabbed", "not_found", "failed", "unknown"):
                findarr_search_outcomes_total.labels(app, mode, outcome)
    for library in ("movies", "tv"):
        deletarr_freed_bytes_total.labels(library)
        for status in ("success", "failed"):
            deletarr_deleted_items_total.labels(library, status)
        for mode in ("heuristic", "arr"):
            deletarr_scan_results.labels(library, mode).set(0)
            for status in ("success", "error"):
                deletarr_scans_total.labels(library, mode, status)
    for status in ("success", "error"):
        languagarr_scans_total.labels(status)
        languagarr_searches_total.labels(status)
        languagarr_deletes_total.labels(status)
    for verdict in ("missing_language", "unknown"):
        languagarr_noncompliant_files.labels(verdict).set(0)
    _initialise_cleanarr_metrics()
    _initialise_remindarr_metrics()


def _initialise_remindarr_metrics() -> None:
    """Initialise Remindarr's closed label set and zero its gauges."""
    for status in REMINDARR_RUN_STATUSES:
        remindarr_runs_total.labels(status)
    for status in REMINDARR_NOTIFICATION_STATUSES:
        remindarr_notifications_total.labels(status)
    remindarr_unwatched_episodes.set(0)
    remindarr_unmatched_series.set(0)


def _initialise_cleanarr_metrics() -> None:
    """Initialise Cleanarr's closed label sets."""
    for status in CLEANARR_RUN_STATUSES:
        cleanarr_runs_total.labels(status)
    for app in CLEANARR_APPS:
        for reason in CLEANARR_REASONS:
            cleanarr_strikes_total.labels(app, reason)
            for mode in CLEANARR_MODES:
                cleanarr_removals_total.labels(app, reason, mode)
    for action in CLEANARR_FILE_ACTIONS:
        for mode in CLEANARR_MODES:
            cleanarr_file_actions_total.labels(action, mode)
    cleanarr_health_warnings.set(0)


def record_sync_run(*, trigger: str, status: str, duration_seconds: float) -> None:
    """Record one List-Syncarr run."""
    sync_runs_total.labels(trigger, status).inc()
    sync_run_duration_seconds.labels(trigger, status).observe(duration_seconds)
    if status == "success":
        sync_last_success_timestamp_seconds.set(time())


def update_service_metrics(
    name: str, *, ok: bool, checked_at: float | None = None
) -> None:
    """Update cached health metrics for one integration."""
    service_status.labels(name).set(1 if ok else 0)
    service_last_check_timestamp_seconds.labels(name).set(checked_at or time())


async def observe_scheduler_job[T](job_id: str, job: Callable[[], Awaitable[T]]) -> T:
    """Run ``job`` and record bounded scheduler metrics around it."""
    started = perf_counter()
    status = "success"
    try:
        return await job()
    except Exception:
        status = "error"
        raise
    finally:
        duration = perf_counter() - started
        scheduler_job_runs_total.labels(job_id, status).inc()
        scheduler_job_duration_seconds.labels(job_id, status).observe(duration)
        scheduler_job_last_run_timestamp_seconds.labels(job_id, status).set(time())


def record_findarr_run(*, app: str, status: str) -> None:
    """Record one Findarr run outcome."""
    findarr_runs_total.labels(app, status).inc()


def record_findarr_search(*, app: str, mode: str, status: str) -> None:
    """Record one attempted Findarr search command."""
    findarr_searches_total.labels(app, mode, status).inc()


def record_findarr_outcome(*, app: str, mode: str, outcome: str) -> None:
    """Record the resolved outcome of one Findarr search command."""
    findarr_search_outcomes_total.labels(app, mode, outcome).inc()


def update_findarr_capacity(remaining: int) -> None:
    """Set the current remaining Findarr hourly capacity."""
    findarr_hourly_capacity_remaining.set(max(0, remaining))


def record_deletarr_scan(
    *, library: str, mode: str, status: str, results_count: int | None = None
) -> None:
    """Record a Deletarr scan outcome."""
    deletarr_scans_total.labels(library, mode, status).inc()
    if results_count is not None:
        deletarr_scan_results.labels(library, mode).set(results_count)


def record_deletarr_delete(
    *, library: str, deleted: int, failed: int, freed_bytes: int
) -> None:
    """Record Deletarr deletion counters."""
    if deleted:
        deletarr_deleted_items_total.labels(library, "success").inc(deleted)
    if failed:
        deletarr_deleted_items_total.labels(library, "failed").inc(failed)
    if freed_bytes:
        deletarr_freed_bytes_total.labels(library).inc(freed_bytes)


def record_languagarr_scan(
    *, status: str, verdict_counts: dict[str, int] | None = None
) -> None:
    """Record a Languagarr scan outcome and, on success, the per-verdict counts."""
    languagarr_scans_total.labels(status).inc()
    for verdict, count in (verdict_counts or {}).items():
        languagarr_noncompliant_files.labels(verdict).set(count)


def record_languagarr_searches(*, succeeded: int, failed: int) -> None:
    """Record Languagarr replacement-search outcomes."""
    if succeeded:
        languagarr_searches_total.labels("success").inc(succeeded)
    if failed:
        languagarr_searches_total.labels("error").inc(failed)


def record_languagarr_deletes(*, deleted: int, failed: int) -> None:
    """Record Languagarr reviewed-deletion outcomes."""
    if deleted:
        languagarr_deletes_total.labels("success").inc(deleted)
    if failed:
        languagarr_deletes_total.labels("error").inc(failed)


def record_cleanarr_run(*, status: str) -> None:
    """Record one Cleanarr run outcome."""
    cleanarr_runs_total.labels(status).inc()


def record_cleanarr_strike(*, app: str, reason: str) -> None:
    """Record one strike given to a queue item."""
    cleanarr_strikes_total.labels(app, reason).inc()


def record_cleanarr_removal(*, app: str, reason: str, dry_run: bool) -> None:
    """Record one queue removal, or one would-be removal in dry run."""
    cleanarr_removals_total.labels(app, reason, "dry_run" if dry_run else "live").inc()


def record_cleanarr_file_actions(*, action: str, count: int, dry_run: bool) -> None:
    """Record ``count`` file actions of one kind (no-op for zero)."""
    if count:
        cleanarr_file_actions_total.labels(
            action, "dry_run" if dry_run else "live"
        ).inc(count)


def update_cleanarr_health_warnings(count: int) -> None:
    """Set the number of Cleanarr health warnings from the last run."""
    cleanarr_health_warnings.set(max(0, count))


def record_remindarr_run(*, status: str) -> None:
    """Record one Remindarr refresh outcome (``success``/``error``/``skipped``)."""
    remindarr_runs_total.labels(status).inc()


def record_remindarr_notification(*, status: str) -> None:
    """Record one Remindarr Telegram send outcome (``sent``/``error``)."""
    remindarr_notifications_total.labels(status).inc()


def update_remindarr_counts(*, unwatched: int, unmatched_series: int) -> None:
    """Set the Remindarr gauges from the stored results."""
    remindarr_unwatched_episodes.set(max(0, unwatched))
    remindarr_unmatched_series.set(max(0, unmatched_series))


initialise_metrics()
