"""The Remindarr selection invariant shared by request validation and writes.

A selection is the fully selected ``tag_ids`` plus the partly selected
``series_picks``. The same rules apply to an incoming request body
(:class:`core.remindarr_api.RemindarrSettingsUpdate`) and to the merged
selection a partial update would persist
(:meth:`modules.remindarr.engine.RemindarrService.update_settings`), so a valid
HTTP request can never be silently repaired by the normaliser. Repairing old
store files stays the job of :func:`core.settings_normalisers.normalise_remindarr_settings`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from core.settings_normalisers import REMINDARR_SERIES_PICKS_MAX, REMINDARR_TAG_IDS_MAX


def check_remindarr_selection(
    tag_ids: Iterable[int], picks: Sequence[tuple[int, int]]
) -> None:
    """Raise ``ValueError`` unless the selection satisfies every invariant.

    ``tag_ids`` are the fully selected tags; ``picks`` holds one
    ``(tag_id, picked series count)`` pair per ``series_picks`` entry. The
    rules: a tag is picked at most once, never both fully and partly
    selected, at most :data:`REMINDARR_TAG_IDS_MAX` distinct tags in total and
    at most :data:`REMINDARR_SERIES_PICKS_MAX` picked series in total.
    """
    pick_tags = [tag_id for tag_id, _ in picks]
    if len(set(pick_tags)) != len(pick_tags):
        raise ValueError("Each tag may appear in series_picks only once")
    full = set(tag_ids)
    overlap = sorted(full.intersection(pick_tags))
    if overlap:
        raise ValueError(
            "Tags cannot be both fully and partly selected: "
            + ", ".join(str(tag_id) for tag_id in overlap)
        )
    if len(full) + len(pick_tags) > REMINDARR_TAG_IDS_MAX:
        raise ValueError(f"At most {REMINDARR_TAG_IDS_MAX} tags can be selected")
    if sum(count for _, count in picks) > REMINDARR_SERIES_PICKS_MAX:
        raise ValueError(
            f"At most {REMINDARR_SERIES_PICKS_MAX} series can be picked in total"
        )


def check_merged_remindarr_selection(
    saved: Mapping[str, Any], updates: Mapping[str, Any]
) -> None:
    """Raise ``ValueError`` when ``updates`` merged over ``saved`` breaks the invariant.

    ``saved`` is the normalised persisted settings and ``updates`` a partial
    update. A selection field missing from (or ``None`` in) ``updates`` keeps
    its saved value, exactly as
    :meth:`core.settings_modules.ModuleSettingsMixin.update_remindarr_settings`
    merges them, so the selection checked is the one that would be written.
    """
    tag_ids = updates.get("tag_ids")
    picks = updates.get("series_picks")
    merged_tags = saved["tag_ids"] if tag_ids is None else tag_ids
    merged_picks = saved["series_picks"] if picks is None else picks
    check_remindarr_selection(
        merged_tags,
        [(pick["tag_id"], len(pick["series_ids"])) for pick in merged_picks],
    )
