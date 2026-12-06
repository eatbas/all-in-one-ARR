"""Tests for core.clients.telegram (Telegram Bot API client)."""

from __future__ import annotations

import json
import logging

import httpx
import pytest
import respx

from core.clients.telegram import (
    TEST_MESSAGE,
    TelegramClient,
    TelegramClientError,
    is_valid_chat_id,
)
from core.logging import configure_logging
from tests.conftest import capture_logger

_BASE = "https://api.telegram.org"
# A clearly fake token in BotFather's ``<bot id>:<secret>`` shape.
_TOKEN = "123456:FAKE-test-token_abcdefghijklmnopqrstu"
_CHAT = "-1001234567890"
_GET_ME = f"{_BASE}/bot{_TOKEN}/getMe"
_SEND = f"{_BASE}/bot{_TOKEN}/sendMessage"
_ME = {"ok": True, "result": {"id": 123456, "is_bot": True, "username": "aio_bot"}}


def make_client(*, api_key: str = _TOKEN, chat_id: str = _CHAT) -> TelegramClient:
    return TelegramClient(api_key=api_key, chat_id=chat_id)


def _error(code: int, description: str, **extra: object) -> httpx.Response:
    body: dict[str, object] = {
        "ok": False,
        "error_code": code,
        "description": description,
        **extra,
    }
    return httpx.Response(code, json=body)


# ---- configuration ----


def test_configured_needs_token_and_chat_id() -> None:
    assert make_client().configured is True
    assert make_client(api_key=" ").configured is False
    assert make_client(chat_id="").configured is False


def test_update_credentials_replaces_token_and_chat() -> None:
    client = make_client(api_key="", chat_id="")
    client.update_credentials(api_key=_TOKEN, chat_id="@my_channel")
    assert client.configured is True


def test_blank_base_url_falls_back_to_the_public_api() -> None:
    client = TelegramClient(api_key=_TOKEN, chat_id=_CHAT, base_url="")
    assert client._base_url == _BASE


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("42", True),
        ("-1001234567890", True),
        ("@my_channel", True),
        ("@abc", False),
        ("@1channel", False),
        ("12a", False),
        ("--5", False),
        ("", False),
    ],
)
def test_is_valid_chat_id(value: str, valid: bool) -> None:
    assert is_valid_chat_id(value) is valid


# ---- status_probe (never sends) ----


@respx.mock
async def test_status_probe_calls_get_me_only() -> None:
    get_me = respx.post(_GET_ME).mock(return_value=httpx.Response(200, json=_ME))
    send = respx.post(_SEND).mock(return_value=httpx.Response(200, json=_ME))
    result = await make_client().status_probe()
    assert result == {"ok": True, "detail": "Connected to Telegram bot @aio_bot"}
    assert get_me.called
    assert not send.called


@respx.mock
async def test_status_probe_without_username_uses_a_fallback_name() -> None:
    respx.post(_GET_ME).mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"id": 1}})
    )
    result = await make_client().status_probe()
    assert result == {"ok": True, "detail": "Connected to Telegram bot (unnamed bot)"}


@respx.mock
async def test_status_probe_reports_a_rejected_token() -> None:
    respx.post(_GET_ME).mock(return_value=_error(401, "Unauthorized"))
    result = await make_client().status_probe()
    assert result == {"ok": False, "detail": "Telegram rejected the bot token"}


@pytest.mark.parametrize(
    ("api_key", "chat_id", "detail"),
    [
        ("", _CHAT, "Telegram bot token is not set"),
        (_TOKEN, " ", "Telegram chat id is not set"),
    ],
)
@respx.mock
async def test_blank_settings_are_reported_without_a_request(
    api_key: str, chat_id: str, detail: str
) -> None:
    client = make_client(api_key=api_key, chat_id=chat_id)
    assert await client.status_probe() == {"ok": False, "detail": detail}
    assert await client.test_connection() == {"ok": False, "detail": detail}
    assert not respx.calls


@respx.mock
async def test_malformed_token_makes_no_request() -> None:
    client = make_client(api_key="123/../../evil:short")
    result = await client.test_connection()
    assert result == {"ok": False, "detail": "Telegram bot token is not valid"}
    assert not respx.calls
    with pytest.raises(TelegramClientError, match="not valid"):
        await client.send_message("hi")
    assert not respx.calls


# ---- test_connection (sends a real message) ----


@respx.mock
async def test_connection_sends_the_test_message() -> None:
    respx.post(_GET_ME).mock(return_value=httpx.Response(200, json=_ME))
    send = respx.post(_SEND).mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {}})
    )
    result = await make_client().test_connection()
    assert result == {"ok": True, "detail": f"Test message sent to chat {_CHAT}."}
    body = json.loads(send.calls.last.request.content)
    assert body == {
        "chat_id": _CHAT,
        "text": TEST_MESSAGE,
        "link_preview_options": {"is_disabled": True},
    }
    assert "parse_mode" not in body


@respx.mock
async def test_connection_reports_a_rejected_chat_id() -> None:
    respx.post(_GET_ME).mock(return_value=httpx.Response(200, json=_ME))
    respx.post(_SEND).mock(return_value=_error(400, "Bad Request: chat not found"))
    result = await make_client().test_connection()
    assert result == {
        "ok": False,
        "detail": "Telegram rejected the chat id: Bad Request: chat not found",
    }


# ---- send_message errors ----


