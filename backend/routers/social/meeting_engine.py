
# backend/routers/social/meeting_engine.py
"""Meeting orchestration for DM group conversations.

Provides the LLM-backed helpers behind the meeting endpoints:
- meeting state persistence (stored in Conversation.meeting_meta JSON)
- meeting minutes generation (stored in MeetingReport + mirrored into the chat)

Nothing here commits transactions or raises HTTP errors; the router owns
request validation and transaction boundaries.
"""
import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from backend.db.models.dm import (
    Conversation as DBConversation,
    ConversationMember as DBConversationMember,
    DirectMessage as DBDirectMessage,
    MeetingReport as DBMeetingReport,
)
from backend.db.models.user import User as DBUser
from backend.security import sanitize_content


MINUTES_SYSTEM_PROMPT = (
    "You are a meticulous meeting secretary. You produce a complete, structured "
    "meeting MINUTES document from a chat transcript. Use Markdown. Never invent "
    "facts that are not in the transcript; when a section has no supporting "
    "material say \"Not discussed\". Refer to participants by their exact @username."
)

MINUTES_TEMPLATE = """## Meeting Minutes

**Title:** {title}
**Date:** {date}
**Participants:** {participants}

### Summary
- (summary)

### Agenda & Coverage
- (agenda)

### Key Discussion Points
- (points)

### Decisions Made
- (decisions)

### Action Items
- [ ] (action) — @owner

### Open Questions
- (questions)
"""

IN_PROGRESS_MARKERS = ("meeting", "minutes", "decision", "action item", "follow up")


def _fmt_timestamp(value: Optional[Any]) -> str:
    """Formats a datetime / ISO string into a short human-readable stamp."""
    if not value:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if isinstance(value, str):
        try:
            value = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    return value.strftime("%Y-%m-%d %H:%M")


def build_transcript_text(db: Session, conversation: DBConversation, limit: int = 400) -> str:
    """Render the conversation as a readable transcript for the LLM."""
    rows = (
        db.query(DBDirectMessage)
        .options(joinedload(DBDirectMessage.sender))
        .filter(DBDirectMessage.conversation_id == conversation.id)
        .order_by(DBDirectMessage.created_at.asc() if hasattr(DBDirectMessage, "created_at") else DBDirectMessage.sent_at.asc())
        .all()
    )
    if limit and len(rows) > limit:
        rows = rows[-limit:]

    lines: List[str] = []
    for msg in rows:
        sender = msg.sender.username if msg.sender else f"user{msg.sender_id}"
        stamp = _fmt_timestamp(getattr(msg, "sent_at", None))
        body = sanitize_content(msg.content or "").strip()
        media_note = ""
        if msg.media:
            try:
                items = msg.media if isinstance(msg.media, list) else []
                kinds = sorted({item.get("type", "file") for item in items if isinstance(item, dict)})
                if kinds:
                    media_note = f" [attachments: {', '.join(kinds)}]"
            except (TypeError, ValueError):
                media_note = ""
        if body or media_note:
            lines.append(f"[{stamp}] @{sender}: {body}{media_note}")

    return "\n".join(lines) if lines else "(empty transcript)"


def participant_names(db: Session, conversation: DBConversation) -> List[str]:
    """Unique usernames of everyone in the conversation."""
    names: List[str] = []
    members = (
        db.query(DBConversationMember)
        .options(joinedload(DBConversationMember.user))
        .filter(DBConversationMember.conversation_id == conversation.id)
        .all()
    )
    for member in members:
        user = member.user or db.query(DBUser).filter(DBUser.id == member.user_id).first()
        if user and user.username and user.username not in names:
            names.append(user.username)
    return names


def build_minutes_prompt(db: Session, conversation: DBConversation, extra_notes: str = "") -> str:
    """Assemble the LLM prompt (context + transcript + expected structure)."""
    meta = conversation.meeting_meta or {}
    title = meta.get("title") or conversation.name or "Meeting"
    scheduled = meta.get("scheduled_at") or ""
    agenda = meta.get("agenda") or ""
    participants = participant_names(db, conversation)
    attendees = meta.get("attendees") or []
    attendee_names = [a if isinstance(a, str) else (a.get("username") or a.get("name")) for a in attendees]
    attendee_names = [n for n in attendee_names if n]

    transcript = build_transcript_text(db, conversation)

    parts = [
        f"MEETING TITLE: {title}",
        f"DATE: {_fmt_timestamp(scheduled) if scheduled else _fmt_timestamp(conversation.created_at)}",
        f"PARTICIPANTS: {', '.join('@' + p for p in participants) or '(unknown)'}",
    ]
    if attendee_names:
        parts.append(f"INVITED ATTENDEES: {', '.join('@' + n for n in attendee_names)}")
    parts.append("")
    parts.append(f"DECLARED AGENDA:\n{agenda or '(not provided)'}")
    if extra_notes:
        parts.append("")
        parts.append(f"MEETING ORGANIZER NOTES:\n{extra_notes}")
    parts.append("")
    parts.append("TRANSCRIPT:")
    parts.append(transcript)
    parts.append("")
    parts.append(
        "Write the full meeting minutes now, using this exact section structure:\n"
        + MINUTES_TEMPLATE.format(
            title=title,
            date=_fmt_timestamp(scheduled) if scheduled else _fmt_timestamp(conversation.created_at),
            participants=", ".join("@" + p for p in participants) or "(unknown)",
        )
    )
    return "\n".join(parts)


