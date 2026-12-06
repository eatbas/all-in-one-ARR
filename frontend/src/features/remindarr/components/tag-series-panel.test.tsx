import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"

vi.mock("@/shared/lib/queries", () => ({
  useRemindarrTags: vi.fn(),
  useRemindarrSeries: vi.fn(),
}))

import { TagChecklist } from "@/features/remindarr/components/tag-checklist"
import {
  REMINDARR_SERIES_PAGE_SIZE,
  TagSeriesPanel,
} from "@/features/remindarr/components/tag-series-panel"
import type { Selection } from "@/features/remindarr/selection"
import type { RemindarrSeriesOption, RemindarrTag } from "@/shared/lib/api"
import { useRemindarrSeries, useRemindarrTags } from "@/shared/lib/queries"
import { queryResult } from "@/shared/test/mock-query"

const EMPTY: Selection = { tagIds: [], picks: [] }

/** `count` series "Show 1".."Show <count>" under `tagId`, in reverse order. */
function shows(count: number, tagId = 1, firstId = 1): RemindarrSeriesOption[] {
  return Array.from({ length: count }, (_, index) => ({
    id: firstId + index,
    title: `Show ${index + 1}`,
    tag_ids: [tagId],
  })).reverse()
}

interface PanelHarnessProps {
  series: RemindarrSeriesOption[] | undefined
  initial?: Selection
  onChange?: (next: Selection) => void
  error?: Error | null
  atTagLimit?: boolean
}

/** One panel holding its selection in state, like the Settings form. */
function PanelHarness({
  series,
  initial = EMPTY,
  onChange,
  error = null,
  atTagLimit = false,
}: PanelHarnessProps) {
  const [selection, setSelection] = useState(initial)
  return (
    <TagSeriesPanel
      tagId={1}
      tagLabel="anime"
      series={series}
      error={error}
      selection={selection}
      onChange={(next) => {
        setSelection(next)
        onChange?.(next)
      }}
      disabled={false}
      atTagLimit={atTagLimit}
    />
  )
}

function rowLabels(): string[] {
  const panel = screen.getByRole("group", { name: "Series tagged anime" })
  return within(panel)
    .getAllByRole("checkbox")
    .map(
      (box) => document.querySelector(`label[for="${box.id}"]`)!.textContent!,
    )
}

