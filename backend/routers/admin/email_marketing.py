
from fastapi import APIRouter, Depends, HTTPException, Body, Query
from sqlalchemy.orm import Session
from typing import List, Optional, Any
from pydantic import BaseModel
import datetime

from backend.db import get_db
from backend.db.models.email_marketing import EmailProposal, EmailTopic, EmailStatus, EmailHistory
from backend.db.models.user import User
from backend.models import UserAuthDetails
from backend.session import get_current_admin_user, get_user_lollms_client
from backend.task_manager import task_manager, Task
from backend.security import send_generic_email

# Prefix is relative to the admin router which is /api/admin
router = APIRouter(
    prefix="/email-marketing",
    tags=["Admin", "Email Marketing"],
    dependencies=[Depends(get_current_admin_user)]
)

AUDIENCE_ALL = "all"       # every active user with an email address
AUDIENCE_OPTIN = "optin"   # only users who kept notification emails enabled
AUDIENCE_SELECTED = "selected"


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #

class ProposalRead(BaseModel):
    id: int
    title: str
    content: str
    source_topic: Optional[str]
    status: EmailStatus
    created_at: datetime.datetime
    sent_at: Optional[datetime.datetime]
    admin_feedback: Optional[str]
    recipients_count: int = 0

    class Config:
        from_attributes = True


class ProposalUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    status: Optional[EmailStatus] = None
    feedback: Optional[str] = None


class TopicCreate(BaseModel):
    topic: str


class TopicRead(BaseModel):
    id: int
    topic: str
    is_active: bool
    source: str

    class Config:
        from_attributes = True


class GenerateProposalRequest(BaseModel):
    topic: str
    tone: Optional[str] = "professional"
    additional_instructions: Optional[str] = ""


class SendCampaignRequest(BaseModel):
    audience: str = AUDIENCE_ALL
    user_ids: Optional[List[int]] = None       # required when audience == 'selected'
    exclude_already_sent: bool = False         # skip users already reached by this proposal


class RecipientRead(BaseModel):
    id: int
    username: str
    email: Optional[str]
    is_active: bool
    receive_notification_emails: bool
    already_sent: bool = False


class HistoryRead(BaseModel):
    id: int
    proposal_id: Optional[int]
    title: str
    content: str
    source_topic: Optional[str]
    audience: str
    recipient_ids: List[int] = []
    failed_recipients: List[dict] = []
    recipients_count: int
    failed_count: int
    total_targeted: int
    status: str
    error_message: Optional[str]
    sent_at: Optional[datetime.datetime]
    completed_at: Optional[datetime.datetime]
    sent_by: Optional[str]

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _proposal_to_read(p: EmailProposal) -> ProposalRead:
    data = ProposalRead.model_validate(p)
    data.recipients_count = len(p.recipients) if p.recipients else 0
    return data


def _resolve_targets(db: Session, audience: str, user_ids: Optional[List[int]],
                     exclude_ids: Optional[set] = None) -> List[User]:
    """Return the concrete list of recipient users for a campaign.

    THE FIX: `all` no longer filters on `receive_notification_emails`. That
    legacy opt-in column defaulted to False for pre-existing users, which
    silently truncated 'send to everyone' to the handful of users that had
    the flag set. Now `all` = every active user that owns an email address,
    and the opt-out is offered as an *explicit* choice ('optin').
    """
    already = exclude_ids or set()
    query = db.query(User).filter(User.email.isnot(None), User.email != "")

    if audience == AUDIENCE_OPTIN:
        query = query.filter(User.receive_notification_emails == True)  # noqa: E712
    elif audience == AUDIENCE_SELECTED:
        query = query.filter(User.id.in_(user_ids or []))
    else:
        query = query.filter(User.is_active == True)  # noqa: E712

    if already:
        query = query.filter(User.id.notin_(already))

    return query.order_by(User.id).all()


# --------------------------------------------------------------------------- #
# Proposals
# --------------------------------------------------------------------------- #

@router.get("/proposals", response_model=List[ProposalRead])
def get_proposals(status: Optional[EmailStatus] = None, limit: int = 100,
                  db: Session = Depends(get_db)):
    query = db.query(EmailProposal)
    if status:
        query = query.filter(EmailProposal.status == status)
    proposals = query.order_by(EmailProposal.created_at.desc()).limit(limit).all()
    return [_proposal_to_read(p) for p in proposals]


@router.post("/proposals", response_model=ProposalRead)
def create_manual_proposal(title: str = Body(...), content: str = Body(...),
                           source_topic: Optional[str] = Body(None),
                           db: Session = Depends(get_db)):
    proposal = EmailProposal(title=title, content=content, source_topic=source_topic,
                             status=EmailStatus.DRAFT, recipients=[])
    db.add(proposal)
    db.commit()
    db.refresh(proposal)
    return _proposal_to_read(proposal)


