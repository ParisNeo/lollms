
# backend/routers/apps_studio_multiplayer.py
"""
Platform-native multiplayer rooms for Apps Studio games.

Players are identified by the LoLLMs session they already have -- the app is
served inside the platform, so the same path-scoped app capability cookie that
authenticates the app's data calls also authenticates the multiplayer
WebSocket. No extra login, no token in the URL, no client-supplied identity.

Security model
--------------
* **Identity is server-side.** The WebSocket handshake authenticates the
  LoLLMs user (app-scoped capability cookie or interactive session), then
  authorizes the viewer against the app exactly like the data service
  (owner / shared friend / published-zoo). Every relayed message is stamped
  with that resolved identity; a client can never claim another username.
* **Origin check (anti-CSWSH).** A browser sends cookies on a cross-site
  WebSocket upgrade, so the handshake is rejected unless the ``Origin`` header
  matches this backend's host (the same-origin contract of the serve iframe).
* **Room isolation.** A connection is bound to one app + one room; messages are
  broadcast only to that room, never across apps or rooms.
* **Bounded resources.** Rooms per app, members per room, message bytes,
  per-connection send rate and idle time are all capped so a client cannot
  exhaust server memory or CPU.
* **Strict envelope validation.** Only a small, known set of message types is
  accepted; payloads are validated and size-checked; malformed frames close the
  socket instead of being relayed.

Rooms are ephemeral (in memory): a game room is a live match/game lobby, not
durable data. Anything that must persist goes through ``window.appDB``.
"""

import asyncio
import json
import time
from typing import Any, Dict, Optional, Set, Tuple
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status

# --------------------------------------------------------------------------- #
# Tunables (bounded, overridable through settings like the rest of the studio)
# --------------------------------------------------------------------------- #
MAX_ROOMS_PER_APP = 64
MAX_MEMBERS_PER_ROOM = 16
MAX_MESSAGE_BYTES = 8192          # one client frame
MAX_MESSAGES_PER_SECOND = 30      # per connection
IDLE_TIMEOUT_SECONDS = 120        # drop a silent socket
MAX_ROOM_ID_LENGTH = 64


def _within(value: str, default: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(number, maximum))


# --------------------------------------------------------------------------- #
# Room registry (in-memory, per app)
# --------------------------------------------------------------------------- #
class _Member:
    __slots__ = ("socket", "user_id", "username", "is_admin", "joined_at")

    def __init__(self, socket: WebSocket, user_id: Any, username: str, is_admin: bool):
        self.socket = socket
        self.user_id = user_id
        self.username = username
        self.is_admin = is_admin
        self.joined_at = time.time()


class _Room:
    __slots__ = ("room_id", "members", "created_at")

    def __init__(self, room_id: str):
        self.room_id = room_id
        self.members: Set[_Member] = set()
        self.created_at = time.time()

    def public_view(self) -> Dict[str, Any]:
        return {
            "room": self.room_id,
            "members": len(self.members),
            "players": sorted(m.username for m in self.members),
        }


_ROOMS: Dict[str, Dict[str, _Room]] = {}
_ROOMS_GUARD = asyncio.Lock()


def _app_key(owner: str, slug: str) -> str:
    return f"{owner}/{slug}"


async def _join_room(app_key: str, room_id: str, member: _Member) -> _Room:
    """Add ``member`` to ``room_id`` enforcing the room/member caps."""
    async with _ROOMS_GUARD:
        app_rooms = _ROOMS.setdefault(app_key, {})
        room = app_rooms.get(room_id)
        if room is None:
            if len(app_rooms) >= MAX_ROOMS_PER_APP:
                raise HTTPException(status_code=429, detail="Too many active rooms for this app.")
            room = _Room(room_id)
            app_rooms[room_id] = room
        if len(room.members) >= MAX_MEMBERS_PER_ROOM:
            raise HTTPException(status_code=429, detail="This room is full.")
        room.members.add(member)
        return room


async def _leave_room(app_key: str, room_id: str, member: _Member) -> None:
    async with _ROOMS_GUARD:
        app_rooms = _ROOMS.get(app_key)
        if not app_rooms:
            return
        room = app_rooms.get(room_id)
        if room is not None:
            room.members.discard(member)
            if not room.members:
                app_rooms.pop(room_id, None)
        if not app_rooms:
            _ROOMS.pop(app_key, None)


async def _room_members(app_key: str, room_id: str) -> Tuple[_Member, ...]:
    async with _ROOMS_GUARD:
        room = (_ROOMS.get(app_key) or {}).get(room_id)
        return tuple(room.members) if room else ()


async def _broadcast(room_members: Tuple[_Member, ...], sender: Optional[_Member], payload: Dict[str, Any]) -> None:
    """Send ``payload`` to every member except the sender (best-effort)."""
    text = json.dumps(payload, ensure_ascii=False)
    for member in room_members:
        if member is sender:
            continue
        try:
            await member.socket.send_text(text)
        except Exception:
            # A dead socket is removed by its own receive loop; never fail the
            # broadcast for the other players because one peer vanished.
            continue


