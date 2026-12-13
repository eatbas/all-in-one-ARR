"""Dashboard JSON API for the managed connection services.

Backs the per-service Settings tabs: view the saved connection (URLs in clear,
secrets reduced to ``<field>_set`` booleans), update fields, and run a Test
connection. The set of services and the fields each one stores are described once
in :mod:`core.service_registry`; this router stays generic over them. Kept
separate from the core dashboard (`core.api`) and the Trakt router
(`core.trakt_api`) so each stays focused.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core.clients.telegram import is_valid_chat_id
from core.logging import get_logger
from core.service_registry import BY_NAME, SERVICE_NAMES
from core.settings_normalisers import normalise_service_url

if TYPE_CHECKING:  # pragma: no cover
    from core.context import AppContext
    from core.service_registry import ServiceDescriptor


class UpdateServiceRequest(BaseModel):
    # ``None`` leaves a field unchanged (so the UI can save one field without
    # re-entering the others). Fields not declared by a service are ignored.
    # The ``api_key_2..4`` slots exist only for OMDb's rotation keys; Plex keeps
    # its X-Plex-Token in ``api_key``. ``chat_id`` exists only for Telegram,
    # which keeps its bot token in ``api_key``.
    url: str | None = None
    api_key: str | None = None
    api_key_2: str | None = None
    api_key_3: str | None = None
    api_key_4: str | None = None
    chat_id: str | None = None


class ServiceTestResponse(BaseModel):
    ok: bool
    detail: str


def _client_for(ctx: AppContext, name: str):
    """Return the reconfigurable client backing a service name."""
    return {
        "seer": ctx.seer,
        "sonarr": ctx.sonarr,
        "radarr": ctx.radarr,
        "tmdb": ctx.tmdb,
        "omdb": ctx.omdb,
        "sabnzbd": ctx.sabnzbd,
        "qbittorrent": ctx.qbittorrent,
        "plex": ctx.plex,
        "telegram": ctx.telegram,
    }[name]


def _apply_credentials(ctx: AppContext, name: str) -> None:
    """Push the stored connection fields into the live client for ``name``.

    Each client's ``update_credentials`` takes exactly the keyword arguments
    for the fields its service declares (``url`` is passed as ``base_url``),
    so this maps the descriptor's fields onto that call generically — OMDb's
    extra rotation keys included.
    """
    desc: ServiceDescriptor = BY_NAME[name]
    values = ctx.settings_store.service_fields(name)
    kwargs: dict[str, str] = {
        field: values[field] for field in desc.fields if field != "url"
    }
    if "url" in desc.fields:
        kwargs["base_url"] = values["url"]
    _client_for(ctx, name).update_credentials(**kwargs)


def _services_response(ctx: AppContext) -> dict[str, dict[str, Any]]:
    """Build the masked services response (descriptor-trimmed per service)."""
    return ctx.settings_store.masked_services()


def _requestable_service_url(url: str) -> str:
    """Normalise a submitted service URL and confirm HTTPX can request it.

    The scheme check in :func:`normalise_service_url` does not parse the host,
    so a value HTTPX later refuses (for example an IDNA hostname that breaks
    the RFC 5893 bidirectional rules, such as ``3d.שלום.example``) would be
    saved and then fail every request. Raises ``ValueError`` carrying the
    user-facing detail for either problem.
    """
    normalised = normalise_service_url(url)
    try:
        httpx.URL(normalised)
    except httpx.InvalidURL as exc:
        raise ValueError(f"URL is not valid: {exc}") from exc
    return normalised


def _invalid_chat_id(chat_id: str | None) -> bool:
    """Whether a non-blank ``chat_id`` is neither numeric nor an @username."""
    if chat_id is None or not chat_id.strip():
        return False
    return not is_valid_chat_id(chat_id.strip())


def _unknown_service(name: str) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": f"Unknown service: {name}"})


def create_services_router(ctx: AppContext) -> APIRouter:
    """Build the ``/api`` router for service connection management."""
    router = APIRouter(prefix="/api")
    log = get_logger("services_api")

    # The masked shape varies per service (e.g. ``{url, api_key_set}`` vs the
    # API-key-only ``{api_key_set}``), so the response model is left untyped and
    # the descriptor-trimmed dict is returned verbatim.
    @router.get("/settings/services", response_model=None)
    async def get_services() -> dict[str, dict[str, Any]]:
        return _services_response(ctx)

    @router.put("/settings/services/{name}", response_model=None)
    async def put_service(
        name: str, body: UpdateServiceRequest
    ) -> JSONResponse | dict[str, dict[str, Any]]:
        if name not in SERVICE_NAMES:
            return _unknown_service(name)
        desc = BY_NAME[name]
        before = ctx.settings_store.service_fields(name)
        url = body.url
        if url is not None and url.strip():
            # Validate before anything is stored or pushed into the live client,
            # so a rejected URL leaves the previous connection in place.
            try:
                url = _requestable_service_url(url)
            except ValueError as exc:
                return JSONResponse(status_code=422, content={"detail": str(exc)})
        # Only services declaring ``chat_id`` validate it; any other service
        # ignores the field, like every other field it does not declare.
        if "chat_id" in desc.fields and _invalid_chat_id(body.chat_id):
            return JSONResponse(
                status_code=422,
                content={
                    "detail": (
                        "Chat id must be a numeric chat id or an @channel username"
                    )
                },
            )
        ctx.settings_store.update_service_fields(
            name,
            url=url,
            api_key=body.api_key,
            api_key_2=body.api_key_2,
            api_key_3=body.api_key_3,
            api_key_4=body.api_key_4,
            chat_id=body.chat_id,
        )
        _apply_credentials(ctx, name)
        changed = any(
            getattr(body, field, None) is not None
            and getattr(body, field).strip() != before[field]
            for field in desc.fields
        )
        if changed:
            label = desc.label
            ctx.db.add_activity(
                f"{label} connection saved",
                f"{label} connection settings saved",
            )
        log.info("updated %s connection", name)
        return _services_response(ctx)

    @router.post("/services/{name}/test", response_model=ServiceTestResponse)
    async def test_service(name: str) -> JSONResponse | ServiceTestResponse:
        if name not in SERVICE_NAMES:
            return _unknown_service(name)
        result = await _client_for(ctx, name).test_connection()
        label = BY_NAME[name].label
        if result["ok"]:
            ctx.db.add_activity(
                f"{label} connection test passed",
                f"{label} connection test passed",
            )
        else:
            ctx.db.add_activity(
                f"{label} connection test failed",
                f"{label} connection test failed",
            )
        return ServiceTestResponse(ok=result["ok"], detail=result["detail"])

    return router
