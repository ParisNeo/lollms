
# backend/routers/social/dm_meetings.py
"""Meeting intelligence for DM conversations: AI meeting report and
meeting scheduling (organize / invite)."""
import datetime
import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from backend.db import get_db
from backend.db.models.dm import (
    Conversation as DBConversation,
    ConversationMember as DBConversationMember,
    DirectMessage as DBDirectMessage,
)
from backend.db.models.user import User as DBUser
from backend.models.user import UserAuthDetails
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


def _transcript(messages: List[DBDirectMessage]) -> str:
    lines = []
    for m in messages:
        sender = m.sender.username if m.sender else "unknown"
        stamp = m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""
        body = sanitize_content(m.content or "").strip()
        media = ""
        if m.media:
            try:
                items = m.media if isinstance(m.media, list) else json.loads(m.media)
                if items:
                    media = " " + " ".join(f"[{i.get('type', 'file')}]" for i in items)
            except (TypeError, ValueError):
                media = ""
        if body or media:
            lines.append(f"[{stamp}] @{sender}: {body}{media}")
    return "\n".join(lines)


def _is_member(db: Session, conversation_id: int, user_id: int) -> bool:
    return bool(
        db.query(DBConversationMember)
        .filter_by(conversation_id=conversation_id, user_id=user_id)
        .first()
    )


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
            DBUser.is_searchable == True,
            DBUser.is_active == True,
            DBUser.username.ilike(search_term),
        )
    users = query.order_by(DBUser.username.asc()).limit(10).all()
    return [DmUserSearchResult(id=u.id, username=u.username, icon=u.icon) for u in users]


@dm_meetings_router.post("/conversations/{conversation_id}/report")
async def generate_meeting_report(
    conversation_id: int,
    payload: MeetingReportRequest = MeetingReportRequest(),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    conv = db.query(DBConversation).filter(DBConversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not _is_member(db, conversation_id, current_user.id) and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="You must be a member of this meeting")

    query = (
        db.query(DBDirectMessage)
        .options(joinedload(DBDirectMessage.sender))
        .filter(DBDirectMessage.conversation_id == conversation_id)
    )
    if payload.message_ids:
        query = query.filter(DBDirectMessage.id.in_(payload.message_ids))
    messages = query.order_by(DBDirectMessage.created_at.asc()).all()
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
        "generated_at": datetime.datetime.utcnow().isoformat(),
    }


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
    conv = db.query(DBConversation).filter(DBConversation.id == conversation_id).first()
    if not conv or not conv.is_group:
        raise HTTPException(status_code=404, detail="Group meeting conversation not found")
    if not _is_member(db, conversation_id, current_user.id) and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="You must be a member to organize a meeting")

    invitees = _resolve_usernames(db, payload.invitee_ids, payload.invitee_usernames)
    added_usernames: List[str] = []
    for user in invitees:
        if not _is_member(db, conversation_id, user.id):
            db.add(DBConversationMember(conversation_id=conversation_id, user_id=user.id))
            added_usernames.append(user.username)

    when = ""
    if payload.scheduled_at:
        try:
            dt = datetime.datetime.fromisoformat(payload.scheduled_at.replace("Z", "+00:00"))
            when = dt.strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            when = payload.scheduled_at

    lines = [f"**Meeting organized: {sanitize_content(payload.title)}**"]
    if when:
        lines.append(f"- When: {when}")
    if payload.duration_minutes:
        lines.append(f"- Duration: {payload.duration_minutes} min")
    if payload.agenda:
        lines.append(f"- Agenda: {sanitize_content(payload.agenda)}")
    if invitees:
        lines.append("- Invited: " + ", ".join(f"@{u.username}" for u in invitees))
    invitation_content = "\n".join(lines)

    invitation = DBDirectMessage(
        sender_id=current_user.id,
        conversation_id=conversation_id,
        content=invitation_content,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)

    for user in invitees:
        note = {"type": "meeting_invite", "data": {"id": conversation_id, "title": payload.title}}
        try:
            await manager.send_personal_message(note, user.id)
        except Exception:
            manager.send_personal_message_sync(note, user.id)

    return {
        "conversation_id": conversation_id,
        "title": payload.title,
        "scheduled_at": payload.scheduled_at,
        "duration_minutes": payload.duration_minutes,
        "agenda": payload.agenda,
        "invited_usernames": [u.username for u in invitees],
        "added_usernames": added_usernames,
        "message_id": invitation.id,
        "created_at": invitation.created_at.isoformat() if invitation.created_at else None,
    }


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
    conv = db.query(DBConversation).filter(DBConversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not conv.is_group:
        raise HTTPException(status_code=400, detail="Only group conversations can invite/remove members")
    if not _is_member(db, conversation_id, current_user.id) and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="You must be a member to manage invitees")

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