@respx.mock
async def test_send_message_posts_plain_text() -> None:
    send = respx.post(_SEND).mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {}})
    )
    await make_client(chat_id=f" {_CHAT} ").send_message("🔔 <b>verbatim</b>")
    body = json.loads(send.calls.last.request.content)
    assert body["chat_id"] == _CHAT
    assert body["text"] == "🔔 <b>verbatim</b>"


@pytest.mark.parametrize(
    ("response", "message", "status_code", "retry_after"),
    [
        (_error(404, "Not Found"), "Telegram rejected the bot token", 404, None),
        (
            _error(403, "Forbidden: bot was kicked from the group chat"),
            "Telegram rejected the chat id: Forbidden: bot was kicked from the "
            "group chat",
            403,
            None,
        ),
        (
            _error(
                429,
                "Too Many Requests: retry after 17",
                parameters={"retry_after": 17},
            ),
            "Telegram rate limit reached; retry after 17s",
            429,
            17,
        ),
        (
            _error(429, "Too Many Requests"),
            "Telegram rate limit reached",
            429,
            None,
        ),
        (
            _error(400, "Bad Request: message is too long"),
            "Telegram returned HTTP 400: Bad Request: message is too long",
            400,
            None,
        ),
        (httpx.Response(502, json=[]), "Telegram returned HTTP 502", 502, None),
        (
            httpx.Response(200, json={"ok": False, "error_code": 401}),
            "Telegram rejected the bot token",
            401,
            None,
        ),
        (
            httpx.Response(200, json={"ok": False, "description": "odd"}),
            "Telegram returned HTTP 200: odd",
            200,
            None,
        ),
    ],
)
@respx.mock
async def test_send_message_maps_api_errors(
    response: httpx.Response,
    message: str,
    status_code: int,
    retry_after: int | None,
) -> None:
    respx.post(_SEND).mock(return_value=response)
    with pytest.raises(TelegramClientError) as raised:
        await make_client().send_message("hi")
    assert str(raised.value) == message
    assert raised.value.status_code == status_code
    assert raised.value.retry_after == retry_after


@respx.mock
async def test_send_message_reports_a_non_json_body() -> None:
    respx.post(_SEND).mock(return_value=httpx.Response(502, text="<html>"))
    with pytest.raises(TelegramClientError) as raised:
        await make_client().send_message("hi")
    assert str(raised.value) == "Telegram returned an unreadable response (HTTP 502)"
    assert raised.value.status_code == 502


@respx.mock
async def test_transport_error_reports_only_the_exception_type() -> None:
    respx.post(_SEND).mock(side_effect=httpx.ConnectError(f"failed for {_SEND}"))
    with pytest.raises(TelegramClientError) as raised:
        await make_client().send_message("hi")
    assert str(raised.value) == "Connection to Telegram failed: ConnectError"
    assert raised.value.status_code is None
    # The chain is dropped so the httpx error (and its URL) cannot resurface.
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True


async def test_aclose_closes_the_http_client() -> None:
    http_client = httpx.AsyncClient()
    client = TelegramClient(api_key=_TOKEN, chat_id=_CHAT, http_client=http_client)
    await client.aclose()
    assert http_client.is_closed


# ---- the token never leaks ----


@respx.mock
async def test_token_never_appears_in_details_errors_or_logs(caplog) -> None:
    configure_logging("DEBUG")
    # The description echoes the token, as a hostile or buggy proxy might.
    respx.post(_GET_ME).mock(return_value=httpx.Response(200, json=_ME))
    respx.post(_SEND).mock(
        return_value=_error(400, f"Bad Request: chat {_TOKEN} not found")
    )
    try:
        with (
            caplog.at_level(logging.DEBUG),
            capture_logger(caplog, "aio_arr", logging.DEBUG),
        ):
            client = make_client()
            probe = await client.status_probe()
            tested = await client.test_connection()
            with pytest.raises(TelegramClientError) as raised:
                await client.send_message("hi")
    finally:
        configure_logging("INFO")
    assert _TOKEN not in probe["detail"]
    assert _TOKEN not in tested["detail"]
    assert "[redacted]" in tested["detail"]
    assert _TOKEN not in str(raised.value)
    assert _TOKEN not in caplog.text
    # httpx would log "HTTP Request: POST <url>" at INFO; it is held at WARNING.
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
    assert not [record for record in caplog.records if record.name == "httpx"]


# ---- credential snapshots ----

_NEW_TOKEN = "654321:FAKE-rotated-token_abcdefghijklmnopq"
_NEW_CHAT = "22222"


@pytest.mark.parametrize("rotate_during", ["getMe", "sendMessage"])
@respx.mock
async def test_test_connection_uses_one_credential_snapshot(rotate_during: str) -> None:
    client = make_client(chat_id="11111")
    sent_to: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "sendMessage":
            sent_to.append(json.loads(request.content)["chat_id"])
        if method == rotate_during:
            # The credentials are replaced while this request is outstanding.
            client.update_credentials(api_key=_NEW_TOKEN, chat_id=_NEW_CHAT)
        return httpx.Response(200, json=_ME)

    old = respx.post(url__startswith=f"{_BASE}/bot{_TOKEN}/").mock(side_effect=answer)
    new = respx.post(url__startswith=f"{_BASE}/bot{_NEW_TOKEN}/").mock(
        side_effect=answer
    )
    result = await client.test_connection()
    assert result == {"ok": True, "detail": "Test message sent to chat 11111."}
    assert sent_to == ["11111"]
    assert old.call_count == 2
    assert not new.called
