
# backend/routers/social/meeting_engine.py
"""Meeting orchestration for DM group conversations.

Provides the LLM-backed helpers behind the meeting endpoints:
- meeting state persistence (stored in Conversation.meeting_meta JSON)
- meeting report generation (stored in MeetingReport + mirrored into the chat)
- invitation bookkeeping

Nothing here commits transactions or raises HTTP errors; the router owns
request validation and transaction boundaries.
"""
import datetime
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.db.models.dm import (
    DBConversation,
    DBConversationMember,
    DBDirectMessage,
    DBMeetingReport,
    DBUser,
)


MEETING_REPORT_SYSTEM_PROMPT = (
    "You are a meticulous meeting secretary. You produce a complete, structured "
    "meeting report from a chat transcript. Use Markdown. Never invent facts that "
    "are not in the transcript; when a section has no supporting material say "
    "\"Not discussed\". Refer to participants by their exact @username."
)

MEETING_REPORT_TEMPLATE = """## Meeting Report

**Title:** {title}
**Date:** {date}
**Participants:** {participants}

### Summary
(summary_placeholder)

### Agenda & Coverage
(agenda_placeholder)

### Key Discussion Points
(points_placeholder)

### Decisions Made
(decisions_placeholder)

### Action Items
(action_placeholder)

### Open Questions
(open_questions_placeholder)
"""

MEETING_ORGANIZE_SYSTEM_PROMPT = (
    "You are a meeting facilitator. Given a meeting title, agenda, participant list "
    "and transcript, you reply with a concise, practical meeting plan in Markdown. "
    "Refer to participants by @username."
)


def _fmt_timestamp(value: Optional[datetime.datetime]) -> str:
    if not value:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if isinstance(value, str):
        return value
    return value.strftime("%Y-%m-%d %H:%M")


def _clean_username(username: Optional[str]) -> str:
    return (username or "").strip().lstrip("@").lower()


def build_transcript_text(db: Session, conversation: DBConversation, limit: int = 400) -> str:
    """Render the conversation as a readable transcript for the LLM."""
    rows = (
        db.query(DBDirectMessage)
        .filter(DBDirectMessage.conversation_id == conversation.id)
        .order_by(DBDirectMessage.created_at.asc())
        .all()
    )
    if limit and len(rows) > limit:
        rows = rows[-limit:]

    users: Dict[int, str] = {}
    for member in conversation.members:
        users[member.user_id] = member.user.username if member.user else f"user{member.user_id}"

    lines: List[str] = []
    for msg in rows:
        sender = msg.sender.username if msg.sender else users.get(msg.sender_id, f"user{msg.sender_id}")
        stamp = msg.created_at.strftime("%Y-%m-%d %H:%M") if msg.created_at else ""
        media_note = ""
        if msg.media:
            kinds = sorted({item.get("type", "file") for item in msg.media})
            media_note = f" [attachments: {', '.join(kinds)}]"
        lines.append(f"[{stamp}] @{sender}: {(msg.content or '').strip()}{media_note}")

    return "\n".join(lines) if lines else "(empty transcript)"


def participant_names(db: Session, conversation: DBConversation) -> List[str]:
    names: List[str] = []
    for member in conversation.members:
        user = member.user or db.query(DBUser).filter(DBUser.id == member.user_id).first()
        if user and user.username and user.username not in names:
            names.append(user.username)
    return names


def build_report_prompt(db: Session, conversation: DBConversation, extra_notes: str = "") -> str:
    meta = conversation.meeting_meta or {}
    title = meta.get("title") or conversation.name or "Meeting"
    scheduled = meta.get("scheduled_at") or ""
    agenda = meta.get("agenda") or ""
    participants = participant_names(db, conversation)
    attendees = meta.get("attendees") or []
    attendee_names = [a if isinstance(a, str) else a.get("username") or a.get("name") for a in attendees]
    attendee_names = [n for n in attendee_names if n]

    transcript = build_transcript_text(db, conversation)

    parts = [
        f"MEETING TITLE: {title}",
        f"DATE: {scheduled or _fmt_timestamp(conversation.created_at)}",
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
        "Write the full meeting report now, using this exact section structure:\n"
        + re.sub(r"\n\([a-z_]+\)", "", MEETING_REPORT_TEMPLATE.format(
            title=title,
            date=scheduled or _fmt_timestamp(conversation.created_at),
            participants=', '.join('@' + p for p in participants) or '(unknown)',
        ))
    )
    return "\n".join(parts)


