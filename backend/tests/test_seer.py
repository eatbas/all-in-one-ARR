"""Tests for core.clients.seer."""

from __future__ import annotations

import httpx
import pytest
import respx

from core.clients.seer import (
    AVAILABLE,
    REQUEST_DECLINED,
    SEER_ANIMATION_POPULAR_SORT,
    SEER_ANIMATION_TRENDING_SORT,
    SeerClient,
    SeerError,
    SeerUnavailableError,
)

_BASE = "http://js:5055"


def make_client():
    return SeerClient(base_url=_BASE + "/", api_key="key")


@respx.mock
async def test_get_status_available() -> None:
    respx.get(f"{_BASE}/api/v1/movie/100").mock(
        return_value=httpx.Response(200, json={"mediaInfo": {"status": AVAILABLE}})
    )
    client = make_client()
    assert await client.get_status(media_type="movie", tmdb_id=100) == AVAILABLE


@respx.mock
async def test_get_status_no_media_info() -> None:
    respx.get(f"{_BASE}/api/v1/tv/200").mock(
        return_value=httpx.Response(200, json={"mediaInfo": None})
    )
    client = make_client()
    assert await client.get_status(media_type="tv", tmdb_id=200) is None


@respx.mock
async def test_get_status_404_returns_none() -> None:
    respx.get(f"{_BASE}/api/v1/movie/300").mock(return_value=httpx.Response(404))
    client = make_client()
    assert await client.get_status(media_type="movie", tmdb_id=300) is None


@respx.mock
async def test_get_status_other_error_raises() -> None:
    respx.get(f"{_BASE}/api/v1/movie/400").mock(return_value=httpx.Response(500))
    client = make_client()
    with pytest.raises(SeerError):
        await client.get_status(media_type="movie", tmdb_id=400)


@respx.mock
async def test_get_status_network_error_raises() -> None:
    respx.get(f"{_BASE}/api/v1/movie/500").mock(side_effect=httpx.ConnectError("boom"))
    client = make_client()
    with pytest.raises(SeerError):
        await client.get_status(media_type="movie", tmdb_id=500)


@respx.mock
async def test_get_status_connect_error_raises_unavailable() -> None:
    # A connection-level failure means Seer was never reached: it is classified as
    # SeerUnavailableError so loops can stop hammering a dead host for the cycle.
    respx.get(f"{_BASE}/api/v1/movie/500").mock(side_effect=httpx.ConnectError("down"))
    client = make_client()
    with pytest.raises(SeerUnavailableError):
        await client.get_status(media_type="movie", tmdb_id=500)


@respx.mock
async def test_get_status_connect_timeout_raises_unavailable() -> None:
    respx.get(f"{_BASE}/api/v1/movie/500").mock(
        side_effect=httpx.ConnectTimeout("too slow")
    )
    client = make_client()
    with pytest.raises(SeerUnavailableError):
        await client.get_status(media_type="movie", tmdb_id=500)


@respx.mock
async def test_get_status_read_timeout_is_not_unavailable() -> None:
    # A read timeout means Seer WAS reached but responded slowly: a plain SeerError,
    # so callers keep treating it as a per-item failure rather than an outage.
    respx.get(f"{_BASE}/api/v1/movie/500").mock(side_effect=httpx.ReadTimeout("slow"))
    client = make_client()
    with pytest.raises(SeerError) as excinfo:
        await client.get_status(media_type="movie", tmdb_id=500)
    assert not isinstance(excinfo.value, SeerUnavailableError)


def test_default_client_has_tight_connect_timeout() -> None:
    # The OS-level connect retry to a dead host can take 20+ seconds; the default
    # client must bound the connect phase well below that.
    client = make_client()
    assert client._client.timeout.connect == 5.0


@respx.mock
async def test_get_request_ids_returns_ids() -> None:
    # Request entries without an id are skipped; the rest are returned in order.
    respx.get(f"{_BASE}/api/v1/movie/100").mock(
        return_value=httpx.Response(
            200,
            json={"mediaInfo": {"requests": [{"id": 371}, {"id": None}, {"id": 5}]}},
        )
    )
    client = make_client()
    assert await client.get_request_ids(media_type="movie", tmdb_id=100) == [371, 5]


@respx.mock
async def test_get_request_ids_empty_when_no_media_info() -> None:
    respx.get(f"{_BASE}/api/v1/tv/200").mock(return_value=httpx.Response(404))
    client = make_client()
    assert await client.get_request_ids(media_type="tv", tmdb_id=200) == []


