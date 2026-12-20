import { useState } from "react"
import {
  ArchiveIcon,
  ChevronDownIcon,
  FolderIcon,
  LibraryIcon,
  SparklesIcon,
} from "lucide-react"
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogTitle,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogCancel,
} from "@/shared/components/ui/alert-dialog"
import { Button } from "@/shared/components/ui/button"
import type { MovieMove, WatchedMovie } from "@/shared/lib/generated"
import { formatBytes, formatCount } from "@/shared/lib/format"
import { posterUrl } from "@/shared/lib/api"
import {
  folderGroup,
  folderName,
  plan,
  recommend,
  sibling,
  type Shortcut,
} from "./folders"

interface Props {
  movies: WatchedMovie[]
  roots: string[]
  shortcut?: Shortcut
  busy: boolean
  close: () => void
  confirm: (moves: MovieMove[]) => void
}

export function MoveDialog({
  movies,
  roots,
  shortcut,
  busy,
  close,
  confirm,
}: Props) {
  const [target, setTarget] = useState<string | undefined>(shortcut)
  const one = movies.length === 1
  const first = movies[0]
  const sources = [...new Set(movies.map((m) => m.source))]
  const available = roots.filter((root) => !sources.includes(root))
  const moves = target ? plan(movies, target) : []
  const destinations = [...new Set(moves.map((m) => m.destination))]
  const canMove =
    moves.length > 0 && destinations.every((d) => available.includes(d))
  const crosses = moves.some(
    (m) => folderGroup(m.source) !== folderGroup(m.destination),
  )
  const smart = one && recommend(first, roots)
  const collection = sibling(first, "collections")
  return (
    <AlertDialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
    >
      <AlertDialogContent className="max-h-[92dvh] overflow-y-auto p-4 sm:p-6">
        <AlertDialogTitle>
          {!target
            ? "Choose a destination"
            : one
              ? "Move to " + folderName(destinations[0]) + "?"
              : "Review " + movies.length + " moves"}
        </AlertDialogTitle>
        <AlertDialogDescription asChild>
          <div className="flex items-center gap-3">
            {one && (
              <img
                className="h-16 w-11 rounded object-cover"
                src={posterUrl("movie", first.tmdb)}
                alt=""
              />
            )}
            <div className="min-w-0">
              <div className="font-medium text-foreground">
                {one
                  ? first.title + " (" + first.year + ")"
                  : formatCount(movies.length, "title") + " selected"}
              </div>
              {one && (
                <div>
                  {first.quality} · {formatBytes(first.size)}
                </div>
              )}
              {sources.map((s) => (
                <div className="break-all text-xs" key={s}>
                  {!one && movies.filter((m) => m.source === s).length + " "}
                  From {s}
                </div>
              ))}
            </div>
          </div>
        </AlertDialogDescription>
        {smart && (
          <div className="space-y-1 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-800 dark:text-amber-300">
            <div className="flex items-center gap-2 font-medium">
              <SparklesIcon className="size-4" />
              Keep this collection together
            </div>
            <div className="text-xs">
              {folderGroup(collection)} / Collections already contains{" "}
              {first.related.join(", ")}.
            </div>
            {target !== collection && target !== "collections" && (
              <Button
                variant="outline"
                className="mt-2 w-full"
                size="sm"
                disabled={busy}
                onClick={() => setTarget(collection)}
              >
                Use suggested folder
              </Button>
            )}
          </div>
        )}
        {!target ? (
          <>
            {sources.length > 1 && (
              <div className="space-y-2">
                <p className="text-sm font-medium">
                  Keep movies and animations separate
                </p>
                <div className="flex flex-wrap gap-2">
                  {(["archive", "collections"] as const).map((d) => (
                    <Button
                      key={d}
                      variant="outline"
                      disabled={
                        !movies.every((m) => available.includes(sibling(m, d)))
                      }
                      onClick={() => setTarget(d)}
                    >
                      {d === "archive" ? <ArchiveIcon /> : <LibraryIcon />}Smart{" "}
                      {folderName(d)}
                    </Button>
                  ))}
                </div>
              </div>
            )}
            {!one && (
              <p className="text-sm text-muted-foreground">
                Or choose one folder for every selected title
              </p>
            )}
            <div className="grid grid-cols-2 gap-3">
              {["Movies", "Animations"].map((group) => (
                <div key={group} className="flex min-w-0 flex-col gap-1.5">
                  <div className="text-sm font-medium">{group}</div>
                  {available
                    .filter((d) => folderGroup(d) === group)
                    .map((d) => (
                      <Button
                        key={d}
                        aria-label={group + " / " + folderName(d)}
                        title={d}
                        size="sm"
                        className="h-auto min-h-9 justify-start py-2 text-xs whitespace-normal sm:text-sm"
                        variant="outline"
                        onClick={() => setTarget(d)}
                      >
                        <FolderIcon className="size-3.5" />
                        <span className="min-w-0 break-all">
                          {folderName(d)}
                        </span>
                      </Button>
                    ))}
                </div>
              ))}
            </div>
            {!available.length && (
              <div role="alert">No other accessible Radarr folders.</div>
            )}
          </>
        ) : (
          <>
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <span className="text-sm font-medium">Destination</span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={() => setTarget(undefined)}
                >
                  Change folder
                  <ChevronDownIcon />
                </Button>
              </div>
              {destinations.map((d) => (
                <div
                  key={d}
                  className="space-y-1 rounded-lg border bg-muted/50 p-3 text-sm"
                >
                  <div className="flex items-center gap-2 font-medium">
                    <FolderIcon className="size-4 shrink-0" />
                    {folderGroup(d)} / {folderName(d)}
                  </div>
                  <code className="text-xs break-all">{d}</code>
                  {!one && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      {movies
                        .filter((_, i) => moves[i].destination === d)
                        .map((m) => m.title)
                        .join(", ")}
                    </p>
                  )}
                </div>
              ))}
            </div>
            {!canMove && (
              <div role="alert">
                This root is unavailable. Choose another folder.
              </div>
            )}
            {crosses && (
              <p
                role="alert"
                className="text-sm text-amber-800 dark:text-amber-300"
              >
                This moves titles between Movies and Animations.
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              Radarr will move the files. Watchedarr will check the destination
              and Plex watch status in History.
            </p>
          </>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Keep in New</AlertDialogCancel>
          {target && (
            <Button disabled={!canMove || busy} onClick={() => confirm(moves)}>
              {busy
                ? "Submitting…"
                : one
                  ? "Move movie"
                  : "Move " + movies.length + " titles"}
            </Button>
          )}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
