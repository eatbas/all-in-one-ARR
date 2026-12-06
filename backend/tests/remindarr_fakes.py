"""In-process Sonarr and Plex fakes shared by the Remindarr engine tests.

Served through ``httpx.MockTransport``, they back a real
:class:`RemindarrSonarrClient` and a real :class:`PlexClient`, so the clients
and the engine's refresh, notification and settings flows run together.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.clients.plex import PlexClient
from modules.remindarr.client import RemindarrSonarrClient

PLEX_SERVICE = {"url": "http://plex:32400", "api_key": "plex-token"}


def sonarr_series(
    series_id: int, tags: list[int], tvdb_id: int | None, **extra: Any
) -> dict[str, Any]:
    return {
        "id": series_id,
        "title": f"Series {series_id}",
        "titleSlug": f"series-{series_id}",
        "tags": tags,
        "tvdbId": tvdb_id,
        "monitored": True,
        **extra,
    }


def sonarr_episode(
    episode_id: int, season: int, number: int, file_id: int, **extra: Any
) -> dict[str, Any]:
    return {
        "id": episode_id,
        "seasonNumber": season,
        "episodeNumber": number,
        "episodeFileId": file_id,
        "title": f"Episode {number}",
        "airDateUtc": f"2026-11-{number:02d}T00:00:00Z",
        "monitored": True,
        **extra,
    }


class FakeSonarr:
    """Minimal read-only Sonarr v3 API: status, tags, series, episodes, files."""

    def __init__(self) -> None:
        self.status: dict[str, Any] = {"appName": "Sonarr", "version": "4.0.20"}
        self.tags: list[Any] = [
            {"id": 2, "label": "watch-together"},
            {"id": 1, "label": "anime"},
            {"id": 3, "label": "Kids"},
            {"id": 0, "label": "zero"},
            {"id": 4, "label": "  "},
            "bad",
        ]
        self.series = [
            sonarr_series(1, [1], 101),
            sonarr_series(2, [2], None),
            sonarr_series(3, [1, 3], 103),
            sonarr_series(4, [3], 104),
            sonarr_series(5, [1], 105, monitored=False),
            sonarr_series(6, [2], 106),
        ]
        self.episodes: dict[int, list[dict[str, Any]]] = {
            1: [
                sonarr_episode(11, 1, 1, 111),
                sonarr_episode(12, 1, 2, 112),
                sonarr_episode(13, 1, 3, 113),
                sonarr_episode(14, 1, 4, 0),
                sonarr_episode(15, 1, 5, 115, monitored=False),
            ],
            2: [sonarr_episode(21, 1, 1, 211)],
            3: [sonarr_episode(31, 1, 1, 311)],
            6: [sonarr_episode(61, 1, 1, 0)],
        }
        self.files: dict[int, list[dict[str, Any]]] = {
            1: [
                {"id": 111, "dateAdded": "2026-11-18T10:00:00Z"},
                {"id": 112, "dateAdded": "2026-11-21T06:00:00Z"},
                {"id": 113, "dateAdded": "2026-11-19T10:00:00Z"},
            ],
            2: [{"id": 211, "dateAdded": "2026-11-17T10:00:00Z"}],
            3: [{"id": 311, "dateAdded": "2026-11-20T10:00:00Z"}],
        }
        self.fail: dict[str, int] = {}
        self.paths: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        if code := self.fail.get(path):
            return httpx.Response(code)
        if path == "/api/v3/system/status":
            return httpx.Response(200, json=self.status)
        if path == "/api/v3/tag":
            return httpx.Response(200, json=self.tags)
        if path == "/api/v3/series":
            return httpx.Response(200, json=self.series)
        series_id = int(request.url.params["seriesId"])
        if path == "/api/v3/episode":
            return httpx.Response(200, json=self.episodes.get(series_id, []))
        return httpx.Response(200, json=self.files.get(series_id, []))

    def client(self) -> RemindarrSonarrClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return RemindarrSonarrClient(
            app="sonarr", base_url="http://sonarr", api_key="key", http_client=http
        )


def plex_leaf(season: int, number: int, views: int | None = None) -> dict[str, Any]:
    leaf: dict[str, Any] = {"parentIndex": season, "index": number}
    if views is not None:
        leaf["viewCount"] = views
    return leaf


class FakePlex:
    """Minimal Plex Media Server: sections, shows with GUIDs, ``allLeaves``."""

    def __init__(self) -> None:
        self.sections = [
            {"key": "1", "type": "show"},
            {"key": "2", "type": "movie"},
            {"key": "3", "type": "show"},
        ]
        self.shows: dict[str, list[dict[str, Any]]] = {
            "1": [
                {"ratingKey": "100", "title": "S1", "Guid": [{"id": "tvdb://101"}]},
                {"ratingKey": "400", "title": "S4", "Guid": [{"id": "tvdb://104"}]},
            ],
            # A 4K library holding the same show again.
            "3": [
                {"ratingKey": "200", "title": "S1 4K", "Guid": [{"id": "tvdb://101"}]}
            ],
        }
        self.leaves: dict[str, list[dict[str, Any]]] = {
            "100": [plex_leaf(1, 1), plex_leaf(1, 2, 0)],
            "200": [plex_leaf(1, 1, 2)],
            "400": [plex_leaf(1, 1)],
        }
        self.fail: int | None = None
        # Raw ``MediaContainer`` bodies served instead of the fake library.
        self.containers: dict[str, dict[str, Any]] = {}
        self.paths: list[str] = []
        self.tokens: set[str] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        self.tokens.add(request.headers["X-Plex-Token"])
        if self.fail is not None:
            return httpx.Response(self.fail)
        if path in self.containers:
            return httpx.Response(200, json={"MediaContainer": self.containers[path]})
        if path == "/library/sections":
            return httpx.Response(
                200, json={"MediaContainer": {"Directory": self.sections}}
            )
        if path.endswith("/all"):
            key = path.split("/")[3]
            return httpx.Response(
                200, json={"MediaContainer": {"Metadata": self.shows[key]}}
            )
        key = path.split("/")[3]
        return httpx.Response(
            200, json={"MediaContainer": {"Metadata": self.leaves[key]}}
        )

    def client(self) -> PlexClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return PlexClient(
            base_url=PLEX_SERVICE["url"],
            api_key=PLEX_SERVICE["api_key"],
            http_client=http,
        )