@respx.mock
async def test_get_request_ids_network_error_raises() -> None:
    respx.get(f"{_BASE}/api/v1/movie/100").mock(side_effect=httpx.ConnectError("x"))
    client = make_client()
    with pytest.raises(SeerError):
        await client.get_request_ids(media_type="movie", tmdb_id=100)


@pytest.mark.parametrize(
    ("requests", "expected"),
    [
        ([{"id": 5, "status": REQUEST_DECLINED}], True),
        # Only the newest request counts, whatever order Seer lists them in.
        ([{"id": 9, "status": 4}, {"id": 5, "status": REQUEST_DECLINED}], False),
        ([{"id": 5, "status": 4}, {"id": 9, "status": REQUEST_DECLINED}], True),
        ([{"id": None, "status": REQUEST_DECLINED}], False),
        ([], False),
    ],
)
@respx.mock
async def test_latest_request_declined(requests, expected) -> None:
    respx.get(f"{_BASE}/api/v1/tv/200").mock(
        return_value=httpx.Response(200, json={"mediaInfo": {"requests": requests}})
    )
    client = make_client()
    assert (
        await client.latest_request_declined(media_type="tv", tmdb_id=200) is expected
    )


@respx.mock
async def test_latest_request_declined_false_without_media_info() -> None:
    respx.get(f"{_BASE}/api/v1/tv/200").mock(return_value=httpx.Response(404))
    client = make_client()
    assert await client.latest_request_declined(media_type="tv", tmdb_id=200) is False


@respx.mock
async def test_create_request_without_id_returns_none() -> None:
    # Seer answers 202 with only a message when no seasons can be requested.
    respx.post(f"{_BASE}/api/v1/request").mock(
        return_value=httpx.Response(
            202, json={"message": "No seasons available to request"}
        )
    )
    client = make_client()
    assert await client.create_request(media_type="tv", tmdb_id=200) is None


@respx.mock
async def test_create_request_movie() -> None:
    route = respx.post(f"{_BASE}/api/v1/request").mock(
        return_value=httpx.Response(201, json={"id": 7})
    )
    client = make_client()
    assert await client.create_request(media_type="movie", tmdb_id=100) == 7
    assert json_body(route)["mediaType"] == "movie"
    assert "seasons" not in json_body(route)


@respx.mock
async def test_create_request_tv_includes_seasons() -> None:
    route = respx.post(f"{_BASE}/api/v1/request").mock(
        return_value=httpx.Response(200, json={"id": 8})
    )
    client = make_client()
    assert await client.create_request(media_type="tv", tmdb_id=200) == 8
    assert json_body(route)["seasons"] == "all"


@respx.mock
async def test_create_request_accepts_accepted_response() -> None:
    respx.post(f"{_BASE}/api/v1/request").mock(
        return_value=httpx.Response(202, json={"id": 9})
    )
    client = make_client()
    assert await client.create_request(media_type="movie", tmdb_id=100) == 9


@respx.mock
async def test_create_request_accepted_without_body_returns_none() -> None:
    respx.post(f"{_BASE}/api/v1/request").mock(return_value=httpx.Response(202))
    client = make_client()
    assert await client.create_request(media_type="movie", tmdb_id=100) is None


@respx.mock
async def test_create_request_error_status_raises() -> None:
    respx.post(f"{_BASE}/api/v1/request").mock(return_value=httpx.Response(409))
    client = make_client()
    with pytest.raises(SeerError):
        await client.create_request(media_type="movie", tmdb_id=100)


@respx.mock
async def test_create_request_network_error_raises() -> None:
    respx.post(f"{_BASE}/api/v1/request").mock(side_effect=httpx.ConnectError("x"))
    client = make_client()
    with pytest.raises(SeerError):
        await client.create_request(media_type="movie", tmdb_id=100)


@respx.mock
async def test_delete_request() -> None:
    route = respx.delete(f"{_BASE}/api/v1/request/7").mock(
        return_value=httpx.Response(204)
    )
    client = make_client()
    await client.delete_request(request_id=7)
    assert route.called


@respx.mock
async def test_delete_request_404_is_already_gone() -> None:
    respx.delete(f"{_BASE}/api/v1/request/7").mock(return_value=httpx.Response(404))
    client = make_client()
    await client.delete_request(request_id=7)


