/**
 * Delayed-response tests for the service card's drafts, autosave and test
 * action, run against the real query hooks with a mocked API, so a PUT can be
 * held in flight while the user keeps typing or clicks the test button.
 */
import { act, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

vi.mock("@/shared/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/shared/lib/api")>()
  return {
    ...actual,
    getServiceSettings: vi.fn(),
    updateServiceSettings: vi.fn(),
    testService: vi.fn(),
    getServiceStatuses: vi.fn(),
  }
})

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}))

import { ServiceConnectionCard } from "@/features/settings/components/service-connection-card"
import { TooltipProvider } from "@/shared/components/ui/tooltip"
import * as api from "@/shared/lib/api"
import type { ServicesSettings, UpdateServicePayload } from "@/shared/lib/api"
import { SERVICE_TABS } from "@/shared/lib/services"
import { setup } from "@/shared/test/query-provider"

const AUTOSAVE_DELAY_MS = 800

const TELEGRAM_TAB = SERVICE_TABS.find((tab) => tab.name === "telegram")!
const SEER_TAB = SERVICE_TABS.find((tab) => tab.name === "seer")!

/** The services response with the given Telegram chat id saved. */
function services(chatId: string): ServicesSettings {
  return {
    seer: { url: "http://js:5055", api_key_set: true },
    sonarr: { url: "", api_key_set: false },
    radarr: { url: "", api_key_set: false },
    tmdb: { api_key_set: false },
    omdb: { api_key_set: false },
    sabnzbd: { url: "", api_key_set: false },
    qbittorrent: { url: "", api_key_set: false },
    plex: { url: "", api_key_set: false },
    telegram: { api_key_set: true, chat_id: chatId },
  }
}

/** A PUT held in flight until the test settles it. */
interface HeldSave {
  body: UpdateServicePayload
  resolve: (value: ServicesSettings) => void
  reject: (error: Error) => void
}

let saved = services("11111")
let heldSaves: HeldSave[] = []

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false })
  saved = services("11111")
  heldSaves = []
  vi.mocked(api.getServiceSettings).mockImplementation(() =>
    Promise.resolve(saved),
  )
  vi.mocked(api.getServiceStatuses).mockResolvedValue({
    interval_seconds: 60,
    last_check_at: null,
    services: {},
  })
  vi.mocked(api.updateServiceSettings).mockImplementation(
    (_name, body) =>
      new Promise<ServicesSettings>((resolve, reject) => {
        heldSaves.push({ body, resolve, reject })
      }),
  )
  vi.mocked(api.testService).mockResolvedValue({
    ok: true,
    detail: "Test message sent to chat 22222.",
  })
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
})

/** Let timers and settled promises (React Query's notifications) run. */
async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

async function renderCard(tab = TELEGRAM_TAB) {
  const { wrapper } = setup()
  render(
    <TooltipProvider>
      <ServiceConnectionCard {...tab} />
    </TooltipProvider>,
    { wrapper },
  )
  await flush()
}

function chatIdInput(): HTMLInputElement {
  return screen.getByRole("textbox", { name: "Chat id" })
}

/** The hint beside the Chat id label (the field's header row). */
function chatIdHint(): string {
  const field = chatIdInput().closest("div.flex-col")!
  return field.querySelector(":scope > div > span")?.textContent ?? ""
}

function typeChatId(value: string) {
  act(() => {
    fireEvent.change(chatIdInput(), { target: { value } })
  })
}

/** Settle the oldest held save successfully, as the server would. */
async function acknowledgeSave(chatId: string) {
  const held = heldSaves.shift()!
  saved = services(chatId)
  await act(async () => {
    held.resolve(saved)
    await vi.advanceTimersByTimeAsync(0)
  })
  await flush()
}

function sendButton(): HTMLElement {
  return screen.getByRole("button", { name: "Send test message" })
}

