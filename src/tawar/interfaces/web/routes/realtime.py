"""Flujo SSE autenticado para actualizaciones locales en vivo."""

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from tawar.application.ports import ClockPort
from tawar.config import Config
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.db.connection import connection_scope
from tawar.infrastructure.repositories.realtime_event import (
    RealtimeEvent,
    SqliteRealtimeEventRepository,
)
from tawar.interfaces.web.cookies import SESSION_COOKIE
from tawar.interfaces.web.deps import (
    build_auth_service,
    get_auth_service,
    get_clock,
    get_config,
)

router = APIRouter()

_POLL_INTERVAL_SECONDS = 1
_SESSION_RECHECK_SECONDS = 10
_HEARTBEAT_SECONDS = 15
_MAX_REPLAY_EVENTS = 500
_MAX_EVENT_ID = 2**63 - 1


def _topics_for_user(user: User) -> tuple[str, ...]:
    topics: list[str] = []
    if user.has_permission(Permission.VIEW_AUDIT):
        topics.append("audit")
    if user.has_permission(Permission.MANAGE_USERS):
        topics.append("users")
    if user.has_permission(Permission.VIEW_INVENTORY):
        topics.append("inventory")
    return tuple(topics)


def _parse_last_event_id(value: str | None) -> int | None:
    if value is None:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cursor de eventos inválido.",
        )
    event_id = int(value)
    if event_id > _MAX_EVENT_ID:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cursor de eventos inválido.",
        )
    return event_id


def _encode_event(event_id: int, event_type: str, data: dict[str, object]) -> str:
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True)
    return f"id: {event_id}\nevent: {event_type}\ndata: {payload}\n\n"


def _load_events(
    db_path: Path,
    last_id: int,
    topics: tuple[str, ...],
    limit: int = 100,
) -> tuple[list[RealtimeEvent], int]:
    with connection_scope(db_path) as conn:
        repository = SqliteRealtimeEventRepository(conn)
        return repository.list_after(last_id, topics, limit), repository.latest_id()


def _validate_stream_session(
    db_path: Path,
    config: Config,
    clock: ClockPort,
    raw_token: str,
) -> tuple[User, bool]:
    with connection_scope(db_path) as conn:
        auth_service = build_auth_service(config, clock, conn)
        user, _, is_locked = auth_service.validate_session(raw_token, touch_last_seen=False)
        return user, is_locked


async def _event_stream(
    request: Request,
    config: Config,
    clock: ClockPort,
    raw_token: str,
    user: User,
    requested_cursor: int | None,
) -> AsyncGenerator[str, None]:
    topics = _topics_for_user(user)
    _, current_latest_id = await asyncio.to_thread(_load_events, config.db_path, 0, ())

    if requested_cursor is None:
        cursor = current_latest_id
        yield _encode_event(cursor, "live.connected", {})
    elif requested_cursor > current_latest_id:
        cursor = current_latest_id
        yield _encode_event(cursor, "live.reset", {})
    else:
        cursor = requested_cursor
        replay, replay_latest_id = await asyncio.to_thread(
            _load_events,
            config.db_path,
            cursor,
            topics,
            _MAX_REPLAY_EVENTS + 1,
        )
        if len(replay) > _MAX_REPLAY_EVENTS:
            cursor = replay_latest_id
            yield _encode_event(cursor, "live.reset", {})
        elif replay:
            for event in replay:
                cursor = event.id
                yield _encode_event(
                    event.id,
                    event.event_type,
                    {"audit_sequence": event.audit_seq},
                )
        else:
            cursor = replay_latest_id

    last_session_check = time.monotonic()
    last_heartbeat = time.monotonic()

    while not await request.is_disconnected():
        events, latest_id = await asyncio.to_thread(
            _load_events,
            config.db_path,
            cursor,
            topics,
        )
        if events:
            for event in events:
                cursor = event.id
                yield _encode_event(
                    event.id,
                    event.event_type,
                    {"audit_sequence": event.audit_seq},
                )
        elif latest_id > cursor:
            cursor = latest_id

        now = time.monotonic()
        if now - last_session_check >= _SESSION_RECHECK_SECONDS:
            try:
                refreshed_user, is_locked = await asyncio.to_thread(
                    _validate_stream_session,
                    config.db_path,
                    config,
                    clock,
                    raw_token,
                )
            except AuthenticationError:
                yield _encode_event(cursor, "session.expired", {})
                return
            if is_locked:
                yield _encode_event(cursor, "session.locked", {})
                return
            user = refreshed_user
            refreshed_topics = _topics_for_user(user)
            if refreshed_topics != topics:
                yield _encode_event(cursor, "permissions.changed", {})
                return
            topics = refreshed_topics
            last_session_check = now

        if now - last_heartbeat >= _HEARTBEAT_SECONDS:
            yield _encode_event(cursor, "live.ping", {})
            last_heartbeat = now

        await asyncio.sleep(_POLL_INTERVAL_SECONDS)


def _single_event(event_type: str) -> StreamingResponse:
    return StreamingResponse(
        iter([_encode_event(0, event_type, {})]),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/events")
async def realtime_events(request: Request) -> StreamingResponse:
    """Entrega cambios de auditoría, personal e inventario sin datos sensibles."""
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        return _single_event("session.expired")

    try:
        user, _, is_locked = get_auth_service(request).validate_session(
            raw_token,
            touch_last_seen=False,
        )
    except AuthenticationError:
        return _single_event("session.expired")
    if is_locked:
        return _single_event("session.locked")

    requested_cursor = _parse_last_event_id(request.headers.get("last-event-id"))
    return StreamingResponse(
        _event_stream(
            request,
            get_config(request),
            get_clock(request),
            raw_token,
            user,
            requested_cursor,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