@respx.mock
async def test_delete_request_error_status_raises() -> None:
    respx.delete(f"{_BASE}/api/v1/request/7").mock(return_value=httpx.Response(500))
    client = make_client()
    with pytest.raises(SeerError):
        await client.delete_request(request_id=7)


@respx.mock
async def test_delete_request_network_error_raises() -> None:
    respx.delete(f"{_BASE}/api/v1/request/7").mock(side_effect=httpx.ConnectError("x"))
    client = make_client()
    with pytest.raises(SeerError):
        await client.delete_request(request_id=7)


@respx.mock
async def test_test_connection_ok_with_user() -> None:
    respx.get(f"{_BASE}/api/v1/auth/me").mock(
        return_value=httpx.Response(200, json={"username": "erena"})
    )
    result = await make_client().test_connection()
    assert result == {"ok": True, "detail": "Connected as erena"}


@respx.mock
async def test_test_connection_ok_without_user() -> None:
    respx.get(f"{_BASE}/api/v1/auth/me").mock(return_value=httpx.Response(200, json={}))
    result = await make_client().test_connection()
    assert result == {"ok": True, "detail": "Connected"}


@respx.mock
async def test_test_connection_forbidden() -> None:
    respx.get(f"{_BASE}/api/v1/auth/me").mock(return_value=httpx.Response(403))
    result = await make_client().test_connection()
    assert result["ok"] is False
    assert "403" in result["detail"]


@respx.mock
async def test_test_connection_network_error() -> None:
    respx.get(f"{_BASE}/api/v1/auth/me").mock(side_effect=httpx.ConnectError("boom"))
    result = await make_client().test_connection()
    assert result["ok"] is False
    assert "boom" in result["detail"]


@respx.mock
async def test_test_connection_invalid_saved_url_fails_safely() -> None:
    # idna 3.22 rejects this mixed-direction host; HTTPX raises InvalidURL,
    # which is not an HTTPError, before any route could be reached.
    client = SeerClient(base_url="http://3d.שלום.example", api_key="key")
    result = await client.test_connection()
    assert result["ok"] is False
    assert result["detail"].startswith("Connection failed: Invalid IDNA hostname")


@respx.mock
async def test_update_credentials_changes_target() -> None:
    respx.get("http://new:5055/api/v1/movie/100").mock(
        return_value=httpx.Response(200, json={"mediaInfo": {"status": AVAILABLE}})
    )
    client = make_client()
    client.update_credentials(base_url="http://new:5055/", api_key="key2")
    assert await client.get_status(media_type="movie", tmdb_id=100) == AVAILABLE


@respx.mock
async def test_discover_trending_filters_people_and_maps_status() -> None:
    respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 603,
                        "mediaType": "movie",
                        "title": "The Matrix",
                        "releaseDate": "1999-03-31",
                        "mediaInfo": {"status": AVAILABLE},
                    },
                    {
                        "id": 1399,
                        "mediaType": "tv",
                        "name": "Game of Thrones",
                        "firstAirDate": "2011-04-17",
                    },
                    {"id": 5, "mediaType": "person", "name": "Keanu Reeves"},  # dropped
                ]
            },
        )
    )
    rows = await make_client().discover_trending(limit=10)
    assert rows == [
        {
            "media_type": "movie",
            "tmdb": 603,
            "title": "The Matrix",
            "year": 1999,
            "seer_status": AVAILABLE,
        },
        {
            "media_type": "show",
            "tmdb": 1399,
            "title": "Game of Thrones",
            "year": 2011,
            "seer_status": None,
        },
    ]


@respx.mock
async def test_search_filters_media_type_and_drops_people() -> None:
    route = respx.get(f"{_BASE}/api/v1/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 603,
                        "mediaType": "movie",
                        "title": "The Matrix",
                        "releaseDate": "1999-03-31",
                        "mediaInfo": {"status": 5},
                    },
                    {
                        # A show: filtered out of a movie search.
                        "id": 1399,
                        "mediaType": "tv",
                        "name": "Game of Thrones",
                        "firstAirDate": "2011-04-17",
                    },
                    {
                        # A person entry: dropped by the normaliser.
                        "id": 6384,
                        "mediaType": "person",
                        "name": "Keanu Reeves",
                    },
                ]
            },
        )
    )
    rows = await make_client().search(media_type="movie", query="matrix", limit=10)
    assert rows == [
        {
            "media_type": "movie",
            "tmdb": 603,
            "title": "The Matrix",
            "year": 1999,
            "seer_status": 5,
        }
    ]
    assert route.calls.last.request.url.params["query"] == "matrix"
    assert route.calls.last.request.url.params["page"] == "1"


