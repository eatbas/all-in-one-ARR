"""Tests for core.services_api (Seer/Sonarr/Radarr settings + test)."""

from __future__ import annotations

from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.services_api import create_services_router
from tests.conftest import StubArr, StubService, make_ctx


def build_client(ctx) -> TestClient:
    app = FastAPI()
    app.include_router(create_services_router(ctx))
    return TestClient(app)


def _activity_actions(ctx) -> list[str]:
    return [entry["action"] for entry in ctx.db.recent_activity()]


def test_get_services_masks_keys(db) -> None:
    ctx = make_ctx(db=db)
    body = build_client(ctx).get("/api/settings/services").json()
    assert body["seer"]["url"] == "http://js:5055"
    assert body["seer"]["api_key_set"] is True
    assert body["sonarr"]["api_key_set"] is False
    # No raw api_key is ever returned.
    assert "api_key" not in body["seer"]


def test_put_service_updates_store_and_client(db) -> None:
    sonarr = StubArr()
    ctx = make_ctx(db=db, sonarr=sonarr)
    resp = build_client(ctx).put(
        "/api/settings/services/sonarr",
        json={"url": "http://sonarr:8989", "api_key": "sk"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["sonarr"] == {"url": "http://sonarr:8989", "api_key_set": True}
    sonarr.update_credentials.assert_called_once_with(
        base_url="http://sonarr:8989", api_key="sk"
    )
    assert any(a["action"] == "Sonarr connection saved" for a in db.recent_activity())


def test_put_service_without_change_does_not_record_activity(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/seer",
        json={"url": "http://js:5055"},
    )
    assert resp.status_code == 200
    assert resp.json()["seer"]["url"] == "http://js:5055"
    assert not any("connection saved" in a for a in _activity_actions(ctx))


def test_put_unknown_service_is_404(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put("/api/settings/services/jellyfin", json={"url": "x"})
    assert resp.status_code == 404


def test_put_service_normalises_url(db) -> None:
    seer = make_ctx(db=db).seer
    ctx = make_ctx(db=db, seer=seer)
    resp = build_client(ctx).put(
        "/api/settings/services/seer",
        json={"url": "seer:5055"},
    )
    assert resp.status_code == 200
    assert resp.json()["seer"]["url"] == "http://seer:5055"
    seer.update_credentials.assert_called_once_with(
        base_url="http://seer:5055", api_key="k"
    )


def test_put_service_strips_trailing_slashes(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/seer",
        json={"url": "http://js:5055/"},
    )
    assert resp.status_code == 200
    assert resp.json()["seer"]["url"] == "http://js:5055"


def test_put_service_rejects_unsupported_scheme(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/seer",
        json={"url": "ftp://host"},
    )
    assert resp.status_code == 422
    assert "http:// or https://" in resp.json()["detail"]


def test_test_service_ok(db) -> None:
    radarr = StubArr()
    radarr.test_connection = AsyncMock(
        return_value={"ok": True, "detail": "Connected to Radarr 5.0"}
    )
    ctx = make_ctx(db=db, radarr=radarr)
    body = build_client(ctx).post("/api/services/radarr/test").json()
    assert body == {"ok": True, "detail": "Connected to Radarr 5.0"}
    assert "Radarr connection test passed" in _activity_actions(ctx)


def test_test_service_failure(db) -> None:
    seer = make_ctx(db=db).seer
    seer.test_connection = AsyncMock(
        return_value={"ok": False, "detail": "Seer returned HTTP 403"}
    )
    ctx = make_ctx(db=db, seer=seer)
    body = build_client(ctx).post("/api/services/seer/test").json()
    assert body["ok"] is False
    assert "403" in body["detail"]
    assert "Seer connection test failed" in _activity_actions(ctx)


def test_test_unknown_service_is_404(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).post("/api/services/jellyfin/test")
    assert resp.status_code == 404


def test_get_services_masks_new_service_shapes(db) -> None:
    body = build_client(make_ctx(db=db)).get("/api/settings/services").json()
    # API-key-only services expose only the boolean (no url field).
    assert body["tmdb"] == {"api_key_set": False}
    assert body["omdb"] == {
        "api_key_set": False,
        "api_key_2_set": False,
        "api_key_3_set": False,
        "api_key_4_set": False,
    }
    assert body["sabnzbd"] == {"url": "", "api_key_set": False}
    # qBittorrent exposes url in clear, api_key masked away.
    assert body["qbittorrent"] == {"url": "", "api_key_set": False}
    assert "api_key" not in body["qbittorrent"]


def test_put_api_key_only_service_applies_just_the_key(db) -> None:
    tmdb = StubService()
    ctx = make_ctx(db=db, tmdb=tmdb)
    resp = build_client(ctx).put("/api/settings/services/tmdb", json={"api_key": "tk"})
    assert resp.status_code == 200
    assert resp.json()["tmdb"] == {"api_key_set": True}
    tmdb.update_credentials.assert_called_once_with(api_key="tk")
    assert "TMDB connection saved" in _activity_actions(ctx)


def test_put_qbittorrent_service_applies_url_and_api_key(db) -> None:
    qbit = StubService()
    ctx = make_ctx(db=db, qbittorrent=qbit)
    resp = build_client(ctx).put(
        "/api/settings/services/qbittorrent",
        json={"url": "http://qb:8080", "api_key": "qbt_key"},
    )
    assert resp.status_code == 200
    assert resp.json()["qbittorrent"] == {
        "url": "http://qb:8080",
        "api_key_set": True,
    }
    qbit.update_credentials.assert_called_once_with(
        base_url="http://qb:8080", api_key="qbt_key"
    )


def test_put_plex_service_applies_url_and_token(db) -> None:
    plex = StubService()
    ctx = make_ctx(db=db, plex=plex)
    resp = build_client(ctx).put(
        "/api/settings/services/plex",
        json={"url": "http://plex:32400", "api_key": "plex-token"},
    )
    assert resp.status_code == 200
    # The token is reduced to a boolean like every other secret.
    assert resp.json()["plex"] == {"url": "http://plex:32400", "api_key_set": True}
    assert "plex-token" not in resp.text
    plex.update_credentials.assert_called_once_with(
        base_url="http://plex:32400", api_key="plex-token"
    )
    assert "Plex connection saved" in _activity_actions(ctx)


def test_test_plex_service_ok(db) -> None:
    plex = StubService()
    plex.test_connection = AsyncMock(
        return_value={"ok": True, "detail": "Connected to Plex Home (1.41.0)"}
    )
    ctx = make_ctx(db=db, plex=plex)
    body = build_client(ctx).post("/api/services/plex/test").json()
    assert body == {"ok": True, "detail": "Connected to Plex Home (1.41.0)"}
    assert "Plex connection test passed" in _activity_actions(ctx)


def test_test_new_service_ok(db) -> None:
    sab = StubService()
    sab.test_connection = AsyncMock(
        return_value={"ok": True, "detail": "Connected to SABnzbd"}
    )
    ctx = make_ctx(db=db, sabnzbd=sab)
    body = build_client(ctx).post("/api/services/sabnzbd/test").json()
    assert body == {"ok": True, "detail": "Connected to SABnzbd"}


def test_put_omdb_extra_keys_round_trip(db) -> None:
    # The three rotation keys save, mask to booleans, and are pushed into the
    # live client alongside the primary in one update.
    ctx = make_ctx(db=db)
    body = (
        build_client(ctx)
        .put(
            "/api/settings/services/omdb",
            json={"api_key": "k1", "api_key_2": "k2", "api_key_4": "k4"},
        )
        .json()
    )
    assert body["omdb"] == {
        "api_key_set": True,
        "api_key_2_set": True,
        "api_key_3_set": False,
        "api_key_4_set": True,
    }
    assert ctx.settings_store.service_fields("omdb") == {
        "api_key": "k1",
        "api_key_2": "k2",
        "api_key_3": "",
        "api_key_4": "k4",
    }
    ctx.omdb.update_credentials.assert_called_with(
        api_key="k1", api_key_2="k2", api_key_3="", api_key_4="k4"
    )


def test_put_omdb_clearing_one_key_keeps_the_others(db) -> None:
    ctx = make_ctx(db=db)
    client = build_client(ctx)
    client.put(
        "/api/settings/services/omdb",
        json={"api_key": "k1", "api_key_2": "k2"},
    )
    body = client.put("/api/settings/services/omdb", json={"api_key_2": ""}).json()
    assert body["omdb"]["api_key_set"] is True
    assert body["omdb"]["api_key_2_set"] is False
    assert ctx.settings_store.service_fields("omdb")["api_key"] == "k1"


# ---- Telegram (bot token + chat id) ----

_BOT_TOKEN = "123456:FAKE-test-token_abcdefghijklmnopqrstu"


def test_put_telegram_service_applies_token_and_chat_id(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/telegram",
        json={"api_key": _BOT_TOKEN, "chat_id": " -1001234567890 "},
    )
    assert resp.status_code == 200
    # The chat id is returned in clear; the bot token never is.
    assert resp.json()["telegram"] == {
        "api_key_set": True,
        "chat_id": " -1001234567890 ",
    }
    assert _BOT_TOKEN not in resp.text
    ctx.telegram.update_credentials.assert_called_once_with(
        api_key=_BOT_TOKEN, chat_id=" -1001234567890 "
    )
    assert "Telegram connection saved" in _activity_actions(ctx)


def test_put_telegram_accepts_a_channel_username(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/telegram", json={"chat_id": "@my_channel"}
    )
    assert resp.status_code == 200
    assert resp.json()["telegram"]["chat_id"] == "@my_channel"


def test_put_telegram_blank_chat_id_clears_it(db) -> None:
    ctx = make_ctx(db=db)
    client = build_client(ctx)
    client.put("/api/settings/services/telegram", json={"chat_id": "42"})
    body = client.put("/api/settings/services/telegram", json={"chat_id": ""}).json()
    assert body["telegram"]["chat_id"] == ""


def test_put_telegram_rejects_an_invalid_chat_id(db) -> None:
    ctx = make_ctx(db=db)
    resp = build_client(ctx).put(
        "/api/settings/services/telegram",
        json={"api_key": _BOT_TOKEN, "chat_id": "my chat"},
    )
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": "Chat id must be a numeric chat id or an @channel username"
    }
    # Nothing is saved or pushed into the client.
    assert ctx.settings_store.service_fields("telegram") == {
        "api_key": "",
        "chat_id": "",
    }
    ctx.telegram.update_credentials.assert_not_called()


def test_put_plex_ignores_an_unused_chat_id(db) -> None:
    ctx = make_ctx(db=db)
    client = build_client(ctx)
    resp = client.put(
        "/api/settings/services/plex",
        json={"url": "http://plex:32400", "chat_id": "not a chat id"},
    )
    assert resp.status_code == 200
    assert resp.json()["plex"]["url"] == "http://plex:32400"
    assert "chat_id" not in resp.json()["plex"]
    # The same value is still rejected for Telegram, which declares the field.
    rejected = client.put(
        "/api/settings/services/telegram", json={"chat_id": "not a chat id"}
    )
    assert rejected.status_code == 422


def test_test_telegram_service_sends_through_test_connection(db) -> None:
    ctx = make_ctx(db=db)
    body = build_client(ctx).post("/api/services/telegram/test").json()
    assert body == {"ok": True, "detail": "Test message sent to chat 42."}
    ctx.telegram.test_connection.assert_awaited_once()
    ctx.telegram.status_probe.assert_not_awaited()
    assert "Telegram connection test passed" in _activity_actions(ctx)
