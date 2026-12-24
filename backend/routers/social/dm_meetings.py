
# backend/routers/social/dm_meetings.py
"""Meeting intelligence for DM conversations.

Endpoints:
- ``GET  /api/dm/users/search``                        invitee search
- ``POST /api/dm/conversations/{id}/meeting``          organize/schedule a meeting (persisted)
- ``GET  /api/dm/conversations/{id}/meeting``          meeting state
- ``PATCH /api/dm/conversations/{id}/meeting``         status / agenda edits
- ``POST /api/dm/conversations/{id}/meeting/minutes``  auto-build minutes via LoLLMs
- ``GET  /api/dm/conversations/{id}/meeting/minutes``  list persisted minutes
- ``POST /api/dm/conversations/{id}/report``           quick, unpersisted report
- ``POST /api/dm/conversations/{id}/members/bulk``     bulk invite/remove
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from backend.db import get_db
from backend.db.models.dm import (
    Conversation as DBConversation,
    ConversationMember as DBConversationMember,
    DirectMessage as DBDirectMessage,
    MeetingReport as DBMeetingReport,
)
from backend.db.models.user import User as DBUser
from backend.models.user import UserAuthDetails
from backend.routers.social.meeting_engine import (
    generate_minutes_text,
    meeting_state,
    report_to_public,
    save_minutes,
    update_meeting_state,
)
from backend.security import sanitize_content
from backend.session import build_lollms_client_from_params, get_current_active_user
from backend.ws_manager import manager

dm_meetings_router = APIRouter(prefix="/api/dm", tags=["Direct Messaging Meetings"])

REPORT_SYSTEM_PROMPT = (
    "You are a meeting-minutes assistant. Read the conversation transcript and "
    "write a concise, well-structured MARKDOWN meeting report. Use these sections: "
    "## Summary, ## Key Points, ## Decisions, ## Action Items (with @username owners "
    "when identifiable), ## Open Questions. Address people by their @username. "
    "Be faithful to the transcript: never invent facts. If a section has no "
    "supporting content, write 'None.' and keep it short."
)


class MeetingReportRequest(BaseModel):
    message_ids: Optional[List[int]] = Field(None, description="If set, only these messages are used")


def _is_member(db: Session, conversation_id: int, user_id: int) -> bool:
    return bool(
        db.query(DBConversationMember)
        .filter_by(conversation_id=conversation_id, user_id=user_id)
        .first()
    )


def _transcript(messages: List[DBDirectMessage]) -> str:
    lines = []
    for m in messages:
        sender = m.sender.username if m.sender else "unknown"
        stamp = m.sent_at.strftime("%Y-%m-%d %H:%M") if m.sent_at else ""
        body = sanitize_content(m.content or "").strip()
        media = ""
        if m.media:
            try:
                items = m.media if isinstance(m.media, list) else []
                if items:
                    media = " " + " ".join(f"[{i.get('type', 'file')}]" for i in items if isinstance(i, dict))
            except (TypeError, ValueError):
                media = ""
        if body or media:
            lines.append(f"[{stamp}] @{sender}: {body}{media}")
    return "\n".join(lines)


def _get_conversation_or_404(db: Session, conversation_id: int) -> DBConversation:
    conv = db.query(DBConversation).filter(DBConversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


def _require_member(db: Session, conversation_id: int, current_user: UserAuthDetails) -> None:
    if not _is_member(db, conversation_id, current_user.id) and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="You must be a member of this meeting")


class DmUserSearchResult(BaseModel):
    id: int
    username: str
    icon: Optional[str] = None


@dm_meetings_router.get("/users/search", response_model=List[DmUserSearchResult])
def search_dm_users(
    q: str = Query(default="", max_length=50),
    exclude_conversation_id: Optional[int] = Query(default=None),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Search users that can be invited to a DM/group meeting."""
    term = (q or "").strip()
    search_term = f"%{term}%" if term else "%"
    query = db.query(DBUser).filter(
        DBUser.id != current_user.id,
        DBUser.username.ilike(search_term),
    )
    if exclude_conversation_id is not None:
        existing = db.query(DBConversationMember.user_id).filter(
            DBConversationMember.conversation_id == exclude_conversation_id
        ).all()
        existing_ids = {row[0] for row in existing}
        if existing_ids:
            query = query.filter(DBUser.id.notin_(existing_ids))
    elif term:
        query = db.query(DBUser).filter(
            DBUser.id != current_user.id,
            DBUser.is_searchable == True,  # noqa: E712
            DBUser.is_active == True,  # noqa: E712
            DBUser.username.ilike(search_term),
        )
    users = query.order_by(DBUser.username.asc()).limit(10).all()
    return [DmUserSearchResult(id=u.id, username=u.username, icon=u.icon) for u in users]


