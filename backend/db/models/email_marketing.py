
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, Enum, JSON
from sqlalchemy.sql import func
import enum
from backend.db.base import Base


class EmailStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    SENT = "sent"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class EmailRecipientMode(str, enum.Enum):
    ALL = "all"                 # every active user with an email address
    OPT_IN = "opt_in"           # only users who opted in to notification emails
    SELECTED = "selected"       # explicit list of user ids


class EmailProposal(Base):
    __tablename__ = "email_proposals"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    source_topic = Column(String, nullable=True)  # The topic that triggered this
    research_notes = Column(Text, nullable=True)  # Context used/found during search

    status = Column(Enum(EmailStatus), default=EmailStatus.DRAFT, index=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    sent_at = Column(DateTime(timezone=True), nullable=True)

    # List of user IDs who have already received this email
    recipients = Column(JSON, default=list)

    admin_feedback = Column(Text, nullable=True)  # Reason for rejection or notes
    generated_by = Column(String, default="lollms_bot")


class EmailHistory(Base):
    """One row per sent campaign — the durable, consultable send log / template library."""
    __tablename__ = "email_history"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    source_topic = Column(String, nullable=True)

    # Snapshot of the audience selection that was used for this campaign.
    recipient_mode = Column(String, default=EmailRecipientMode.ALL.value)
    recipients_count = Column(Integer, default=0)
    # Snapshot of the successful sends: [{user_id, username, email}]
    recipients = Column(JSON, default=list)
    # Per-recipient failures: [{user_id, username, email, error}]
    failures = Column(JSON, default=list)

    status = Column(String, default="sending", index=True)  # sending | completed | partial | failed | cancelled
    sent_at = Column(DateTime(timezone=True), server_default=func.now())

    # Template metadata — a history row can be reused as a starting point.
    is_template = Column(Boolean, default=False, nullable=False, server_default='0')

    created_by = Column(String, nullable=True)
    candidates_count = Column(Integer, default=0)


class EmailTopic(Base):
    """Topics suggested by admin or learned from successful emails"""
    __tablename__ = "email_topics"
    id = Column(Integer, primary_key=True)
    topic = Column(String, nullable=False)
    source = Column(String, default="admin")  # admin, learned
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
