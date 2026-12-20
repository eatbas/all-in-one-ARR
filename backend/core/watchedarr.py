"""Watchedarr: read the Plex token owner's queue and submit reviewed Radarr moves."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from pathlib import PurePosixPath as Path
from time import time
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, TypeAdapter

from core.clients.plex import PlexClientError
from core.clients.servarr import ServarrClient, ServarrClientError
from core.context import AppContext

HISTORY_KEY = "watchedarr.moves.v1"
Raw = dict[str, Any]


class WatchedMovie(BaseModel):
    id: int
    tmdb: int
    title: str
    year: int
    file: str
    size: int
    quality: str
    source: str
    animation: bool
    plays: int
    watched: int
    related: list[str]


class MovieMove(BaseModel):
    """The file and source identify the exact version shown at confirmation."""

    id: int
    tmdb: int
    file: str
    source: str
    destination: str


class MoveRequest(BaseModel):
    moves: list[MovieMove] = Field(min_length=1, max_length=500)
    confirmed: Literal[True]


class MoveRecord(MovieMove):
    title: str
    submitted: int
    status: Literal["Pending", "Moved", "Rejected", "Check Radarr"] = "Pending"
    plex: Literal["Waiting for Plex", "Watched", "Check Plex"] | None = None


records = TypeAdapter(list[MoveRecord])


class WatchedQueue(BaseModel):
    movies: list[WatchedMovie]
    roots: list[str]
    history: list[MoveRecord]
    checked: int
    message: str | None = None


class Radarr(ServarrClient):
    async def read(self, resource: str) -> list[Raw]:
        data = await self._request("GET", "/api/v3/" + resource)
        if not isinstance(data, list):
            raise ServarrClientError("Invalid Radarr response")
        return self._as_dicts(data)

    async def move(self, ids: list[int], root: str) -> None:
        # Movie Editor changes only the root. Radarr queues its own BulkMoveMovie.
        await self._request(
            "PUT",
            "/api/v3/movie/editor",
            json={"movieIds": ids, "rootFolderPath": root, "moveFiles": True},
        )


def movie_file(movie: Raw, root: str) -> str | None:
    """Reject missing files, sibling prefix matches and stale root metadata."""
    file = (movie.get("movieFile") or {}).get("path")
    if not (file and movie.get("hasFile") and movie.get("rootFolderPath") == root):
        return None
    path = Path(file)
    directory = Path(movie["path"])
    if (
        ".." in path.parts
        or directory.parent != Path(root)
        or not path.is_relative_to(directory)
    ):
        return None
    return file


def build_queue(
    library: list[Raw],
    sources: dict[str, bool],
    watched: dict[tuple[str, int], tuple[int, int]],
    blocked: set[int],
) -> list[WatchedMovie]:
    """Compare TMDB collection IDs only within the corresponding Collections root."""
    collections: dict[tuple[str, int], dict[int, str]] = defaultdict(dict)
    for movie in library:
        root = movie["rootFolderPath"]
        group = (movie.get("collection") or {}).get("tmdbId")
        if group and Path(root).name == "collections" and movie_file(movie, root):
            collections[root, group][movie["tmdbId"]] = movie["title"]
    result = []
    for movie in library:
        root = movie["rootFolderPath"]
        if (
            root not in sources
            or movie["id"] in blocked
            or not (file := movie_file(movie, root))
        ):
            continue
        tmdb = movie["tmdbId"]
        plays, last = watched.get((file, tmdb), (0, 0))
        if plays <= 0:
            continue
        group = (movie.get("collection") or {}).get("tmdbId")
        siblings = collections.get(
            (str(Path(root).with_name("collections")), group or 0), {}
        )
        media = movie["movieFile"]
        result.append(
            WatchedMovie(
                id=movie["id"],
                tmdb=tmdb,
                title=movie["title"],
                year=movie["year"],
                source=root,
                animation=sources[root],
                file=file,
                plays=plays,
                watched=last,
                size=media["size"],
                quality=media["quality"]["quality"]["name"],
                related=sorted(title for key, title in siblings.items() if key != tmdb),
            )
        )
    return sorted(result, key=lambda m: (-m.watched, m.title))


class Watchedarr:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.lock = asyncio.Lock()
        self.cache: WatchedQueue | None = None

    def history(self) -> list[MoveRecord]:
        return records.validate_json(self.ctx.db.app_state_get(HISTORY_KEY) or "[]")

    def save(self, history: list[MoveRecord]) -> None:
        self.ctx.db.app_state_set(HISTORY_KEY, records.dump_json(history).decode())

    async def reconcile(
        self,
        history: list[MoveRecord],
        library: list[Raw],
        sections: dict[str, str],
        now: int,
    ) -> None:
        """Never infer completion from an accepted, asynchronous editor request."""
        by_id = {m["id"]: m for m in library}
        refresh = set()
        checking = []
        for h in history:
            movie = by_id.get(h.id, {})
            file = movie_file(movie, h.destination)
            if h.status == "Pending":
                if file and movie["tmdbId"] == h.tmdb:
                    h.status = "Moved"
                    h.plex = "Waiting for Plex"
                    refresh.update([h.source, h.destination])
                elif now - h.submitted >= 1800:
                    h.status = "Check Radarr"
            if h.plex == "Waiting for Plex":
                checking.append((h, file))
        if not checking:
            return
        # One scan per affected root, even for a large bulk move. No scrobbling.
        self.save(history)
        try:
            for root in sorted(refresh):
                if root in sections:
                    await self.ctx.plex.scan_folder(sections[root], root)
            found = {}
            for dest in {h.destination for h, _ in checking}:
                if dest in sections:
                    found.update(await self.ctx.plex.movie_files(sections[dest]))
            for h, file in checking:
                if file and found.get((file, h.tmdb), (0, 0))[0] > 0:
                    h.plex = "Watched"
                elif now - h.submitted >= 1800:
                    h.plex = "Check Plex"
        except PlexClientError:
            for h, _ in checking:
                h.plex = "Check Plex"

    async def scan(self, radarr: Radarr, history: list[MoveRecord]) -> WatchedQueue:
        now = int(time())
        settings = self.ctx.settings
        sources = {
            settings.WATCHEDARR_MOVIES_NEW.rstrip("/"): False,
            settings.WATCHEDARR_ANIMATIONS_NEW.rstrip("/"): True,
        }
        if not radarr.configured or not self.ctx.plex.configured:
            return WatchedQueue(
                movies=[],
                roots=[],
                history=history,
                checked=now,
                message="Connect Radarr and Plex in Settings.",
            )
        roots = sorted(
            r["path"].rstrip("/")
            for r in await radarr.read("rootfolder")
            if r.get("accessible") and str(r.get("path")).startswith("/")
        )
        sections = await self.ctx.plex.movie_sections()
        active = {
            root: kind
            for root, kind in sources.items()
            if root in sections and root in roots
        }
        files = {}
        for section in {sections[root] for root in active}:
            files.update(await self.ctx.plex.movie_files(section))
        library = await radarr.read("movie")
        if any(h.status == "Pending" or h.plex == "Waiting for Plex" for h in history):
            await self.reconcile(history, library, sections, now)
            self.save(history)
        queue = build_queue(
            library, active, files, {h.id for h in history if h.status == "Pending"}
        )
        missing = sorted(sources.keys() - active.keys())
        return WatchedQueue(
            movies=queue,
            roots=roots,
            history=history,
            checked=now,
            message="Check Radarr and Plex library paths for " + ", ".join(missing)
            if missing
            else None,
        )

    async def submit(
        self, radarr: Radarr, queue: WatchedQueue, body: MoveRequest
    ) -> None:
        candidates = {m.id: m for m in queue.movies}
        groups: dict[str, list[MoveRecord]] = defaultdict(list)
        for move in body.moves:
            m = candidates.pop(move.id, None)
            if not m or (m.source, m.file, m.tmdb) != (
                move.source,
                move.file,
                move.tmdb,
            ):
                raise HTTPException(
                    409,
                    "Selection changed or is no longer watched. Refresh and review again.",
                )
            if move.destination not in queue.roots or move.source == move.destination:
                raise HTTPException(
                    409, "Choose a different, accessible Radarr root folder."
                )
            groups[move.destination].append(
                MoveRecord(**move.model_dump(), title=m.title, submitted=int(time()))
            )
        # Validate the entire selection before submitting even the first group.
        for destination, batch in groups.items():
            queue.history = batch + queue.history
            self.save(queue.history)
            try:
                await radarr.move([h.id for h in batch], destination)
            except ServarrClientError as exc:
                # A timeout can occur after acceptance. Keep those pending to avoid retries.
                if exc.status_code and 400 <= exc.status_code < 500:
                    for h in batch:
                        h.status = "Rejected"
                else:
                    queue.message = (
                        "Radarr's response was unclear. Check History before retrying."
                    )
                self.save(queue.history)
        pending = {h.id for h in queue.history if h.status == "Pending"}
        queue.movies = [m for m in queue.movies if m.id not in pending]

    async def run(
        self, *, force: bool = False, body: MoveRequest | None = None
    ) -> WatchedQueue:
        async with self.lock:
            if self.cache and not force and not body:
                busy = any(
                    h.status == "Pending" or h.plex == "Waiting for Plex"
                    for h in self.cache.history
                )
                if time() - self.cache.checked < (15 if busy else 900):
                    return self.cache
            self.cache = None
            conn = self.ctx.radarr.connection_fields()
            radarr = Radarr(
                app="radarr", base_url=conn["base_url"], api_key=conn["api_key"]
            )
            history = self.history()
            try:
                queue = await self.scan(radarr, history)
                if body:
                    await self.submit(radarr, queue, body)
            except (
                ServarrClientError,
                PlexClientError,
                httpx.InvalidURL,
                KeyError,
                TypeError,
                ValueError,
                AttributeError,
            ) as exc:
                raise HTTPException(
                    502,
                    "Could not verify the library. Check Radarr and Plex connections and refresh.",
                ) from exc
            finally:
                await radarr.aclose()
            self.cache = queue
            return queue

    async def refresh(self) -> None:
        await self.run(force=True)


def create_watchedarr_router(service: Watchedarr) -> APIRouter:
    router = APIRouter(prefix="/api/watchedarr")

    @router.get("")
    async def watchedarr_queue() -> WatchedQueue:
        return await service.run()

    @router.post("/refresh")
    async def refresh_watchedarr() -> WatchedQueue:
        return await service.run(force=True)

    @router.post("/move")
    async def move_watched_movies(body: MoveRequest) -> WatchedQueue:
        return await service.run(body=body)

    return router
