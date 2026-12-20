"""Exercise the complete Watchedarr contract against fake Plex and Radarr servers."""

import json
from types import SimpleNamespace

import httpx
import pytest
import respx
from fastapi import FastAPI

from core.clients.arr_client import ArrClient
from core.clients.plex import PlexClient
from core.config import Settings
from core.watchedarr import Watchedarr, create_watchedarr_router, movie_file

BASE = "/data/media/movies/"
NEW = BASE + "new"
ANIM = BASE + "animations/new"
COL = BASE + "collections"
ARC = BASE + "animations/archive"
ROOTS = [NEW, ANIM, COL, ARC]
API = "/api/watchedarr"


def movie(i, root):
    directory = f"{root}/Movie {i}"
    return dict(
        id=i,
        tmdbId=i + 100,
        title=f"Movie {i}",
        year=2025,
        path=directory,
        rootFolderPath=root,
        hasFile=True,
        collection={"tmdbId": 5},
        movieFile={
            "path": directory + "/film.mkv",
            "size": 500,
            "quality": {"quality": {"name": "1080p"}},
        },
    )


def plex(m, plays=1):
    return {
        "Guid": [{"id": "tmdb://" + str(m["tmdbId"])}],
        "viewCount": plays,
        "lastViewedAt": m["id"],
        "Media": [{"Part": [{}, {"file": m["movieFile"]["path"]}]}],
    }


def move(m, dest):
    return {
        "id": m["id"],
        "tmdb": m["tmdbId"],
        "source": m["rootFolderPath"],
        "file": m["movieFile"]["path"],
        "destination": dest,
    }


def container(**entries):
    return httpx.Response(200, json={"MediaContainer": entries})