@router.post("/generate-proposal")
async def generate_proposal_content(req: GenerateProposalRequest,
                                    current_admin: UserAuthDetails = Depends(get_current_admin_user)):
    """Uses AI to generate a subject and body for an email based on a topic."""
    try:
        lc = get_user_lollms_client(current_admin.username)
        prompt = f"""Write an engaging email to our users.
Topic: {req.topic}
Tone: {req.tone}
Special Instructions: {req.additional_instructions}

Return the result as a JSON object with:
"subject": "A catchy email subject line",
"body": "The full email body in HTML format (using simple tags like <p>, <strong>, <br>). Include a friendly greeting and sign-off from the LoLLMs Team."
"""
        schema = {
            "type": "object",
            "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
            "required": ["subject", "body"],
        }
        return lc.generate_structured_content(prompt, schema=schema)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/proposals/{proposal_id}", response_model=ProposalRead)
def update_proposal(proposal_id: int, payload: ProposalUpdate, db: Session = Depends(get_db)):
    proposal = db.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if payload.title is not None:
        proposal.title = payload.title
    if payload.content is not None:
        proposal.content = payload.content
    if payload.status is not None:
        proposal.status = payload.status
    if payload.feedback is not None:
        proposal.admin_feedback = payload.feedback
    db.commit()
    db.refresh(proposal)
    return _proposal_to_read(proposal)


@router.post("/proposals/{proposal_id}/send", response_model=HistoryRead)
def send_campaign(proposal_id: int, payload: SendCampaignRequest,
                  current_admin: UserAuthDetails = Depends(get_current_admin_user),
                  db: Session = Depends(get_db)):
    """Dispatch a proposal to a resolved audience.

    A history row is created immediately and returned so the UI can poll live
    per-recipient progress; the actual delivery runs in a background task.
    """
    proposal = db.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")

    if payload.audience not in (AUDIENCE_ALL, AUDIENCE_OPTIN, AUDIENCE_SELECTED):
        raise HTTPException(status_code=400, detail="Unknown audience mode")

    exclude = set(proposal.recipients or []) if payload.exclude_already_sent else set()
    targets = _resolve_targets(db, payload.audience, payload.user_ids, exclude)
    if not targets:
        raise HTTPException(status_code=400, detail="No eligible recipients for this audience")

    history = EmailHistory(
        proposal_id=proposal.id, title=proposal.title, content=proposal.content,
        source_topic=proposal.source_topic, audience=payload.audience,
        total_targeted=len(targets), status="sending",
        sent_by=current_admin.username,
    )
    db.add(history)
    db.commit()
    db.refresh(history)

    target_ids = [u.id for u in targets]
    task_manager.submit_task(
        name=f"Campaign: {proposal.title}",
        target=_send_campaign_task,
        args=(proposal.id, history.id, target_ids),
        owner_username="admin",
    )
    return HistoryRead.model_validate(history)


@router.post("/proposals/{proposal_id}/resend", response_model=HistoryRead)
def resend_to_new_users(proposal_id: int, payload: SendCampaignRequest,
                        current_admin: UserAuthDetails = Depends(get_current_admin_user),
                        db: Session = Depends(get_db)):
    """Send again, by default only to users not reached by previous sends."""
    payload.exclude_already_sent = True
    return send_campaign(proposal_id, payload, current_admin, db)


@router.delete("/proposals/{proposal_id}")
def delete_proposal(proposal_id: int, db: Session = Depends(get_db)):
    proposal = db.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
    if proposal:
        db.delete(proposal)
        db.commit()
    return {"message": "Deleted"}


# --------------------------------------------------------------------------- #
# Recipient picker
# --------------------------------------------------------------------------- #

@router.get("/recipients", response_model=List[RecipientRead])
def list_eligible_recipients(proposal_id: Optional[int] = None,
                             include_inactive: bool = False,
                             db: Session = Depends(get_db)):
    """Lists users that can receive a campaign, with a flag marking those who
    already received the given proposal. Used by the UI recipient picker."""
    already: set = set()
    if proposal_id is not None:
        p = db.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
        if p and p.recipients:
            already = set(p.recipients)

    query = db.query(User).filter(User.email.isnot(None), User.email != "")
    if not include_inactive:
        query = query.filter(User.is_active == True)  # noqa: E712
    users = query.order_by(User.id).all()
    return [
        RecipientRead(
            id=u.id, username=u.username, email=u.email, is_active=u.is_active,
            receive_notification_emails=bool(u.receive_notification_emails),
            already_sent=u.id in already,
        )
        for u in users
    ]


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #

@router.get("/history", response_model=List[HistoryRead])
def get_history(limit: int = 100, db: Session = Depends(get_db)):
    rows = (db.query(EmailHistory)
              .order_by(EmailHistory.sent_at.desc(), EmailHistory.id.desc())
              .limit(limit).all())
    return [HistoryRead.model_validate(r) for r in rows]


@router.get("/history/{history_id}", response_model=HistoryRead)
def get_history_entry(history_id: int, db: Session = Depends(get_db)):
    entry = db.query(EmailHistory).filter(EmailHistory.id == history_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="History entry not found")
    return HistoryRead.model_validate(entry)


