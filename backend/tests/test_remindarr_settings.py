"""Tests for Remindarr settings normalisation and persistence."""

from __future__ import annotations

import json

import pytest

from core.settings_normalisers import (
    DEFAULT_REMINDARR_SETTINGS,
    REMINDARR_SERIES_PICKS_MAX,
    REMINDARR_TAG_IDS_MAX,
    normalise_remindarr_settings,
)
from core.settings_store import SettingsStore


def test_defaults_are_safe() -> None:
    assert normalise_remindarr_settings() == DEFAULT_REMINDARR_SETTINGS
    assert DEFAULT_REMINDARR_SETTINGS == {
        "enabled": False,
        "interval_minutes": 60,
        "tag_ids": [],
        "series_picks": [],
        "monitored_only": True,
        "notify_telegram": False,
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1, 15), (14, 15), (15, 15), (1440, 1440), (99999, 1440), ("bad", 60), (None, 60)],
)
def test_interval_is_bounded(value: object, expected: int) -> None:
    assert normalise_remindarr_settings({"interval_minutes": value})[
        "interval_minutes"
    ] == (expected)


def test_tag_ids_are_unique_positive_ints_in_order() -> None:
    raw = [3, 1, 3, 0, -2, True, "4", 2.0, None, 7, 1]
    assert normalise_remindarr_settings({"tag_ids": raw})["tag_ids"] == [3, 1, 7]


@pytest.mark.parametrize("value", [None, "1,2", {"1": True}, 5])
def test_non_list_tag_ids_track_nothing(value: object) -> None:
    assert normalise_remindarr_settings({"tag_ids": value})["tag_ids"] == []


def test_tag_ids_are_capped() -> None:
    raw = list(range(1, REMINDARR_TAG_IDS_MAX + 20))
    tag_ids = normalise_remindarr_settings({"tag_ids": raw})["tag_ids"]
    assert tag_ids == list(range(1, REMINDARR_TAG_IDS_MAX + 1))


def test_booleans_are_coerced() -> None:
    settings = normalise_remindarr_settings(
        {"enabled": 1, "monitored_only": 0, "notify_telegram": "yes"}
    )
    assert settings["enabled"] is True
    assert settings["monitored_only"] is False
    assert settings["notify_telegram"] is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        ("true", True),
        (" TRUE ", True),
        ("yes", True),
        ("on", True),
        ("1", True),
        (1, True),
        (False, False),
        ("false", False),
        ("False", False),
        ("no", False),
        ("off", False),
        ("0", False),
        ("", False),
        (0, False),
        (2, False),
        ("maybe", False),
        (["true"], False),
        ({"on": True}, False),
        (1.0, False),
        (None, False),
    ],
)
def test_notify_telegram_is_on_only_for_recognised_true_values(
    value: object, expected: bool
) -> None:
    settings = normalise_remindarr_settings({"notify_telegram": value})
    assert settings["notify_telegram"] is expected


@pytest.mark.parametrize(
    ("stored", "expected"), [(True, True), ("false", False), ("garbage", False)]
)
def test_notify_telegram_survives_a_reload(
    tmp_path, stored: object, expected: bool
) -> None:
    path = tmp_path / "settings.json"
    SettingsStore(str(path)).load_or_seed(client_id="c", client_secret="s")
    data = json.loads(path.read_text())
    data["remindarr"]["notify_telegram"] = stored
    path.write_text(json.dumps(data), encoding="utf-8")
    store = SettingsStore(str(path))
    store.load_or_seed(client_id="c", client_secret="s")
    assert store.remindarr_settings()["notify_telegram"] is expected


def test_older_store_without_new_keys_keeps_tracking_unchanged() -> None:
    settings = normalise_remindarr_settings({"enabled": True, "tag_ids": [3]})
    assert settings["tag_ids"] == [3]
    assert settings["series_picks"] == []
    assert settings["notify_telegram"] is False


def test_series_picks_are_cleaned_in_order() -> None:
    raw = [
        {"tag_id": 5, "series_ids": [10, 11, 10, 0, -1, True, "12", 13]},
        "not a pick",
        {"tag_id": 0, "series_ids": [1]},
        {"tag_id": True, "series_ids": [1]},
        {"tag_id": 5, "series_ids": [99]},
        {"tag_id": 6, "series_ids": []},
        {"tag_id": 7, "series_ids": "1,2"},
        {"tag_id": 8, "series_ids": [0, False]},
        {"tag_id": 9, "series_ids": [20]},
    ]
    picks = normalise_remindarr_settings({"series_picks": raw})["series_picks"]
    assert picks == [
        {"tag_id": 5, "series_ids": [10, 11, 13]},
        {"tag_id": 9, "series_ids": [20]},
    ]


