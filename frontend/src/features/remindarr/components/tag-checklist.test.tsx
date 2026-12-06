import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"

vi.mock("@/shared/lib/queries", () => ({
  useRemindarrTags: vi.fn(),
  useRemindarrSeries: vi.fn(),
}))

import { TagChecklist } from "@/features/remindarr/components/tag-checklist"
import type { Selection } from "@/features/remindarr/selection"
import type { RemindarrSeriesOption, RemindarrTag } from "@/shared/lib/api"
import { useRemindarrSeries, useRemindarrTags } from "@/shared/lib/queries"
import { queryResult } from "@/shared/test/mock-query"

const TAGS: RemindarrTag[] = [
  { id: 1, label: "anime" },
  { id: 3, label: "kids" },
]

const SERIES: RemindarrSeriesOption[] = [
  { id: 10, title: "Dandadan", tag_ids: [1] },
  { id: 11, title: "Blue Lock", tag_ids: [1, 3] },
  { id: 12, title: "Vinland Saga", tag_ids: [3] },
]

/** The checklist holding its selection in state, like the Settings form. */
function Harness({
  initial,
  onChange,
}: {
  initial: Selection
  onChange: (next: Selection) => void
}) {
  const [selection, setSelection] = useState(initial)
  return (
    <TagChecklist
      tagIds={selection.tagIds}
      picks={selection.picks}
      onChange={(next) => {
        setSelection(next)
        onChange(next)
      }}
      disabled={false}
    />
  )
}

function renderChecklist(initial: Selection = { tagIds: [], picks: [] }) {
  const onChange = vi.fn()
  render(<Harness initial={initial} onChange={onChange} />)
  return {
    onChange,
    tags: screen.getByRole("group", { name: "Sonarr tags to track" }),
  }
}

beforeEach(() => {
  vi.mocked(useRemindarrTags).mockReturnValue(queryResult(TAGS))
  vi.mocked(useRemindarrSeries).mockReturnValue(queryResult(SERIES))
})

describe("TagChecklist", () => {
  it("keeps the approved label and help text", () => {
    const { tags } = renderChecklist()
    expect(
      within(tags).getByText(
        "Series carrying any checked tag are tracked. A tag marked “not in Sonarr” matches no series until you uncheck it. Expand a tag to track only some of its series.",
      ),
    ).toBeInTheDocument()
  })

  it("expands and collapses a tag, fetching series only once expanded", async () => {
    const user = userEvent.setup()
    renderChecklist()
    expect(useRemindarrSeries).toHaveBeenLastCalledWith({ enabled: false })
    const chevron = screen.getByRole("button", {
      name: "Show series for anime",
    })
    expect(chevron).toHaveAttribute("aria-expanded", "false")

    await user.click(chevron)
    expect(chevron).toHaveAttribute("aria-expanded", "true")
    expect(useRemindarrSeries).toHaveBeenLastCalledWith({ enabled: true })
    const panel = screen.getByRole("group", { name: "Series tagged anime" })
    expect(chevron).toHaveAttribute("aria-controls", panel.parentElement!.id)
    expect(within(panel).getByLabelText("Blue Lock")).not.toBeChecked()
    expect(within(panel).getByLabelText("Dandadan")).not.toBeChecked()

    await user.click(chevron)
    expect(chevron).toHaveAttribute("aria-expanded", "false")
    expect(
      screen.queryByRole("group", { name: "Series tagged anime" }),
    ).not.toBeInTheDocument()
  })

  it("checks a whole tag", async () => {
    const user = userEvent.setup()
    const { onChange } = renderChecklist()
    await user.click(screen.getByLabelText("anime"))
    expect(onChange).toHaveBeenLastCalledWith({ tagIds: [1], picks: [] })
    expect(screen.getByLabelText("anime")).toBeChecked()
  })

  it("unticking one series of a full tag picks the others", async () => {
    const user = userEvent.setup()
    const { onChange } = renderChecklist({ tagIds: [1], picks: [] })
    await user.click(
      screen.getByRole("button", { name: "Show series for anime" }),
    )
    const panel = screen.getByRole("group", { name: "Series tagged anime" })
    expect(
      within(panel).getByText("2 of 2 series selected"),
    ).toBeInTheDocument()

    await user.click(within(panel).getByLabelText("Dandadan"))
    expect(onChange).toHaveBeenLastCalledWith({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [11] }],
    })
    const tagBox = screen.getByRole("checkbox", { name: "anime" })
    expect(tagBox).toHaveAttribute("aria-checked", "mixed")
    expect(tagBox).toHaveAttribute("data-state", "indeterminate")
  })

  it("renders a partly selected tag as indeterminate and re-checks it fully", async () => {
    const user = userEvent.setup()
    const { onChange } = renderChecklist({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [10] }],
    })
    const tagBox = screen.getByRole("checkbox", { name: "anime" })
    expect(tagBox).toHaveAttribute("aria-checked", "mixed")
    await user.click(tagBox)
    expect(onChange).toHaveBeenLastCalledWith({ tagIds: [1], picks: [] })
  })

  it("shows a stale pick and lets it be unticked", async () => {
    const user = userEvent.setup()
    const { onChange } = renderChecklist({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [10, 12] }],
    })
    await user.click(
      screen.getByRole("button", { name: "Show series for anime" }),
    )
    const panel = screen.getByRole("group", { name: "Series tagged anime" })
    expect(within(panel).getByText("(no longer tagged)")).toBeInTheDocument()
    await user.click(within(panel).getByLabelText(/Vinland Saga/))
    expect(onChange).toHaveBeenLastCalledWith({
      tagIds: [],
      picks: [{ tag_id: 1, series_ids: [10] }],
    })
  })

  it("lists a picked tag Sonarr no longer reports", () => {
    const { tags } = renderChecklist({
      tagIds: [],
      picks: [{ tag_id: 9, series_ids: [10] }],
    })
    expect(within(tags).getByText("tag 9")).toBeInTheDocument()
    expect(within(tags).getByText("(not in Sonarr)")).toBeInTheDocument()
    expect(screen.getByRole("checkbox", { name: /tag 9/ })).toHaveAttribute(
      "aria-checked",
      "mixed",
    )
  })

  it("shows the series loading notice in the panel", async () => {
    const user = userEvent.setup()
    vi.mocked(useRemindarrSeries).mockReturnValue(
      queryResult<RemindarrSeriesOption[]>(undefined, true),
    )
    renderChecklist()
    await user.click(
      screen.getByRole("button", { name: "Show series for kids" }),
    )
    expect(screen.getByText("Loading Sonarr series…")).toBeInTheDocument()
  })

  it("locks unchecked tags at the tag limit, counting partial tags", () => {
    const full = Array.from({ length: 49 }, (_, index) => 100 + index)
    renderChecklist({
      tagIds: full,
      picks: [{ tag_id: 1, series_ids: [10] }],
    })
    expect(screen.getByRole("checkbox", { name: "kids" })).toBeDisabled()
    // A selected tag can always be changed.
    expect(screen.getByRole("checkbox", { name: "anime" })).toBeEnabled()
  })

  it("disables every box while saving", () => {
    render(<TagChecklist tagIds={[1]} picks={[]} onChange={vi.fn()} disabled />)
    expect(screen.getByRole("checkbox", { name: "anime" })).toBeDisabled()
    expect(screen.getByRole("checkbox", { name: "kids" })).toBeDisabled()
  })
})
