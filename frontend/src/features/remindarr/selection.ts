import type {
  RemindarrSeriesOption,
  RemindarrSeriesPick,
} from "@/shared/lib/api"

/**
 * The tag and series selection being edited on the Settings tab.
 *
 * `tagIds` are fully selected tags: every series carrying one is tracked,
 * including series tagged later. `picks` are partly selected tags: only the
 * listed series are tracked, each only while it still carries the tag. A tag
 * is never in both.
 */
export interface Selection {
  tagIds: number[]
  picks: RemindarrSeriesPick[]
}

/** How a tag is selected: every series, some series, or none. */
export type TagState = "full" | "partial" | "none"

/** One series row in an expanded tag's panel. */
export interface PanelRow {
  id: number
  /** The Sonarr title, or "Series <id>" for a pick Sonarr no longer has. */
  label: string
  /** Picked, but no longer carrying the tag (or no longer in Sonarr). */
  stale: boolean
  /** Picked, but Sonarr no longer reports the series at all. */
  missing: boolean
}

/**
 * The one collator ordering panel rows: case- and accent-insensitive
 * ("ébc" sits between "Abc" and "abd") and numeric-aware ("Season 2" before
 * "Season 10"). It follows the browser locale.
 */
const TITLE_COLLATOR = new Intl.Collator(undefined, {
  sensitivity: "base",
  numeric: true,
})

/** Whether `tagId` is fully, partly or not selected. */
export function tagState(tagId: number, selection: Selection): TagState {
  if (selection.tagIds.includes(tagId)) return "full"
  return selection.picks.some((pick) => pick.tag_id === tagId)
    ? "partial"
    : "none"
}

/** The series ids picked under `tagId` (empty when it has no pick). */
export function pickedSeries(
  tagId: number,
  picks: readonly RemindarrSeriesPick[],
): number[] {
  return picks.find((pick) => pick.tag_id === tagId)?.series_ids ?? []
}

/** `picks` without the pick for `tagId`. */
function withoutPick(
  tagId: number,
  picks: readonly RemindarrSeriesPick[],
): RemindarrSeriesPick[] {
  return picks.filter((pick) => pick.tag_id !== tagId)
}

/** `picks` with `tagId` picking `seriesIds`; an empty list removes the pick. */
function withPick(
  tagId: number,
  seriesIds: number[],
  picks: readonly RemindarrSeriesPick[],
): RemindarrSeriesPick[] {
  const others = withoutPick(tagId, picks)
  if (seriesIds.length === 0) return others
  const index = picks.findIndex((pick) => pick.tag_id === tagId)
  const pick = { tag_id: tagId, series_ids: seriesIds }
  if (index === -1) return [...others, pick]
  // Keep an edited pick in its place so the saved order stays stable.
  return [...others.slice(0, index), pick, ...others.slice(index)]
}

/**
 * The tag checkbox's click: an unselected or partly selected tag becomes fully
 * selected (dropping its pick, since "full" includes series tagged later); a
 * fully selected tag is cleared.
 */
export function toggleTag(tagId: number, selection: Selection): Selection {
  if (tagState(tagId, selection) === "full") {
    return {
      tagIds: selection.tagIds.filter((current) => current !== tagId),
      picks: selection.picks,
    }
  }
  return {
    tagIds: [...selection.tagIds, tagId],
    picks: withoutPick(tagId, selection.picks),
  }
}

/**
 * A series checkbox's click under `tagId`.
 *
 * `tagSeriesIds` must hold **every** series currently carrying the tag, across
 * all pages, never only the visible page. Unticking one series of a fully
 * selected tag turns the tag into a pick of all its other series. Ticking or
 * unticking under a partial tag edits its pick; unticking the last picked
 * series removes the pick. Ticking every series keeps the tag partial: only
 * the tag checkbox means "including series tagged later".
 */
export function toggleSeries(
  tagId: number,
  seriesId: number,
  tagSeriesIds: readonly number[],
  selection: Selection,
): Selection {
  if (tagState(tagId, selection) === "full") {
    return {
      tagIds: selection.tagIds.filter((current) => current !== tagId),
      picks: withPick(
        tagId,
        tagSeriesIds.filter((current) => current !== seriesId),
        selection.picks,
      ),
    }
  }
  const picked = pickedSeries(tagId, selection.picks)
  const next = picked.includes(seriesId)
    ? picked.filter((current) => current !== seriesId)
    : [...picked, seriesId]
  return {
    tagIds: selection.tagIds,
    picks: withPick(tagId, next, selection.picks),
  }
}

/** Distinct tags selected fully or partly (capped by the backend at 50). */
export function distinctTagCount(selection: Selection): number {
  return new Set([
    ...selection.tagIds,
    ...selection.picks.map((pick) => pick.tag_id),
  ]).size
}

/** Series ids held by every pick together (capped by the backend at 500). */
export function pickedSeriesCount(
  picks: readonly RemindarrSeriesPick[],
): number {
  return picks.reduce((total, pick) => total + pick.series_ids.length, 0)
}

/** Order titled rows by title, then id; "Series <id>" rows last, by id. */
function compareRows(left: PanelRow, right: PanelRow): number {
  const byMissing = Number(left.missing) - Number(right.missing)
  if (byMissing !== 0) return byMissing
  if (!left.missing) {
    const byTitle = TITLE_COLLATOR.compare(left.label, right.label)
    if (byTitle !== 0) return byTitle
  }
  return left.id - right.id
}

/**
 * The rows of `tagId`'s panel, in display order: the series currently
 * carrying the tag plus its stale picks, merged and sorted alphabetically
 * (see {@link TITLE_COLLATOR}), ties broken by id. A picked series Sonarr no
 * longer reports has no title; it is labelled "Series <id>" and placed after
 * every titled row.
 */
export function panelRows(
  tagId: number,
  series: readonly RemindarrSeriesOption[],
  picks: readonly RemindarrSeriesPick[],
): PanelRow[] {
  const byId = new Map(series.map((item) => [item.id, item]))
  const rows: PanelRow[] = series
    .filter((item) => item.tag_ids.includes(tagId))
    .map((item) => ({
      id: item.id,
      label: item.title,
      stale: false,
      missing: false,
    }))
  const current = new Set(rows.map((row) => row.id))
  for (const seriesId of pickedSeries(tagId, picks)) {
    if (current.has(seriesId)) continue
    const known = byId.get(seriesId)
    rows.push({
      id: seriesId,
      label: known?.title ?? `Series ${seriesId}`,
      stale: true,
      missing: known === undefined,
    })
  }
  return rows.sort(compareRows)
}
