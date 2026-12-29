import { render as rtlRender, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import type { ReactElement } from "react"
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest"

vi.mock("@/shared/lib/queries", () => ({
  useTraktSettings: vi.fn(),
  useTraktLists: vi.fn(),
  useAddTraktList: vi.fn(),
  useRemoveTraktList: vi.fn(),
  useGeneralSettings: vi.fn(),
  useUpdateSyncInterval: vi.fn(),
  useUpdateAutoRemoveWhenAvailable: vi.fn(),
}))

import {
  useAddTraktList,
  useGeneralSettings,
  useRemoveTraktList,
  useTraktLists,
  useTraktSettings,
  useUpdateAutoRemoveWhenAvailable,
  useUpdateSyncInterval,
} from "@/shared/lib/queries"
import { ListSettings } from "@/features/list-syncarr/tabs/ListSettings"
import { TooltipProvider } from "@/shared/components/ui/tooltip"
import type {
  GeneralSettings,
  TraktListEntry,
  TraktSettings,
} from "@/shared/lib/api"
import { mutationResult, queryResult } from "@/shared/test/mock-query"
import { expectHelpTooltip } from "@/shared/test/tooltip"

const SETTINGS: TraktSettings = {
  client_id: "abcd1234",
  client_id_hint: "1234",
  client_id_set: true,
  client_secret_set: true,
  connected: true,
  lists: [{ owner_user: "me", slug: "movies", name: "Movies" }],
}

const GENERAL: GeneralSettings = {
  interval_seconds: 60,
  sync_interval_minutes: 15,
  trending_sync_interval_minutes: 60,
  anime_ids_refresh_days: 3,
  rating_ttl_days: 7,
  omdb_daily_budget_per_key: 800,
  auto_remove_when_available: false,
}

function render(ui: ReactElement) {
  return rtlRender(<TooltipProvider>{ui}</TooltipProvider>)
}

let syncIntervalMutate: Mock<(minutes: number) => void>
let autoRemoveMutate: Mock<(enabled: boolean) => void>

beforeEach(() => {
  syncIntervalMutate = vi.fn()
  autoRemoveMutate = vi.fn()
  vi.mocked(useTraktSettings).mockReturnValue(queryResult(SETTINGS))
  vi.mocked(useTraktLists).mockReturnValue(queryResult<TraktListEntry[]>([]))
  vi.mocked(useAddTraktList).mockReturnValue(mutationResult(vi.fn()))
  vi.mocked(useRemoveTraktList).mockReturnValue(mutationResult(vi.fn()))
  vi.mocked(useGeneralSettings).mockReturnValue(queryResult(GENERAL))
  vi.mocked(useUpdateSyncInterval).mockReturnValue(
    mutationResult(syncIntervalMutate),
  )
  vi.mocked(useUpdateAutoRemoveWhenAvailable).mockReturnValue(
    mutationResult(autoRemoveMutate),
  )
})

describe("ListSettings", () => {
  it("prompts to connect when Trakt is not connected", async () => {
    vi.mocked(useTraktSettings).mockReturnValue(
      queryResult<TraktSettings>({ ...SETTINGS, connected: false }),
    )
    const user = userEvent.setup()
    render(<ListSettings />)
    await user.click(screen.getByRole("tab", { name: "Your Trakt lists" }))
    expect(
      screen.getByText("Connect Trakt to discover your lists."),
    ).toBeInTheDocument()
  })

  it("renders the empty, disconnected state before settings load", async () => {
    // Settings is undefined until the first fetch resolves: treat it as not
    // connected with nothing synced rather than crashing on the missing data.
    vi.mocked(useTraktSettings).mockReturnValue(
      queryResult<TraktSettings>(undefined),
    )
    const user = userEvent.setup()
    render(<ListSettings />)
    expect(screen.getByText("No lists selected yet.")).toBeInTheDocument()
    await user.click(screen.getByRole("tab", { name: "Your Trakt lists" }))
    expect(
      screen.getByText("Connect Trakt to discover your lists."),
    ).toBeInTheDocument()
  })
})

describe("ListSettings — sync behaviour", () => {
  it("toggles remove-from-Trakt-when-available on", async () => {
    const user = userEvent.setup()
    render(<ListSettings />)
    const toggle = screen.getByRole("switch", {
      name: "Toggle remove from Trakt when available",
    })
    expect(toggle).not.toBeChecked() // GENERAL has it off
    await user.click(toggle)
    expect(autoRemoveMutate).toHaveBeenCalledWith(true)
  })

  it("reflects the configured auto-remove state", () => {
    vi.mocked(useGeneralSettings).mockReturnValue(
      queryResult({ ...GENERAL, auto_remove_when_available: true }),
    )
    render(<ListSettings />)
    expect(
      screen.getByRole("switch", {
        name: "Toggle remove from Trakt when available",
      }),
    ).toBeChecked()
  })

  it("shows and updates the sync interval", async () => {
    vi.mocked(useGeneralSettings).mockReturnValue(
      queryResult({ ...GENERAL, sync_interval_minutes: 45 }),
    )
    const user = userEvent.setup()
    render(<ListSettings />)
    const combobox = screen.getByRole("combobox", { name: "Sync interval" })
    expect(combobox).toHaveTextContent("45 minutes")
    await user.click(combobox)
    await user.click(screen.getByRole("option", { name: "30 minutes" }))
    expect(syncIntervalMutate).toHaveBeenCalledWith(30)
  })

  it("shows help for sync behaviour controls", async () => {
    const user = userEvent.setup()
    render(<ListSettings />)
    await expectHelpTooltip(
      user,
      "Explain Remove from Trakt when available",
      "Removes the list entry and the Seer request once Seer reports the item available or partially available. A merely-requested item is not removed; media files in Radarr/Sonarr are untouched.",
    )
  })

  it("falls back to defaults when general settings are unset", () => {
    vi.mocked(useGeneralSettings).mockReturnValue(
      queryResult<GeneralSettings>(undefined),
    )
    render(<ListSettings />)
    expect(
      screen.getByRole("switch", {
        name: "Toggle remove from Trakt when available",
      }),
    ).not.toBeChecked()
    expect(
      screen.getByRole("combobox", { name: "Sync interval" }),
    ).toHaveTextContent("15 minutes")
  })
})