@respx.mock
async def test_search_shows_concatenates_pages_stops_when_empty_and_caps() -> None:
    respx.get(f"{_BASE}/api/v1/search").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 1, "mediaType": "tv", "name": "A"},
                        {"id": 2, "mediaType": "tv", "name": "B"},
                    ]
                },
            ),
            httpx.Response(200, json={"results": []}),
        ]
    )
    rows = await make_client().search(media_type="show", query="a", limit=1, pages=3)
    # The empty second page short-circuits the third; the cap trims to one row.
    assert [row["tmdb"] for row in rows] == [1]


@respx.mock
async def test_discover_popular_movies_uses_default_media_type() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        return_value=httpx.Response(
            200,
            # No mediaType on the result; the type-specific endpoint supplies the default.
            json={
                "results": [
                    {"id": 603, "title": "The Matrix", "release_date": "1999-03-31"}
                ]
            },
        )
    )
    rows = await make_client().discover_popular(media_type="movie", limit=10)
    assert rows == [
        {
            "media_type": "movie",
            "tmdb": 603,
            "title": "The Matrix",
            "year": 1999,
            "seer_status": None,
        }
    ]
    assert route.calls.last.request.url.params["sortBy"] == "popularity.desc"


@respx.mock
async def test_discover_popular_tv_endpoint_and_cap() -> None:
    respx.get(f"{_BASE}/api/v1/discover/tv").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {"id": 1, "name": "A", "firstAirDate": "2020-01-01"},
                    {"id": 2, "name": "B", "firstAirDate": "2021-01-01"},
                ]
            },
        )
    )
    rows = await make_client().discover_popular(media_type="show", limit=1)
    assert [row["tmdb"] for row in rows] == [1]


@respx.mock
async def test_discover_popular_concatenates_pages_and_stops_when_empty() -> None:
    respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [{"id": 1, "title": "A", "release_date": "2020-01-01"}]
                },
            ),
            httpx.Response(
                200,
                json={
                    "results": [{"id": 2, "title": "B", "release_date": "2021-01-01"}]
                },
            ),
            httpx.Response(200, json={"results": []}),
        ]
    )
    rows = await make_client().discover_popular(media_type="movie", limit=40, pages=3)
    assert [row["tmdb"] for row in rows] == [1, 2]


@respx.mock
async def test_discover_trending_stops_on_empty_page() -> None:
    respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "mediaType": "movie",
                            "title": "A",
                            "releaseDate": "2020-01-01",
                        }
                    ]
                },
            ),
            httpx.Response(200, json={"results": []}),
        ]
    )
    rows = await make_client().discover_trending(limit=40, pages=3)
    assert [row["tmdb"] for row in rows] == [1]


@respx.mock
async def test_discover_trending_buckets_fill_from_later_mixed_pages() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "mediaType": "movie",
                            "title": "A",
                            "releaseDate": "2020-01-01",
                        },
                        {"id": 5, "mediaType": "person", "name": "Actor"},
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "mediaType": "movie",
                            "title": "A",
                            "releaseDate": "2020-01-01",
                        },
                        {
                            "id": 2,
                            "mediaType": "movie",
                            "title": "B",
                            "releaseDate": "2021-01-01",
                        },
                        {
                            "id": 10,
                            "mediaType": "tv",
                            "name": "Show A",
                            "firstAirDate": "2022-01-01",
                        },
                    ]
                },
            ),
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 3,
                            "mediaType": "movie",
                            "title": "C",
                            "releaseDate": "2023-01-01",
                        },
                        {
                            "mediaType": "tv",
                            "name": "Show B",
                            "firstAirDate": "2024-01-01",
                        },
                    ]
                },
            ),
            httpx.Response(200, json={"results": []}),
        ]
    )

    buckets = await make_client().discover_trending_buckets(limit_per_media=2, pages=4)

    assert [row["tmdb"] for row in buckets["movie"]] == [1, 2]
    assert [row["tmdb"] for row in buckets["show"]] == [10, None]
    assert route.call_count == 3


