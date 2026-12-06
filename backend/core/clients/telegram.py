"""Outbound Telegram Bot API client (connection test and notifications).

Remindarr sends one plain-text message per refresh through a bot the user
creates with BotFather. Only two Bot API methods are used: ``getMe`` (to check
the token) and ``sendMessage`` (to post to the configured chat).

The Bot API carries the bot token in the URL path (``/bot<token>/<method>``),
so the token is treated with extra care:

* it is validated against :data:`_TOKEN_PATTERN` **before** any URL is built,
  so a malformed value can never alter the request path;
* error messages are built from fixed text plus the HTTP status and Telegram's
  ``description`` only (never ``str(exc)`` of an httpx error, which can include
  the URL), and every message passes through :func:`_redact`;
* :func:`core.logging.configure_logging` holds the ``httpx`` and ``httpcore``
  loggers at WARNING, so request URLs are never logged.

:meth:`TelegramClient.status_probe` (used by the recurring status checker)
only calls ``getMe``; :meth:`TelegramClient.test_connection` (the Settings
"Send test message" button) also posts a real message to the chat.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from core.coerce import coerce_int, stripped_text

DEFAULT_TELEGRAM_URL = "https://api.telegram.org"

# ``<bot id>:<secret>`` as issued by BotFather.
_TOKEN_PATTERN = re.compile(r"\d{1,20}:[A-Za-z0-9_-]{30,64}")
# A numeric chat id (negative for groups and channels) or a public @username.
_CHAT_ID_PATTERN = re.compile(r"-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}")

TEST_MESSAGE = "✅ All-in-One ARR test message — Telegram notifications are working."

# Sends must not hold the Remindarr refresh gate for long.
_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
_REDACTED = "[redacted]"


class TelegramClientError(RuntimeError):
    """Raised when a Telegram request cannot be completed.

    ``status_code`` is Telegram's error code (or the HTTP status) when the API
    answered with an error, and ``None`` for transport failures, an invalid or
    missing token and unreadable payloads. ``retry_after`` is the number of
    seconds Telegram asked the bot to wait after a 429, when given.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def is_valid_chat_id(value: str) -> bool:
    """Whether ``value`` is a numeric chat id or a public ``@username``."""
    return _CHAT_ID_PATTERN.fullmatch(value) is not None


def _missing_setting(token: str, chat_id: str) -> str | None:
    """Describe a blank token or chat id, or return ``None`` when both are set."""
    if not token:
        return "Telegram bot token is not set"
    if not chat_id:
        return "Telegram chat id is not set"
    return None


def _redact(text: str, token: str) -> str:
    """Return ``text`` with every occurrence of ``token`` replaced."""
    return text.replace(token, _REDACTED) if token else text


