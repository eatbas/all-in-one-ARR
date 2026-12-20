import type { WatchedMovie, MovieMove } from "@/shared/lib/generated"

export type Shortcut = "archive" | "collections"
export function sibling(m: WatchedMovie, folder: Shortcut) {
  return m.source.slice(0, m.source.lastIndexOf("/") + 1) + folder
}
export function folderGroup(path: string) {
  return path.split("/").at(-2) === "animations" ? "Animations" : "Movies"
}
export function folderName(path: string) {
  const name = path.split("/").at(-1)!
  return name.charAt(0).toUpperCase() + name.slice(1)
}
export function recommend(m: WatchedMovie, roots: string[]) {
  return m.related.length > 0 && roots.includes(sibling(m, "collections"))
}
export function plan(
  movies: WatchedMovie[],
  target: Shortcut | string,
): MovieMove[] {
  return movies.map((m) => ({
    id: m.id,
    tmdb: m.tmdb,
    file: m.file,
    source: m.source,
    destination:
      target === "archive" || target === "collections"
        ? sibling(m, target)
        : target,
  }))
}
