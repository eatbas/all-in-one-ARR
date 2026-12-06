"""Tests for modules.remindarr.telegram_message (pure message builder)."""

from __future__ import annotations

from modules.remindarr.models import ReminderEpisode, TrackedSeries
from modules.remindarr.telegram_message import (
    TELEGRAM_MESSAGE_LIMIT,
    build_message,
    utf16_length,
)


def _series(series_id: int, title: str) -> TrackedSeries:
    return TrackedSeries(
        series_id=series_id,
        series_title=title,
        series_slug=None,
        tvdb_id=series_id,
        plex_match="matched",
        episodes_not_in_plex=0,
        latest_added_at=None,
    )


def _episode(
    episode_id: int, series_id: int, season: int, number: int, title: str = ""
) -> ReminderEpisode:
    return ReminderEpisode(
        episode_id=episode_id,
        series_id=series_id,
        episode_file_id=episode_id * 10,
        season_number=season,
        episode_number=number,
        title=title,
        air_date_utc=None,
        added_at=None,
    )


def test_utf16_length_counts_surrogate_pairs_twice() -> None:
    assert utf16_length("abc") == 3
    assert utf16_length("é") == 1
    assert utf16_length("🔔") == 2
    assert utf16_length("▶️") == 2


def test_message_groups_series_and_lists_episodes_by_season_and_number() -> None:
    frieren = _series(1, "Frieren: Beyond Journey’s End")
    diaries = _series(2, "The Apothecary Diaries")
    groups = [
        (
            frieren,
            [
                _episode(12, 1, 2, 5),
                _episode(11, 1, 2, 4, "The Hero’s Statue"),
            ],
        ),
        (diaries, [_episode(21, 2, 2, 13, "A Night of Lanterns")]),
    ]
    assert build_message(groups, 14) == (
        "🔔 New episodes to watch\n"
        "\n"
        "🎬 Frieren: Beyond Journey’s End\n"
        "  ▶️ S02E04 — The Hero’s Statue\n"
        "  ▶️ S02E05\n"
        "\n"
        "🎬 The Apothecary Diaries\n"
        "  ▶️ S02E13 — A Night of Lanterns\n"
        "\n"
        "📊 14 unwatched in total"
    )


def test_titles_are_sent_verbatim() -> None:
    groups = [(_series(1, "<b>Bold & *stars*</b>"), [_episode(1, 1, 1, 1, "_x_")])]
    message = build_message(groups, 1)
    assert "🎬 <b>Bold & *stars*</b>" in message
    assert "  ▶️ S01E01 — _x_" in message


def _long_groups(count: int) -> list[tuple[TrackedSeries, list[ReminderEpisode]]]:
    series = _series(1, "Solo Leveling")
    return [
        (
            series,
            [_episode(index, 1, 1, index, "x" * 40) for index in range(1, count + 1)],
        )
    ]


def test_long_message_is_truncated_with_the_remaining_count() -> None:
    message = build_message(_long_groups(200), 212)
    assert utf16_length(message) <= TELEGRAM_MESSAGE_LIMIT
    lines = message.split("\n")
    assert lines[-1] == "📊 212 unwatched in total"
    assert lines[-2] == ""
    shown = sum(1 for line in lines if line.startswith("  ▶️"))
    assert lines[-3] == f"…and {200 - shown} more episodes"
    # The next episode line would not have fitted.
    assert shown < 200


def test_truncation_boundary_is_exact() -> None:
    groups = _long_groups(3)
    full = build_message(groups, 3)
    # Exactly at the limit, nothing is truncated.
    assert build_message(groups, 3, limit=utf16_length(full)) == full
    # One unit less, the last episode no longer fits.
    truncated = build_message(groups, 3, limit=utf16_length(full) - 1)
    assert truncated.endswith(
        "  ▶️ S01E02 — " + "x" * 40 + "\n…and 1 more episode\n\n📊 3 unwatched in total"
    )
    assert utf16_length(truncated) <= utf16_length(full) - 1


def test_surrogate_pair_titles_count_as_two_units() -> None:
    title = "🌸" * 10
    groups = [
        (_series(1, "S"), [_episode(1, 1, 1, 1, title), _episode(2, 1, 1, 2, title)])
    ]
    full = build_message(groups, 2)
    # len() undercounts emoji; Telegram's UTF-16 measure is what decides.
    assert utf16_length(full) > len(full)
    truncated = build_message(groups, 2, limit=utf16_length(full) - 1)
    assert "…and 1 more episode" in truncated
    assert utf16_length(truncated) <= utf16_length(full) - 1


def test_footer_always_fits_even_when_no_episode_does() -> None:
    groups = [(_series(1, "y" * 5000), [_episode(1, 1, 1, 1), _episode(2, 1, 1, 2)])]
    message = build_message(groups, 9)
    assert message == (
        "🔔 New episodes to watch\n\n…and 2 more episodes\n\n📊 9 unwatched in total"
    )


def test_a_new_series_header_counts_towards_the_limit() -> None:
    first = (_series(1, "A"), [_episode(1, 1, 1, 1)])
    second = (_series(2, "B" * 30), [_episode(2, 2, 1, 1)])
    full = build_message([first, second], 2)
    truncated = build_message([first, second], 2, limit=utf16_length(full) - 1)
    assert "🎬 A\n  ▶️ S01E01\n…and 1 more episode" in truncated
    assert "🎬 BBB" not in truncated


def test_complete_message_at_the_exact_limit_is_sent_whole() -> None:
    # A short, untitled final episode: its line is shorter than the
    # "…and 2 more episodes" line, so reserving that line first would drop it.
    groups = [
        (
            _series(1, "z" * 20),
            [_episode(1, 1, 1, 1, "t" * 10), _episode(2, 1, 1, 2)],
        )
    ]
    full = build_message(groups, 2)
    assert build_message(groups, 2, limit=utf16_length(full)) == full
    assert "  ▶️ S01E01 — tttttttttt\n  ▶️ S01E02\n\n📊 2 unwatched" in full


def test_truncation_uses_the_actual_omitted_count() -> None:
    title = "t" * 30
    groups = [
        (
            _series(1, "z" * 20),
            [_episode(index, 1, 1, index, title) for index in range(1, 4)],
        )
    ]
    full = build_message(groups, 3)
    # Two episodes plus "…and 1 more episode" fit; the third line does not.
    two_shown = (
        "🔔 New episodes to watch\n\n🎬 " + "z" * 20 + "\n"
        f"  ▶️ S01E01 — {title}\n  ▶️ S01E02 — {title}\n"
        "…and 1 more episode\n\n📊 3 unwatched in total"
    )
    assert utf16_length(two_shown) < utf16_length(full)
    assert build_message(groups, 3, limit=utf16_length(two_shown)) == two_shown
    one_shown = build_message(groups, 3, limit=utf16_length(two_shown) - 1)
    assert one_shown.endswith(
        f"  ▶️ S01E01 — {title}\n…and 2 more episodes\n\n📊 3 unwatched in total"
    )