describe("TagSeriesPanel", () => {
  it("pages twenty series at a time", () => {
    expect(REMINDARR_SERIES_PAGE_SIZE).toBe(20)
  })

  it("sorts rows alphabetically regardless of the API order", () => {
    render(
      <PanelHarness
        series={[
          { id: 1, title: "zeta", tag_ids: [1] },
          { id: 2, title: "Émile", tag_ids: [1] },
          { id: 3, title: "alpha", tag_ids: [1] },
          { id: 4, title: "Season 10", tag_ids: [1] },
          { id: 5, title: "Season 2", tag_ids: [1] },
          { id: 6, title: "Other tag", tag_ids: [2] },
        ]}
      />,
    )
    expect(rowLabels()).toEqual([
      "alpha",
      "Émile",
      "Season 2",
      "Season 10",
      "zeta",
    ])
    expect(screen.getByText("0 of 5 series selected")).toBeInTheDocument()
  })

  it("shows no pager for twenty series or fewer", () => {
    render(<PanelHarness series={shows(20)} />)
    expect(rowLabels()).toHaveLength(20)
    expect(
      screen.queryByRole("button", { name: "Next page" }),
    ).not.toBeInTheDocument()
  })

  it("pages forty-five series with Previous and Next", async () => {
    const user = userEvent.setup()
    render(<PanelHarness series={shows(45)} />)

    expect(rowLabels()[0]).toBe("Show 1")
    expect(rowLabels()).toHaveLength(20)
    expect(screen.getByText("Showing 1–20 of 45")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled()

    await user.click(screen.getByRole("button", { name: "Next page" }))
    expect(rowLabels()[0]).toBe("Show 21")
    expect(rowLabels().at(-1)).toBe("Show 40")
    expect(screen.getByText("Showing 21–40 of 45")).toBeInTheDocument()

    await user.click(screen.getByRole("button", { name: "Previous page" }))
    expect(rowLabels()[0]).toBe("Show 1")

    await user.click(screen.getByRole("button", { name: "Next page" }))
    await user.click(screen.getByRole("button", { name: "Next page" }))
    expect(rowLabels()).toEqual([
      "Show 41",
      "Show 42",
      "Show 43",
      "Show 44",
      "Show 45",
    ])
    expect(screen.getByText("Page 3 of 3")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled()
  })

  it("keeps the page and counts across pages when a series is ticked", async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    render(<PanelHarness series={shows(45)} onChange={onChange} />)
    await user.click(screen.getByRole("button", { name: "Next page" }))
    await user.click(screen.getByLabelText("Show 25"))

    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument()
    expect(screen.getByLabelText("Show 25")).toBeChecked()
    expect(screen.getByText("1 of 45 series selected")).toBeInTheDocument()
    expect(onChange).toHaveBeenLastCalledWith({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [25] }],
    })
  })

  it("unticking a page-2 series of a full tag picks all 44 others", async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    render(
      <PanelHarness
        series={shows(45)}
        initial={{ tagIds: [1], picks: [] }}
        onChange={onChange}
      />,
    )
    expect(screen.getByText("45 of 45 series selected")).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: "Next page" }))
    await user.click(screen.getByLabelText("Show 30"))

    const next = onChange.mock.lastCall![0] as Selection
    expect(next.tagIds).toEqual([])
    expect(next.picks).toHaveLength(1)
    expect(next.picks[0].tag_id).toBe(1)
    expect([...next.picks[0].series_ids].sort((a, b) => a - b)).toEqual(
      Array.from({ length: 45 }, (_, index) => index + 1).filter(
        (id) => id !== 30,
      ),
    )
    expect(screen.getByText("44 of 45 series selected")).toBeInTheDocument()
  })

  it("clamps to the last page when a refetch shrinks the list", async () => {
    const user = userEvent.setup()
    const { rerender } = render(<PanelHarness series={shows(45)} />)
    await user.click(screen.getByRole("button", { name: "Next page" }))
    await user.click(screen.getByRole("button", { name: "Next page" }))
    expect(screen.getByText("Page 3 of 3")).toBeInTheDocument()

    rerender(<PanelHarness series={shows(25)} />)
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument()
    expect(rowLabels()[0]).toBe("Show 21")
    expect(rowLabels()).toHaveLength(5)
  })

  it("lists stale picks by title and missing ones last", () => {
    render(
      <PanelHarness
        series={[
          { id: 1, title: "Witch Watch", tag_ids: [1] },
          { id: 2, title: "Blue Lock", tag_ids: [1] },
          { id: 3, title: "Vinland Saga", tag_ids: [2] },
        ]}
        initial={{
          tagIds: [],
          picks: [{ tag_id: 1, series_ids: [1, 3, 412] }],
        }}
      />,
    )
    expect(rowLabels()).toEqual([
      "Blue Lock",
      "Vinland Saga(no longer tagged)",
      "Witch Watch",
      "Series 412(no longer tagged)",
    ])
    // Stale picks count towards the selection but not the tag's total.
    expect(screen.getByText("3 of 2 series selected")).toBeInTheDocument()
  })

  it.each([
    [undefined, null, "Loading Sonarr series…"],
    [
      undefined,
      new Error("HTTP 503"),
      "Could not load Sonarr series: HTTP 503",
    ],
    [shows(2, 9), null, "No Sonarr series carry this tag."],
  ])("shows a notice in place of the list %#", (series, error, notice) => {
    render(<PanelHarness series={series} error={error} />)
    expect(screen.getByText(notice)).toBeInTheDocument()
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument()
  })

  it("keeps the cached list when a refetch fails", () => {
    render(<PanelHarness series={shows(2)} error={new Error("offline")} />)
    expect(rowLabels()).toEqual(["Show 1", "Show 2"])
  })

  it("locks new picks at the tag limit", () => {
    render(<PanelHarness series={shows(2)} atTagLimit />)
    expect(screen.getByLabelText("Show 1")).toBeDisabled()
  })

  it("locks unticked series at the picked-series cap", () => {
    const full = Array.from({ length: 500 }, (_, index) => 1000 + index)
    render(
      <PanelHarness
        series={shows(2)}
        initial={{
          tagIds: [],
          picks: [
            { tag_id: 1, series_ids: [1] },
            { tag_id: 5, series_ids: full.slice(1) },
          ],
        }}
      />,
    )
    expect(screen.getByLabelText("Show 1")).toBeEnabled()
    expect(screen.getByLabelText("Show 2")).toBeDisabled()
  })

  it("locks unticking under a full tag that would exceed the cap", () => {
    render(
      <PanelHarness
        series={shows(3)}
        initial={{
          tagIds: [1],
          picks: [
            {
              tag_id: 5,
              series_ids: Array.from({ length: 499 }, (_, i) => 1000 + i),
            },
          ],
        }}
      />,
    )
    // 499 picked + the 2 other series of the tag would be 501.
    expect(screen.getByLabelText("Show 1")).toBeDisabled()
  })
})

describe("TagSeriesPanel inside the checklist", () => {
  const TAGS: RemindarrTag[] = [
    { id: 1, label: "anime" },
    { id: 2, label: "kids" },
  ]

  beforeEach(() => {
    vi.mocked(useRemindarrTags).mockReturnValue(queryResult(TAGS))
    vi.mocked(useRemindarrSeries).mockReturnValue(
      queryResult([...shows(45, 1, 1), ...shows(45, 2, 101)]),
    )
  })

  function Checklist() {
    const [selection, setSelection] = useState(EMPTY)
    return (
      <TagChecklist
        tagIds={selection.tagIds}
        picks={selection.picks}
        onChange={setSelection}
        disabled={false}
      />
    )
  }

  it("returns to page 1 when the panel is collapsed and reopened", async () => {
    const user = userEvent.setup()
    render(<Checklist />)
    const chevron = screen.getByRole("button", {
      name: "Show series for anime",
    })
    await user.click(chevron)
    await user.click(screen.getByRole("button", { name: "Next page" }))
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument()

    await user.click(chevron)
    expect(
      screen.queryByRole("group", { name: "Series tagged anime" }),
    ).not.toBeInTheDocument()
    await user.click(chevron)
    expect(screen.getByText("Page 1 of 3")).toBeInTheDocument()
  })

  it("pages two open panels independently", async () => {
    const user = userEvent.setup()
    render(<Checklist />)
    await user.click(
      screen.getByRole("button", { name: "Show series for anime" }),
    )
    await user.click(
      screen.getByRole("button", { name: "Show series for kids" }),
    )
    const anime = screen.getByRole("group", { name: "Series tagged anime" })
    const kids = screen.getByRole("group", { name: "Series tagged kids" })

    await user.click(within(kids).getByRole("button", { name: "Next page" }))
    await user.click(within(kids).getByRole("button", { name: "Next page" }))
    expect(within(kids).getByText("Page 3 of 3")).toBeInTheDocument()
    expect(within(anime).getByText("Page 1 of 3")).toBeInTheDocument()
  })
})