describe("ServiceConnectionCard drafts", () => {
  it("keeps a chat id typed while the previous save is in flight and saves it next", async () => {
    await renderCard()
    expect(chatIdInput()).toHaveValue("11111")

    typeChatId("22222")
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves.map((save) => save.body)).toEqual([{ chat_id: "22222" }])

    // A newer edit while the first PUT is in flight.
    typeChatId("33333")
    expect(chatIdHint()).toBe("Saving…")
    await acknowledgeSave("22222")

    // The acknowledged save does not revert the newer edit…
    expect(chatIdInput()).toHaveValue("33333")
    expect(chatIdHint()).toBe("Unsaved")
    // …which is saved next.
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves.map((save) => save.body)).toEqual([{ chat_id: "33333" }])
    await acknowledgeSave("33333")
    expect(chatIdInput()).toHaveValue("33333")
    expect(chatIdHint()).toBe("Saved")
    expect(api.updateServiceSettings).toHaveBeenCalledTimes(2)
  })

  it("clears the drafts a save stored once it succeeds", async () => {
    await renderCard()
    typeChatId("22222")
    act(() => {
      fireEvent.change(screen.getByLabelText("Bot token"), {
        target: { value: "123456:FAKE-test-token_abcdefghijklmnopqrstu" },
      })
    })
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves[0].body).toEqual({
      chat_id: "22222",
      api_key: "123456:FAKE-test-token_abcdefghijklmnopqrstu",
    })
    await acknowledgeSave("22222")
    expect(screen.getByLabelText("Bot token")).toHaveValue("")
    expect(chatIdInput()).toHaveValue("22222")
    await flush(AUTOSAVE_DELAY_MS)
    expect(api.updateServiceSettings).toHaveBeenCalledTimes(1)
  })

  it("keeps a bot token typed while the previous save is in flight", async () => {
    await renderCard()
    const tokenInput = () => screen.getByLabelText("Bot token")
    act(() => {
      fireEvent.change(tokenInput(), { target: { value: "first-token" } })
    })
    await flush(AUTOSAVE_DELAY_MS)
    act(() => {
      fireEvent.change(tokenInput(), { target: { value: "second-token" } })
    })
    await acknowledgeSave("11111")
    expect(tokenInput()).toHaveValue("second-token")
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves.map((save) => save.body)).toEqual([
      { api_key: "second-token" },
    ])
  })

  it("keeps a URL typed while the previous save is in flight", async () => {
    await renderCard(SEER_TAB)
    const urlInput = () => screen.getByPlaceholderText("http://host:port")
    act(() => {
      fireEvent.change(urlInput(), { target: { value: "http://seer:5055" } })
    })
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves[0].body).toEqual({ url: "http://seer:5055" })
    act(() => {
      fireEvent.change(urlInput(), { target: { value: "http://seer:6066" } })
    })
    const held = heldSaves.shift()!
    saved = {
      ...services("11111"),
      seer: { url: "http://seer:5055", api_key_set: true },
    }
    await act(async () => {
      held.resolve(saved)
      await vi.advanceTimersByTimeAsync(0)
    })
    await flush()
    expect(urlInput()).toHaveValue("http://seer:6066")
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves.map((save) => save.body)).toEqual([
      { url: "http://seer:6066" },
    ])
  })

  it("marks an unsaved replacement chat id as unsaved, not saved", async () => {
    await renderCard()
    expect(chatIdHint()).toBe("Saved")
    typeChatId("22222")
    expect(chatIdHint()).toBe("Unsaved")
  })
})

describe("ServiceConnectionCard test action", () => {
  it("cannot send a test until the displayed chat id is saved", async () => {
    await renderCard()
    expect(sendButton()).toBeEnabled()

    // Immediately after the edit (before the autosave delay) the test would
    // still use the old chat, so it is disabled…
    typeChatId("22222")
    expect(sendButton()).toBeDisabled()
    fireEvent.click(sendButton())
    // …and stays disabled while the PUT is in flight.
    await flush(AUTOSAVE_DELAY_MS)
    expect(heldSaves).toHaveLength(1)
    expect(sendButton()).toBeDisabled()
    fireEvent.click(sendButton())
    expect(api.testService).not.toHaveBeenCalled()

    await acknowledgeSave("22222")
    expect(sendButton()).toBeEnabled()
    fireEvent.click(sendButton())
    await flush()
    expect(api.testService).toHaveBeenCalledTimes(1)
    expect(api.testService).toHaveBeenCalledWith("telegram")
    expect(
      screen.getByText("Test message sent to chat 22222."),
    ).toBeInTheDocument()
  })

  it("stays disabled after a failed save of the displayed chat id", async () => {
    await renderCard()
    typeChatId("not a chat")
    await flush(AUTOSAVE_DELAY_MS)
    const held = heldSaves.shift()!
    await act(async () => {
      held.reject(
        new api.ApiError(
          422,
          "Chat id must be a numeric chat id or an @channel username",
        ),
      )
      await vi.advanceTimersByTimeAsync(0)
    })
    await flush(AUTOSAVE_DELAY_MS)
    // The failed draft is kept (not retried automatically) and not tested.
    expect(chatIdInput()).toHaveValue("not a chat")
    expect(chatIdHint()).toBe("Unsaved")
    expect(sendButton()).toBeDisabled()
    expect(api.updateServiceSettings).toHaveBeenCalledTimes(1)
    expect(api.testService).not.toHaveBeenCalled()
  })

  it("applies the same rule to a regular service's Test connection", async () => {
    await renderCard(SEER_TAB)
    const testButton = () =>
      screen.getByRole("button", { name: "Test connection" })
    expect(testButton()).toBeEnabled()
    act(() => {
      fireEvent.change(screen.getByPlaceholderText("http://host:port"), {
        target: { value: "http://seer:5055" },
      })
    })
    expect(testButton()).toBeDisabled()
  })
})
