import { describe, expect, it } from "vitest"

import {
  distinctTagCount,
  panelRows,
  pickedSeries,
  pickedSeriesCount,
  tagState,
  toggleSeries,
  toggleTag,
  type Selection,
} from "@/features/remindarr/selection"
import type { RemindarrSeriesOption } from "@/shared/lib/api"

function series(
  id: number,
  title: string,
  tagIds: number[] = [1],
): RemindarrSeriesOption {
  return { id, title, tag_ids: tagIds }
}

const EMPTY: Selection = { tagIds: [], picks: [] }

describe("tagState", () => {
  it("reports full, partial and none", () => {
    const selection: Selection = {
      tagIds: [1],
      picks: [{ tag_id: 2, series_ids: [5] }],
    }
    expect(tagState(1, selection)).toBe("full")
    expect(tagState(2, selection)).toBe("partial")
    expect(tagState(3, selection)).toBe("none")
  })
})

describe("toggleTag", () => {
  it("makes an unselected tag full", () => {
    expect(toggleTag(1, EMPTY)).toEqual({ tagIds: [1], picks: [] })
  })

  it("makes a partial tag full and drops its pick", () => {
    const selection: Selection = {
      tagIds: [3],
      picks: [
        { tag_id: 1, series_ids: [5] },
        { tag_id: 2, series_ids: [6] },
      ],
    }
    expect(toggleTag(1, selection)).toEqual({
      tagIds: [3, 1],
      picks: [{ tag_id: 2, series_ids: [6] }],
    })
  })

  it("clears a full tag", () => {
    const selection: Selection = { tagIds: [1, 2], picks: [] }
    expect(toggleTag(1, selection)).toEqual({ tagIds: [2], picks: [] })
  })
})

describe("toggleSeries", () => {
  it("turns a full tag into a pick of every other series", () => {
    expect(
      toggleSeries(1, 6, [5, 6, 7], { tagIds: [1, 2], picks: [] }),
    ).toEqual({ tagIds: [2], picks: [{ tag_id: 1, series_ids: [5, 7] }] })
  })

  it("unticking the only series of a full tag leaves the tag unselected", () => {
    expect(toggleSeries(1, 5, [5], { tagIds: [1], picks: [] })).toEqual(EMPTY)
  })

  it("keeps every series on every page when a page-2 series is unticked", () => {
    const allIds = Array.from({ length: 45 }, (_, index) => index + 1)
    const next = toggleSeries(1, 30, allIds, { tagIds: [1], picks: [] })
    expect(next.tagIds).toEqual([])
    expect(next.picks).toEqual([
      { tag_id: 1, series_ids: allIds.filter((id) => id !== 30) },
    ])
    expect(pickedSeries(1, next.picks)).toHaveLength(44)
  })

  it("starts a pick under an unselected tag", () => {
    expect(toggleSeries(1, 5, [5, 6], EMPTY)).toEqual({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [5] }],
    })
  })

  it("adds and removes series of a partial tag, keeping its place", () => {
    const selection: Selection = {
      tagIds: [],
      picks: [
        { tag_id: 1, series_ids: [5] },
        { tag_id: 2, series_ids: [8] },
      ],
    }
    const added = toggleSeries(1, 6, [5, 6], selection)
    expect(added.picks).toEqual([
      { tag_id: 1, series_ids: [5, 6] },
      { tag_id: 2, series_ids: [8] },
    ])
    expect(toggleSeries(1, 5, [5, 6], added).picks).toEqual([
      { tag_id: 1, series_ids: [6] },
      { tag_id: 2, series_ids: [8] },
    ])
  })

  it("keeps a tag partial when every series is ticked", () => {
    const next = toggleSeries(1, 6, [5, 6], {
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [5] }],
    })
    expect(tagState(1, next)).toBe("partial")
  })

  it("removes the pick when its last series is unticked", () => {
    expect(
      toggleSeries(1, 5, [5], {
        tagIds: [],
        picks: [{ tag_id: 1, series_ids: [5] }],
      }),
    ).toEqual(EMPTY)
  })
})

describe("counts", () => {
  it("counts distinct tags across full and partial selections", () => {
    expect(
      distinctTagCount({
        tagIds: [1, 2],
        picks: [
          { tag_id: 3, series_ids: [5] },
          { tag_id: 4, series_ids: [6, 7] },
        ],
      }),
    ).toBe(4)
  })

  it("counts picked series across every pick", () => {
    expect(
      pickedSeriesCount([
        { tag_id: 3, series_ids: [5] },
        { tag_id: 4, series_ids: [6, 7] },
      ]),
    ).toBe(3)
    expect(pickedSeriesCount([])).toBe(0)
  })

  it("returns no picked series for a tag without a pick", () => {
    expect(pickedSeries(9, [{ tag_id: 1, series_ids: [5] }])).toEqual([])
  })
})

describe("panelRows", () => {
  it("lists only the tag's series, alphabetically regardless of API order", () => {
    const rows = panelRows(
      1,
      [
        series(1, "ebd"),
        series(2, "ébc"),
        series(3, "abd"),
        series(4, "Abc"),
        series(5, "Other tag", [2]),
      ],
      [],
    )
    // Case- and accent-insensitive: "ébc" sorts as "ebc", before "ebd"
    // (a code-point sort would put it after every unaccented title).
    expect(rows.map((row) => row.label)).toEqual(["Abc", "abd", "ébc", "ebd"])
    expect(rows.every((row) => !row.stale && !row.missing)).toBe(true)
  })

  it("orders numbers naturally", () => {
    const rows = panelRows(
      1,
      [series(1, "Season 10"), series(2, "Season 2"), series(3, "Season 1")],
      [],
    )
    expect(rows.map((row) => row.label)).toEqual([
      "Season 1",
      "Season 2",
      "Season 10",
    ])
  })

  it("breaks equal titles by id", () => {
    const rows = panelRows(
      1,
      [series(9, "Dandadan"), series(3, "dandadan"), series(5, "Dandadan")],
      [],
    )
    expect(rows.map((row) => row.id)).toEqual([3, 5, 9])
  })

  it("interleaves a stale pick by title and puts missing series last", () => {
    const rows = panelRows(
      1,
      [
        series(1, "Witch Watch"),
        series(2, "Blue Lock"),
        series(3, "Vinland Saga", [2]),
      ],
      [{ tag_id: 1, series_ids: [2, 500, 3, 412] }],
    )
    expect(rows).toEqual([
      { id: 2, label: "Blue Lock", stale: false, missing: false },
      { id: 3, label: "Vinland Saga", stale: true, missing: false },
      { id: 1, label: "Witch Watch", stale: false, missing: false },
      { id: 412, label: "Series 412", stale: true, missing: true },
      { id: 500, label: "Series 500", stale: true, missing: true },
    ])
  })
})