@respx.mock
async def test_discover_trending_buckets_stop_when_empty_page_exhausts_feed() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "mediaType": "movie",
                            "title": "A",
                            "releaseDate": "2020-01-01",
                        }
                    ]
                },
            ),
            httpx.Response(200, json={"results": []}),
        ]
    )

    buckets = await make_client().discover_trending_buckets(limit_per_media=2, pages=3)

    assert [row["tmdb"] for row in buckets["movie"]] == [1]
    assert buckets["show"] == []
    assert route.call_count == 2


@respx.mock
async def test_discover_trending_buckets_respect_page_cap_when_still_short() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 1,
                        "mediaType": "movie",
                        "title": "A",
                        "releaseDate": "2020-01-01",
                    }
                ]
            },
        )
    )

    buckets = await make_client().discover_trending_buckets(limit_per_media=2, pages=1)

    assert [row["tmdb"] for row in buckets["movie"]] == [1]
    assert buckets["show"] == []
    assert route.call_count == 1


@respx.mock
async def test_discover_trending_buckets_returns_empty_for_non_positive_bounds() -> (
    None
):
    route = respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": 1, "mediaType": "movie"}]}
        )
    )
    client = make_client()

    assert await client.discover_trending_buckets(limit_per_media=0, pages=1) == {
        "movie": [],
        "show": [],
    }
    assert await client.discover_trending_buckets(limit_per_media=1, pages=0) == {
        "movie": [],
        "show": [],
    }
    assert route.call_count == 0


@respx.mock
async def test_discover_non_200_raises() -> None:
    respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        return_value=httpx.Response(500)
    )
    with pytest.raises(SeerError):
        await make_client().discover_trending()


@respx.mock
async def test_discover_network_error_raises() -> None:
    respx.get(f"{_BASE}/api/v1/discover/trending").mock(
        side_effect=httpx.ConnectError("down")
    )
    with pytest.raises(SeerError):
        await make_client().discover_trending()


@pytest.mark.parametrize(
    ("media_type", "endpoint", "sort_by", "expected_type"),
    [
        ("movie", "movies", SEER_ANIMATION_TRENDING_SORT, "movie"),
        ("show", "tv", SEER_ANIMATION_POPULAR_SORT, "show"),
    ],
)
@respx.mock
async def test_discover_animation_filters_genre_and_sorts(
    media_type: str, endpoint: str, sort_by: str, expected_type: str
) -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/{endpoint}").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 862,
                        "title": "Toy Story",
                        "releaseDate": "1995-11-22",
                        "originalLanguage": "en",
                    }
                ]
            },
        )
    )
    rows = await make_client().discover_animation(
        media_type=media_type, sort_by=sort_by, limit=10
    )
    assert rows == [
        {
            "media_type": expected_type,
            "tmdb": 862,
            "title": "Toy Story",
            "year": 1995,
            "seer_status": None,
        }
    ]
    params = route.calls.last.request.url.params
    assert params["genre"] == "16"
    assert params["sortBy"] == sort_by
    assert params["page"] == "1"


def test_seer_animation_sort_constants() -> None:
    assert SEER_ANIMATION_TRENDING_SORT == "popularity.desc"
    assert SEER_ANIMATION_POPULAR_SORT == "vote_count.desc"


@respx.mock
async def test_discover_animation_drops_japanese_in_either_spelling() -> None:
    respx.get(f"{_BASE}/api/v1/discover/tv").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {"id": 1, "name": "Arcane", "originalLanguage": "en"},
                    # camelCase Japanese: anime, dropped.
                    {"id": 2, "name": "Frieren", "originalLanguage": "ja"},
                    # snake_case Japanese: anime, dropped.
                    {"id": 3, "name": "Dan Da Dan", "original_language": "ja"},
                    # No language: the feed is genre filtered, so kept.
                    {"id": 4, "name": "Bluey"},
                    # snake_case non-Japanese: kept.
                    {"id": 5, "name": "Bob's Burgers", "original_language": "en"},
                ]
            },
        )
    )
    rows = await make_client().discover_animation(
        media_type="show", sort_by=SEER_ANIMATION_TRENDING_SORT, limit=10
    )
    assert [row["tmdb"] for row in rows] == [1, 4, 5]
    assert all(row["media_type"] == "show" for row in rows)


