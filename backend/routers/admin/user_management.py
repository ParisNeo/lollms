# backend/routers/admin/user_management.py
import json
import shutil
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional, Any, Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session, joinedload, aliased, Query as SQLAlchemyQuery
from sqlalchemy import func, case, literal_column, exists, select
from lollms_client import LollmsDataManager
from pydantic import EmailStr

from backend.db import get_db
from backend.db.models.user import User as DBUser, Friendship as DBFriendship
from backend.db.models.connections import WebSocketConnection
from backend.db.models.api_key import OpenAIAPIKey
from backend.db.models.db_task import DBTask
from backend.db.models.email_marketing import EmailProposal, EmailStatus
from backend.db.base import FriendshipStatus
from backend.models.user import (
    UserCreateAdmin, UserPasswordResetAdmin,
    AdminUserUpdate, BatchUsersSettingsUpdate, EmailUsersRequest,
    EnhanceEmailRequest, EnhancedEmailResponse, UserPublic, UserAuthDetails
)
from backend.models.admin import (
    UserForAdminPanel, UserStats, UserActivityStat, AdminDashboardStats,
    TokenQuotaUpdate, TokenQuotaStatus, TokenQuotaUsage,
    DiskQuotaUpdate, DiskQuotaBatchUpdate, DiskQuotaStatus,
)
from backend.session import get_current_admin_user, get_user_data_root, user_sessions, get_user_lollms_client
from backend.security import get_password_hash as hash_password, create_reset_token, send_generic_email
from backend.settings import settings
from backend.config import INITIAL_ADMIN_USER_CONFIG
from backend.task_manager import task_manager, Task, TaskInfo
from ascii_colors import trace_exception

from sqlalchemy import func, desc, or_, and_

from collections import defaultdict

user_management_router = APIRouter()

def safe_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _to_task_info(db_task) -> "TaskInfo":
    from backend.models.task import TaskInfo
    return TaskInfo(
        id=db_task.id, name=db_task.name, description=db_task.description,
        status=db_task.status, progress=db_task.progress,
        logs=[log for log in (db_task.logs or [])], result=db_task.result, error=db_task.error,
        created_at=db_task.created_at, started_at=db_task.started_at, updated_at=db_task.updated_at, completed_at=db_task.completed_at,
        file_name=db_task.file_name, total_files=db_task.total_files,
        owner_username=db_task.owner.username if db_task.owner else "System"
    )

# ──────────────────────────────────────────────────────────────────────────────
# Welcome email — sent on the inactive→active transition of an account.
# ────
# Design notes:
#   • Non-blocking: dispatched through task_manager because SMTP can be slow.
#   • Opt-out respected: skipped when receive_notification_emails is False —
#     this is a policy message, not a security-critical notice.
#   • Only fires on transition: Reactivating an already-active account must NOT
#     re-send, otherwise a repeated click spams the user.
#   • Content uses the global welcome config so the email matches the landing
#     page (same logo/slogan the admin already set up). Never embeds secrets.
# ──────────────────────────────────────────────────────────────────────────────
_WELCOME_EMAIL_STYLES = (
    "font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, "
    "Helvetica, Arial, sans-serif; line-height: 1.55; color: #111827;"
)

def _render_welcome_email_html(username: str, server_url: str) -> str:
    """Render the welcome HTML body. All values are admin-controlled globals +
    the already-public username, never user-private data."""
    try:
        welcome_text = settings.get("welcome_text") or "lollms"
    except Exception:
        welcome_text = "lollms"
    try:
        welcome_slogan = settings.get("welcome_slogan") or "One tool to rule them all"
    except Exception:
        welcome_slogan = "One tool to rule them all"

    # Minimal, self-contained HTML. Inline styles only (Gmail/Outlook safe).
    return f"""
<div style="{_WELCOME_EMAIL_STYLES}">
  <h2 style="margin:0 0 8px 0;">Welcome to {welcome_text}, {username}!</h2>
  <p style="margin:0 0 12px 0; color:#4b5563;">{welcome_slogan}</p>

  <p>Your account is now active. Here is what LoLLMS gives you:</p>

  <ul style="padding-left:20px; margin:12px 0;">
    <li><strong>Sovereign AI chat</strong> — hold conversations with LLMs, switch models at will,
        and keep full ownership of every message. Nothing leaves your server unless you choose so.</li>
    <li><strong>Multimodal studios</strong> — image generation and editing, video, music,
        voice synthesis and transcription, all wired to your own bindings.</li>
    <li><strong>Artefacts &amp; workspaces</strong> — versioned documents, code, notes, and
        data stores that the AI can read and build on inside each discussion.</li>
    <li><strong>Personalities, skills &amp; MCPs</strong> — reusable assistants, tools, and
        behaviours you can share with people you trust.</li>
    <li><strong>Recipes, prompts &amp; memory</strong> — save what works, and let the AI
        remember what matters to you.</li>
  </ul>

  <p>Open the app here:</p>
  <p style="margin:16px 0;">
    <a href="{server_url}"
       style="display:inline-block; padding:10px 18px; background:#6366f1; color:#ffffff;
              text-decoration:none; border-radius:8px; font-weight:600;">
      Go to {welcome_text}
    </a>
  </p>

  <hr style="border:none; border-top:1px solid #e5e7eb; margin:20px 0;" />

  <p style="font-size:12px; color:#6b7280; margin:0;">
    You are receiving this message because your account on {server_url} was activated.
    If this was unexpected, please contact the administrator of this server.
  </p>
  <p style="font-size:12px; color:#6b7280; margin:12px 0 0 0;">
    — The {welcome_text} team
  </p>
</div>
""".strip()


def _welcome_email_task(task: Task, to_email: str, username: str, server_url: str):
    """Background worker: render and send one welcome email. Failures are logged
    to the task but never bubbled — the activation itself already succeeded."""
    try:
        html = _render_welcome_email_html(username, server_url)
        subject = f"Welcome to {settings.get('welcome_text') or 'LoLLMS'}!"
        send_generic_email(
            to_email=to_email,
            subject=subject,
            body=html,
            background_color="#ffffff",
            send_as_text=False,
        )
        task.log(f"Welcome email sent to {username} <{to_email}>.")
    except Exception as exc:
        # Do not raise — this would fail the task and confuse the admin into
        # thinking activation failed. The account is already active.
        task.log(f"Welcome email failed for {username} <{to_email}>: {exc}", level="ERROR")


def _maybe_send_welcome_email(db: Session, user: DBUser, server_url: str) -> bool:
    """Dispatch the welcome email if (a) SMTP is configured, (b) the user has
    an email, (c) they have not opted out of notifications. Returns True iff
    a task was queued. Never raises — a failure to notify must not fail the
    activation."""
    try:
        # (a) Is SMTP configured? Same gate used everywhere else in this file.
        if settings.get("password_recovery_mode") not in ["automatic", "gmail", "system_mail", "outlook"]:
            return False
        # (b) Has a valid recipient address?
        if not user or not user.email:
            return False
        # (c) Has the user opted out of notification emails?
        if getattr(user, "receive_notification_emails", True) is False:
            return False

        task_manager.submit_task(
            name=f"Welcome email → {user.username}",
            target=_welcome_email_task,
            args=(user.email, user.username, server_url),
            owner_username="system",
        )
        return True
    except Exception:
        # Never surface this to the caller — see docstring.
        return False


def _resolve_server_base_url(request: Optional[Request]) -> str:
    """Return the base URL to feature in the welcome email. Falls back to a
    relative '/' when the request is unavailable (bulk path may be called from
    a background scheduler in the future)."""
    if request is not None:
        try:
            return str(request.base_url).rstrip("/")
        except Exception:
            pass
    return "/"


def _email_users_task(task: Task, user_ids: List[int], subject: str, body: str, background_color: str, send_as_text: bool, proposal_id: Optional[int] = None, respect_opt_out: bool = False):
    db_session_local = next(get_db())
    try:
        users = db_session_local.query(DBUser).filter(DBUser.id.in_(user_ids)).all()
        sent_count = 0
        skipped = []
        failed = []
        actual_recipients = []
        for i, user in enumerate(users):
            if task.cancellation_event.is_set():
                task.log("Cancellation requested.", level="WARNING")
                break
            if not user.email:
                reason = "no email address"
            elif respect_opt_out and not user.receive_notification_emails:
                reason = "opted out of notification emails"
            else:
                reason = None

            if reason:
                skipped.append({"user_id": user.id, "username": user.username, "reason": reason})
                task.log(f"Skipped {user.username}: {reason}", level="WARNING")
            else:
                try:
                    send_generic_email(user.email, subject, body, background_color, send_as_text)
                    sent_count += 1
                    actual_recipients.append(user.id)
                    task.log(f"Email sent to {user.username}.")
                except Exception as e:
                    failed.append({"user_id": user.id, "username": user.username, "email": user.email, "error": str(e)})
                    task.log(f"Failed to send to {user.username}: {e}", level="ERROR")
            task.set_progress(5 + int(90 * (i + 1) / max(len(users), 1)))

        # Update archived campaign record in DB
        if proposal_id:
            proposal = db_session_local.query(EmailProposal).filter(EmailProposal.id == proposal_id).first()
            if proposal:
                proposal.status = EmailStatus.SENT
                proposal.sent_at = datetime.now(timezone.utc)
                proposal.recipients = actual_recipients
                db_session_local.commit()

        task.set_progress(100)
        summary = f"Emails sent to {sent_count} of {len(users)} selected users."
        if skipped:
            summary += f" Skipped {len(skipped)}."
        if failed:
            summary += f" Failed {len(failed)}."
        return {
            "message": summary,
            "proposal_id": proposal_id,
            "sent_count": sent_count,
            "total_selected": len(users),
            "skipped": skipped,
            "failed": failed,
        }
    finally:
        db_session_local.close()