@router.post("/history/{history_id}/reuse", response_model=ProposalRead)
def reuse_history_as_template(history_id: int, db: Session = Depends(get_db)):
    """Creates a fresh draft proposal prefilled from a past campaign."""
    entry = db.query(EmailHistory).filter(EmailHistory.id == history_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="History entry not found")
    proposal = EmailProposal(
        title=entry.title, content=entry.content, source_topic=entry.source_topic,
        status=EmailStatus.DRAFT, recipients=[], generated_by="template_reuse",
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)
    return _proposal_to_read(proposal)


@router.delete("/history/{history_id}")
def delete_history_entry(history_id: int, db: Session = Depends(get_db)):
    entry = db.query(EmailHistory).filter(EmailHistory.id == history_id).first()
    if entry:
        db.delete(entry)
        db.commit()
    return {"message": "Deleted"}


# --------------------------------------------------------------------------- #
# Topics
# --------------------------------------------------------------------------- #

@router.get("/topics", response_model=List[TopicRead])
def get_topics(db: Session = Depends(get_db)):
    return (db.query(EmailTopic).filter(EmailTopic.is_active == True)  # noqa: E712
              .order_by(EmailTopic.created_at.desc()).all())


@router.post("/topics", response_model=TopicRead)
def add_topic(payload: TopicCreate, db: Session = Depends(get_db)):
    topic = EmailTopic(topic=payload.topic, source="admin")
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


@router.delete("/topics/{topic_id}")
def delete_topic(topic_id: int, db: Session = Depends(get_db)):
    topic = db.query(EmailTopic).filter(EmailTopic.id == topic_id).first()
    if topic:
        topic.is_active = False
        db.commit()
    return {"message": "Topic removed"}


# --------------------------------------------------------------------------- #
# Background delivery
# --------------------------------------------------------------------------- #

def _send_campaign_task(task: Task, proposal_id: int, history_id: int, target_ids: List[int]):
    """Deliver a campaign to an explicit list of user IDs.

    Everything is recorded on the EmailHistory row as it progresses (successes,
    per-recipient failures, final status) so the UI can poll live progress and
    the admin keeps a permanent, consultable record — even after a partial or
    cancelled send.
    """
    db = next(get_db())
    try:
        proposal = db.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
        history = db.query(EmailHistory).filter(EmailHistory.id == history_id).first()
        if not proposal or not history:
            task.log("Proposal or history entry vanished; aborting.", "ERROR")
            return

        users = db.query(User).filter(User.id.in_(target_ids)).order_by(User.id).all()
        total = len(users)
        task.log(f"Sending '{proposal.title}' to {total} recipient(s)...")

        sent_ids = list(history.recipient_ids or [])
        failed = list(history.failed_recipients or [])
        cancelled = False

        for i, user in enumerate(users):
            if task.cancellation_event.is_set():
                cancelled = True
                task.log("Sending cancelled.")
                break
            if not user.email:
                failed.append({"user_id": user.id, "username": user.username,
                               "email": None, "error": "Missing email address"})
            else:
                try:
                    send_generic_email(user.email, proposal.title, proposal.content)
                    sent_ids.append(user.id)
                except Exception as e:  # noqa: BLE001 - per-recipient isolation is intended
                    failed.append({"user_id": user.id, "username": user.username,
                                   "email": user.email, "error": str(e)})
                    task.log(f"Failed to send to {user.username}: {e}", "ERROR")

            history.recipient_ids = list(set(sent_ids))
            history.recipients_count = len(history.recipient_ids)
            history.failed_recipients = failed
            history.failed_count = len(failed)
            db.commit()
            task.set_progress(int(((i + 1) / total) * 100) if total else 100)

        history.recipient_ids = list(set(sent_ids))
        history.recipients_count = len(history.recipient_ids)
        history.failed_recipients = failed
        history.failed_count = len(failed)
        history.completed_at = datetime.datetime.utcnow()
        if cancelled:
            history.status = "cancelled"
        elif history.failed_count == 0:
            history.status = "sent"
        elif history.recipients_count == 0:
            history.status = "failed"
        else:
            history.status = "partial"

        existing = set(proposal.recipients or [])
        proposal.recipients = list(existing.union(history.recipient_ids))
        proposal.status = EmailStatus.SENT
        proposal.sent_at = datetime.datetime.utcnow()
        db.commit()
        task.log(f"Campaign finished: {history.recipients_count} sent, "
                 f"{history.failed_count} failed (status={history.status}).")
    except Exception as e:
        task.log(f"Campaign failed: {e}", "ERROR")
        try:
            history = db.query(EmailHistory).filter(EmailHistory.id == history_id).first()
            if history:
                history.status = "failed"
                history.error_message = str(e)
                history.completed_at = datetime.datetime.utcnow()
                db.commit()
        except Exception:  # noqa: BLE001
            pass
    finally:
        db.close()
