import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { Watchedarr } from "./Watchedarr"
import type {
  WatchedMovie,
  WatchedQueue,
  MoveRequest,
} from "@/shared/lib/generated"
import { NavBadge } from "@/shared/layout/nav-badge"

const source = "/movies/new",
  animation = "/movies/animations/new"
const a: WatchedMovie = {
  id: 1,
  title: "Sequel",
  year: 2020,
  tmdb: 101,
  source,
  animation: false,
  file: source + "/film.mkv",
  related: ["Original", "Prequel"],
  plays: 2,
  watched: 100,
  quality: "1080p",
  size: 1024,
}
const b = {
  ...a,
  id: 2,
  title: "Cartoon",
  animation: true,
  tmdb: 102,
  source: animation,
  file: animation + "/film.mkv",
  related: [],
  plays: 1,
  watched: 0,
}
const base: WatchedQueue = {
  checked: 100,
  history: [],
  movies: [a, b],
  roots: [
    source,
    animation,
    "/movies/collections",
    "/movies/animations/collections",
    "/movies/archive",
    "/movies/animations/archive",
    "/movies/turkish",
  ],
}
const mockFetch = vi.fn()
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const dialog = () => within(screen.getByRole("alertdialog"))
const click = async (name: string | RegExp) => userEvent.click(button(name))
let sent: MoveRequest | undefined

function show(data = base) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  mockFetch.mockImplementation(async (url: string, init: RequestInit) => {
    if (url.endsWith("/move")) {
      sent = JSON.parse(String(init.body)) as MoveRequest
      return Response.json({
        ...data,
        movies: [],
        history: sent.moves.map((m) => ({
          ...m,
          title: "Sequel",
          status: "Pending",
          submitted: 100,
        })),
      })
    }
    return Response.json(data)
  })
  render(
    <QueryClientProvider client={client}>
      <NavBadge source="watchedarr" collapsed={false} />
      <Watchedarr />
    </QueryClientProvider>,
  )
}
beforeEach(() => {
  localStorage.clear()
  sent = undefined
  vi.stubGlobal("fetch", mockFetch)
})
afterEach(() => vi.unstubAllGlobals())

it("recommends related titles but allows a different accessible root after review", async () => {
  show()
  expect(await screen.findByText("Keep with Original +1")).toBeVisible()
  expect(await screen.findByLabelText("2 watched movies")).toBeVisible()
  await click("Move Sequel to Collections")
  expect(dialog().getByText(/contains Original, Prequel/)).toBeVisible()
  await click("Change folder")
  expect(screen.queryByRole("button", { name: "Movies / New" })).toBeNull()
  await click("Movies / Turkish")
  expect(dialog().getByText("/movies/turkish")).toBeVisible()
  await click("Keep in New")
  expect(sent).toBeUndefined()
  await click("Choose folder for Sequel")
  await click("Use suggested folder")
  await click("Change folder")
  await click("Movies / Turkish")
  await click("Move movie")
  await screen.findByRole("button", { name: /History .*1 pending/ })
  expect(button(/To organize/)).toHaveAttribute("aria-pressed", "true")
  expect(screen.queryByRole("alertdialog")).toBeNull()
  await click(/History/)
  expect(await screen.findByText("Checking Radarr…")).toBeVisible()
  expect(sent).toEqual({
    confirmed: true,
    moves: [
      {
        id: 1,
        tmdb: 101,
        file: a.file,
        source,
        destination: "/movies/turkish",
      },
    ],
  })
})

it("splits mixed selections into the matching roots, including across layouts", async () => {
  show()
  await screen.findByText("Cartoon")
  await userEvent.click(
    screen.getByRole("checkbox", { name: "Select Cartoon" }),
  )
  await userEvent.click(
    screen.getByRole("checkbox", { name: "Select Cartoon" }),
  )
  await userEvent.click(screen.getByRole("checkbox", { name: "Select all" }))
  await click("Table")
  await click("Archive selected titles")
  expect(dialog().getByText("/movies/animations/archive")).toBeVisible()
  await click("Change folder")
  await click("Movies / Turkish")
  expect(dialog().getByRole("alert")).toHaveTextContent(
    "between Movies and Animations",
  )
  await click("Change folder")
  await click("Smart Collections")
  expect(dialog().getByText("/movies/animations/collections")).toBeVisible()
  await click("Move 2 titles")
  await screen.findByRole("button", { name: /History .*2 pending/ })
  expect(button(/To organize/)).toHaveAttribute("aria-pressed", "true")
  expect(button("Table")).toHaveAttribute("aria-pressed", "true")
  await waitFor(() =>
    expect(sent?.moves.map((m) => m.destination)).toEqual([
      "/movies/collections",
      "/movies/animations/collections",
    ]),
  )
})

it("filters and refreshes without moving or changing watch history", async () => {
  show()
  await screen.findByText("Cartoon")
  await click(/Animations 1/)
  expect(screen.queryByText("Sequel")).toBeNull()
  await click("Archive Cartoon")
  await click("Keep in New")
  await userEvent.type(screen.getByRole("searchbox"), "none")
  expect(screen.getByText("No matching titles.")).toBeVisible()
  await click("Refresh")
  await waitFor(() =>
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/watchedarr/refresh",
      expect.objectContaining({ method: "POST" }),
    ),
  )
  await click("History")
  expect(screen.getByText("No moves yet.")).toBeVisible()
  expect(sent).toBeUndefined()
})

it("supports pagination and hides suggestions if the target is inaccessible", async () => {
  show({
    ...base,
    roots: [],
    movies: Array.from({ length: 13 }, (_, i) => ({
      ...a,
      id: i,
      title: "Film " + i,
    })),
  })
  await screen.findByText("Film 1")
  await click("Next page")
  expect(screen.getByText("Film 12")).toBeVisible()
  await click("Previous page")
  await click("Choose folder for Film 0")
  expect(
    dialog().getByText("No other accessible Radarr folders."),
  ).toBeVisible()
  expect(screen.queryByText("Use suggested folder")).toBeNull()
})