@pytest.fixture
async def system(db):
    ctx = SimpleNamespace(
        db=db,
        settings=Settings(_env_file=None),
        radarr=ArrClient(name="radarr", base_url="http://radarr", api_key="radarr-key"),
        plex=PlexClient(base_url="http://plex", api_key="owner-token"),
    )
    service = Watchedarr(ctx)
    app = FastAPI()
    app.include_router(create_watchedarr_router(service))
    a, b, c = movie(1, NEW), movie(2, ANIM), movie(3, COL)
    with respx.mock(assert_all_called=False) as mock:
        roots = mock.get("http://radarr/api/v3/rootfolder").respond(
            200,
            json=[{"path": r, "accessible": True} for r in ROOTS]
            + [{"path": "/offline", "accessible": False}],
        )
        library = mock.get("http://radarr/api/v3/movie").respond(
            200, json=[a, b, c, movie(4, NEW), movie(5, NEW)]
        )
        editor = mock.put("http://radarr/api/v3/movie/editor").respond(200, json=[])
        mock.get("http://plex/library/sections").mock(
            return_value=container(
                Directory=[
                    {"type": "movie", "key": str(i), "Location": [{"path": r}]}
                    for i, r in enumerate(ROOTS)
                ]
                + [{"type": "show"}]
            )
        )
        sections = []
        for i, items in enumerate(
            [
                [
                    plex(a),
                    plex(movie(4, NEW), 0),
                    {},
                    plex(movie(5, NEW)) | {"Guid": [{"id": "tmdb://999"}]},
                ],
                [plex(b)],
                [plex(c)],
                [],
            ]
        ):
            sections.append(
                mock.get(f"http://plex/library/sections/{i}/all").mock(
                    return_value=container(Metadata=items)
                )
            )
        scan = mock.get(url__regex=r"http://plex/library/sections/\d/refresh").respond(
            200
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield SimpleNamespace(
                service=service,
                client=client,
                a=a,
                b=b,
                roots=roots,
                library=library,
                editor=editor,
                sections=sections,
                scan=scan,
            )
    await ctx.plex.aclose()
    await ctx.radarr.aclose()


async def test_queue_and_refresh(system):
    s = system
    queue = (await s.client.get(API)).json()
    assert queue["roots"] == sorted(ROOTS)
    b, a = queue["movies"]
    assert b["animation"] and b["related"] == []
    assert a["id"] == 1 and a["related"] == ["Movie 3"]
    request = s.sections[0].calls[0].request
    assert request.headers[
        "X-Plex-Token"
    ] == "owner-token" and "owner-token" not in str(request.url)
    assert (await s.client.get(API)).json() == queue and s.library.call_count == 1
    s.sections[0].mock(return_value=container())
    assert len((await s.client.post(API + "/refresh")).json()["movies"]) == 1
    assert not s.editor.called and not s.scan.called
    assert not movie_file(s.a | {"path": NEW + "er/other"}, NEW)
    assert not movie_file(s.a | {"hasFile": False}, NEW)
    await s.service.refresh()
    s.roots.respond(200, json={})
    assert (await s.client.post(API + "/refresh")).status_code == 502
    s.service.ctx.plex.update_credentials(base_url="", api_key="")
    assert "Connect" in (await s.client.post(API + "/refresh")).json()["message"]


async def test_entire_batch_checked_before_writing(system):
    s = system
    url = API + "/move"
    a = move(s.a, COL)
    assert (await s.client.post(url, json={"moves": [a]})).status_code == 422
    for invalid in (
        a,
        move(s.b, ANIM),
        move(s.b, "/offline"),
        move(s.b, "/arbitrary"),
        move(s.b, ARC) | {"file": "new-file"},
        move(movie(4, NEW), COL),
    ):
        assert (
            await s.client.post(url, json={"confirmed": True, "moves": [a, invalid]})
        ).status_code == 409
    assert not s.editor.called
    s.sections[0].mock(return_value=container(Metadata=[plex(s.a, 0)]))
    assert (
        await s.client.post(url, json={"confirmed": True, "moves": [a]})
    ).status_code == 409
    assert not s.editor.called


async def test_pending_recheck_restart_and_plex_verification(system, monkeypatch):
    s = system
    url = API + "/move"
    body = {"confirmed": True, "moves": [move(s.a, COL), move(s.b, ARC)]}
    result = (await s.client.post(url, json=body)).json()
    assert result["movies"] == []
    assert all(h["status"] == "Pending" for h in result["history"])
    assert not s.scan.called
    assert [json.loads(c.request.content) for c in s.editor.calls] == [
        {"movieIds": [1], "rootFolderPath": COL, "moveFiles": True},
        {"movieIds": [2], "rootFolderPath": ARC, "moveFiles": True},
    ]
    assert (await s.client.post(url, json=body)).status_code == 409
    assert s.editor.call_count == 2
    s.library.respond(200, json=[movie(1, COL), movie(2, ARC)])
    s.sections[2].mock(return_value=container(Metadata=[plex(movie(1, COL))]))
    # A new instance must recover unresolved moves from SQLite.
    restarted = Watchedarr(s.service.ctx)
    queue = await restarted.run()
    assert s.scan.call_count == 4
    assert [(h.status, h.plex) for h in queue.history] == [
        ("Moved", "Waiting for Plex"),
        ("Moved", "Watched"),
    ]
    monkeypatch.setattr("core.watchedarr.time", lambda: queue.checked + 1900)
    assert (await restarted.run()).history[0].plex == "Check Plex"
    assert s.scan.call_count == 4


async def test_mixed_failure_does_not_replay_requests(system, monkeypatch):
    s = system
    s.editor.mock(side_effect=[httpx.Response(400), httpx.ReadTimeout("uncertain")])
    queue = (
        await s.client.post(
            API + "/move",
            json={"confirmed": True, "moves": [move(s.a, COL), move(s.b, ARC)]},
        )
    ).json()
    assert queue["message"] and [h["status"] for h in queue["history"]] == [
        "Pending",
        "Rejected",
    ]
    assert [m["id"] for m in queue["movies"]] == [1]
    monkeypatch.setattr("core.watchedarr.time", lambda: queue["checked"] + 1900)
    assert (await s.service.run()).history[0].status == "Check Radarr"
    assert s.editor.call_count == 2


async def test_plex_scan_error_is_distinct_from_move_failure(system):
    s = system
    await s.client.post(
        API + "/move", json={"confirmed": True, "moves": [move(s.a, COL)]}
    )
    s.scan.respond(403)
    s.library.respond(200, json=[movie(1, COL)])
    h = (await s.service.run(force=True)).history[0]
    assert h.status == "Moved" and h.plex == "Check Plex"


async def test_unmapped_destination_does_not_trigger_unrelated_plex_scan(system):
    s = system
    s.roots.respond(
        200, json=[{"path": r, "accessible": True} for r in [*ROOTS, "/elsewhere"]]
    )
    await s.client.post(
        API + "/move", json={"confirmed": True, "moves": [move(s.a, "/elsewhere")]}
    )
    s.library.respond(200, json=[movie(1, "/elsewhere")])
    h = (await s.service.run(force=True)).history[0]
    assert h.status == "Moved" and h.plex == "Waiting for Plex"
    assert s.scan.call_count == 1