@pytest.mark.parametrize("value", [None, "picks", {"tag_id": 1}, 5])
def test_non_list_series_picks_pick_nothing(value: object) -> None:
    assert normalise_remindarr_settings({"series_picks": value})["series_picks"] == []


def test_fully_selected_tag_wins_over_its_pick() -> None:
    settings = normalise_remindarr_settings(
        {
            "tag_ids": [5],
            "series_picks": [
                {"tag_id": 5, "series_ids": [10]},
                {"tag_id": 6, "series_ids": [11]},
            ],
        }
    )
    assert settings["tag_ids"] == [5]
    assert settings["series_picks"] == [{"tag_id": 6, "series_ids": [11]}]


def test_distinct_tags_across_full_and_picks_are_capped() -> None:
    full = list(range(1, REMINDARR_TAG_IDS_MAX))
    picks = [{"tag_id": 1000 + index, "series_ids": [index + 1]} for index in range(5)]
    settings = normalise_remindarr_settings({"tag_ids": full, "series_picks": picks})
    assert len(settings["tag_ids"]) + len(settings["series_picks"]) == (
        REMINDARR_TAG_IDS_MAX
    )
    assert settings["series_picks"] == [{"tag_id": 1000, "series_ids": [1]}]


def test_picked_series_are_capped_in_total() -> None:
    first = list(range(1, REMINDARR_SERIES_PICKS_MAX - 1))
    picks = [
        {"tag_id": 1, "series_ids": first},
        {"tag_id": 2, "series_ids": [9001, 9002, 9003]},
        {"tag_id": 3, "series_ids": [9004]},
    ]
    settings = normalise_remindarr_settings({"series_picks": picks})
    assert settings["series_picks"] == [
        {"tag_id": 1, "series_ids": first},
        {"tag_id": 2, "series_ids": [9001, 9002]},
    ]
    total = sum(len(pick["series_ids"]) for pick in settings["series_picks"])
    assert total == REMINDARR_SERIES_PICKS_MAX


def test_store_seeds_updates_persists_and_migrates(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(str(path))
    store.load_or_seed(client_id="c", client_secret="s")
    assert store.remindarr_settings() == DEFAULT_REMINDARR_SETTINGS
    assert store.remindarr_interval_minutes() == 60
    assert json.loads(path.read_text())["remindarr"] == DEFAULT_REMINDARR_SETTINGS
    assert store.masked()["remindarr"] == DEFAULT_REMINDARR_SETTINGS

    updated = store.update_remindarr_settings(
        {
            "enabled": True,
            "interval_minutes": 120,
            "tag_ids": [4, 4, 2],
            "series_picks": [{"tag_id": 6, "series_ids": [30, 31]}],
            "monitored_only": None,
            "notify_telegram": True,
            "unknown": "ignored",
        }
    )
    assert updated == {
        "enabled": True,
        "interval_minutes": 120,
        "tag_ids": [4, 2],
        "series_picks": [{"tag_id": 6, "series_ids": [30, 31]}],
        "monitored_only": True,
        "notify_telegram": True,
    }
    # The returned copy is detached from the store's state.
    updated["tag_ids"].append(99)
    assert store.remindarr_settings()["tag_ids"] == [4, 2]

    reopened = SettingsStore(str(path))
    reopened.load_or_seed(client_id="c", client_secret="s")
    assert reopened.remindarr_settings()["tag_ids"] == [4, 2]
    assert reopened.remindarr_settings()["series_picks"] == [
        {"tag_id": 6, "series_ids": [30, 31]}
    ]
    assert reopened.remindarr_settings()["notify_telegram"] is True
    assert reopened.remindarr_interval_minutes() == 120

    # A store written before Remindarr existed gains the section on load.
    data = json.loads(path.read_text())
    data.pop("remindarr")
    path.write_text(json.dumps(data), encoding="utf-8")
    migrated = SettingsStore(str(path))
    migrated.load_or_seed(client_id="c", client_secret="s")
    assert migrated.remindarr_settings() == DEFAULT_REMINDARR_SETTINGS
    assert json.loads(path.read_text())["remindarr"] == DEFAULT_REMINDARR_SETTINGS


def test_store_normalises_a_corrupt_persisted_section(tmp_path) -> None:
    path = tmp_path / "settings.json"
    SettingsStore(str(path)).load_or_seed(client_id="c", client_secret="s")
    data = json.loads(path.read_text())
    data["remindarr"] = {"interval_minutes": 5, "tag_ids": ["x", 9], "enabled": "y"}
    path.write_text(json.dumps(data), encoding="utf-8")
    store = SettingsStore(str(path))
    store.load_or_seed(client_id="c", client_secret="s")
    assert store.remindarr_settings() == {
        "enabled": True,
        "interval_minutes": 15,
        "tag_ids": [9],
        "series_picks": [],
        "monitored_only": True,
        "notify_telegram": False,
    }