def _run_llm_task(system_prompt: str, user_prompt: str) -> str:
    """Invoke the platform LLM for a one-off completion.

    Returns an empty string on failure so callers can fall back to a local report.
    """
    try:
        from backend.services import llm_service  # local import: optional heavy dependency
    except Exception:
        llm_service = None

    if llm_service is not None:
        for func_name in ("generate_text", "complete", "chat", "quick_complete"):
            fn = getattr(llm_service, func_name, None)
            if callable(fn):
                try:
                    result = fn(
                        prompt=user_prompt,
                        system_prompt=system_prompt,
                        max_tokens=2048,
                        temperature=0.2,
                    )
                    if isinstance(result, str):
                        return result.strip()
                    if isinstance(result, dict):
                        return str(result.get("text") or result.get("content") or "").strip()
                except Exception:
                    continue

    try:
        from backend.services.llm_manager import get_llm_manager  # type: ignore
        manager = get_llm_manager()
        if manager is not None:
            result = manager.chat(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=2048,
                temperature=0.2,
            )
            return (result or "").strip()
    except Exception:
        pass

    return ""


def generate_meeting_report_text(
    db: Session, conversation: DBConversation, extra_notes: str = ""
) -> str:
    """Produce the meeting report body, falling back to a deterministic draft."""
    prompt = build_report_prompt(db, conversation, extra_notes)
    generated = _run_llm_task(MEETING_REPORT_SYSTEM_PROMPT, prompt)
    if generated:
        return generated

    meta = conversation.meeting_meta or {}
    title = meta.get("title") or conversation.name or "Meeting"
    participants = participant_names(db, conversation)
    transcript = build_transcript_text(db, conversation)
    date = meta.get("scheduled_at") or _fmt_timestamp(conversation.created_at)
    return (
        MEETING_REPORT_TEMPLATE.format(
            title=title,
            date=date,
            participants=", ".join("@" + p for p in participants) or "(unknown)",
        )
        .replace("(summary_placeholder)", "Automatic draft: no LLM available for summarisation.")
        .replace("(agenda_placeholder)", meta.get("agenda") or "Not discussed")
        .replace("(points_placeholder)", "See transcript below.")
        .replace("(decisions_placeholder)", "Not discussed")
        .replace("(action_placeholder)", "Not discussed")
        .replace("(open_questions_placeholder)", "Not discussed")
        + "\n\n### Transcript\n"
        + transcript
    )


def meeting_state(conversation: DBConversation) -> Dict[str, Any]:
    meta = conversation.meeting_meta or {}
    return {
        "is_meeting": bool(conversation.is_meeting),
        "title": meta.get("title") or conversation.name or "Meeting",
        "agenda": meta.get("agenda") or "",
        "scheduled_at": meta.get("scheduled_at"),
        "status": meta.get("status") or ("scheduled" if conversation.is_meeting else "idle"),
        "attendees": meta.get("attendees") or [],
        "report_generated_at": meta.get("report_generated_at"),
    }


def save_meeting_report(
    db: Session,
    conversation: DBConversation,
    generated_by: DBUser,
    report_text: str,
    extra_notes: str = "",
) -> DBMeetingReport:
    """Persist the report and mirror a pointer message into the conversation."""
    meta = dict(conversation.meeting_meta or {})
    now = datetime.datetime.utcnow()
    meta["report_generated_at"] = now.isoformat()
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
        report = DBMeetingReport(conversation_id=conversation.id, created_by=generated_by.id)
        db.add(report)
    report.title = meta.get("title") or conversation.name or "Meeting"
    report.content = report_text
    report.extra_notes = extra_notes or None
    report.updated_at = now

    summary_line = report_text.strip().splitlines()[0] if report_text.strip() else "Meeting report generated."
    pointer = DBDirectMessage(
        sender_id=generated_by.id,
        conversation_id=conversation.id,
        content=f"[Meeting report] {summary_line[:300]}\n\n{report_text}",
        media=[{"type": "meeting-report", "url": "", "filename": "meeting-report.md", "size": len(report_text.encode("utf-8"))}],
    )
    db.add(pointer)
    db.commit()
    db.refresh(report)
    return report


def report_to_public(report: DBMeetingReport, conversation: DBConversation) -> Dict[str, Any]:
    return {
        "id": report.id,
        "conversation_id": report.conversation_id,
        "title": report.title,
        "content": report.content,
        "extra_notes": report.extra_notes,
        "created_by": report.created_by,
        "created_at": report.created_at.isoformat() if report.created_at else None,
        "updated_at": report.updated_at.isoformat() if report.updated_at else None,
        "conversation": {
            "id": conversation.id,
            "name": conversation.name,
            "is_meeting": conversation.is_meeting,
            "meeting_meta": conversation.meeting_meta or {},
        },
    }