# --------------------------------------------------------------------------- #
# Handshake authentication + authorization
# --------------------------------------------------------------------------- #
def _check_origin(websocket: WebSocket) -> None:
    """
    Reject a cross-site WebSocket upgrade (anti-CSWSH).

    Browsers attach cookies to a cross-site WS handshake, so without this an
    attacker page could ride a signed-in user's app cookie. The app is always
    served same-origin from the platform, so the ``Origin`` host must match the
    request host.
    """
    origin = websocket.headers.get("origin")
    if not origin:
        # Non-browser clients (tests, native) send no Origin; still require auth
        # and rely on the cookie requirement below.
        return
    origin_host = urlparse(origin).netloc.lower()
    request_host = (websocket.headers.get("host") or "").lower()
    if not request_host:
        return
    # X-Forwarded-Host aware: a reverse proxy may present the public host.
    forwarded = (websocket.headers.get("x-forwarded-host") or "").split(",")[0].strip().lower()
    allowed_hosts = {h for h in (request_host, forwarded) if h}
    if origin_host and origin_host not in allowed_hosts:
        raise HTTPException(status_code=403, detail="Cross-origin multiplayer connection rejected.")


def _authenticate_websocket(websocket: WebSocket, owner: str, slug: str):
    """
    Resolve the LoLLMs user from the WebSocket's app capability cookie.

    Returns a minimal user object with ``id``, ``username``, ``is_admin`` and
    ``is_active``. Never trusts anything the client puts in a frame.
    """
    from backend.security import APP_SCOPE_CLAIM, decode_main_access_token, is_app_scoped_payload

    token = websocket.cookies.get("access_token") or websocket.cookies.get("lollms_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated for multiplayer.")

    decoded = decode_main_access_token(token)
    if not decoded:
        raise HTTPException(status_code=401, detail="Invalid multiplayer credential.")

    app_scope = decoded.get(APP_SCOPE_CLAIM) if is_app_scoped_payload(decoded) else None
    if app_scope and str(app_scope) != f"{owner}/{slug}":
        raise HTTPException(status_code=403, detail="This credential is not valid for this app.")

    username = decoded.get("sub")
    if not username:
        raise HTTPException(status_code=401, detail="Invalid multiplayer credential.")

    from backend.db.session import get_db
    from backend.db.models.user import User as DBUser

    db = next(get_db())
    try:
        user_row = db.query(DBUser).filter(DBUser.username == username).first()
        if not user_row or not user_row.is_active:
            raise HTTPException(status_code=401, detail="Account not available.")
        # Detach the few fields we need before the session closes.
        return _Viewer(
            id=user_row.id,
            username=user_row.username,
            is_admin=bool(getattr(user_row, "is_admin", False)),
            is_active=True,
        )
    finally:
        db.close()


class _Viewer:
    """The minimal detached user shape ``load_data_context`` needs."""

    __slots__ = ("id", "username", "is_admin", "is_active")

    def __init__(self, id: Any, username: str, is_admin: bool, is_active: bool):
        self.id = id
        self.username = username
        self.is_admin = is_admin
        self.is_active = is_active


async def _current_app_viewer(request):
    """FastAPI dependency: resolve the app viewer lazily (no circular import)."""
    from backend.routers.discussion.artefacts import _resolve_asset_user

    return await _resolve_asset_user(request)


def _authorize_viewer(owner: str, slug: str, viewer: _Viewer) -> None:
    """
    Authorize ``viewer`` against the app through the data service's own gate.

    Reuses ``load_data_context`` so owner / shared-friend / published-zoo access
    rules stay identical to the rest of the app surface.
    """
    from backend.routers.apps_studio_data import load_data_context

    load_data_context(owner, slug, viewer, require_schema=False)


# --------------------------------------------------------------------------- #
# Frame validation
# --------------------------------------------------------------------------- #
_ALLOWED_TYPES = {"ping", "join", "leave", "state", "message", "signal"}


def _parse_frame(raw: str) -> Dict[str, Any]:
    """Validate one client frame; raise ``ValueError`` when unusable."""
    if len(raw.encode("utf-8", errors="ignore")) > MAX_MESSAGE_BYTES:
        raise ValueError("message too large")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("malformed JSON")
    if not isinstance(data, dict):
        raise ValueError("frame must be a JSON object")
    kind = data.get("type")
    if not isinstance(kind, str) or kind not in _ALLOWED_TYPES:
        raise ValueError("unknown message type")
    return data


def _client_payload(frame: Dict[str, Any]) -> Any:
    """The client-supplied body that may be relayed (never identity)."""
    if "data" in frame:
        return frame["data"]
    return frame.get("payload")