@user_management_router.get("/stats", response_model=AdminDashboardStats)
async def get_dashboard_stats(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    total_users = db.query(DBUser).count()
    active_24h = db.query(DBUser).filter(DBUser.last_activity_at > now - timedelta(hours=24)).count()
    new_7d = db.query(DBUser).filter(DBUser.created_at > now - timedelta(days=7)).count()

    pending_approval = db.query(DBUser).filter(
        or_(
            DBUser.status == "pending_admin_validation",
            and_(DBUser.is_active == False, DBUser.status == "pending")
        )
    ).count()

    pending_resets = db.query(DBUser).filter(DBUser.password_reset_token.isnot(None), DBUser.reset_token_expiry > now).count()
    return AdminDashboardStats(total_users=total_users, active_users_24h=active_24h, new_users_7d=new_7d, pending_approval=pending_approval, pending_password_resets=pending_resets)

@user_management_router.get("/users", response_model=List[UserForAdminPanel])
async def admin_get_all_users(
    filter_online: Optional[bool] = Query(None),
    filter_has_keys: Optional[bool] = Query(None),
    status_filter: Optional[str] = Query(None, description="Filter by user status"),
    sort_by: Literal[
        'username', 'email', 'last_activity_at', 'created_at',
        'task_count', 'api_key_count', 'connection_count', 'status',
        'total_tokens', 'generation_count',
    ] = Query('username'),
    sort_order: Literal['asc', 'desc'] = Query('asc'),
    db: Session = Depends(get_db)
):
    from backend.db.models.generation_metric import (
        GenerationMetric, KWH_PER_TOKEN, CO2_G_PER_KWH,
    )

    online_users_subquery = select(WebSocketConnection.user_id).distinct()

    # Token usage is pre-aggregated in its own subquery so joining GenerationMetric
    # does not multiply the outer task / api-key / connection row counts.
    token_agg = db.query(
        GenerationMetric.user_id.label('user_id'),
        func.coalesce(func.sum(GenerationMetric.total_tokens), 0).label('total_tokens'),
        func.coalesce(func.sum(GenerationMetric.prompt_tokens), 0).label('prompt_tokens'),
        func.coalesce(func.sum(GenerationMetric.completion_tokens), 0).label('completion_tokens'),
        func.count(GenerationMetric.id).label('generation_count'),
        func.coalesce(
            func.sum(case((GenerationMetric.source == 'chat', GenerationMetric.total_tokens), else_=0)),
            0,
        ).label('webui_tokens'),
        func.coalesce(
            func.sum(case((GenerationMetric.source != 'chat', GenerationMetric.total_tokens), else_=0)),
            0,
        ).label('api_tokens'),
    ).filter(GenerationMetric.user_id.isnot(None)).group_by(GenerationMetric.user_id).subquery()

    query = db.query(
        DBUser,
        case((DBUser.id.in_(online_users_subquery), True), else_=False).label('is_online'),
        func.count(func.distinct(DBTask.id)).label('task_count'),
        func.count(func.distinct(OpenAIAPIKey.id)).label('api_key_count'),
        func.count(func.distinct(WebSocketConnection.id)).label('connection_count'),
        func.coalesce(token_agg.c.total_tokens, 0).label('total_tokens'),
        func.coalesce(token_agg.c.prompt_tokens, 0).label('prompt_tokens'),
        func.coalesce(token_agg.c.completion_tokens, 0).label('completion_tokens'),
        func.coalesce(token_agg.c.generation_count, 0).label('generation_count'),
        func.coalesce(token_agg.c.webui_tokens, 0).label('webui_tokens'),
        func.coalesce(token_agg.c.api_tokens, 0).label('api_tokens'),
    ).outerjoin(DBTask, DBUser.id == DBTask.owner_user_id) \
     .outerjoin(OpenAIAPIKey, DBUser.id == OpenAIAPIKey.user_id) \
     .outerjoin(WebSocketConnection, DBUser.id == WebSocketConnection.user_id) \
     .outerjoin(token_agg, DBUser.id == token_agg.c.user_id) \
     .group_by(DBUser.id)

    if filter_online is not None:
        if filter_online:
            query = query.filter(DBUser.id.in_(online_users_subquery))
        else:
            query = query.filter(DBUser.id.notin_(online_users_subquery))

    if filter_has_keys is not None:
        if filter_has_keys:
            query = query.filter(exists().where(OpenAIAPIKey.user_id == DBUser.id))
        else:
            query = query.filter(~exists().where(OpenAIAPIKey.user_id == DBUser.id))

    if status_filter:
        if status_filter in ["pending_admin_validation", "pending", "pending_approval"]:
            query = query.filter(
                or_(
                    DBUser.status == "pending_admin_validation",
                    DBUser.status == "pending",
                    and_(DBUser.is_active == False, DBUser.status.notin_(["inactivated_by_admin", "blocked_by_lollms"]))
                )
            )
        else:
            query = query.filter(DBUser.status == status_filter)

    # Sorting: total_tokens / generation_count live in the token subquery, so they
    # need their own branch (they are not ORM attributes on DBUser).
    if sort_by == 'total_tokens':
        token_sort = func.coalesce(token_agg.c.total_tokens, 0)
        query = query.order_by(token_sort.desc() if sort_order == 'desc' else token_sort.asc())
    elif sort_by == 'generation_count':
        gen_sort = func.coalesce(token_agg.c.generation_count, 0)
        query = query.order_by(gen_sort.desc() if sort_order == 'desc' else gen_sort.asc())
    else:
        sort_column = getattr(DBUser, sort_by) if hasattr(DBUser, sort_by) else literal_column(sort_by)
        query = query.order_by(sort_column.desc() if sort_order == 'desc' else sort_column.asc())

    results = query.all()

    users_for_panel = []
    for row in results:
        (
            user, is_online, task_count, api_key_count, connection_count,
            total_tokens, prompt_tokens, completion_tokens,
            generation_count, webui_tokens, api_tokens,
        ) = row
        try:
            total_tokens = int(total_tokens or 0)
            energy_kwh = total_tokens * KWH_PER_TOKEN
            co2_g = energy_kwh * CO2_G_PER_KWH

            # Distinguishing "has a verified email" from "has an email" uses the
            # presence of ``email_verification_code``/``email_verification_token``
            # as the not-yet-verified signal — those columns are cleared on
            # successful verification in /auth/verify-email-code.
            has_verification_pending = bool(
                getattr(user, "email_verification_code", None)
                or getattr(user, "email_verification_token", None)
            )
            email_verified = bool(user.email) and not has_verification_pending

            now = datetime.now(timezone.utc)
            reset_expiry = getattr(user, "reset_token_expiry", None)
            if reset_expiry is not None and reset_expiry.tzinfo is None:
                reset_expiry = reset_expiry.replace(tzinfo=timezone.utc)
            has_pending_password_reset = bool(
                getattr(user, "password_reset_token", None)
                and reset_expiry
                and reset_expiry > now
            )

            user_data = {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "icon": user.icon,
                "is_admin": getattr(user, "is_admin", False) or False,
                "is_moderator": getattr(user, "is_moderator", False) or False,
                "is_active": user.is_active,
                "status": user.status,
                "created_at": safe_datetime(user.created_at),
                "last_activity_at": safe_datetime(user.last_activity_at),
                "total_logins": getattr(user, "total_logins", 0) or 0,
                "email_verified": email_verified,
                "has_pending_password_reset": has_pending_password_reset,
                "is_online": is_online,
                "connection_count": connection_count,
                "api_key_count": api_key_count,
                "task_count": task_count,
                "generation_count": int(generation_count or 0),
                "total_tokens": total_tokens,
                "total_prompt_tokens": int(prompt_tokens or 0),
                "total_completion_tokens": int(completion_tokens or 0),
                "total_energy_kwh": round(energy_kwh, 4),
                "total_co2_g": round(co2_g, 2),
                "webui_tokens": int(webui_tokens or 0),
                "api_tokens": int(api_tokens or 0),
            }
            users_for_panel.append(UserForAdminPanel.model_validate(user_data))
        except Exception as e:
            trace_exception(e)
    return users_for_panel

def _project_user_public(user: DBUser) -> UserPublic:
    return UserPublic(
        id=user.id,
        username=user.username,
        email=user.email,
        icon=user.icon,
        is_active=user.is_active,
        is_admin=getattr(user, "is_admin", False) or False,
        is_moderator=getattr(user, "is_moderator", False) or False,
        status=user.status,
        created_at=user.created_at,
        last_activity_at=user.last_activity_at
    )

@user_management_router.post("/users", response_model=UserPublic, status_code=201)
async def admin_add_new_user(user_data: UserCreateAdmin, db: Session = Depends(get_db)):
    if db.query(DBUser).filter(DBUser.username == user_data.username).first():
        raise HTTPException(status_code=400, detail="Username already registered.")
    if user_data.email and db.query(DBUser).filter(DBUser.email == user_data.email).first():
        raise HTTPException(status_code=400, detail="Email already in use.")

    user_dict = user_data.model_dump(exclude={'username', 'password'})
    # Fields the create-user form actually submitted — used so operator-defined
    # defaults only fill what the admin did NOT explicitly choose (schema
    # defaults on UserCreateAdmin must not mask the new-user defaults).
    explicit_fields = set(user_data.model_fields_set) - {'username', 'password'}

    defaults_map = {
        'lollms_model_name': 'default_lollms_model_name',
        'safe_store_vectorizer': 'default_safe_store_vectorizer',
        'llm_temperature': 'default_llm_temperature',
        'llm_repeat_last_n': 'default_llm_repeat_last_n',
        'rag_top_k': 'default_rag_top_k',
        'max_rag_len': 'default_max_rag_len',
        'rag_n_hops': 'default_rag_n_hops',
        'rag_min_sim_percent': 'default_rag_min_sim_percent',
        'rag_use_graph': 'default_rag_use_graph',
        'rag_graph_response_type': 'default_rag_graph_response_type',
    }

    # Binding-level settings only apply to fields neither explicitly chosen nor
    # governed by an operator default (the operator default is applied next and
    # must be able to override these).
    for field, setting_key in defaults_map.items():
        if field in explicit_fields:
            continue
        if user_dict.get(field) is None:
            user_dict[field] = settings.get(setting_key)

    # Operator-defined new-user defaults fill every field the create-user form
    # left untouched, overriding schema/binding defaults for those fields.
    from backend.routers.admin.user_defaults import apply_new_user_defaults
    user_dict = apply_new_user_defaults(user_dict, db, explicit_fields=explicit_fields)

    user_dict.pop('google_client_secret_json', None)

    new_user = DBUser(
        username=user_data.username,
        hashed_password=hash_password(user_data.password),
        is_active=True,
        status="active",
        **user_dict
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return _project_user_public(new_user)

@user_management_router.get("/users/{user_id}/stats", response_model=UserStats)
async def get_user_stats(
    user_id: int,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Aggregate per-user usage statistics for the admin stats modal.

    Single source of truth shared by the JSON endpoint and every export format
    (html/pdf/docx/xlsx). All series are 30-day windows built from
    ``GenerationMetric`` plus the user's ``UserStats`` shape.
    """
    from backend.db.models.generation_metric import (
        GenerationMetric, KWH_PER_TOKEN, CO2_G_PER_KWH, calculate_co2_equivalents,
    )

    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    now = datetime.now(timezone.utc)
    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)

    base = db.query(GenerationMetric).filter(GenerationMetric.user_id == user_id)
    rows_30d = base.filter(GenerationMetric.created_at >= cutoff_30d).all()

    total_tokens = total_prompt = total_completion = 0
    tokens_7d = tokens_30d = gens_7d = gens_30d = 0
    webui_tokens = api_tokens = webui_requests = api_requests = 0
    energy_kwh = co2_g = 0.0

    def _norm_dt(dt):
        if dt is None:
            return now
        if isinstance(dt, str):
            try:
                return datetime.fromisoformat(dt)
            except ValueError:
                return now
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    daily_tokens = defaultdict(int)
    daily_webui = defaultdict(int)
    daily_api = defaultdict(int)
    daily_prompt = defaultdict(int)
    daily_completion = defaultdict(int)
    daily_gens = defaultdict(int)
    model_totals = defaultdict(lambda: {"model_name": "", "total_tokens": 0, "count": 0})
    weekday_counts = defaultdict(list)

    for r in rows_30d:
        pt = int(r.prompt_tokens or 0)
        ct = int(r.completion_tokens or 0)
        tt = int(r.total_tokens or (pt + ct))
        energy_kwh += float(r.energy_kwh or 0)
        co2_g += float(r.co2_g or 0)
        dt = _norm_dt(r.created_at)
        day = dt.strftime("%Y-%m-%d")
        daily_tokens[day] += tt
        daily_prompt[day] += pt
        daily_completion[day] += ct
        daily_gens[day] += 1
        weekday_counts[dt.weekday()].append(1)
        if (r.source or "chat") == "chat":
            daily_webui[day] += tt
            webui_tokens += tt
            webui_requests += 1
        else:
            daily_api[day] += tt
            api_tokens += tt
            api_requests += 1
        mname = r.model_name or "unknown"
        m = model_totals[mname]
        m["model_name"] = mname
        m["total_tokens"] += tt
        m["count"] += 1

    # Lifetime totals (independent of the 30-day window).
    lifetime = db.query(
        func.coalesce(func.sum(GenerationMetric.total_tokens), 0),
        func.coalesce(func.sum(GenerationMetric.prompt_tokens), 0),
        func.coalesce(func.sum(GenerationMetric.completion_tokens), 0),
    ).filter(GenerationMetric.user_id == user_id).first()
    if lifetime:
        total_tokens, total_prompt, total_completion = (int(lifetime[0] or 0), int(lifetime[1] or 0), int(lifetime[2] or 0))

    seven = db.query(
        func.coalesce(func.sum(GenerationMetric.total_tokens), 0),
        func.count(GenerationMetric.id),
    ).filter(GenerationMetric.user_id == user_id, GenerationMetric.created_at >= cutoff_7d).first()
    if seven:
        tokens_7d, gens_7d = int(seven[0] or 0), int(seven[1] or 0)
    tokens_30d = sum(daily_tokens.values())
    gens_30d = sum(daily_gens.values())

    # Tasks per day (last 30 days) owned by this user. ``UserStats.tasks_per_day``
    # is a REQUIRED field, so we must always supply it (empty list is valid).
    task_rows = db.query(
        func.date(DBTask.created_at).label("d"),
        func.count(DBTask.id).label("c"),
    ).filter(
        DBTask.owner_user_id == user_id,
        DBTask.created_at >= cutoff_30d,
    ).group_by(func.date(DBTask.created_at)).all()
    tasks_per_day = [
        UserActivityStat(date=datetime.strptime(str(d), "%Y-%m-%d").date(), count=int(c or 0))
        for d, c in task_rows
        if d
    ]

    def _series(source_map):
        return [{"date": d, "count": int(v)} for d, v in sorted(source_map.items())]

    weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    weekday_mean = {weekday_names[i]: round(len(weekday_counts.get(i, [])), 2) for i in range(7) if weekday_counts.get(i)}
    for i in range(7):
        weekday_mean.setdefault(weekday_names[i], 0.0)

    share_base = (webui_tokens + api_tokens) or 1
    webui_ratio = round(webui_tokens / share_base * 100, 1)
    api_ratio = round(api_tokens / share_base * 100, 1)

    top_models = sorted(model_totals.values(), key=lambda x: x["total_tokens"], reverse=True)[:10]

    from backend.models.admin import SourceConsumptionBreakdown
    source_breakdown = SourceConsumptionBreakdown(
        webui_tokens=webui_tokens,
        api_tokens=api_tokens,
        total_tokens=webui_tokens + api_tokens,
        webui_requests=webui_requests,
        api_requests=api_requests,
        total_requests=webui_requests + api_requests,
        webui_ratio=webui_ratio,
        api_ratio=api_ratio,
        webui_energy_kwh=round(webui_tokens * KWH_PER_TOKEN, 4),
        api_energy_kwh=round(api_tokens * KWH_PER_TOKEN, 4),
        webui_co2_g=round(webui_tokens * KWH_PER_TOKEN * CO2_G_PER_KWH, 2),
        api_co2_g=round(api_tokens * KWH_PER_TOKEN * CO2_G_PER_KWH, 2),
    )

    return UserStats(
        user_id=user_id,
        username=user.username,
        tokens_last_7d=tokens_7d,
        tokens_last_30d=tokens_30d,
        generations_last_7d=gens_7d,
        generations_last_30d=gens_30d,
        total_tokens=total_tokens,
        total_prompt_tokens=total_prompt,
        total_completion_tokens=total_completion,
        total_generations_30d=gens_30d,
        total_energy_kwh=round(energy_kwh, 4),
        total_co2_g=round(co2_g, 2),
        co2_equivalents=calculate_co2_equivalents(co2_g),
        tokens_per_day=_series(daily_tokens),
        prompt_tokens_per_day=_series(daily_prompt),
        completion_tokens_per_day=_series(daily_completion),
        webui_tokens_per_day=_series(daily_webui),
        api_tokens_per_day=_series(daily_api),
        messages_per_day=_series(daily_gens),
        tasks_per_day=tasks_per_day,
        weekday_generation_mean=weekday_mean,
        source_breakdown=source_breakdown,
        top_models=top_models,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Rich, animated HTML report — mirrors the admin UserStatsModal UI 1:1.
# ──────────────────────────────────────────────────────────────────────────────
# The report is intentionally a *single source of truth*: the same HTML is used
# for the ``html`` download and (through the shared conversion helpers) for the
# ``pdf`` and ``docx`` exports, so every format matches the on-screen modal.
# Charts are rendered as inline, responsive SVG (no PNG / matplotlib) so they
# keep the exact UI look and can animate on load.
# ──────────────────────────────────────────────────────────────────────────────

def _ustats_number(n: Any) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


def _ustats_compact(n: Any) -> str:
    try:
        v = float(n or 0)
    except (TypeError, ValueError):
        v = 0.0
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.1f}B"
    if a >= 1e6:
        return f"{v / 1e6:.1f}M"
    if a >= 1e3:
        return f"{v / 1e3:.1f}K"
    return f"{v:.0f}"


def _ustats_daily_map(series: List[Dict[str, Any]]) -> Dict[str, int]:
    """Normalise a ``[{date, count}]`` series into an ordered ``{iso_day: n}``."""
    out: Dict[str, int] = {}
    for entry in (series or []):
        if not isinstance(entry, dict):
            continue
        day = entry.get("date")
        if day is None:
            continue
        key = str(day)[:10]
        try:
            out[key] = int(entry.get("count") or 0)
        except (TypeError, ValueError):
            out[key] = 0
    return out


def _ustats_trailing_days(*maps: Dict[str, int], window: int = 30) -> List[str]:
    """Union of the series' days, sorted. Falls back to a trailing window."""
    keys: set = set()
    for m in maps:
        keys.update(m.keys())
    if not keys:
        today = datetime.utcnow().date()
        return [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(window - 1, -1, -1)]
    return sorted(keys)


def _ustats_svg_area(days: List[str], series: List[Dict[str, Any]],
                     gradient_id: str, height: int = 120) -> str:
    """Render a stacked/overlaid SVG area+line chart from multiple series.

    Each series is ``{"label", "color", "values": [ints aligned to ``days``]}``.
    Uses a fixed viewBox with ``preserveAspectRatio="none"`` so it stretches to
    any container width. Bars/points are animated via CSS (see the <style>).
    """
    n = len(days)
    W, H = 640, height
    pad_x, pad_top, pad_bottom = 6, 10, 22
    inner_w = W - pad_x * 2
    inner_h = H - pad_top - pad_bottom
    all_vals = [v for s in series for v in (s.get("values") or [])] or [0]
    max_v = max(all_vals) or 1
    zero_y = H - pad_bottom

    def x_at(i: int) -> float:
        if n <= 1:
            return pad_x + inner_w / 2
        return pad_x + (i / (n - 1)) * inner_w

    def y_at(v: float) -> float:
        return pad_top + (1 - (v / max_v)) * inner_h

    # Gradient defs (one per series colour).
    defs = "".join(
        f'<linearGradient id="{gradient_id}-{idx}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{s["color"]}" stop-opacity="0.30"/>'
        f'<stop offset="100%" stop-color="{s["color"]}" stop-opacity="0.02"/>'
        f'</linearGradient>'
        for idx, s in enumerate(series)
    )

    base_line = f'<line x1="{pad_x}" y1="{zero_y}" x2="{W - pad_x}" y2="{zero_y}" class="u-baseline"/>'

    paths = []
    for idx, s in enumerate(series):
        vals = s.get("values") or [0] * n
        line_pts = " ".join(
            f'{"M" if i == 0 else "L"} {x_at(i):.2f} {y_at(vals[i]):.2f}'
            for i in range(n)
        )
        area_pts = f"M {x_at(0):.2f} {zero_y} " + " ".join(
            f"L {x_at(i):.2f} {y_at(vals[i]):.2f}" for i in range(n)
        ) + f" L {x_at(n - 1):.2f} {zero_y} Z"
        paths.append(
            f'<path d="{area_pts}" fill="url(#{gradient_id}-{idx})" class="u-area"/>'
            f'<path d="{line_pts}" fill="none" stroke="{s["color"]}" stroke-width="2" '
            f'stroke-linejoin="round" stroke-linecap="round" class="u-line"/>'
        )

    # Sparse x-axis labels.
    step = max(1, n // 7)
    labels = []
    for i in range(0, n, step):
        labels.append(
            f'<text x="{x_at(i):.2f}" y="{H - 6}" class="u-axis-label" '
            f'text-anchor="middle">{days[i][5:]}</text>'
        )

    legend = "".join(
        f'<span class="u-legend-item"><span class="u-legend-dot" '
        f'style="background:{s["color"]}"></span>{s["label"]}</span>'
        for s in series
    )

    return (
        f'<div class="u-chart-wrap">'
        f'<div class="u-legend">{legend}</div>'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" class="u-svg">'
        f'<defs>{defs}</defs>{base_line}{"".join(paths)}{"".join(labels)}'
        f'</svg>'
        f'</div>'
    )


def _ustats_svg_bars(labels: List[str], values: List[float], color: str,
                     height: int = 160) -> str:
    """Vertical bar chart as inline SVG (used for the weekday profile)."""
    n = max(len(labels), 1)
    W, H = 640, height
    pad_x, pad_top, pad_bottom = 12, 12, 26
    inner_w = W - pad_x * 2
    inner_h = H - pad_top - pad_bottom
    max_v = max([v for v in values] or [0]) or 1
    zero_y = H - pad_bottom
    bar_slot = inner_w / n
    bar_w = max(6, bar_slot * 0.55)
    bars = []
    for i, (label, v) in enumerate(zip(labels, values)):
        cx = pad_x + bar_slot * (i + 0.5)
        h = inner_h * (float(v) / max_v) if max_v else 0
        y = zero_y - h
        bars.append(
            f'<rect x="{cx - bar_w / 2:.2f}" y="{y:.2f}" width="{bar_w:.2f}" '
            f'height="{h:.2f}" rx="4" fill="{color}" class="u-bar" '
            f'style="transform-origin:{cx:.2f}px {zero_y:.2f}px"/>'
            f'<text x="{cx:.2f}" y="{H - 8}" class="u-axis-label" '
            f'text-anchor="middle">{label}</text>'
        )
    return (
        f'<div class="u-chart-wrap">'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" class="u-svg">'
        f'<line x1="{pad_x}" y1="{zero_y}" x2="{W - pad_x}" y2="{zero_y}" class="u-baseline"/>'
        f'{"".join(bars)}</svg></div>'
    )


def _render_user_stats_report_html(
    data: Dict[str, Any],
    user: Any,
    subtitle: str,
) -> str:
    """Build the full animated HTML report mirroring the admin stats modal."""
    COL_WEBUI = "#6366f1"
    COL_API = "#f59e0b"
    COL_TOTAL = "#10b981"
    COL_INPUT = "#0ea5e9"
    COL_OUTPUT = "#f43f5e"

    sb = data.get("source_breakdown") or {}
    username = getattr(user, "username", "user")
    role = "Admin" if getattr(user, "is_admin", False) else (
        "Moderator" if getattr(user, "is_moderator", False) else "User"
    )
    status = getattr(user, "status", "—") or "—"
    email = getattr(user, "email", None) or "—"
    uid = getattr(user, "id", "—")

    created = getattr(user, "created_at", None)
    last_seen = getattr(user, "last_activity_at", None)
    joined_str = created.strftime("%m/%d/%Y") if isinstance(created, datetime) else "—"
    last_seen_str = last_seen.strftime("%m/%d/%Y %H:%M:%S") if isinstance(last_seen, datetime) else "Never"

    # ── Summary cards (mirror the modal) ────────────────────────────────────
    webui_ratio = sb.get("webui_ratio", 0) or 0
    api_ratio = sb.get("api_ratio", 0) or 0
    cards = [
        {
            "label": "Tokens · 7d",
            "value": _ustats_number(data.get("tokens_last_7d", 0)),
            "sub": f"{_ustats_number(data.get('generations_last_7d', 0))} generations",
            "accent": COL_TOTAL,
        },
        {
            "label": "Tokens · 30d",
            "value": _ustats_number(data.get("tokens_last_30d", 0)),
            "sub": f"{_ustats_number(data.get('generations_last_30d', 0))} generations",
            "accent": COL_WEBUI,
        },
        {
            "label": "Lifetime tokens",
            "value": _ustats_number(data.get("total_tokens", 0)),
            "sub": f"Prompt {_ustats_number(data.get('total_prompt_tokens', 0))} · "
                   f"Completion {_ustats_number(data.get('total_completion_tokens', 0))}",
            "accent": COL_API,
        },
        {
            "label": "WebUI / API split",
            "value": f"{round(webui_ratio)}% / {round(api_ratio)}%",
            "sub": f"{_ustats_number(sb.get('webui_requests', 0))} / "
                   f"{_ustats_number(sb.get('api_requests', 0))} requests",
            "accent": COL_WEBUI,
        },
    ]
    cards_html = "".join(
        f'<div class="u-kpi">'
        f'<div class="u-kpi-head"><span class="u-kpi-dot" style="background:{c["accent"]}"></span>'
        f'<span class="u-kpi-label">{c["label"]}</span></div>'
        f'<div class="u-kpi-value">{c["value"]}</div>'
        f'<div class="u-kpi-sub">{c["sub"]}</div>'
        f'</div>'
        for c in cards
    )

    # ── Charts ───────────────────────────────────────────────────────────────
    webui_map = _ustats_daily_map(data.get("webui_tokens_per_day"))
    api_map = _ustats_daily_map(data.get("api_tokens_per_day"))
    prompt_map = _ustats_daily_map(data.get("prompt_tokens_per_day"))
    completion_map = _ustats_daily_map(data.get("completion_tokens_per_day"))
    gens_map = _ustats_daily_map(data.get("messages_per_day"))

    days_io = _ustats_trailing_days(prompt_map, completion_map)
    input_output_chart = ""
    if prompt_map or completion_map:
        input_output_chart = f'''
        <section class="u-card u-anim">
          <div class="u-card-head">
            <h3>Input vs Output tokens <span class="u-muted">(30d)</span></h3>
            <span class="u-muted u-mono">Prompt {_ustats_number(data.get('total_prompt_tokens', 0))} ·
              Completion {_ustats_number(data.get('total_completion_tokens', 0))}</span>
          </div>
          {_ustats_svg_area(days_io, [
              {"label": "Input (prompt)", "color": COL_INPUT, "values": [prompt_map.get(d, 0) for d in days_io]},
              {"label": "Output (completion)", "color": COL_OUTPUT, "values": [completion_map.get(d, 0) for d in days_io]},
          ], gradient_id="gradIO")}
        </section>'''

    days_tok = _ustats_trailing_days(webui_map, api_map)
    tokens_chart = _ustats_svg_area(days_tok, [
        {"label": "WebUI tokens", "color": COL_WEBUI, "values": [webui_map.get(d, 0) for d in days_tok]},
        {"label": "API tokens", "color": COL_API, "values": [api_map.get(d, 0) for d in days_tok]},
    ], gradient_id="gradTok")

    days_gens = _ustats_trailing_days(gens_map)
    gens_chart = _ustats_svg_area(days_gens, [
        {"label": "Generations", "color": COL_TOTAL, "values": [gens_map.get(d, 0) for d in days_gens]},
    ], gradient_id="gradGens")

    weekday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    weekday_mean = data.get("weekday_generation_mean") or {}
    weekday_vals = [float(weekday_mean.get(d) or 0) for d in weekday_order]
    weekday_chart = _ustats_svg_bars(
        [d[:3] for d in weekday_order], weekday_vals, COL_WEBUI
    ) if any(weekday_vals) else '<div class="u-empty">No weekday activity recorded.</div>'

    # ── Top models ──────────────────────────────────────────────────────────
    top_models = data.get("top_models") or []
    top_models_html = ""
    if top_models:
        rows = "".join(
            f'<div class="u-row"><span class="u-mono u-trunc">{m.get("model_name") or "unknown"}</span>'
            f'<span class="u-mono u-muted">{_ustats_number(m.get("total_tokens", 0))} tokens '
            f'<span class="u-dim">· {_ustats_number(m.get("count", 0))} gens</span></span></div>'
            for m in top_models
        )
        top_models_html = f'''
        <section class="u-card u-anim">
          <div class="u-card-head"><h3>Top models</h3></div>
          <div class="u-list">{rows}</div>
        </section>'''

    # ── Carbon footprint ─────────────────────────────────────────────────────
    co2_eq = data.get("co2_equivalents") or {}
    co2_cells = (
        f'<div class="u-co2-cell"><div class="u-co2-label">Energy</div>'
        f'<div class="u-co2-value">{data.get("total_energy_kwh", 0)} kWh</div></div>'
        f'<div class="u-co2-cell"><div class="u-co2-label">CO₂</div>'
        f'<div class="u-co2-value">{data.get("total_co2_g", 0)} g</div></div>'
    ) + "".join(
        f'<div class="u-co2-cell"><div class="u-co2-label">{str(k).replace("_", " ")}</div>'
        f'<div class="u-co2-value">{v}</div></div>'
        for k, v in co2_eq.items()
    )

    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>User Statistics — {username}</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --border: #e5e7eb;
    --text: #1f2937; --dim: #6b7280; --accent: #6366f1;
    --radius: 16px;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    margin: 0; padding: 32px; background: var(--bg); color: var(--text);
    line-height: 1.5;
  }}
  .u-shell {{ max-width: 1080px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }}
  h1 {{ font-size: 1.5rem; font-weight: 800; margin: 0; }}
  .u-sub {{ color: var(--dim); font-size: .8rem; margin-top: 2px; }}
  .u-muted {{ color: var(--dim); font-weight: 500; }}
  .u-dim {{ opacity: .6; }}
  .u-mono {{ font-family: ui-monospace, "SF Mono", Consolas, monospace; }}

  /* Identity block */
  .u-identity {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 18px;
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 16px 20px;
  }}
  .u-avatar {{
    width: 42px; height: 42px; border-radius: 50%; background: var(--accent); color: #fff;
    display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 1rem;
    flex-shrink: 0;
  }}
  .u-identity-name {{ font-weight: 800; font-size: .95rem; }}
  .u-identity-id {{ font-size: .7rem; color: var(--dim); font-family: ui-monospace, monospace; }}
  .u-identity-meta {{ display: flex; flex-wrap: wrap; gap: 18px; font-size: .72rem; }}
  .u-identity-meta span.k {{ text-transform: uppercase; font-size: .62rem; font-weight: 800; letter-spacing: .06em; color: var(--dim); }}
  .u-identity-meta b {{ margin-left: 4px; }}

  /* KPI cards */
  .u-kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; }}
  .u-kpi {{
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 16px 18px;
  }}
  .u-kpi-head {{ display: flex; align-items: center; gap: 7px; }}
  .u-kpi-dot {{ width: 8px; height: 8px; border-radius: 50%; }}
  .u-kpi-label {{ text-transform: uppercase; font-size: .62rem; font-weight: 800; letter-spacing: .06em; color: var(--dim); }}
  .u-kpi-value {{ font-size: 1.55rem; font-weight: 800; font-family: ui-monospace, monospace; margin-top: 4px; }}
  .u-kpi-sub {{ font-size: .68rem; color: var(--dim); font-family: ui-monospace, monospace; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  /* Cards / charts */
  .u-card {{ background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px 18px; }}
  .u-card-head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; gap: 12px; }}
  .u-card-head h3 {{ margin: 0; font-size: .9rem; font-weight: 800; }}
  .u-chart-wrap {{ width: 100%; }}
  .u-legend {{ display: flex; gap: 16px; margin-bottom: 6px; }}
  .u-legend-item {{ display: inline-flex; align-items: center; gap: 6px; font-size: .72rem; font-weight: 600; color: var(--text); }}
  .u-legend-dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
  .u-svg {{ display: block; width: 100%; height: 120px; }}
  .u-baseline {{ stroke: var(--border); stroke-width: 1; vector-effect: non-scaling-stroke; }}
  .u-axis-label {{ font-size: 9px; fill: var(--dim); font-family: ui-monospace, monospace; }}
  .u-row {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 4px 0; font-size: .78rem; border-bottom: 1px solid #f3f4f6; }}
  .u-row:last-child {{ border-bottom: none; }}
  .u-trunc {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .u-list {{ display: flex; flex-direction: column; }}
  .u-empty {{ padding: 24px; text-align: center; color: var(--dim); font-size: .8rem; }}

  /* Carbon */
  .u-co2-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 12px; }}
  .u-co2-label {{ text-transform: uppercase; font-size: .6rem; font-weight: 800; letter-spacing: .06em; color: var(--dim); }}
  .u-co2-value {{ font-family: ui-monospace, monospace; font-weight: 700; margin-top: 2px; }}

  /* ── Animations ─────────────────────────────────────────────────────── */
  @keyframes u-fade-up {{ from {{ opacity: 0; transform: translateY(14px); }} to {{ opacity: 1; transform: translateY(0); }} }}
  @keyframes u-draw {{ from {{ stroke-dashoffset: var(--len); }} to {{ stroke-dashoffset: 0; }} }}
  @keyframes u-grow-bar {{ from {{ transform: scaleY(0); }} to {{ transform: scaleY(1); }} }}
  @keyframes u-fill-in {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
  @keyframes u-pulse {{ 0%,100% {{ box-shadow: 0 0 0 0 rgba(99,102,241,.4); }} 50% {{ box-shadow: 0 0 0 6px rgba(99,102,241,0); }} }}

  .u-anim {{ animation: u-fade-up .5s ease both; }}
  .u-kpi {{ animation: u-fade-up .5s ease both; }}
  .u-kpi:nth-child(1) {{ animation-delay: .05s; }}
  .u-kpi:nth-child(2) {{ animation-delay: .12s; }}
  .u-kpi:nth-child(3) {{ animation-delay: .19s; }}
  .u-kpi:nth-child(4) {{ animation-delay: .26s; }}
  .u-area {{ opacity: 0; animation: u-fill-in .8s ease .3s forwards; }}
  .u-line {{
    stroke-dasharray: 2000; stroke-dashoffset: 2000;
    animation: u-draw 1.2s ease .2s forwards;
  }}
  .u-bar {{ transform: scaleY(0); animation: u-grow-bar .6s cubic-bezier(.22,1,.36,1) both; transform-box: fill-box; }}
  .u-bar:nth-child(1) {{ animation-delay: .05s; }}
  .u-bar:nth-child(2) {{ animation-delay: .1s; }}
  .u-bar:nth-child(3) {{ animation-delay: .15s; }}
  .u-bar:nth-child(4) {{ animation-delay: .2s; }}
  .u-bar:nth-child(5) {{ animation-delay: .25s; }}
  .u-bar:nth-child(6) {{ animation-delay: .3s; }}
  .u-bar:nth-child(7) {{ animation-delay: .35s; }}
  .u-avatar {{ animation: u-pulse 2.4s ease-in-out infinite; }}

  @media (prefers-reduced-motion: reduce) {{
    * {{ animation: none !important; }}
  }}
  @media print {{
    body {{ padding: 12px; background: #fff; }}
    .u-card, .u-kpi, .u-identity {{ break-inside: avoid; }}
    * {{ animation: none !important; }}
    .u-area {{ opacity: 1; }}
    .u-line {{ stroke-dashoffset: 0; }}
    .u-bar {{ transform: scaleY(1); }}
  }}
</style></head>
<body>
<div class="u-shell">
  <header>
    <h1>User Statistics — {username}</h1>
    <div class="u-sub">{subtitle}</div>
  </header>

  <div class="u-identity">
    <div class="u-avatar">{(username or "?")[:1].upper()}</div>
    <div>
      <div class="u-identity-name">{username}</div>
      <div class="u-identity-id">ID {uid} · {email}</div>
    </div>
    <div class="u-identity-meta">
      <span><span class="k">Role</span><b>{role}</b></span>
      <span><span class="k">Status</span><b>{status}</b></span>
      <span><span class="k">Joined</span><b>{joined_str}</b></span>
      <span><span class="k">Last seen</span><b>{last_seen_str}</b></span>
    </div>
  </div>

  <div class="u-kpi-grid">{cards_html}</div>

  {input_output_chart}

  <section class="u-card u-anim">
    <div class="u-card-head">
      <h3>Tokens per day <span class="u-muted">(WebUI vs API · 30d)</span></h3>
      <span class="u-muted u-mono">Total 30d: {_ustats_number(data.get("tokens_last_30d", 0))}</span>
    </div>
    {tokens_chart}
  </section>

  <div class="u-two-col">
    <section class="u-card u-anim">
      <div class="u-card-head">
        <h3>Generations per day</h3>
        <span class="u-muted u-mono">Total 30d: {_ustats_number(data.get("total_generations_30d", 0))}</span>
      </div>
      {gens_chart}
    </section>
    <section class="u-card u-anim">
      <div class="u-card-head"><h3>Weekday profile</h3><span class="u-muted u-mono">Avg gens / weekday</span></div>
      {weekday_chart}
    </section>
  </div>

  {top_models_html}

  <section class="u-card u-anim">
    <div class="u-card-head"><h3>Carbon footprint (lifetime)</h3></div>
    <div class="u-co2-grid">{co2_cells}</div>
  </section>
</div>
</body></html>'''.strip()


@user_management_router.get("/users/{user_id}/stats/export")
async def export_user_stats(

    user_id: int,
    format: str = Query("xlsx", pattern="^(xlsx|html|docx|pdf)$"),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Export a single user's statistics in html/pdf/docx/xlsx.

    Strictly scoped to ``user_id`` so the exported document can never leak
    another user's data. Reuses ``get_user_stats`` as the single source of
    truth so every format matches the on-screen modal exactly.
    """
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    report = await get_user_stats(user_id=user_id, db=db, current_admin=current_admin)
    data = report.model_dump() if hasattr(report, "model_dump") else dict(report)

    import io as _io
    from datetime import datetime as _dt
    from fastapi import Response as _Resp

    stamp = _dt.now().strftime("%Y-%m-%d %H:%M")
    filename_base = f"user_stats_{user.username}_{_dt.now().strftime('%Y%m%d_%H%M%S')}"
    title = f"User Statistics — {user.username}"
    subtitle = (
        f"Account: {user.username} (id {user.id}) · Role: "
        f"{'Admin' if getattr(user, 'is_admin', False) else ('Moderator' if getattr(user, 'is_moderator', False) else 'User')}"
        f" · Status: {user.status} · Generated: {stamp}"
    )


    sb = data.get("source_breakdown") or {}
    tokens_per_day = data.get("tokens_per_day") or []
    webui_per_day = data.get("webui_tokens_per_day") or []
    api_per_day = data.get("api_tokens_per_day") or []
    generations_per_day = data.get("messages_per_day") or []
    top_models = data.get("top_models") or []

    # The report is a 1:1 mirror of the admin stats modal (same identity block,
    # KPI cards, and inline-SVG charts with load animations) — rendered ONCE as
    # HTML and reused verbatim for html / pdf / docx so every format matches the
    # on-screen UI. No matplotlib / PNG regeneration happens here on purpose.
    report_html = _render_user_stats_report_html(data, user, subtitle)

    if format == "html":
        return _Resp(
            content=report_html.encode("utf-8"),
            media_type="text/html",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.html"'},
        )

    # DOCX / PDF reuse the shared, Windows-safe conversion helpers in
    # ``backend.routers.files`` (the same ones powering the consumption-analytics
    # export). This avoids importing WeasyPrint directly, which raises an
    # ``OSError`` at import time on hosts missing GTK/Pango (libgobject) — that
    # turned every PDF request into a 500. The helpers transparently fall back
    # to a pure-Python engine, so PDF/DOCX work on any platform. Because the
    # charts are inline SVG, the helpers render them natively (HTML -> DOM)
    # instead of needing pre-baked PNGs.
    try:
        from backend.routers.files import html_to_docx_bytes, html_to_pdf_bytes
    except Exception:
        html_to_docx_bytes = html_to_pdf_bytes = None

    if format == "docx":
        # DOCX needs a NATIVE python-docx build: the shared HTML->DOCX walker
        # only understands headings/paragraphs/lists/tables and silently drops
        # inline SVG + CSS, so the animated HTML report would export almost
        # empty. We therefore build real Word tables from the same data the
        # HTML/PDF reports use (no charts, which DOCX cannot render as SVG).
        try:
            from docx import Document
        except Exception:
            Document = None

        if Document is not None:
            try:
                doc = Document()
                doc.add_heading(title, level=1)
                doc.add_paragraph(subtitle)

                doc.add_heading("Summary", level=2)
                summary = doc.add_table(rows=0, cols=2)
                try:
                    summary.style = "Light Grid Accent 1"
                except Exception:
                    pass
                for label, value in (
                    ("Total tokens", f"{int(data.get('total_tokens', 0)):,}"),
                    ("Prompt tokens", f"{int(data.get('total_prompt_tokens', 0)):,}"),
                    ("Completion tokens", f"{int(data.get('total_completion_tokens', 0)):,}"),
                    ("Tokens (7d)", f"{int(data.get('tokens_last_7d', 0)):,}"),
                    ("Tokens (30d)", f"{int(data.get('tokens_last_30d', 0)):,}"),
                    ("WebUI tokens", f"{int(sb.get('webui_tokens', 0)):,}"),
                    ("API tokens", f"{int(sb.get('api_tokens', 0)):,}"),
                    ("Energy (kWh)", str(data.get("total_energy_kwh", 0))),
                    ("CO2 (g)", str(data.get("total_co2_g", 0))),
                ):
                    cells = summary.add_row().cells
                    cells[0].text = str(label)
                    cells[1].text = str(value)

                doc.add_heading("Top models", level=2)
                mt = doc.add_table(rows=1, cols=3)
                try:
                    mt.style = "Light Grid Accent 1"
                except Exception:
                    pass
                hdr = mt.rows[0].cells
                hdr[0].text, hdr[1].text, hdr[2].text = "Model", "Tokens", "Calls"
                if top_models:
                    for m in top_models:
                        c = mt.add_row().cells
                        c[0].text = str(m.get("model_name") or "unknown")
                        c[1].text = f"{int(m.get('total_tokens', 0)):,}"
                        c[2].text = f"{int(m.get('count', 0)):,}"
                else:
                    mt.add_row().cells[0].text = "No model usage recorded."

                doc.add_heading("Carbon footprint (lifetime)", level=2)
                co2_eq = data.get("co2_equivalents") or {}
                ct = doc.add_table(rows=1, cols=2)
                try:
                    ct.style = "Light Grid Accent 1"
                except Exception:
                    pass
                chdr = ct.rows[0].cells
                chdr[0].text, chdr[1].text = "Metric", "Value"
                co2_rows = [
                    ("Energy (kWh)", data.get("total_energy_kwh", 0)),
                    ("CO2 (g)", data.get("total_co2_g", 0)),
                ] + [(str(k).replace("_", " "), v) for k, v in co2_eq.items()]
                for label_k, val in co2_rows:
                    c = ct.add_row().cells
                    c[0].text = str(label_k)
                    c[1].text = str(val)

                bio = _io.BytesIO()
                doc.save(bio)
                content = bio.getvalue()
            except Exception as e:
                trace_exception(e)
                raise HTTPException(status_code=500, detail=f"DOCX generation failed: {e}")
        else:
            if html_to_docx_bytes is None:
                raise HTTPException(status_code=501, detail="DOCX export is unavailable (helper import failed).")
            try:
                content = html_to_docx_bytes(report_html)
            except Exception as e:
                trace_exception(e)
                raise HTTPException(status_code=500, detail=f"DOCX generation failed: {e}")
        return _Resp(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.docx"'},
        )

    if format == "pdf":
        if html_to_pdf_bytes is None:
            raise HTTPException(status_code=501, detail="PDF export is unavailable (no PDF engine).")
        try:
            content = html_to_pdf_bytes(report_html)
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"PDF generation failed: {e}")
        return _Resp(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.pdf"'},
        )

    # ---- XLSX: styled tables + native Excel charts -----------------------
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    _HEADER_FILL = PatternFill("solid", fgColor="4F46E5")
    _HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
    _TITLE_FONT = Font(bold=True, size=16, color="1F2937")
    _SUB_FONT = Font(italic=True, size=10, color="6B7280")
    _THIN = Side(style="thin", color="E5E7EB")
    _BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
    _CENTER = Alignment(horizontal="center", vertical="center")

    def _style_header(ws, row, ncols):
        for c in range(1, ncols + 1):
            cell = ws.cell(row=row, column=c)
            cell.fill = _HEADER_FILL
            cell.font = _HEADER_FONT
            cell.alignment = _CENTER
            cell.border = _BORDER

    def _style_body(ws, first_row, last_row, ncols, right_cols=()):
        for r in range(first_row, last_row + 1):
            for c in range(1, ncols + 1):
                cell = ws.cell(row=r, column=c)
                cell.border = _BORDER
                if c in right_cols:
                    cell.alignment = Alignment(horizontal="right")

    # --- Summary sheet (user info block + KPIs) ---
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = title
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = subtitle
    ws["A2"].font = _SUB_FONT
    ws.merge_cells("A1:D1")
    ws.merge_cells("A2:D2")

    ws["A4"] = "User Information"
    ws["A4"].font = Font(bold=True, size=13)
    info_rows = [
        ("Username", user.username),
        ("User ID", user.id),
        ("Role", "Admin" if getattr(user, "is_admin", False) else ("Moderator" if getattr(user, "is_moderator", False) else "User")),
        ("Status", user.status),
        ("Email", user.email or "—"),
    ]
    r = 5
    for label, value in info_rows:
        ws.cell(row=r, column=1, value=label).font = Font(bold=True)
        ws.cell(row=r, column=2, value=value)
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Key Metrics").font = Font(bold=True, size=13)
    r += 1
    ws.cell(row=r, column=1, value="Metric")
    ws.cell(row=r, column=2, value="Value")
    _style_header(ws, r, 2)
    metrics = [
        ("Total tokens", int(data.get("total_tokens", 0))),
        ("Prompt tokens", int(data.get("total_prompt_tokens", 0))),
        ("Completion tokens", int(data.get("total_completion_tokens", 0))),
        ("Tokens last 7d", int(data.get("tokens_last_7d", 0))),
        ("Tokens last 30d", int(data.get("tokens_last_30d", 0))),
        ("Generations last 7d", int(data.get("generations_last_7d", 0))),
        ("Generations last 30d", int(data.get("generations_last_30d", 0))),
        ("WebUI tokens", int(sb.get("webui_tokens", 0))),
        ("API tokens", int(sb.get("api_tokens", 0))),
        ("Energy (kWh)", float(data.get("total_energy_kwh", 0))),
        ("CO2 (g)", float(data.get("total_co2_g", 0))),
    ]
    first_metric_row = r + 1
    for label, value in metrics:
        r += 1
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=value)
    _style_body(ws, first_metric_row, r, 2, right_cols=(2,))
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 24

    # --- WebUI vs API split: small data block + native pie chart ---
    split_label_row = r + 2
    ws.cell(row=split_label_row, column=1, value="WebUI vs API tokens").font = Font(bold=True, size=13)
    ws.cell(row=split_label_row + 1, column=1, value="Channel")
    ws.cell(row=split_label_row + 1, column=2, value="Tokens")
    _style_header(ws, split_label_row + 1, 2)
    ws.cell(row=split_label_row + 2, column=1, value="WebUI")
    ws.cell(row=split_label_row + 2, column=2, value=int(sb.get("webui_tokens", 0)))
    ws.cell(row=split_label_row + 3, column=1, value="API")
    ws.cell(row=split_label_row + 3, column=2, value=int(sb.get("api_tokens", 0)))
    _style_body(ws, split_label_row + 2, split_label_row + 3, 2, right_cols=(2,))
    if (int(sb.get("webui_tokens", 0)) + int(sb.get("api_tokens", 0))) > 0:
        from openpyxl.chart import PieChart, Reference
        pie = PieChart()
        pie.title = "WebUI vs API token share"
        pdata = Reference(ws, min_col=2, min_row=split_label_row + 1, max_row=split_label_row + 3)
        plabels = Reference(ws, min_col=1, min_row=split_label_row + 2, max_row=split_label_row + 3)
        pie.add_data(pdata, titles_from_data=True)
        pie.set_categories(plabels)
        pie.height = 7
        pie.width = 11
        ws.add_chart(pie, "D5")

    # --- Timeline sheet + chart ---
    ws2 = wb.create_sheet("Timeline")
    ws2["A1"] = "Tokens per day"
    ws2["A1"].font = Font(bold=True, size=13)
    headers = ["Date", "Tokens", "WebUI", "API", "Generations"]
    for i, h in enumerate(headers, start=1):
        ws2.cell(row=3, column=i, value=h)
    _style_header(ws2, 3, len(headers))

    webui_map = {str(w.get("date")): int(w.get("count", 0)) for w in webui_per_day}
    api_map = {str(a.get("date")): int(a.get("count", 0)) for a in api_per_day}
    gen_map = {str(g.get("date")): int(g.get("count", 0)) for g in generations_per_day}

    row_idx = 4
    for t in tokens_per_day:
        d = str(t.get("date"))
        ws2.cell(row=row_idx, column=1, value=d)
        ws2.cell(row=row_idx, column=2, value=int(t.get("count", 0)))
        ws2.cell(row=row_idx, column=3, value=webui_map.get(d, 0))
        ws2.cell(row=row_idx, column=4, value=api_map.get(d, 0))
        ws2.cell(row=row_idx, column=5, value=gen_map.get(d, 0))
        row_idx += 1
    last_row = row_idx - 1
    if last_row >= 4:
        _style_body(ws2, 4, last_row, len(headers), right_cols=(2, 3, 4, 5))
        from openpyxl.chart import BarChart, Reference
        chart = BarChart()
        chart.type = "col"
        chart.title = f"Tokens per day — {user.username}"
        chart.y_axis.title = "Tokens"
        chart.x_axis.title = "Date"
        data_ref = Reference(ws2, min_col=2, min_row=3, max_row=last_row)
        cats_ref = Reference(ws2, min_col=1, min_row=4, max_row=last_row)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        chart.height = 9
        chart.width = 24
        ws2.add_chart(chart, "G3")
    for col, w in zip("ABCDE", (14, 12, 12, 12, 14)):
        ws2.column_dimensions[col].width = w

    # --- Top models sheet + chart ---
    ws3 = wb.create_sheet("Top Models")
    ws3["A1"] = "Top models"
    ws3["A1"].font = Font(bold=True, size=13)
    m_headers = ["Model", "Tokens", "Calls"]
    for i, h in enumerate(m_headers, start=1):
        ws3.cell(row=3, column=i, value=h)
    _style_header(ws3, 3, len(m_headers))
    mr = 4
    for m in top_models:
        ws3.cell(row=mr, column=1, value=m.get("model_name", ""))
        ws3.cell(row=mr, column=2, value=int(m.get("total_tokens", 0)))
        ws3.cell(row=mr, column=3, value=int(m.get("count", 0)))
        mr += 1
    m_last = mr - 1
    if m_last >= 4:
        _style_body(ws3, 4, m_last, len(m_headers), right_cols=(2, 3))
        from openpyxl.chart import BarChart, Reference
        chart2 = BarChart()
        chart2.type = "bar"
        chart2.title = "Tokens by model"
        chart2.y_axis.title = "Model"
        chart2.x_axis.title = "Tokens"
        data_ref2 = Reference(ws3, min_col=2, min_row=3, max_row=m_last)
        cats_ref2 = Reference(ws3, min_col=1, min_row=4, max_row=m_last)
        chart2.add_data(data_ref2, titles_from_data=True)
        chart2.set_categories(cats_ref2)
        chart2.height = 8
        chart2.width = 22
        ws3.add_chart(chart2, "E3")
    for col, w in zip("ABC", (28, 14, 12)):
        ws3.column_dimensions[col].width = w

    bio = _io.BytesIO()
    wb.save(bio)
    return _Resp(
        content=bio.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'},
    )


def _build_quota_status(db: Session, user: DBUser) -> TokenQuotaStatus:
    """Resolve the effective quota for a user and attach current-period usage."""
    from backend.token_quota import get_quota_status
    status = get_quota_status(db, user)
    return TokenQuotaStatus(
        enforced=status.enforced,
        exempt=status.exempt,
        period=status.period,
        enabled=getattr(user, "token_quota_enabled", None),
        input_max=status.input_max,
        output_max=status.output_max,
        reset_at=status.period_end,
        usage=TokenQuotaUsage(
            input_used=status.input_used,
            input_max=status.input_max,
            output_used=status.output_used,
            output_max=status.output_max,
            period_start=status.period_start,
            period_end=status.period_end,
        ),
    )


@user_management_router.get("/users/{user_id}/token-quota", response_model=TokenQuotaStatus)
async def admin_get_user_token_quota(
    user_id: int,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Return a single user's resolved quota overrides + current-period usage."""
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return _build_quota_status(db, user)


@user_management_router.put("/users/{user_id}/token-quota", response_model=TokenQuotaStatus)
async def admin_update_user_token_quota(
    user_id: int,
    payload: TokenQuotaUpdate,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """
    Update a user's token quota overrides.

    Semantics per field:
      • ``None`` → inherit the global default (column set to NULL).
      • ``0``    → unlimited for that direction.
      • ``> 0``  → explicit per-user maximum.
    Only fields present in the payload are touched so partial updates are safe.
    """
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    provided = payload.model_dump(exclude_unset=True)

    if "period" in provided:
        period = provided["period"]
        if period is not None and period not in ("daily", "weekly", "monthly"):
            raise HTTPException(
                status_code=400,
                detail="period must be 'daily', 'weekly', 'monthly', or null.",
            )
        user.token_quota_period = period

    if "enabled" in provided:
        user.token_quota_enabled = provided["enabled"]

    if "exempt" in provided:
        user.token_quota_exempt = bool(provided["exempt"])

    for field_name in ("input_max", "output_max"):
        if field_name in provided:
            value = provided[field_name]
            if value is not None and int(value) < 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field_name} must be >= 0 (0 = unlimited) or null to inherit.",
                )
            setattr(user, f"token_quota_{field_name}", value)

    db.commit()
    db.refresh(user)
    return _build_quota_status(db, user)


def _build_disk_quota_status(user: DBUser) -> DiskQuotaStatus:
    """Resolve a user's effective disk quota + current on-disk usage."""
    from backend.disk_quota import get_disk_quota_status, build_exhausted_message, format_bytes

    status = get_disk_quota_status(user)
    return DiskQuotaStatus(
        user_id=getattr(user, "id", None),
        username=getattr(user, "username", None),
        enforced=status.enforced,
        exempt=status.exempt,
        enabled=getattr(user, "disk_quota_enabled", None),
        limit_bytes=status.limit_bytes,
        used_bytes=status.used_bytes,
        remaining_bytes=status.remaining_bytes,
        percent_used=round(status.percent_used, 1),
        exhausted=status.exhausted,
        limit_label=format_bytes(status.limit_bytes) if status.limit_bytes > 0 else "Unlimited",
        used_label=format_bytes(status.used_bytes),
        categories=status.categories,
        message=build_exhausted_message(status) if status.exhausted else None,
    )


@user_management_router.get("/users/{user_id}/disk-quota", response_model=DiskQuotaStatus)
async def admin_get_user_disk_quota(
    user_id: int,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Return a single user's resolved disk quota overrides + current usage."""
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return _build_disk_quota_status(user)


@user_management_router.put("/users/{user_id}/disk-quota", response_model=DiskQuotaStatus)
async def admin_update_user_disk_quota(
    user_id: int,
    payload: DiskQuotaUpdate,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """
    Update a user's disk-space quota overrides.

    Semantics per field:
      • ``None`` → inherit the global default (column set to NULL).
      • ``0``    → unlimited.
      • ``> 0``  → explicit per-user maximum in bytes.
    Only fields present in the payload are touched so partial updates are safe.
    """
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    provided = payload.model_dump(exclude_unset=True)

    if "enabled" in provided:
        user.disk_quota_enabled = provided["enabled"]

    if "exempt" in provided:
        user.disk_quota_exempt = bool(provided["exempt"])

    if "limit_bytes" in provided:
        value = provided["limit_bytes"]
        if value is not None and int(value) < 0:
            raise HTTPException(
                status_code=400,
                detail="limit_bytes must be >= 0 (0 = unlimited) or null to inherit.",
            )
        user.disk_quota_limit_bytes = value

    db.commit()
    db.refresh(user)
    return _build_disk_quota_status(user)


@user_management_router.put("/users/disk-quota/batch", response_model=Dict[str, Any])
async def admin_batch_update_disk_quota(
    payload: DiskQuotaBatchUpdate,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Apply the same disk-quota override to one or many users at once."""
    if not payload.user_ids:
        raise HTTPException(status_code=400, detail="user_ids must not be empty.")

    provided = payload.model_dump(exclude_unset=True)
    if "limit_bytes" in provided and provided["limit_bytes"] is not None and int(provided["limit_bytes"]) < 0:
        raise HTTPException(
            status_code=400,
            detail="limit_bytes must be >= 0 (0 = unlimited) or null to inherit.",
        )

    users = db.query(DBUser).filter(DBUser.id.in_(payload.user_ids)).all()
    if not users:
        raise HTTPException(status_code=404, detail="No matching users found.")

    for user in users:
        if "enabled" in provided:
            user.disk_quota_enabled = provided["enabled"]
        if "exempt" in provided:
            user.disk_quota_exempt = bool(provided["exempt"])
        if "limit_bytes" in provided:
            user.disk_quota_limit_bytes = provided["limit_bytes"]

    db.commit()
    return {"updated": len(users)}


@user_management_router.put("/users/{user_id}", response_model=UserPublic)
async def admin_update_user(user_id: int, update_data: AdminUserUpdate, db: Session = Depends(get_db), current_admin: UserAuthDetails = Depends(get_current_admin_user)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == current_admin.id and update_data.is_admin is False:
        raise HTTPException(status_code=403, detail="Cannot revoke own admin status.")
    if user.username == INITIAL_ADMIN_USER_CONFIG.get("username") and update_data.is_admin is False:
        raise HTTPException(status_code=403, detail="Cannot revoke initial superadmin status.")

    update_dict = update_data.model_dump(exclude_unset=True)
    if 'is_admin' in update_dict and update_dict['is_admin']:
        update_dict['is_moderator'] = True

    if 'status' in update_dict:
        if update_dict['status'] == 'active':
            update_dict['is_active'] = True
        else:
            update_dict['is_active'] = False

    if 'is_active' in update_dict:
        if update_dict['is_active']:
            update_dict['status'] = 'active'
        else:
            update_dict['status'] = 'inactivated_by_admin'

    if update_dict.get('is_admin') is True:
        update_dict['is_moderator'] = True

    # Columns an admin editor must never overwrite through this generic path.
    _protected = {
        "id", "username", "hashed_password", "created_at",
        "external_id", "password",
    }
    for key, value in update_dict.items():
        if key in _protected:
            continue
        if hasattr(user, key):
            setattr(user, key, value)

    db.commit()
    db.refresh(user)
    if user.username in user_sessions:
        user_sessions[user.username]["lollms_clients_cache"] = {}
    return _project_user_public(user)

@user_management_router.post("/users/batch-update-settings", response_model=Dict[str, str])
async def admin_batch_update_user_settings(update_data: BatchUsersSettingsUpdate, db: Session = Depends(get_db)):
    if not update_data.user_ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")

    users = db.query(DBUser).filter(DBUser.id.in_(update_data.user_ids)).all()
    if not users:
        raise HTTPException(status_code=404, detail="No valid users found.")

    raw_fields = update_data.model_dump(exclude={"user_ids"}, exclude_unset=True)
    update_fields = {}
    if "settings" in raw_fields and isinstance(raw_fields["settings"], dict):
        update_fields.update(raw_fields["settings"])
    for k, v in raw_fields.items():
        if k != "settings":
            update_fields[k] = v

    if not update_fields:
        raise HTTPException(status_code=400, detail="No settings provided.")

    for user in users:
        for key, value in update_fields.items():
            if hasattr(user, key):
                setattr(user, key, value)
        if user.username in user_sessions:
            user_sessions[user.username]["lollms_clients_cache"] = {}

    db.commit()
    return {"message": f"Updated settings for {len(users)} users."}

@user_management_router.post("/users/{user_id}/activate", response_model=UserPublic)
async def admin_activate_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # Capture the transition BEFORE writing so we only send the welcome email
    # on an inactive→active change (re-clicking /activate is a no-op for mail).
    was_active = bool(user.is_active) and user.status == "active"

    user.is_active = True
    user.status = "active"
    user.activation_token = user.password_reset_token = user.reset_token_expiry = None
    db.commit()
    db.refresh(user)

    # Best-effort welcome email. Failure here must never fail activation.
    if not was_active:
        _maybe_send_welcome_email(db, user, _resolve_server_base_url(request))

    return _project_user_public(user)

@user_management_router.post("/users/bulk-activate", response_model=Dict[str, Any])
async def admin_bulk_activate(
    payload: Dict[str, List[int]],
    request: Request,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """
    Activate every user in ``user_ids`` in one call. Skips the current admin and
    the super-admin (mirrors bulk-deactivate). Returns per-id results so the UI
    can surface individual failures without the whole batch rolling back.
    Welcome emails are sent (non-blocking) only for non-skipped users that made
    a genuine inactive→active transition.
    """
    ids = payload.get("user_ids") or []
    if not ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")
    users = db.query(DBUser).filter(DBUser.id.in_(ids)).all()
    updated = []
    skipped = []
    transitioned = []
    for u in users:
        # Never let a bulk operation re-activate the acting admin or the
        # environment's root super-admin account.
        if u.id == current_admin.id or u.username == INITIAL_ADMIN_USER_CONFIG.get("username"):
            skipped.append(u.id)
            continue
        # Only users moving into the active state qualify for a welcome email.
        was_active = bool(u.is_active) and u.status == "active"
        u.is_active = True
        u.status = "active"
        u.activation_token = None
        u.password_reset_token = None
        u.reset_token_expiry = None
        updated.append(u.id)
        if not was_active:
            transitioned.append(u)
    db.commit()

    server_url = _resolve_server_base_url(request)
    welcome_queued = 0
    for u in transitioned:
        db.refresh(u)
        if _maybe_send_welcome_email(db, u, server_url):
            welcome_queued += 1

    return {
        "updated": updated,
        "skipped": skipped,
        "count": len(updated),
        "welcome_emails_queued": welcome_queued,
    }


@user_management_router.post("/users/bulk-deactivate", response_model=Dict[str, Any])
async def admin_bulk_deactivate(
    payload: Dict[str, List[int]],
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Deactivate every user in ``user_ids``. Skips the current admin and super-admin."""
    ids = payload.get("user_ids") or []
    if not ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")
    users = db.query(DBUser).filter(DBUser.id.in_(ids)).all()
    updated = []
    skipped = []
    for u in users:
        if u.id == current_admin.id or u.username == INITIAL_ADMIN_USER_CONFIG.get("username"):
            skipped.append(u.id)
            continue
        u.is_active = False
        u.status = "inactivated_by_admin"
        if u.username in user_sessions:
            del user_sessions[u.username]
        updated.append(u.id)
    db.commit()
    return {"updated": updated, "skipped": skipped, "count": len(updated)}


@user_management_router.post("/users/bulk-disconnect", response_model=Dict[str, Any])
async def admin_bulk_disconnect(
    payload: Dict[str, List[int]],
    db: Session = Depends(get_db),
):
    """Force disconnect every user in ``user_ids`` (session clear + WS kick)."""
    ids = payload.get("user_ids") or []
    if not ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")
    from backend.ws_manager import manager
    disconnected = []
    for uid in ids:
        user = db.query(DBUser).filter(DBUser.id == uid).first()
        if not user:
            continue
        if user.username in user_sessions:
            del user_sessions[user.username]
        try:
            manager.disconnect_user_sync(user.id)
        except Exception:
            pass
        disconnected.append(user.id)
    return {"disconnected": disconnected, "count": len(disconnected)}


@user_management_router.post("/users/bulk-set-role", response_model=Dict[str, Any])
async def admin_bulk_set_role(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """
    Grant or revoke a role for every user in ``user_ids``.
    Payload: ``{ "user_ids": [...], "role": "admin"|"moderator", "grant": true|false }``
    Super-admin and self demotions are silently skipped.
    """
    ids = payload.get("user_ids") or []
    role = payload.get("role")
    grant = bool(payload.get("grant", True))
    if not ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")
    if role not in ("admin", "moderator"):
        raise HTTPException(status_code=400, detail="role must be 'admin' or 'moderator'.")

    users = db.query(DBUser).filter(DBUser.id.in_(ids)).all()
    updated = []
    skipped = []
    for u in users:
        if not grant and (u.id == current_admin.id or u.username == INITIAL_ADMIN_USER_CONFIG.get("username")):
            skipped.append(u.id)
            continue
        if role == "admin":
            u.is_admin = grant
            if not grant:
                # Revoking admin also revokes moderator (matches single-user rule).
                u.is_moderator = False
        else:
            u.is_moderator = grant
            if grant and not u.is_admin:
                pass  # moderator without admin is allowed
        updated.append(u.id)
    db.commit()
    return {"updated": updated, "skipped": skipped, "count": len(updated)}


@user_management_router.post("/users/{user_id}/disconnect", response_model=Dict[str, str])
async def admin_disconnect_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.username in user_sessions:
        del user_sessions[user.username]
    
    from backend.ws_manager import manager
    manager.disconnect_user_sync(user_id)
    
    return {"message": f"User '{user.username}' disconnected and session cleared."}

@user_management_router.post("/users/{user_id}/deactivate", response_model=UserPublic)
async def admin_deactivate_user(user_id: int, db: Session = Depends(get_db), current_admin: UserAuthDetails = Depends(get_current_admin_user)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == current_admin.id:
        raise HTTPException(status_code=403, detail="Cannot deactivate own account.")

    user.is_active = False
    user.status = "inactivated_by_admin"
    db.commit()
    db.refresh(user)
    if user.username in user_sessions:
        del user_sessions[user.username]
    return _project_user_public(user)

@user_management_router.post("/users/{user_id}/reset-password", response_model=Dict[str, str])
async def admin_reset_user_password(user_id: int, payload: UserPasswordResetAdmin, db: Session = Depends(get_db)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    
    user.hashed_password = hash_password(payload.new_password)
    user.password_reset_token = user.reset_token_expiry = None
    user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    if user.username in user_sessions:
        del user_sessions[user.username]
    from backend.ws_manager import manager
    manager.disconnect_user_sync(user.id)
    return {"message": f"Password for '{user.username}' reset."}

@user_management_router.post("/users/{user_id}/generate-reset-link", response_model=Dict[str, str])
async def admin_generate_password_reset_link(user_id: int, request: Request, db: Session = Depends(get_db)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    token = create_reset_token()
    user.password_reset_token = token
    user.reset_token_expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    db.commit()
    reset_link = f"{str(request.base_url).strip('/')}/reset-password?token={token}"
    return {"reset_link": reset_link}

@user_management_router.delete("/users/{user_id}", response_model=Dict[str, str])
async def admin_remove_user(user_id: int, db: Session = Depends(get_db), current_admin: UserAuthDetails = Depends(get_current_admin_user)):
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.username == INITIAL_ADMIN_USER_CONFIG.get("username") or user.id == current_admin.id:
        raise HTTPException(status_code=403, detail="This account cannot be deleted.")
    
    user_data_dir = get_user_data_root(user.username)
    if user.username in user_sessions:
        del user_sessions[user.username]
    db.delete(user)
    db.commit()
    
    if user_data_dir.exists():
        task_manager.submit_task(
            name=f"Delete user data for {user.username}",
            target=shutil.rmtree,
            args=(user_data_dir,),
            kwargs={'ignore_errors': True}
        )
    return {"message": f"User '{user.username}' deleted. Data cleanup initiated."}

@user_management_router.post("/email-users", response_model=TaskInfo, status_code=202)
async def email_users(
    payload: EmailUsersRequest, 
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user)
):
    if settings.get("password_recovery_mode") not in ["automatic", "gmail", "system_mail", "outlook"]:
        raise HTTPException(status_code=412, detail="Email dispatch is not configured. Please configure SMTP or system mail in Admin Settings.")
    if payload.send_to_all:
        # Broadcast: resolve EVERY active user with an email server-side. This is
        # intentionally independent of ``user_ids`` because the admin UI only ever
        # knows the currently loaded/paginated page of users and would otherwise
        # silently drop everyone else.
        recipient_ids = [
            u.id for u in db.query(DBUser).filter(
                DBUser.is_active == True,
                DBUser.email.isnot(None),
                DBUser.email != "",
            ).all()
        ]
        if not recipient_ids:
            raise HTTPException(status_code=400, detail="No eligible recipients (active users with an email address).")
    else:
        if not payload.user_ids:
            raise HTTPException(status_code=400, detail="No users selected.")
        recipient_ids = payload.user_ids

    # Auto-create an EmailProposal (Campaign) in DB to archive this campaign.
    # ``recipients`` is left empty here: the email task records the ACCURATE list
    # of users actually reached (as opposed to the ids requested) once delivery
    # completes.
    scope_label = "All users" if payload.send_to_all else f"{len(recipient_ids)} recipients"
    proposal = EmailProposal(
        title=payload.subject,
        content=payload.body,
        source_topic=f"Targeted Campaign ({scope_label})",
        status=EmailStatus.APPROVED,
        recipients=[],
        generated_by=current_admin.username
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    db_task = task_manager.submit_task(
        name=f"Targeted Campaign: {payload.subject[:30]}",
        target=_email_users_task,
        args=(recipient_ids, payload.subject, payload.body, payload.background_color, payload.send_as_text, proposal.id),
        owner_username=current_admin.username
    )
    return db_task

@user_management_router.post("/users/{user_id}/email", response_model=TaskInfo, status_code=202)
async def admin_email_single_user(
    user_id: int,
    payload: EmailUsersRequest,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """
    Send a one-off email to a single user without going through the multi-recipient
    campaign UI. Thin wrapper around the existing ``email_users`` task path so
    delivery, logging, and audit (EmailProposal) behave identically.

    Payload: ``EmailUsersRequest`` where ``user_ids`` is overridden with the path
    ``user_id`` — callers pass only subject/body/background_color/send_as_text.
    """
    if settings.get("password_recovery_mode") not in ["automatic", "gmail", "system_mail", "outlook"]:
        raise HTTPException(
            status_code=412,
            detail="Email dispatch is not configured. Configure SMTP or system mail in Admin Settings.",
        )
    target = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if not target.email:
        raise HTTPException(status_code=400, detail=f"User '{target.username}' has no email address.")
    if not target.receive_notification_emails:
        raise HTTPException(
            status_code=409,
            detail=f"User '{target.username}' has opted out of notification emails.",
        )

    # Archive as a single-recipient Campaign so it appears in the audit trail
    # alongside batch and newsletter sends.
    proposal = EmailProposal(
        title=payload.subject,
        content=payload.body,
        source_topic=f"Direct message to {target.username}",
        status=EmailStatus.APPROVED,
        recipients=[target.id],
        generated_by=current_admin.username,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    db_task = task_manager.submit_task(
        name=f"Direct email to {target.username}: {payload.subject[:40]}",
        target=_email_users_task,
        args=(
            [target.id],
            payload.subject,
            payload.body,
            payload.background_color,
            payload.send_as_text,
            proposal.id,
        ),
        owner_username=current_admin.username,
    )
    return db_task


@user_management_router.post("/enhance-email", response_model=EnhancedEmailResponse)
async def enhance_email_with_ai(payload: EnhanceEmailRequest, current_admin: UserAuthDetails = Depends(get_current_admin_user)):
    try:
        lc = get_user_lollms_client(current_admin.username)
        
        schema = {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "The enhanced subject line."},
                "body": {"type": "string", "description": "The enhanced email body content (HTML allowed)."},
                "background_color": {"type": "string", "description": "Suggested hex code for background color (e.g. #FFFFFF)."}
            },
            "required": ["subject", "body"]
        }
        
        system_prompt = "You are an expert copywriter and designer. Enhance the email draft to be more engaging and professional."
        
        prompt = f"""Original Subject: {payload.subject}
Original Body: {payload.body}
Current Background: {payload.background_color or "#FFFFFF"}

Instruction: {payload.prompt.strip() if payload.prompt else 'Enhance this email.'}
"""

        enhanced_data = lc.generate_structured_content(prompt, system_prompt=system_prompt, schema=schema)
        
        if not enhanced_data or not isinstance(enhanced_data, dict):
             raise ValueError("AI failed to generate valid structured data.")

        return EnhancedEmailResponse(**enhanced_data)
        
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"AI enhancement failed: {e}")