# ──────────────────────────────────────────────────────────────────────────────
# Meeting scheduling (persisted in Conversation.meeting_meta)
# ──────────────────────────────────────────────────────────────────────────────

class OrganizeMeetingRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    scheduled_at: Optional[str] = None          # ISO 8601
    duration_minutes: Optional[int] = Field(None, ge=5, le=1440)
    agenda: Optional[str] = None
    invitee_ids: List[int] = Field(default_factory=list)
    invitee_usernames: List[str] = Field(default_factory=list)


def _resolve_usernames(db: Session, user_ids: List[int], usernames: List[str]) -> List[DBUser]:
    """Resolve a mixed id/username invitee list into unique users."""
    found: Dict[int, DBUser] = {}
    if user_ids:
        for u in db.query(DBUser).filter(DBUser.id.in_(user_ids)).all():
            found[u.id] = u
    if usernames:
        names = [n.lstrip("@#").strip().lower() for n in usernames if n]
        if names:
            for u in db.query(DBUser).filter(DBUser.username.in_(names)).all():
                found[u.id] = u
    return list(found.values())


@dm_meetings_router.post("/conversations/{conversation_id}/meeting")
async def organize_meeting(
    conversation_id: int,
    payload: OrganizeMeetingRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Schedule/organize a meeting on a group conversation.

    Persists the meeting metadata on the conversation, adds invitees that are
    not yet members and posts a human-readable invitation into the chat.
    """
    conv = _get_conversation_or_404(db, conversation_id)
    if not conv.is_group:
        raise HTTPException(status_code=400, detail="Meetings can only be organized in group conversations")
    _require_member(db, conversation_id, current_user)

    invitees = [u for u in _resolve_usernames(db, payload.invitee_ids, payload.invitee_usernames) if u.id != current_user.id]
    added_usernames: List[str] = []
    for user in invitees:
        if not _is_member(db, conversation_id, user.id):
            db.add(DBConversationMember(conversation_id=conversation_id, user_id=user.id))
            added_usernames.append(user.username)

    clean_title = sanitize_content(payload.title)
    clean_agenda = sanitize_content(payload.agenda) if payload.agenda else None

    attendees = [{"user_id": u.id, "username": u.username, "icon": u.icon} for u in invitees]
    meta = update_meeting_state(
        conv,
        title=clean_title,
        agenda=clean_agenda,
        scheduled_at=payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
        attendees=attendees,
        status="scheduled",
    )

    when = ""
    if payload.scheduled_at:
        try:
            import datetime as _dt
            dt = _dt.datetime.fromisoformat(payload.scheduled_at.replace("Z", "+00:00"))
            when = dt.strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            when = payload.scheduled_at

    lines = [f"**Meeting organized: {clean_title}**"]
    if when:
        lines.append(f"- When: {when}")
    if payload.duration_minutes:
        lines.append(f"- Duration: {payload.duration_minutes} min")
    if clean_agenda:
        lines.append(f"- Agenda: {clean_agenda}")
    if invitees:
        lines.append("- Invited: " + ", ".join(f"@{u.username}" for u in invitees))
    invitation = DBDirectMessage(
        sender_id=current_user.id,
        conversation_id=conversation_id,
        content="\n".join(lines),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)

    notification = {
        "type": "meeting_invite",
        "data": {"id": conversation_id, "title": clean_title, "scheduled_at": payload.scheduled_at},
    }
    for user in invitees:
        if user.id == current_user.id:
            continue
        try:
            await manager.send_personal_message(notification, user.id)
        except Exception:
            manager.send_personal_message_sync(notification, user.id)

    return {
        "conversation_id": conversation_id,
        "title": clean_title,
        "scheduled_at": payload.scheduled_at,
        "duration_minutes": payload.duration_minutes,
        "agenda": clean_agenda,
        "invited_usernames": [u.username for u in invitees],
        "added_usernames": added_usernames,
        "message_id": invitation.id,
        "created_at": invitation.sent_at.isoformat() if invitation.sent_at else None,
        "meeting": meeting_state(conv),
        "meeting_meta": meta,
    }


class UpdateMeetingRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    agenda: Optional[str] = None
    scheduled_at: Optional[str] = None
    duration_minutes: Optional[int] = Field(None, ge=5, le=1440)
    status: Optional[str] = Field(None, description="scheduled | in_progress | completed | cancelled")


@dm_meetings_router.patch("/conversations/{conversation_id}/meeting")
def update_meeting(
    conversation_id: int,
    payload: UpdateMeetingRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Update a meeting's title/agenda/schedule and lifecycle status."""
    conv = _get_conversation_or_404(db, conversation_id)
    _require_member(db, conversation_id, current_user)
    allowed = {"scheduled", "in_progress", "completed", "cancelled"}
    if payload.status is not None and payload.status not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {sorted(allowed)}")

    update_meeting_state(
        conv,
        title=sanitize_content(payload.title) if payload.title else None,
        agenda=sanitize_content(payload.agenda) if payload.agenda is not None else None,
        scheduled_at=payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
        status=payload.status,
    )
    db.commit()
    db.refresh(conv)
    return {"conversation_id": conversation_id, "meeting": meeting_state(conv)}


@dm_meetings_router.get("/conversations/{conversation_id}/meeting")
def get_meeting(
    conversation_id: int,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Return the persisted meeting state for a conversation."""
    conv = _get_conversation_or_404(db, conversation_id)
    _require_member(db, conversation_id, current_user)
    return {"conversation_id": conversation_id, "meeting": meeting_state(conv)}


# ──────────────────────────────────────────────────────────────────────────────
# Meeting minutes (auto-built by LoLLMs, persisted in MeetingReport)
# ──────────────────────────────────────────────────────────────────────────────

@dm_meetings_router.post("/conversations/{conversation_id}/meeting/minutes")
async def build_meeting_minutes(
    conversation_id: int,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Auto-build meeting minutes from the conversation transcript via LoLLMs.

    Persists the minutes in ``meeting_reports``, marks the meeting completed
    and mirrors a summary message into the chat.
    """
    conv = _get_conversation_or_404(db, conversation_id)
    _require_member(db, conversation_id, current_user)

    has_messages = (
        db.query(DBDirectMessage.id)
        .filter(DBDirectMessage.conversation_id == conversation_id)
        .first()
    )
    if not has_messages:
        raise HTTPException(status_code=400, detail="Nothing to summarize: no messages in this meeting")

    minutes_md = generate_minutes_text(db, conv, current_user.username)
    minutes_md = (minutes_md or "").strip()
    if not minutes_md:
        raise HTTPException(status_code=502, detail="Minutes generation produced no content")

    report = save_minutes(db, conv, db.query(DBUser).filter(DBUser.id == current_user.id).first(), minutes_md)
    public = report_to_public(report, conv)
    public["minutes_markdown"] = minutes_md
    public["generated_at"] = report.created_at.isoformat() if report.created_at else None
    await _notify_meeting_update(conversation_id, "meeting_minutes_ready")
    return public


@dm_meetings_router.get("/conversations/{conversation_id}/meeting/minutes")
def list_meeting_minutes(
    conversation_id: int,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List the persisted minutes/reports for a conversation (newest first)."""
    conv = _get_conversation_or_404(db, conversation_id)
    _require_member(db, conversation_id, current_user)
    reports = (
        db.query(DBMeetingReport)
        .filter(DBMeetingReport.conversation_id == conversation_id)
        .order_by(DBMeetingReport.created_at.desc())
        .all()
    )
    return [report_to_public(r, conv) for r in reports]


async def _notify_meeting_update(conversation_id: int, event: str) -> None:
    """Best-effort live notification to every conversation member."""
    members = manager.active_connections.keys()
    payload = {"type": event, "data": {"conversation_id": conversation_id}}
    for uid in list(members):
        try:
            await manager.send_personal_message(payload, uid)
        except Exception:
            manager.send_personal_message_sync(payload, uid)


# ──────────────────────────────────────────────────────────────────────────────
# Quick, unpersisted report (kept for backward compatibility)
# ──────────────────────────────────────────────────────────────────────────────

@dm_meetings_router.post("/conversations/{conversation_id}/report")
async def generate_meeting_report(
    conversation_id: int,
    payload: MeetingReportRequest = MeetingReportRequest(),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Ad-hoc meeting report (not persisted). See /meeting/minutes for minutes."""
    conv = _get_conversation_or_404(db, conversation_id)
    _require_member(db, conversation_id, current_user)

    query = (
        db.query(DBDirectMessage)
        .options(joinedload(DBDirectMessage.sender))
        .filter(DBDirectMessage.conversation_id == conversation_id)
    )
    if payload.message_ids:
        query = query.filter(DBDirectMessage.id.in_(payload.message_ids))
    messages = query.order_by(DBDirectMessage.sent_at.asc()).all()
    transcript = _transcript(messages)
    if not transcript.strip():
        raise HTTPException(status_code=400, detail="Nothing to report: no messages in this meeting")

    try:
        client = build_lollms_client_from_params(username=current_user.username)
        report_md = client.generate_text(
            prompt=(
                f"Meeting/title: {conv.name or 'Untitled discussion'}\n"
                f"Participants: {', '.join(sorted({'@' + m.sender.username for m in messages if m.sender}))}\n\n"
                f"TRANSCRIPT:\n{transcript}\n\n"
                "Produce the markdown meeting report now."
            ),
            system_prompt=REPORT_SYSTEM_PROMPT,
            temperature=0.2,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Report generation failed: {exc}")

    return {
        "conversation_id": conversation_id,
        "title": conv.name or "Meeting report",
        "report_markdown": (report_md or "").strip(),
        "message_count": len(messages),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Bulk membership update
# ──────────────────────────────────────────────────────────────────────────────

class UpdateMembersRequest(BaseModel):
    add_ids: List[int] = Field(default_factory=list)
    add_usernames: List[str] = Field(default_factory=list)
    remove_ids: List[int] = Field(default_factory=list)


@dm_meetings_router.post("/conversations/{conversation_id}/members/bulk")
async def update_group_members(
    conversation_id: int,
    payload: UpdateMembersRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    conv = _get_conversation_or_404(db, conversation_id)
    if not conv.is_group:
        raise HTTPException(status_code=400, detail="Only group conversations can invite/remove members")
    _require_member(db, conversation_id, current_user)

    resolved = _resolve_usernames(db, payload.add_ids, payload.add_usernames)
    added: List[str] = []
    for user in resolved:
        if not _is_member(db, conversation_id, user.id):
            db.add(DBConversationMember(conversation_id=conversation_id, user_id=user.id))
            added.append(user.username)

    removed: List[str] = []
    for uid in payload.remove_ids:
        if uid == current_user.id:
            continue
        member = db.query(DBConversationMember).filter_by(conversation_id=conversation_id, user_id=uid).first()
        if member:
            db.delete(member)
            user = db.query(DBUser).filter(DBUser.id == uid).first()
            if user:
                removed.append(user.username)
    db.commit()

    members = (
        db.query(DBConversationMember)
        .options(joinedload(DBConversationMember.user))
        .filter(DBConversationMember.conversation_id == conversation_id)
        .all()
    )
    return {
        "conversation_id": conversation_id,
        "added_usernames": added,
        "removed_usernames": removed,
        "members": [
            {"user_id": m.user_id, "username": m.user.username, "icon": m.user.icon}
            for m in members if m.user
        ],
    }