# --------------------------------------------------------------------------- #
# Router
# --------------------------------------------------------------------------- #
def build_app_multiplayer_router(router: APIRouter) -> None:
    """Register the multiplayer room endpoints on the Apps Studio router."""

    @router.get("/rt/{owner_username}/{slug}/rooms")
    async def list_rooms(
        owner_username: str,
        slug: str,
        current_user=Depends(_current_app_viewer),
    ):
        """The live rooms of this app (occupancy + player names)."""
        _authorize_viewer(owner_username, slug, current_user)
        app_key = _app_key(owner_username, slug)
        async with _ROOMS_GUARD:
            rooms = list((_ROOMS.get(app_key) or {}).values())
            return [room.public_view() for room in rooms]

    @router.websocket("/rt/{owner_username}/{slug}/ws")
    async def multiplayer_ws(
        websocket: WebSocket,
        owner_username: str,
        slug: str,
        room: str = Query(default="lobby"),
    ):
        """
        The multiplayer WebSocket for one app room.

        Handshake: Origin check -> cookie auth -> app authorization. Then the
        socket joins ``room`` and relays validated frames to its members,
        stamping each with the server-resolved identity.
        """
        room_id = (room or "lobby").strip()[:MAX_ROOM_ID_LENGTH] or "lobby"

        try:
            _check_origin(websocket)
        except HTTPException as exc:
            # Reject before accepting: FastAPI closes the socket on raise.
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc.detail))
            return

        try:
            viewer = _authenticate_websocket(websocket, owner_username, slug)
        except HTTPException as exc:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc.detail))
            return
        except Exception:
            # Never leak an internal error (or leave the socket half-open) on a
            # hostile/failed handshake: fail closed with a policy violation.
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication failed.")
            return

        try:
            _authorize_viewer(owner_username, slug, viewer)
        except HTTPException as exc:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc.detail))
            return
        except Exception:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Access denied.")
            return

        from backend.routers.apps_studio_security import audit_app_event, enforce_data_rate_limit

        try:
            enforce_data_rate_limit(viewer.username, owner_username, slug, "realtime")
        except HTTPException as exc:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc.detail))
            return

        app_key = _app_key(owner_username, slug)
        member = _Member(websocket, viewer.id, viewer.username, viewer.is_admin)

        try:
            await _join_room(app_key, room_id, member)
        except HTTPException as exc:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc.detail))
            return

        await websocket.accept()
        audit_app_event("realtime_join", viewer.username, owner_username, slug, f"room={room_id}")

        # Handshake: tell the player who they are and who is already here.
        try:
            await websocket.send_text(json.dumps({
                "type": "welcome",
                "room": room_id,
                "you": {"username": viewer.username, "is_admin": viewer.is_admin},
                "members": sorted(m.username for m in await _room_members(app_key, room_id)),
            }, ensure_ascii=False))
        except Exception:
            await _leave_room(app_key, room_id, member)
            return

        # Announce the arrival to the other players.
        await _broadcast(
            await _room_members(app_key, room_id),
            member,
            {"type": "presence", "room": room_id, "event": "join", "username": viewer.username},
        )

        # Per-connection send-rate window.
        window_start = time.monotonic()
        window_count = 0

        try:
            while True:
                try:
                    raw = await asyncio.wait_for(
                        websocket.receive_text(), timeout=IDLE_TIMEOUT_SECONDS
                    )
                except asyncio.TimeoutError:
                    await websocket.close(code=status.WS_1001_GOING_AWAY, reason="Idle timeout.")
                    break

                # Rate limit.
                now = time.monotonic()
                if now - window_start >= 1.0:
                    window_start = now
                    window_count = 0
                window_count += 1
                if window_count > MAX_MESSAGES_PER_SECOND:
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Rate limit exceeded.")
                    break

                try:
                    frame = _parse_frame(raw)
                except ValueError as exc:
                    await websocket.send_text(json.dumps({
                        "type": "error", "detail": str(exc),
                    }, ensure_ascii=False))
                    # Oversized / abusive input ends the connection.
                    if str(exc) in {"message too large", "malformed JSON"}:
                        await websocket.close(code=status.WS_1003_UNSUPPORTED_DATA, reason="Bad frame.")
                        break
                    continue

                kind = frame["type"]
                if kind == "ping":
                    await websocket.send_text(json.dumps({"type": "pong", "ts": time.time()}))
                    continue
                if kind == "leave":
                    break

                # Relay everything else to the room, stamped with the server
                # identity (a client can never set `from`).
                await _broadcast(
                    await _room_members(app_key, room_id),
                    member,
                    {
                        "type": kind,
                        "room": room_id,
                        "from": viewer.username,
                        "data": _client_payload(frame),
                        "ts": time.time(),
                    },
                )
        except WebSocketDisconnect:
            pass
        except Exception:
            # Never leak internals to other players; the socket is dropped.
            pass
        finally:
            await _leave_room(app_key, room_id, member)
            try:
                await _broadcast(
                    await _room_members(app_key, room_id),
                    member,
                    {"type": "presence", "room": room_id, "event": "leave", "username": viewer.username},
                )
            except Exception:
                pass
            try:
                await websocket.close()
            except Exception:
                pass