@respx.mock
async def test_discover_animation_pages_past_filtered_page_stops_and_caps() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        side_effect=[
            # Every result is anime, but the response page is non-empty, so
            # paging continues.
            httpx.Response(
                200, json={"results": [{"id": 1, "originalLanguage": "ja"}]}
            ),
            httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 2, "originalLanguage": "en"},
                        {"id": 3, "originalLanguage": "fr"},
                    ]
                },
            ),
            httpx.Response(200, json={"results": [{"id": 4}]}),
            # The empty page stops paging before the page cap.
            httpx.Response(200, json={"results": []}),
        ]
    )
    rows = await make_client().discover_animation(
        media_type="movie", sort_by=SEER_ANIMATION_POPULAR_SORT, limit=40, pages=10
    )
    assert [row["tmdb"] for row in rows] == [2, 3, 4]
    assert route.call_count == 4
    assert [call.request.url.params["page"] for call in route.calls] == [
        "1",
        "2",
        "3",
        "4",
    ]


@respx.mock
async def test_discover_animation_stops_once_kept_rows_fill_the_limit() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/tv").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 1, "originalLanguage": "ja"},
                        {"id": 2, "originalLanguage": "en"},
                    ]
                },
            ),
            httpx.Response(
                200, json={"results": [{"id": 3, "originalLanguage": "en"}]}
            ),
            # The limit is already met after the filter, so this failure must
            # never be requested.
            httpx.Response(503),
        ]
    )
    rows = await make_client().discover_animation(
        media_type="show", sort_by=SEER_ANIMATION_TRENDING_SORT, limit=2, pages=10
    )
    assert [row["tmdb"] for row in rows] == [2, 3]
    assert route.call_count == 2


@respx.mock
async def test_search_stops_once_matching_media_fills_the_limit() -> None:
    route = respx.get(f"{_BASE}/api/v1/search").mock(
        side_effect=[
            # Only the wanted media type counts towards the limit.
            httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 1, "mediaType": "movie", "genreIds": [16]},
                        {"id": 2, "mediaType": "tv", "genreIds": [16]},
                    ]
                },
            ),
            httpx.Response(
                200,
                json={"results": [{"id": 3, "mediaType": "tv", "genreIds": [16]}]},
            ),
            httpx.Response(503),
        ]
    )
    rows = await make_client().search_animation(
        media_type="show", query="x", limit=2, pages=10
    )
    assert [row["tmdb"] for row in rows] == [2, 3]
    assert route.call_count == 2


@respx.mock
async def test_discover_popular_stops_once_the_limit_is_met() -> None:
    route = respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        side_effect=[
            httpx.Response(200, json={"results": [{"id": 1}, {"id": 2}]}),
            httpx.Response(503),
        ]
    )
    rows = await make_client().discover_popular(media_type="movie", limit=2, pages=5)
    assert [row["tmdb"] for row in rows] == [1, 2]
    assert route.call_count == 1


@respx.mock
async def test_discover_animation_caps_at_limit() -> None:
    respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": 1}, {"id": 2}, {"id": 3}]}
        )
    )
    rows = await make_client().discover_animation(
        media_type="movie", sort_by=SEER_ANIMATION_TRENDING_SORT, limit=2
    )
    assert [row["tmdb"] for row in rows] == [1, 2]


@respx.mock
async def test_discover_animation_non_200_raises() -> None:
    respx.get(f"{_BASE}/api/v1/discover/tv").mock(return_value=httpx.Response(400))
    with pytest.raises(SeerError) as exc_info:
        await make_client().discover_animation(
            media_type="show", sort_by=SEER_ANIMATION_POPULAR_SORT
        )
    assert not isinstance(exc_info.value, SeerUnavailableError)


@respx.mock
async def test_discover_animation_connect_error_raises_unavailable() -> None:
    respx.get(f"{_BASE}/api/v1/discover/movies").mock(
        side_effect=httpx.ConnectError("down")
    )
    with pytest.raises(SeerUnavailableError):
        await make_client().discover_animation(
            media_type="movie", sort_by=SEER_ANIMATION_TRENDING_SORT
        )


