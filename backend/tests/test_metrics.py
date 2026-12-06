"""Tests for shared Prometheus metric helpers."""

from __future__ import annotations

import pytest

from core.app_metrics import (
    cleanarr_file_actions_total,
    cleanarr_health_warnings,
    cleanarr_removals_total,
    cleanarr_runs_total,
    cleanarr_strikes_total,
    deletarr_deleted_items_total,
    deletarr_freed_bytes_total,
    deletarr_scan_results,
    findarr_hourly_capacity_remaining,
    findarr_runs_total,
    findarr_searches_total,
    initialise_metrics,
    observe_scheduler_job,
    record_cleanarr_file_actions,
    record_cleanarr_removal,
    record_cleanarr_run,
    record_cleanarr_strike,
    record_deletarr_delete,
    record_deletarr_scan,
    record_findarr_run,
    record_findarr_search,
    record_remindarr_notification,
    record_sync_run,
    remindarr_notifications_total,
    scheduler_job_runs_total,
    service_status,
    sync_runs_total,
    update_cleanarr_health_warnings,
    update_findarr_capacity,
    update_service_metrics,
)


def _counter_value(metric, *labels: str) -> float:
    return metric.labels(*labels)._value.get()


def test_sync_and_service_metrics_update() -> None:
    before = _counter_value(sync_runs_total, "manual", "success")
    record_sync_run(trigger="manual", status="success", duration_seconds=0.01)
    assert _counter_value(sync_runs_total, "manual", "success") == before + 1

    update_service_metrics("trakt", ok=True, checked_at=123)
    assert service_status.labels("trakt")._value.get() == 1


def test_initialise_metrics_includes_plex_service_label() -> None:
    initialise_metrics()
    assert service_status.labels("plex")._value.get() == 0
    update_service_metrics("plex", ok=True, checked_at=123)
    assert service_status.labels("plex")._value.get() == 1


def test_initialise_metrics_includes_telegram_and_notification_labels() -> None:
    initialise_metrics()
    assert service_status.labels("telegram")._value.get() == 0
    before = remindarr_notifications_total.labels("sent")._value.get()
    record_remindarr_notification(status="sent")
    assert remindarr_notifications_total.labels("sent")._value.get() == before + 1
    assert remindarr_notifications_total.labels("error")._value.get() >= 0


@pytest.mark.asyncio
async def test_scheduler_job_metrics_update() -> None:
    before = _counter_value(scheduler_job_runs_total, "findarr_poll", "success")

    async def job() -> str:
        return "done"

    assert await observe_scheduler_job("findarr_poll", job) == "done"
    assert (
        _counter_value(scheduler_job_runs_total, "findarr_poll", "success")
        == before + 1
    )


@pytest.mark.asyncio
async def test_scheduler_job_metrics_record_error_and_reraise() -> None:
    before = _counter_value(scheduler_job_runs_total, "findarr_poll", "error")

    async def job() -> str:
        raise RuntimeError("job boom")

    with pytest.raises(RuntimeError, match="job boom"):
        await observe_scheduler_job("findarr_poll", job)
    assert (
        _counter_value(scheduler_job_runs_total, "findarr_poll", "error") == before + 1
    )


def test_findarr_metrics_update() -> None:
    run_before = _counter_value(findarr_runs_total, "sonarr", "completed")
    search_before = _counter_value(
        findarr_searches_total, "sonarr", "missing", "success"
    )

    record_findarr_run(app="sonarr", status="completed")
    record_findarr_search(app="sonarr", mode="missing", status="success")
    update_findarr_capacity(12)

    assert _counter_value(findarr_runs_total, "sonarr", "completed") == run_before + 1
    assert (
        _counter_value(findarr_searches_total, "sonarr", "missing", "success")
        == search_before + 1
    )
    assert findarr_hourly_capacity_remaining._value.get() == 12


def test_deletarr_metrics_update() -> None:
    deleted_before = _counter_value(deletarr_deleted_items_total, "movies", "success")
    failed_before = _counter_value(deletarr_deleted_items_total, "movies", "failed")
    freed_before = _counter_value(deletarr_freed_bytes_total, "movies")

    record_deletarr_scan(
        library="movies", mode="arr", status="success", results_count=4
    )
    record_deletarr_delete(library="movies", deleted=2, failed=1, freed_bytes=2048)

    assert deletarr_scan_results.labels("movies", "arr")._value.get() == 4
    assert (
        _counter_value(deletarr_deleted_items_total, "movies", "success")
        == deleted_before + 2
    )
    assert (
        _counter_value(deletarr_deleted_items_total, "movies", "failed")
        == failed_before + 1
    )
    assert _counter_value(deletarr_freed_bytes_total, "movies") == freed_before + 2048


def test_cleanarr_metrics_update() -> None:
    run_before = _counter_value(cleanarr_runs_total, "completed")
    strike_before = _counter_value(cleanarr_strikes_total, "sonarr", "failed_import")
    live_before = _counter_value(
        cleanarr_removals_total, "radarr", "failed_download", "live"
    )
    dry_before = _counter_value(
        cleanarr_removals_total, "radarr", "failed_download", "dry_run"
    )
    quarantine_before = _counter_value(
        cleanarr_file_actions_total, "quarantine", "dry_run"
    )
    purge_before = _counter_value(cleanarr_file_actions_total, "purge", "live")

    record_cleanarr_run(status="completed")
    record_cleanarr_strike(app="sonarr", reason="failed_import")
    record_cleanarr_removal(app="radarr", reason="failed_download", dry_run=False)
    record_cleanarr_removal(app="radarr", reason="failed_download", dry_run=True)
    record_cleanarr_file_actions(action="quarantine", count=3, dry_run=True)
    record_cleanarr_file_actions(action="purge", count=0, dry_run=False)
    update_cleanarr_health_warnings(-2)
    assert cleanarr_health_warnings._value.get() == 0
    update_cleanarr_health_warnings(4)

    assert _counter_value(cleanarr_runs_total, "completed") == run_before + 1
    assert (
        _counter_value(cleanarr_strikes_total, "sonarr", "failed_import")
        == strike_before + 1
    )
    assert (
        _counter_value(cleanarr_removals_total, "radarr", "failed_download", "live")
        == live_before + 1
    )
    assert (
        _counter_value(cleanarr_removals_total, "radarr", "failed_download", "dry_run")
        == dry_before + 1
    )
    assert (
        _counter_value(cleanarr_file_actions_total, "quarantine", "dry_run")
        == quarantine_before + 3
    )
    assert _counter_value(cleanarr_file_actions_total, "purge", "live") == purge_before
    assert cleanarr_health_warnings._value.get() == 4

    # Re-initialising resets the gauge and keeps every closed label set.
    initialise_metrics()
    assert cleanarr_health_warnings._value.get() == 0
    labels = {
        sample.labels["action"]
        for metric in cleanarr_file_actions_total.collect()
        for sample in metric.samples
    }
    assert labels == {"malware_delete", "quarantine", "purge"}
