import { useState } from "react"

import { Pagination } from "@/shared/components/pagination/pagination"
import { pageCount } from "@/shared/components/pagination/pagination-utils"
import { Checkbox } from "@/shared/components/ui/checkbox"
import {
  pickedSeries,
  pickedSeriesCount,
  panelRows,
  tagState,
  toggleSeries,
  type PanelRow,
  type Selection,
} from "@/features/remindarr/selection"
import {
  REMINDARR_MAX_SERIES_PICKS,
  type RemindarrSeriesOption,
} from "@/shared/lib/api"

/**
 * Series shown per page in an expanded tag's panel: ten rows of two columns,
 * matching the tag grid. The shared pager appears only beyond one page.
 */
export const REMINDARR_SERIES_PAGE_SIZE = 20

interface TagSeriesPanelProps {
  tagId: number
  tagLabel: string
  /** Every Sonarr series (all tags), or `undefined` while it loads. */
  series: RemindarrSeriesOption[] | undefined
  error: Error | null
  selection: Selection
  onChange: (next: Selection) => void
  disabled: boolean
  /** Whether a new pick would exceed the distinct-tag limit. */
  atTagLimit: boolean
}

/**
 * Notice shown in place of the list: loading, load failure or no series. A
 * failed background refetch keeps showing the cached series.
 */
function panelNotice(
  series: RemindarrSeriesOption[] | undefined,
  error: Error | null,
  rows: PanelRow[],
): string | null {
  if (series === undefined) {
    return error
      ? `Could not load Sonarr series: ${error.message}`
      : "Loading Sonarr series…"
  }
  if (rows.length === 0) return "No Sonarr series carry this tag."
  return null
}

/** Which series boxes are ticked, and whether unticked boxes may be ticked. */
function rowState(
  tagId: number,
  selection: Selection,
  tagSeriesCount: number,
  atTagLimit: boolean,
) {
  const state = tagState(tagId, selection)
  const picked = new Set(pickedSeries(tagId, selection.picks))
  const pickedTotal = pickedSeriesCount(selection.picks)
  return {
    isChecked: (row: PanelRow) => state === "full" || picked.has(row.id),
    selectedCount: state === "full" ? tagSeriesCount : picked.size,
    // A new pick needs room under the tag limit; ticking needs room under the
    // series cap; unticking under a full tag picks all its other series.
    lockUnchecked:
      (state === "none" && atTagLimit) ||
      pickedTotal >= REMINDARR_MAX_SERIES_PICKS,
    lockChecked:
      state === "full" &&
      pickedTotal + tagSeriesCount - 1 > REMINDARR_MAX_SERIES_PICKS,
  }
}

/**
 * The expanded panel of one tag: its series (and stale picks) as checkboxes,
 * sorted alphabetically and paged {@link REMINDARR_SERIES_PAGE_SIZE} at a
 * time. Mounted only while the tag is expanded, so collapsing and reopening
 * returns to page 1. Every toggle passes the tag's full series id list (all
 * pages) to {@link toggleSeries}, and the count line counts across all pages.
 */
export function TagSeriesPanel({
  tagId,
  tagLabel,
  series,
  error,
  selection,
  onChange,
  disabled,
  atTagLimit,
}: TagSeriesPanelProps) {
  const [page, setPage] = useState(1)
  const rows = panelRows(tagId, series ?? [], selection.picks)
  const tagSeriesIds = rows.filter((row) => !row.stale).map((row) => row.id)
  const { isChecked, selectedCount, lockUnchecked, lockChecked } = rowState(
    tagId,
    selection,
    tagSeriesIds.length,
    atTagLimit,
  )
  // Clamp rather than trust the stored page: a refetch can shrink the list
  // while a later page is shown (as in the Bandwidth queue).
  const currentPage = Math.min(
    page,
    pageCount(rows.length, REMINDARR_SERIES_PAGE_SIZE),
  )
  const visible = rows.slice(
    (currentPage - 1) * REMINDARR_SERIES_PAGE_SIZE,
    currentPage * REMINDARR_SERIES_PAGE_SIZE,
  )
  const notice = panelNotice(series, error, rows)

  return (
    <div
      role="group"
      aria-label={`Series tagged ${tagLabel}`}
      className="flex flex-col gap-3 pt-1 pb-2 sm:pl-8"
    >
      {notice ? (
        <p className="rounded-md border p-3 text-xs text-muted-foreground">
          {notice}
        </p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            {selectedCount} of {tagSeriesIds.length} series selected
          </p>
          <ul className="grid gap-2 rounded-md border p-3 sm:grid-cols-2">
            {visible.map((row) => {
              const rowId = `remindarr-tag-${tagId}-series-${row.id}`
              const checked = isChecked(row)
              return (
                <li key={row.id} className="flex items-center gap-2">
                  <Checkbox
                    id={rowId}
                    checked={checked}
                    onCheckedChange={() =>
                      onChange(
                        toggleSeries(tagId, row.id, tagSeriesIds, selection),
                      )
                    }
                    disabled={
                      disabled || (checked ? lockChecked : lockUnchecked)
                    }
                  />
                  <label htmlFor={rowId} className="text-sm">
                    {row.label}
                    {row.stale && (
                      <span className="ml-1.5 text-xs text-destructive">
                        (no longer tagged)
                      </span>
                    )}
                  </label>
                </li>
              )
            })}
          </ul>
          {rows.length > REMINDARR_SERIES_PAGE_SIZE && (
            <Pagination
              page={currentPage}
              pageSize={REMINDARR_SERIES_PAGE_SIZE}
              totalItems={rows.length}
              onPageChange={setPage}
            />
          )}
        </>
      )}
    </div>
  )
}