@respx.mock
async def test_search_animation_keeps_only_non_anime_animation() -> None:
    route = respx.get(f"{_BASE}/api/v1/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 808,
                        "mediaType": "movie",
                        "title": "Shrek",
                        "genreIds": [16, 35],
                        "originalLanguage": "en",
                    },
                    {
                        # snake_case spellings are read too: kept.
                        "id": 809,
                        "mediaType": "movie",
                        "title": "Shrek 2",
                        "genre_ids": [16],
                        "original_language": "en",
                    },
                    {
                        # Animation but Japanese: anime, dropped.
                        "id": 129,
                        "mediaType": "movie",
                        "title": "Spirited Away",
                        "genreIds": [16],
                        "originalLanguage": "ja",
                    },
                    {
                        # Not Animation: dropped.
                        "id": 2,
                        "mediaType": "movie",
                        "title": "Shrek the Musical",
                        "genreIds": [10402],
                        "originalLanguage": "en",
                    },
                    {
                        # No genre ids: search has no server-side genre
                        # filter, so the row is dropped.
                        "id": 3,
                        "mediaType": "movie",
                        "title": "Bare Result",
                        "originalLanguage": "en",
                    },
                    {
                        # Animation, but the other media type: dropped.
                        "id": 4,
                        "mediaType": "tv",
                        "name": "Shrek Show",
                        "genreIds": [16],
                        "originalLanguage": "en",
                    },
                ]
            },
        )
    )
    rows = await make_client().search_animation(
        media_type="movie", query="shrek", limit=10
    )
    assert [row["tmdb"] for row in rows] == [808, 809]
    assert route.calls.last.request.url.params["query"] == "shrek"


@respx.mock
async def test_search_animation_pages_past_filtered_page_and_caps() -> None:
    respx.get(f"{_BASE}/api/v1/search").mock(
        side_effect=[
            httpx.Response(
                200,
                json={"results": [{"id": 1, "mediaType": "tv", "genreIds": [18]}]},
            ),
            httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 2, "mediaType": "tv", "genreIds": [16]},
                        {"id": 3, "mediaType": "tv", "genreIds": [16]},
                    ]
                },
            ),
        ]
    )
    rows = await make_client().search_animation(
        media_type="show", query="x", limit=1, pages=2
    )
    assert [row["tmdb"] for row in rows] == [2]


async def test_aclose() -> None:
    await make_client().aclose()


def json_body(route):
    import json

    return json.loads(route.calls.last.request.content)


@respx.mock
async def test_request_counts_returns_every_bucket() -> None:
    payload = {
        "total": 12,
        "movie": 7,
        "tv": 5,
        "pending": 2,
        "approved": 3,
        "declined": 1,
        "processing": 4,
        "available": 2,
    }
    route = respx.get(f"{_BASE}/api/v1/request/count").mock(
        return_value=httpx.Response(200, json=payload)
    )
    client = make_client()
    assert await client.request_counts() == payload
    assert route.calls.last.request.headers["X-Api-Key"] == "key"


@respx.mock
async def test_request_counts_missing_keys_default_to_zero() -> None:
    respx.get(f"{_BASE}/api/v1/request/count").mock(
        return_value=httpx.Response(200, json={"total": 3, "pending": "bad"})
    )
    client = make_client()
    counts = await client.request_counts()
    assert counts["total"] == 3
    assert counts["pending"] == 0
    assert counts["available"] == 0


@respx.mock
async def test_request_counts_non_200_raises_seer_error() -> None:
    respx.get(f"{_BASE}/api/v1/request/count").mock(return_value=httpx.Response(403))
    client = make_client()
    with pytest.raises(SeerError, match="403") as excinfo:
        await client.request_counts()
    assert not isinstance(excinfo.value, SeerUnavailableError)
    assert "key" not in str(excinfo.value)


@respx.mock
async def test_request_counts_connect_failure_raises_unavailable() -> None:
    respx.get(f"{_BASE}/api/v1/request/count").mock(
        side_effect=httpx.ConnectError("refused")
    )
    client = make_client()
    with pytest.raises(SeerUnavailableError):
        await client.request_counts()


@respx.mock
async def test_request_counts_non_json_raises_seer_error() -> None:
    respx.get(f"{_BASE}/api/v1/request/count").mock(
        return_value=httpx.Response(200, text="<html>login</html>")
    )
    client = make_client()
    with pytest.raises(SeerError, match="non-JSON"):
        await client.request_counts()


@respx.mock
async def test_request_counts_non_object_raises_seer_error() -> None:
    respx.get(f"{_BASE}/api/v1/request/count").mock(
        return_value=httpx.Response(200, json=[1, 2])
    )
    client = make_client()
    with pytest.raises(SeerError, match="invalid payload"):
        await client.request_counts()
