"""Dashboard JSON API for Remindarr (unwatched episodes of tagged Sonarr series)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal, Self

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from core.clients.plex import PlexClientError
from core.clients.servarr import ServarrClientError
from core.context import SyncAlreadyRunning
from core.remindarr_selection import check_remindarr_selection
from core.settings_normalisers import (
    REMINDARR_INTERVAL_MAX,
    REMINDARR_INTERVAL_MIN,
    REMINDARR_SERIES_PICKS_MAX,
    REMINDARR_TAG_IDS_MAX,
)

if TYPE_CHECKING:  # pragma: no cover
    from core.context import AppContext

UnmatchedReasonLiteral = Literal["no_tvdb_id", "not_in_plex"]


class RemindarrSeriesPick(BaseModel):
    """A partly selected tag: only these series of the tag are tracked.

    A picked series is tracked only while it still carries ``tag_id``.
    """

    tag_id: Annotated[int, Field(ge=1)]
    series_ids: Annotated[
        list[Annotated[int, Field(ge=1)]],
        Field(min_length=1, max_length=REMINDARR_SERIES_PICKS_MAX),
    ]


class RemindarrSettings(BaseModel):
    enabled: bool
    interval_minutes: int
    # Fully selected Sonarr tag ids; every series carrying one is tracked.
    tag_ids: list[int]
    # Partly selected tags; never overlaps ``tag_ids``.
    series_picks: list[RemindarrSeriesPick]
    monitored_only: bool
    # Send one Telegram message per refresh with newly found unwatched episodes.
    notify_telegram: bool


class RemindarrSettingsUpdate(BaseModel):
    """Partial settings update; bounds are the normaliser's, exposed in OpenAPI.

    The model validator rejects selections the normaliser would otherwise
    silently repair: a tag both fully and partly selected, a tag picked twice,
    more than :data:`REMINDARR_TAG_IDS_MAX` distinct tags or more than
    :data:`REMINDARR_SERIES_PICKS_MAX` picked series in total.
    """

    enabled: bool | None = None
    interval_minutes: (
        Annotated[int, Field(ge=REMINDARR_INTERVAL_MIN, le=REMINDARR_INTERVAL_MAX)]
        | None
    ) = None
    tag_ids: (
        Annotated[
            list[Annotated[int, Field(ge=1)]],
            Field(max_length=REMINDARR_TAG_IDS_MAX),
        ]
        | None
    ) = None
    series_picks: (
        Annotated[list[RemindarrSeriesPick], Field(max_length=REMINDARR_TAG_IDS_MAX)]
        | None
    ) = None
    monitored_only: bool | None = None
    notify_telegram: bool | None = None

    @model_validator(mode="after")
    def _check_selection(self) -> Self:
        """Reject overlapping, duplicated or oversized tag and series selections.

        Only the fields present in the body are checked here; the merged
        selection a partial update would persist is checked against the saved
        settings by the engine before anything is written.
        """
        check_remindarr_selection(
            self.tag_ids or [],
            [(pick.tag_id, len(pick.series_ids)) for pick in self.series_picks or []],
        )
        return self


class RemindarrTag(BaseModel):
    """A Sonarr tag offered in the tag checklist."""

    id: int
    label: str


class RemindarrSeriesOption(BaseModel):
    """A Sonarr series offered under an expanded tag, with all of its tag ids."""

    id: int
    title: str
    tag_ids: list[int]


class RemindarrCounts(BaseModel):
    unwatched: int
    # Series with at least one unwatched episode. The page's series groups also
    # include matched series whose only details are episodes not in Plex.
    series_with_unwatched: int
    tracked_series: int
    unmatched_series: int


class RemindarrStatus(BaseModel):
    settings: RemindarrSettings
    running: bool
    plex_configured: bool
    # A Telegram bot token and chat id are stored (no request is made).
    telegram_configured: bool
    last_success_at: str | None
    last_attempt_at: str | None
    last_error: str | None
    # True when the last refresh failed: the stored results are older.
    stale: bool
    # Selected tag ids Sonarr no longer reported at the last refresh.
    missing_tag_ids: list[int]
    counts: RemindarrCounts


class RemindarrEpisode(BaseModel):
    episode_id: int
    series_id: int
    episode_file_id: int
    season_number: int
    episode_number: int
    label: str
    title: str
    air_date_utc: str | None
    added_at: str | None
    # The episode file was added on today's local date (computed per request).
    new_today: bool


class RemindarrSeriesGroup(BaseModel):
    series_id: int
    series_title: str
    series_slug: str | None
    tvdb_id: int | None
    # Downloaded episodes of this matched series that Plex does not list.
    episodes_not_in_plex: int
    latest_added_at: str | None
    new_today: int
    # Empty when every episode Plex lists is watched but some are not in Plex.
    episodes: list[RemindarrEpisode]


class RemindarrUnmatchedSeries(BaseModel):
    series_id: int
    series_title: str
    series_slug: str | None
    tvdb_id: int | None
    reason: UnmatchedReasonLiteral
    reason_label: str


class RemindarrResults(BaseModel):
    last_success_at: str | None
    series: list[RemindarrSeriesGroup]
    unmatched: list[RemindarrUnmatchedSeries]


class RemindarrRunResult(BaseModel):
    status: Literal["success", "disabled"]
    unwatched: int
    series_with_unwatched: int
    tracked_series: int
    unmatched_series: int


def _unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="Remindarr unavailable")


def _busy() -> HTTPException:
    return HTTPException(
        status_code=409, detail="A Remindarr refresh is already running."
    )


def create_remindarr_router(ctx: AppContext) -> APIRouter:
    """Create the Remindarr API router."""
    router = APIRouter(prefix="/api/remindarr", tags=["remindarr"])

    @router.get("/settings", response_model=RemindarrSettings)
    async def get_settings() -> dict:
        return ctx.settings_store.remindarr_settings()

    @router.put("/settings", response_model=RemindarrStatus)
    async def put_settings(body: RemindarrSettingsUpdate) -> dict:
        if ctx.remindarr_update_settings is None:
            raise _unavailable()
        try:
            return await ctx.remindarr_update_settings(
                body.model_dump(exclude_none=True)
            )
        except ServarrClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            # An unknown newly selected tag (RemindarrTagError), a newly picked
            # series that does not carry its tag (RemindarrPickError), or a
            # merged selection that breaks the selection invariant.
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/tags", response_model=list[RemindarrTag])
    async def get_tags() -> list[dict]:
        if ctx.remindarr_tags is None:
            raise _unavailable()
        try:
            return await ctx.remindarr_tags()
        except ServarrClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.get("/series", response_model=list[RemindarrSeriesOption])
    async def get_series() -> list[dict]:
        """List every Sonarr series with its tag ids (one live Sonarr read).

        503 while Remindarr is not wired; 502 when Sonarr cannot be read.
        """
        if ctx.remindarr_series is None:
            raise _unavailable()
        try:
            return await ctx.remindarr_series()
        except ServarrClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.get("/status", response_model=RemindarrStatus)
    async def get_status() -> dict:
        if ctx.remindarr_status is None:
            raise _unavailable()
        return await ctx.remindarr_status()

    @router.get("/results", response_model=RemindarrResults)
    async def get_results() -> dict:
        if ctx.remindarr_results is None:
            raise _unavailable()
        return await ctx.remindarr_results()

    @router.post("/run", response_model=RemindarrRunResult)
    async def post_run() -> dict:
        if ctx.remindarr_run_now is None:
            raise _unavailable()
        try:
            return await ctx.remindarr_run_now()
        except SyncAlreadyRunning as exc:
            raise _busy() from exc
        except (ServarrClientError, PlexClientError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return router
