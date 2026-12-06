"""Pure builder for Remindarr's Telegram notification text (no I/O).

The message is plain text (sent without ``parse_mode``, so titles go out
verbatim), grouped by series::

    🔔 New episodes to watch

    🎬 <series title>
      ▶️ S01E03 — <episode title>

    📊 <N> unwatched in total

An episode without a title renders as ``  ▶️ S01E03``. Telegram limits a
message to :data:`TELEGRAM_MESSAGE_LIMIT` UTF-16 code units; the complete
message is sent whenever it fits, otherwise the episodes left out are
summarised as ``…and N more episodes`` just before the footer, which always
fits.
"""

from __future__ import annotations

from collections.abc import Sequence

from modules.remindarr.matching import SeriesGroup
from modules.remindarr.models import ReminderEpisode

TELEGRAM_MESSAGE_LIMIT = 4096

_HEADER = "🔔 New episodes to watch"


def utf16_length(text: str) -> int:
    """Return the length of ``text`` in UTF-16 code units, as Telegram counts it."""
    return len(text.encode("utf-16-le")) // 2


def _episode_line(episode: ReminderEpisode) -> str:
    """Return one indented episode line, with the title when there is one."""
    line = f"  ▶️ {episode.label}"
    return f"{line} — {episode.title}" if episode.title else line


def _footer(total_unwatched: int) -> str:
    """Return the closing ``📊 <N> unwatched in total`` line."""
    return f"📊 {total_unwatched} unwatched in total"


def _omitted_line(omitted: int) -> str:
    """Return the truncation line for ``omitted`` (at least one) left-out episodes."""
    noun = "episode" if omitted == 1 else "episodes"
    return f"…and {omitted} more {noun}"


def _compose(lines: list[str], omitted: int, footer: str) -> str:
    """Join the shown lines, the truncation line (when needed) and the footer."""
    body = list(lines)
    if omitted:
        if len(body) == 1:
            # Nothing but the header is shown: keep a blank line under it.
            body.append("")
        body.append(_omitted_line(omitted))
    return "\n".join([*body, "", footer])


def _episode_blocks(groups: Sequence[SeriesGroup]) -> list[list[str]]:
    """Return each episode's lines, led by its series header when it is the first.

    Episodes are listed per series by season, then episode, in the order of
    ``groups``; joining every block under the header gives the full message.
    """
    blocks: list[list[str]] = []
    for series, episodes in groups:
        ordered = sorted(
            episodes, key=lambda item: (item.season_number, item.episode_number)
        )
        for position, episode in enumerate(ordered):
            header = ["", f"🎬 {series.series_title}"] if position == 0 else []
            blocks.append([*header, _episode_line(episode)])
    return blocks


def build_message(
    groups: Sequence[SeriesGroup],
    total_unwatched: int,
    *,
    limit: int = TELEGRAM_MESSAGE_LIMIT,
) -> str:
    """Return the notification text for ``groups`` within ``limit``.

    ``groups`` are the series with newly found episodes, already in display
    order (see :func:`modules.remindarr.matching.order_groups`); each series'
    episodes are listed by season, then episode. ``total_unwatched`` is the
    whole unwatched count shown in the footer.

    The complete message is returned whenever it fits. Otherwise the longest
    prefix of episodes that fits together with the truncation line for the
    actual number left out, and the footer, is returned. Each extra episode
    adds more than the shrinking count can save, so the first prefix that does
    not fit ends the search.
    """
    footer = _footer(total_unwatched)
    blocks = _episode_blocks(groups)
    lines = [_HEADER]
    complete = _compose(
        [*lines, *(line for block in blocks for line in block)], 0, footer
    )
    if utf16_length(complete) <= limit:
        return complete
    message = _compose(lines, len(blocks), footer)
    for shown, block in enumerate(blocks[:-1], start=1):
        candidate = _compose([*lines, *block], len(blocks) - shown, footer)
        if utf16_length(candidate) > limit:
            break
        lines.extend(block)
        message = candidate
    return message
