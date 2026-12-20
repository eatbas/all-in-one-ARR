import { useState } from "react"
import {
  ArchiveIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  FolderIcon,
  HistoryIcon,
  LayoutGridIcon,
  LibraryIcon,
  RefreshCwIcon,
  SearchIcon,
  SparklesIcon,
  TableIcon,
} from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/shared/components/ui/button"
import { Checkbox } from "@/shared/components/ui/checkbox"
import { Input } from "@/shared/components/ui/input"
import { posterUrl } from "@/shared/lib/api"
import type {
  MoveRecord,
  WatchedMovie,
  MovieMove,
} from "@/shared/lib/generated"
import { useWatchedarr, useWatchedarrAction } from "@/shared/lib/queries"
import { cn } from "@/shared/lib/utils"
import { formatCount, formatBytes } from "@/shared/lib/format"
import { MoveDialog } from "./MoveDialog"
import { sibling, recommend, type Shortcut } from "./folders"

type Selection = { movies: WatchedMovie[]; shortcut?: Shortcut }
const filters = ["All", "Movies", "Animations"] as const
const gold = "text-amber-800 dark:text-amber-300"
const viewKey = "watchedarr.layout"

function History({ items }: { items: MoveRecord[] }) {
  if (!items.length)
    return (
      <p className="py-14 text-center text-muted-foreground">No moves yet.</p>
    )
  return (
    <div className="divide-y">
      {items.map((h, i) => (
        <article className="flex flex-wrap items-center gap-3 py-3" key={i}>
          <img
            className="h-16 w-11 rounded object-cover"
            alt=""
            loading="lazy"
            src={posterUrl("movie", h.tmdb)}
          />
          <div className="min-w-0 flex-1 space-y-1 text-sm">
            <p className="font-medium">{h.title}</p>
            <p className="text-xs break-all text-muted-foreground">
              {h.source} → {h.destination}
            </p>
            <p className="text-xs text-muted-foreground">
              {new Date(h.submitted * 1000).toLocaleString()}
            </p>
          </div>
          <div className="text-right text-sm">
            <div
              className={cn(
                (h.status === "Rejected" || h.status === "Check Radarr") &&
                  "text-destructive",
              )}
            >
              {h.status === "Pending" ? "Checking Radarr…" : h.status}
            </div>
            <div
              className={cn(
                "text-xs text-muted-foreground",
                h.plex === "Check Plex" && gold,
              )}
            >
              {h.plex === "Watched" ? "Watched on Plex" : h.plex}
            </div>
          </div>
        </article>
      ))}
    </div>
  )
}