def _run_llm_task(system_prompt: str, user_prompt: str, username: str) -> str:
    """Invoke the platform LLM for a one-off completion (empty string on failure)."""
    try:
        from backend.session import build_lollms_client_from_params
        client = build_lollms_client_from_params(username=username)
        result = client.generate_text(
            prompt=user_prompt,
            system_prompt=system_prompt,
            temperature=0.2,
        )
        return (result or "").strip() if isinstance(result, str) else ""
    except Exception:
        return ""


def generate_minutes_text(
    db: Session, conversation: DBConversation, username: str, extra_notes: str = ""
) -> str:
    """Produce the meeting minutes body, falling back to a deterministic draft."""
    prompt = build_minutes_prompt(db, conversation, extra_notes)
    generated = _run_llm_task(MINUTES_SYSTEM_PROMPT, prompt, username)
    if generated:
        return generated

    meta = conversation.meeting_meta or {}
    title = meta.get("title") or conversation.name or "Meeting"
    participants = participant_names(db, conversation)
    transcript = build_transcript_text(db, conversation)
    date = _fmt_timestamp(meta.get("scheduled_at")) if meta.get("scheduled_at") else _fmt_timestamp(conversation.created_at)
    return (
        "*(Automatic draft: no LLM available for summarisation.)*\n\n"
        + MINUTES_TEMPLATE.format(
            title=title,
            date=date,
            participants=", ".join("@" + p for p in participants) or "(unknown)",
        )
        .replace("- (summary)", "Automatic draft generated without an LLM.")
        .replace("- (agenda)", meta.get("agenda") or "Not discussed")
        .replace("- (points)", "See transcript below.")
        .replace("- (decisions)", "Not discussed")
        .replace("- [ ] (action) — @owner", "Not discussed")
        .replace("- (questions)", "Not discussed")
        + "\n\n### Transcript\n"
        + transcript
    )


def meeting_state(conversation: DBConversation) -> Dict[str, Any]:
    """Public representation of a conversation's meeting metadata."""
    meta = conversation.meeting_meta or {}
    return {
        "is_meeting": bool(conversation.is_meeting),
        "title": meta.get("title") or conversation.name or "Meeting",
        "agenda": meta.get("agenda") or "",
        "scheduled_at": meta.get("scheduled_at"),
        "duration_minutes": meta.get("duration_minutes"),
        "status": meta.get("status") or ("scheduled" if conversation.is_meeting else "idle"),
        "attendees": meta.get("attendees") or [],
        "minutes_generated_at": meta.get("minutes_generated_at"),
    }


def update_meeting_state(
    conversation: DBConversation,
    *,
    title: Optional[str] = None,
    agenda: Optional[str] = None,
    scheduled_at: Optional[str] = None,
    duration_minutes: Optional[int] = None,
    attendees: Optional[List[Any]] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    """Mutates the in-memory meeting metadata (caller commits)."""
    meta = dict(conversation.meeting_meta or {})
    if title is not None:
        meta["title"] = title
    if agenda is not None:
        meta["agenda"] = agenda
    if scheduled_at is not None:
        meta["scheduled_at"] = scheduled_at
    if duration_minutes is not None:
        meta["duration_minutes"] = duration_minutes
    if attendees is not None:
        meta["attendees"] = attendees
    if status is not None:
        meta["status"] = status
    meta.setdefault("status", "scheduled")
    conversation.meeting_meta = meta
    conversation.is_meeting = True
    return meta


def save_minutes(
    db: Session,
    conversation: DBConversation,
    generated_by: DBUser,
    minutes_text: str,
    extra_notes: str = "",
) -> DBMeetingReport:
    """Persist the minutes and mirror a summary message into the conversation."""
    meta = dict(conversation.meeting_meta or {})
    now = datetime.datetime.utcnow()
    meta["minutes_generated_at"] = now.isoformat()
    meta["status"] = "completed"
    conversation.meeting_meta = meta
    conversation.is_meeting = True

    report = (
        db.query(DBMeetingReport)
        .filter(DBMeetingReport.conversation_id == conversation.id)
        .order_by(DBMeetingReport.created_at.desc())
        .first()
    )
    if report is None:
        report = DBMeetingReport(
            conversation_id=conversation.id,
            created_by=generated_by.id,
            title=meta.get("title") or conversation.name or "Meeting",
            content=minutes_text,
        )
        db.add(report)
    else:
        report.title = meta.get("title") or conversation.name or "Meeting"
        report.content = minutes_text

    first_line = next((ln.strip("# ").strip() for ln in minutes_text.splitlines() if ln.strip()), "Meeting minutes")
    pointer = DBDirectMessage(
        sender_id=generated_by.id,
        conversation_id=conversation.id,
        content=f"[Meeting minutes] {first_line[:200]}\n\n{minutes_text[:4000]}",
        media=[{
            "type": "meeting-minutes",
            "url": "",
            "filename": "meeting-minutes.md",
            "size": len(minutes_text.encode("utf-8")),
        }],
    )
    db.add(pointer)
    db.commit()
    db.refresh(report)
    return report


def report_to_public(report: DBMeetingReport, conversation: DBConversation) -> Dict[str, Any]:
    """Serialize a persisted meeting report / minutes document."""
    return {
        "id": report.id,
        "conversation_id": report.conversation_id,
        "title": report.title,
        "content": report.content,
        "created_by": report.created_by,
        "created_at": report.created_at.isoformat() if report.created_at else None,
        "conversation": {
            "id": conversation.id,
            "name": conversation.name,
            "is_meeting": bool(conversation.is_meeting),
            "meeting": meeting_state(conversation),
        },
    }