class TelegramClient:
    """Async client for the two Telegram Bot API methods Remindarr needs."""

    def __init__(
        self,
        *,
        api_key: str,
        chat_id: str,
        base_url: str = DEFAULT_TELEGRAM_URL,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._chat_id = chat_id
        self._base_url = (base_url or DEFAULT_TELEGRAM_URL).rstrip("/")
        self._client = http_client or httpx.AsyncClient(timeout=_TIMEOUT)

    def update_credentials(self, *, api_key: str, chat_id: str) -> None:
        """Replace the in-use bot token and chat id (set from the dashboard)."""
        self._api_key = api_key
        self._chat_id = chat_id

    @property
    def configured(self) -> bool:
        """Whether both a bot token and a chat id are set (no request is made)."""
        token, chat_id = self._credentials()
        return bool(token and chat_id)

    async def status_probe(self) -> dict[str, Any]:
        """Check the bot token with ``getMe`` only; never sends a message.

        Returns ``{ok, detail}`` and never raises for an expected failure. A
        blank token or chat id is reported without a request.
        """
        token, chat_id = self._credentials()
        missing = _missing_setting(token, chat_id)
        if missing is not None:
            return {"ok": False, "detail": missing}
        try:
            bot = await self._get_me(token)
        except TelegramClientError as exc:
            return {"ok": False, "detail": str(exc)}
        return {"ok": True, "detail": f"Connected to Telegram bot {bot}"}

    async def test_connection(self) -> dict[str, Any]:
        """Check the token, then post :data:`TEST_MESSAGE` to the chat.

        Returns ``{ok, detail}`` and never raises for an expected failure. A
        blank token or chat id is reported without a request. The token and
        chat id are read once, on entry, so the probe, the send and the
        reported recipient always use the same credentials even when they are
        replaced while a request is outstanding.
        """
        token, chat_id = self._credentials()
        missing = _missing_setting(token, chat_id)
        if missing is not None:
            return {"ok": False, "detail": missing}
        try:
            await self._get_me(token)
            await self._send(token, chat_id, TEST_MESSAGE)
        except TelegramClientError as exc:
            return {"ok": False, "detail": str(exc)}
        return {"ok": True, "detail": f"Test message sent to chat {chat_id}."}

    async def send_message(self, text: str) -> None:
        """Post ``text`` to the chat as plain text with link previews disabled.

        No ``parse_mode`` is set, so series and episode titles are sent
        verbatim. The credentials are read once, on entry. Raises
        :class:`TelegramClientError` on any failure.
        """
        token, chat_id = self._credentials()
        await self._send(token, chat_id, text)

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    def _credentials(self) -> tuple[str, str]:
        """Return a snapshot of the stripped ``(bot token, chat id)``."""
        return self._api_key.strip(), self._chat_id.strip()

    async def _get_me(self, token: str) -> str:
        """Return the bot's ``@username`` (or a fallback name) from ``getMe``."""
        result = await self._call(token, "getMe", {})
        username = (
            stripped_text(result.get("username")) if isinstance(result, dict) else ""
        )
        return f"@{username}" if username else "(unnamed bot)"

    async def _send(self, token: str, chat_id: str, text: str) -> None:
        """Post ``text`` to ``chat_id`` with ``token``; raise on failure."""
        await self._call(
            token,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "link_preview_options": {"is_disabled": True},
            },
        )

    async def _call(self, token: str, method: str, payload: dict[str, Any]) -> Any:
        """POST one Bot API method with ``token`` and return its ``result``.

        Raises :class:`TelegramClientError` on any failure.
        """
        if _TOKEN_PATTERN.fullmatch(token) is None:
            raise TelegramClientError("Telegram bot token is not valid")
        url = f"{self._base_url}/bot{token}/{method}"
        try:
            response = await self._client.post(url, json=payload)
        except httpx.HTTPError as exc:
            # The httpx exception text and its chain can include the URL (and so
            # the token): report only the exception type and drop the chain.
            raise TelegramClientError(
                f"Connection to Telegram failed: {type(exc).__name__}"
            ) from None
        try:
            body = response.json()
        except ValueError:
            raise TelegramClientError(
                f"Telegram returned an unreadable response (HTTP {response.status_code})",
                status_code=response.status_code,
            ) from None
        if isinstance(body, dict) and body.get("ok") is True:
            return body.get("result")
        raise _api_error(body, response.status_code, token)


def _api_error(body: Any, http_status: int, token: str) -> TelegramClientError:
    """Build the error for an ``{"ok": false, …}`` (or malformed) response.

    401 and 404 mean the token was rejected (Telegram answers 404 for an
    unknown bot); a 400 or 403 whose description mentions the chat means the
    chat id was rejected; a 429 carries ``parameters.retry_after``.
    """
    data = body if isinstance(body, dict) else {}
    code = coerce_int(data.get("error_code"), 0) or http_status
    description = _redact(stripped_text(data.get("description")), token)
    parameters = data.get("parameters")
    retry_after = (
        coerce_int(parameters.get("retry_after"), 0) or None
        if isinstance(parameters, dict)
        else None
    )
    if code in (401, 404):
        message = "Telegram rejected the bot token"
    elif code in (400, 403) and "chat" in description.casefold():
        message = f"Telegram rejected the chat id: {description}"
    elif code == 429:
        message = "Telegram rate limit reached"
        if retry_after is not None:
            message += f"; retry after {retry_after}s"
    else:
        message = f"Telegram returned HTTP {code}"
        if description:
            message += f": {description}"
    return TelegramClientError(
        _redact(message, token), status_code=code, retry_after=retry_after
    )