export function Watchedarr() {
  const { data, error, isFetching } = useWatchedarr()
  const action = useWatchedarrAction()
  const [history, setHistory] = useState(false)
  const [grid, setGrid] = useState(
    () => localStorage.getItem(viewKey) !== "table",
  )
  const [filter, setFilter] = useState<(typeof filters)[number]>("All")
  const [search, setSearch] = useState("")
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState<number[]>([])
  const [dialog, setDialog] = useState<Selection | null>(null)
  const movies = data?.movies ?? [],
    roots = data?.roots ?? []
  const groups = {
    All: movies,
    Movies: movies.filter((m) => !m.animation),
    Animations: movies.filter((m) => m.animation),
  }
  const visible = groups[filter].filter((m) =>
    m.title.toLowerCase().includes(search.trim().toLowerCase()),
  )
  const chosen = visible.filter((m) => selected.includes(m.id))
  const matches = visible.filter((m) => recommend(m, roots)).length
  const size = grid ? 12 : 10
  const pages = Math.ceil(visible.length / size)
  const current = Math.max(0, Math.min(page, pages - 1))
  const shown = visible.slice(current * size, (current + 1) * size)
  const waiting =
    data?.history.filter((h) => h.status === "Pending").length ?? 0
  const disabled = !!error || action.isPending
  function reset() {
    setPage(0)
    setSelected([])
  }
  function submit(moves: MovieMove[] | null) {
    action.mutate(moves ? { moves, confirmed: true } : null, {
      onSuccess: (result) => {
        if (moves) {
          const rejected = result.history
            .slice(0, moves.length)
            .filter((h) => h.status === "Rejected").length
          if (rejected)
            toast.error(
              "Radarr rejected " +
                formatCount(rejected, "move") +
                ". Check History.",
            )
          else if (!result.message)
            toast.success("Sent to Radarr. Track progress in History.")
          setSelected([])
          setDialog(null)
        } else {
          reset()
          toast.success("Watchedarr refreshed")
        }
      },
      onError: (err) => {
        toast.error(err.message)
        setDialog(null)
        reset()
      },
    })
  }
  function actions(items: WatchedMovie[], bulk = false) {
    const single = items[0]
    const smart = !bulk && recommend(single, roots)
    const available = (s: Shortcut) =>
      items.every((m) => roots.includes(sibling(m, s)))
    const label = bulk ? "selected titles" : single.title
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        {!smart && available("archive") && (
          <Button
            size="sm"
            className="flex-1 gap-1 text-xs has-[>svg]:px-2"
            variant="outline"
            disabled={disabled}
            aria-label={"Archive " + label}
            onClick={() => setDialog({ movies: items, shortcut: "archive" })}
          >
            <ArchiveIcon className="size-3.5" />
            Archive
          </Button>
        )}
        {(smart || (bulk && available("collections"))) && (
          <Button
            size="sm"
            variant="outline"
            className={cn(
              "flex-1 gap-1 text-xs has-[>svg]:px-2",
              smart &&
                "border-amber-500/40 bg-amber-500/10 dark:bg-amber-500/10",
              smart && gold,
            )}
            aria-label={"Move " + label + " to Collections"}
            disabled={disabled}
            onClick={() =>
              setDialog({ movies: items, shortcut: "collections" })
            }
          >
            {smart ? (
              <SparklesIcon className="size-3.5" />
            ) : (
              <LibraryIcon className="size-3.5" />
            )}
            {bulk ? "Collections" : "Collection"}
          </Button>
        )}
        <Button
          variant="outline"
          size="sm"
          className="flex-1 gap-1 text-xs has-[>svg]:px-2"
          disabled={disabled}
          aria-label={"Choose folder for " + label}
          onClick={() => setDialog({ movies: items })}
        >
          Move to
          <ChevronDownIcon className="size-3.5" />
        </Button>
      </div>
    )
  }
  function card(m: WatchedMovie) {
    const checked = selected.includes(m.id)
    const checkbox = (
      <Checkbox
        checked={checked}
        aria-label={"Select " + m.title}
        onCheckedChange={(value) =>
          setSelected(
            value ? [...selected, m.id] : selected.filter((id) => id !== m.id),
          )
        }
      />
    )
    const kind = m.animation ? "Animation" : "Movie"
    const date = m.watched
      ? new Date(m.watched * 1000).toLocaleDateString(undefined, {
          year: "numeric",
          month: "short",
          day: "numeric",
        })
      : "Date unknown"
    const poster = (
      <img
        src={posterUrl("movie", m.tmdb)}
        alt=""
        className={cn(
          "bg-muted object-cover",
          grid ? "aspect-[2/3] w-full" : "h-[66px] w-11 shrink-0 rounded",
        )}
        loading="lazy"
      />
    )
    const title = (
      <div className="min-w-0 space-y-1">
        <h2 className="text-sm leading-tight font-semibold">{m.title}</h2>
        <p className="text-xs text-muted-foreground">
          {!grid && kind + " · "}
          {m.year} · {m.quality} · {formatBytes(m.size)}
        </p>
        <p
          className={cn("text-xs text-muted-foreground", !grid && "lg:hidden")}
        >
          Watched {date}
          {m.plays > 1 ? " · " + formatCount(m.plays, "play") : ""}
        </p>
        {recommend(m, roots) && (
          <p className={cn("flex items-center gap-1 text-xs", gold)}>
            <SparklesIcon className="size-3.5 shrink-0" />
            Keep with {m.related[0]}
            {m.related.length > 1 ? " +" + (m.related.length - 1) : ""}
          </p>
        )}
      </div>
    )
    if (!grid)
      return (
        <tr
          key={m.id}
          className={cn("border-b last:border-none", checked && "bg-muted/60")}
        >
          <td className="w-9 pl-3">{checkbox}</td>
          <td className="p-2">
            <div className="flex items-center gap-3">
              {poster}
              {title}
            </div>
            <div className="mt-2 sm:hidden">{actions([m])}</div>
          </td>
          <td className="hidden px-2 lg:table-cell">
            {date}
            <div className="text-xs text-muted-foreground">
              {formatCount(m.plays, "play")}
            </div>
          </td>
          <td className="hidden w-52 p-2 sm:table-cell">{actions([m])}</td>
        </tr>
      )
    return (
      <article
        key={m.id}
        className={cn(
          "flex min-w-0 flex-col overflow-hidden rounded-xl border shadow-xs",
          checked && "ring-2 ring-primary",
        )}
      >
        <div className="relative">
          {poster}
          <div className="absolute top-2 left-2 flex rounded-md bg-background p-1.5 shadow">
            {checkbox}
          </div>
          <span className="absolute bottom-2 left-2 flex items-center gap-1 rounded-md bg-black/80 px-2 py-1 text-xs text-white">
            <FolderIcon className="size-3" />
            {kind}
          </span>
        </div>
        <div className="p-3">{title}</div>
        <div className="mt-auto px-2 pb-2">{actions([m])}</div>
      </article>
    )
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Watchedarr</h1>
          <p className="text-sm text-muted-foreground">
            My Plex account · Radarr{" "}
            {data &&
              "· Checked " + new Date(data.checked * 1000).toLocaleTimeString()}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!history && (
            <div className="flex rounded-lg bg-muted p-1">
              {[true, false].map((v) => (
                <Button
                  key={String(v)}
                  size="sm"
                  variant={v === grid ? "outline" : "ghost"}
                  aria-pressed={v === grid}
                  onClick={() => {
                    setGrid(v)
                    setPage(0)
                    localStorage.setItem(viewKey, v ? "grid" : "table")
                  }}
                >
                  {v ? <LayoutGridIcon /> : <TableIcon />}
                  {v ? "Grid" : "Table"}
                </Button>
              ))}
            </div>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={isFetching || action.isPending}
            onClick={() => submit(null)}
          >
            <RefreshCwIcon
              className={cn((isFetching || action.isPending) && "animate-spin")}
            />
            Refresh
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-b">
        <Button
          className={cn(
            "rounded-none border-b-2 border-transparent",
            !history && "border-foreground",
          )}
          variant="ghost"
          aria-pressed={!history}
          onClick={() => setHistory(false)}
        >
          To organize{" "}
          <span className="rounded bg-muted px-1.5 text-xs">
            {movies.length}
          </span>
        </Button>
        <Button
          className={cn(
            "rounded-none border-b-2 border-transparent",
            history && "border-foreground",
          )}
          variant="ghost"
          aria-pressed={history}
          onClick={() => setHistory(true)}
        >
          <HistoryIcon />
          History {waiting > 0 && "(" + waiting + " pending)"}
        </Button>
      </div>
      {(error || data?.message) && (
        <p role="alert" className="text-sm text-destructive">
          {error?.message ?? data?.message}
        </p>
      )}
      {!data && !error && <p role="status">Checking Radarr and Plex…</p>}
      {data &&
        (history ? (
          <History items={data.history} />
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1">
                {filters.map((key) => (
                  <Button
                    key={key}
                    size="sm"
                    className="px-2 text-xs sm:text-sm"
                    aria-pressed={filter === key}
                    variant={filter === key ? "secondary" : "ghost"}
                    onClick={() => {
                      setFilter(key)
                      reset()
                    }}
                  >
                    {key}{" "}
                    <span className="text-xs text-muted-foreground">
                      {groups[key].length}
                    </span>
                  </Button>
                ))}
              </div>
              <div className="relative w-full sm:w-56">
                <SearchIcon className="absolute top-2.5 left-3 size-4 text-muted-foreground" />
                <Input
                  type="search"
                  aria-label="Search titles"
                  className="pl-9"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value)
                    reset()
                  }}
                  placeholder="Search titles…"
                />
              </div>
            </div>
            {visible.length ? (
              <>
                <div className="flex min-h-8 flex-wrap items-center justify-between gap-2 text-xs">
                  <label className="flex items-center gap-2">
                    <Checkbox
                      aria-label="Select all"
                      checked={
                        chosen.length === visible.length
                          ? true
                          : chosen.length
                            ? "indeterminate"
                            : false
                      }
                      onCheckedChange={(v) =>
                        setSelected(v ? visible.map((m) => m.id) : [])
                      }
                    />
                    {chosen.length
                      ? chosen.length + " selected"
                      : "Select all " + visible.length}
                  </label>
                  {chosen.length ? (
                    actions(chosen, true)
                  ) : matches ? (
                    <span className={cn("flex items-center gap-1", gold)}>
                      <SparklesIcon className="size-4" />
                      {matches} collection {matches === 1 ? "match" : "matches"}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">
                      Recently watched first
                    </span>
                  )}
                </div>
                {grid ? (
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(205px,1fr))]">
                    {shown.map(card)}
                  </div>
                ) : (
                  <div className="overflow-hidden rounded-xl border">
                    <table
                      aria-label="Watched movies"
                      className="w-full text-left text-sm"
                    >
                      <thead className="bg-muted/50 text-xs text-muted-foreground">
                        <tr>
                          <th aria-label="Select" />
                          <th className="p-3">Title</th>
                          <th className="hidden p-2 lg:table-cell">
                            Last watched
                          </th>
                          <th className="hidden p-2 sm:table-cell">Move to</th>
                        </tr>
                      </thead>
                      <tbody>{shown.map(card)}</tbody>
                    </table>
                  </div>
                )}
                {pages > 1 && (
                  <div className="flex items-center justify-end gap-3 text-xs">
                    <Button
                      size="icon-sm"
                      variant="outline"
                      disabled={!current}
                      aria-label="Previous page"
                      onClick={() => setPage(current - 1)}
                    >
                      <ChevronLeftIcon />
                    </Button>{" "}
                    Page {current + 1} of {pages}
                    <Button
                      size="icon-sm"
                      variant="outline"
                      disabled={current + 1 >= pages}
                      aria-label="Next page"
                      onClick={() => setPage(current + 1)}
                    >
                      <ChevronRightIcon />
                    </Button>
                  </div>
                )}
              </>
            ) : (
              !data.message &&
              !error && (
                <p className="py-14 text-center text-muted-foreground">
                  {search
                    ? "No matching titles."
                    : "No watched titles to organize."}
                </p>
              )
            )}
          </>
        ))}
      {dialog && (
        <MoveDialog
          {...dialog}
          roots={roots}
          busy={action.isPending}
          close={() => setDialog(null)}
          confirm={submit}
        />
      )}
    </div>
  )
}
