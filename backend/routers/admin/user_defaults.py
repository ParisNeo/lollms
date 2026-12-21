
# backend/routers/admin/user_defaults.py
"""
Admin control plane for *new-user defaults* and *bulk per-user configuration*.

Two concerns live here:

1. **New-user defaults** — a JSON document stored in ``global_configs`` under
   ``new_user_defaults`` describing the values that every freshly-created user
   should receive (default models per binding type, default capability flags,
   RAG tuning, etc.). ``admin_add_new_user`` consumes this document so a field
   that the create-user form leaves empty is filled from the operator-defined
   default instead of the ORM column default.

2. **Bulk apply** — lets an administrator push a partial configuration onto an
   explicit set of existing users (force their LLM model, enable/disable a
   capability, …). This is the multi-select counterpart of "new-user defaults".

The catalog of *acceptable* fields is derived from
``backend.user_setting_policies.get_manageable_settings()`` (the same registry
that powers the Settings Policy matrix), so the admin UI and this module never
drift apart. Every write is additionally validated against the ``User`` ORM
columns (``hasattr``) as the final authority.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.config import GlobalConfig
from backend.db.models.user import User as DBUser
from backend.session import get_current_admin_user, user_sessions
from backend.user_setting_policies import get_manageable_settings

logger = logging.getLogger(__name__)

user_defaults_router = APIRouter(tags=["Admin: User Defaults"])

# Storage key in ``global_configs`` holding the new-user default document.
NEW_USER_DEFAULTS_CONFIG_KEY = "new_user_defaults"
NEW_USER_DEFAULTS_CATEGORY = "User Defaults"

# Model-pointer fields. When a ``User`` ORM column exists for them they are safe
# to persist. ``admin_add_new_user`` still prefers a live binding default when
# the value is empty, but a value explicitly pinned here (new-user defaults or
# bulk apply) always wins so an operator can force a model per user.
_MODEL_POINTER_FIELDS = frozenset({
    "lollms_model_name",
    "tti_binding_model_name",
    "iti_binding_model_name",
    "tts_binding_model_name",
    "stt_binding_model_name",
    "ttv_binding_model_name",
    "safe_store_vectorizer",
})

# Extra per-user fields that are legitimately part of a "user configuration"
# snapshot but are intentionally excluded from the settings-policy matrix
# (dedicated studios / landing behaviour manage them). They MUST be accepted by
# the bulk-apply + new-user-defaults writers so the admin "Default behavior" tab
# can persist model choices and the landing destination.
_EXTRA_CONFIG_FIELDS = _MODEL_POINTER_FIELDS | frozenset({
    "last_discussion_id",
    "tti_models_config",
    "tts_models_config",
    "stt_models_config",
    "ttv_models_config",
})
# NOTE: TTM (music) has NO per-user model column on the ``User`` model, so it is
# deliberately absent above — adding ``ttm_binding_model_name`` / ``ttm_models_config``
# would be silently dropped by the ``hasattr`` guard. The admin UI must not offer
# a TTM default-model picker until that column exists.

# String columns whose value must be one of a small fixed set. Validated on the
# bulk/defaults write path so a stale or hand-crafted payload cannot store an
# out-of-range destination that the frontend would then fail to route.
# Landing-page values must stay in lock-step with the frontend shared list
# (frontend/webui/src/utils/landingPages.js).
_ENUM_ALLOWED: Dict[str, frozenset] = {
    "first_page": frozenset({
        "feed", "chat", "last_discussion", "new_discussion",
        "news", "notes", "skills", "artefacts", "notebooks", "datastores",
        "image", "music", "video", "character", "comic", "voices",
        "personality", "flow", "apps",
    }),
    "reasoning_effort": frozenset({"low", "medium", "high", "max"}),
}


# ──────────────────────────────────────────────────────────────────────────────
# Request models
# ──────────────────────────────────────────────────────────────────────────────
class NewUserDefaultsUpdate(BaseModel):
    """Partial replacement of the new-user defaults document."""

    model_config = ConfigDict(extra="allow")

    defaults: Dict[str, Any]


class BulkApplyConfigRequest(BaseModel):
    """Apply a partial configuration onto an explicit list of users."""

    model_config = ConfigDict(extra="allow")

    user_ids: List[int]
    settings: Dict[str, Any]


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def _manageable_keys() -> set:
    """Set of field names an admin is allowed to set as a default / bulk value."""
    return set(get_manageable_settings().keys())


def _filter_valid_fields(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Keep only fields that are governable *and* real ``User`` columns.

    ``_EXTRA_CONFIG_FIELDS`` (model pointers, landing destination, modality
    model configs) are accepted on top of the settings-policy registry so the
    admin "Default behavior" tab can pin a model or a landing page for users.
    Unknown keys are dropped with a warning rather than raising so a slightly
    stale frontend can never hard-fail the whole save.
    """
    if not isinstance(raw, dict):
        return {}

    allowed = _manageable_keys() | _EXTRA_CONFIG_FIELDS
    accepted: Dict[str, Any] = {}
    for key, value in raw.items():
        if key not in allowed:
            logger.warning("Ignoring unknown user-config field '%s'.", key)
            continue
        if not hasattr(DBUser, key):
            logger.warning("Ignoring non-column user-config field '%s'.", key)
            continue
        accepted[key] = value
    return accepted


def build_catalog() -> Dict[str, Dict[str, Any]]:
    """
    Registry of governable settings, annotated with per-user persistability.

    ``persistable`` is ``False`` for capability flags that are enforced in
    router code instead of being stored on the ``User`` row (the personality
    editor gates). A per-user bulk write for such a key would be silently
    dropped by the ``hasattr`` guard, so the admin UI must hide it — those
    flags can only be governed globally through the settings policy.
    """
    catalog = get_manageable_settings()
    for key, entry in catalog.items():
        entry["persistable"] = hasattr(DBUser, key)
    return catalog


def _coerce_field_value(
    key: str, value: Any, expected_type: Optional[str]
) -> Tuple[bool, Any]:
    """
    Coerce one admin-supplied value to the target column's Python type.

    Returns ``(accepted, coerced_value)``. ``expected_type`` is ``None`` for the
    extra config fields (model pointers, modality model configs, ids) that live
    outside the settings-policy registry: their payload already carries the
    column's own type, so they are accepted verbatim.
    """
    if expected_type is None:
        return True, value

    if expected_type == "boolean":
        if isinstance(value, bool):
            return True, value
        if isinstance(value, (int, float)):
            return True, bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ("1", "true", "yes", "on"):
                return True, True
            if normalized in ("0", "false", "no", "off", ""):
                return True, False
        return False, None

    if expected_type in ("integer", "int"):
        if value is None or value == "":
            return False, None
        try:
            return True, int(value)
        except (TypeError, ValueError):
            return False, None

    if expected_type == "float":
        if value is None or value == "":
            return False, None
        try:
            return True, float(value)
        except (TypeError, ValueError):
            return False, None

    if expected_type == "json":
        if isinstance(value, (dict, list)):
            return True, value
        if value is None or value == "":
            return False, None
        try:
            return True, json.loads(value)
        except (TypeError, ValueError):
            return False, None

    # String column: ``None`` clears a nullable field, anything else is cast.
    if value is None:
        return True, None
    text = str(value)
    allowed = _ENUM_ALLOWED.get(key)
    if allowed is not None and text not in allowed:
        return False, None
    return True, text


def _coerce_updates(raw: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Coerce a whole bulk/defaults payload to real column types.

    Returns the accepted ``{field: value}`` mapping plus the list of rejected
    field names. Rejecting (rather than coercing to a wrong type) stops a
    malformed payload from writing ``"true"`` into an integer column.
    """
    registry = get_manageable_settings()
    accepted: Dict[str, Any] = {}
    rejected: List[str] = []
    for key, value in raw.items():
        entry = registry.get(key)
        expected_type = entry["type"] if entry else None
        ok, coerced = _coerce_field_value(key, value, expected_type)
        if ok:
            accepted[key] = coerced
        else:
            logger.warning("Rejected user-config value for '%s': %r", key, value)
            rejected.append(key)
    return accepted, rejected


def build_user_config_snapshot(db_user: DBUser) -> Dict[str, Any]:
    """
    Return the subset of a user's real columns that the bulk-config editor may
    seed itself from: every governable setting plus the extra config fields.
    """
    keys = _manageable_keys() | _EXTRA_CONFIG_FIELDS
    snapshot: Dict[str, Any] = {}
    for key in keys:
        if hasattr(db_user, key):
            snapshot[key] = getattr(db_user, key)
    return snapshot


def load_new_user_defaults(db: Session) -> Dict[str, Any]:
    """Read the persisted new-user defaults document (empty dict when unset)."""
    record = (
        db.query(GlobalConfig)
        .filter(GlobalConfig.key == NEW_USER_DEFAULTS_CONFIG_KEY)
        .first()
    )
    if not record or record.value is None:
        return {}

    value = record.value
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            logger.warning("Malformed '%s' config; ignoring.", NEW_USER_DEFAULTS_CONFIG_KEY)
    return {}


def save_new_user_defaults(db: Session, defaults: Dict[str, Any]) -> Dict[str, Any]:
    """Persist the validated, type-coerced new-user defaults document."""
    cleaned, rejected = _coerce_updates(_filter_valid_fields(defaults))
    if rejected:
        logger.warning(
            "Dropped %d uncoercible new-user default(s): %s",
            len(rejected), ", ".join(sorted(rejected)),
        )

    record = (
        db.query(GlobalConfig)
        .filter(GlobalConfig.key == NEW_USER_DEFAULTS_CONFIG_KEY)
        .first()
    )
    if record:
        record.value = cleaned
        record.description = "Default values applied to every newly created user."
        record.category = NEW_USER_DEFAULTS_CATEGORY
    else:
        record = GlobalConfig(
            key=NEW_USER_DEFAULTS_CONFIG_KEY,
            value=cleaned,
            description="Default values applied to every newly created user.",
            category=NEW_USER_DEFAULTS_CATEGORY,
        )
        db.add(record)
    db.commit()
    return cleaned


def apply_new_user_defaults(
    user_dict: Dict[str, Any],
    db: Session,
    explicit_fields: Optional[set] = None,
) -> Dict[str, Any]:
    """
    Overlay the new-user defaults document onto ``user_dict``.

    ``explicit_fields`` is the set of fields the create-user form actually
    submitted (``model_fields_set``). Any field in that set keeps the form's
    value; every OTHER field is filled from the operator defaults, overriding
    the ORM/schema column default that ``model_dump`` materialised. This is what
    lets an operator-pinned ``first_page`` or capability flag actually win over
    the Pydantic defaults on ``UserCreateAdmin``.

    When ``explicit_fields`` is ``None`` (legacy callers) the previous rule
    applies: only ``None`` values are filled.
    """
    defaults = load_new_user_defaults(db)
    if not defaults:
        return user_dict

    for key, value in defaults.items():
        if value is None:
            continue
        if not hasattr(DBUser, key):
            continue
        if explicit_fields is not None:
            # Explicit form value always wins; otherwise the operator default
            # replaces the schema default (which is a non-None value).
            if key not in explicit_fields:
                user_dict[key] = value
        elif user_dict.get(key) is None:
            user_dict[key] = value
    return user_dict


# ──────────────────────────────────────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────────────────────────────────────
@user_defaults_router.get("/user-defaults")
async def get_new_user_defaults(
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """Return the current new-user defaults document plus the field catalog."""
    return {
        "defaults": load_new_user_defaults(db),
        "catalog": build_catalog(),
    }


@user_defaults_router.put("/user-defaults")
async def update_new_user_defaults(
    payload: NewUserDefaultsUpdate,
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """Replace the new-user defaults document (field-filtered against the registry)."""
    saved = save_new_user_defaults(db, payload.defaults)
    return {"defaults": saved, "message": f"Saved {len(saved)} new-user default(s)."}


@user_defaults_router.get("/users/{user_id}/config")
async def get_user_config_snapshot(
    user_id: int,
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """
    Return a user's configurable fields so the admin bulk-config editor can seed
    itself from an existing user's configuration before applying it elsewhere.
    """
    user = db.query(DBUser).filter(DBUser.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return {"user_id": user.id, "username": user.username, "config": build_user_config_snapshot(user)}


@user_defaults_router.post("/users/bulk-apply-config")
async def bulk_apply_user_config(
    payload: BulkApplyConfigRequest,
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """
    Apply ``settings`` onto every user in ``user_ids``.

    Only governable, real-column fields are written. Users with an active live
    session have their cached ``lollms_clients_cache`` invalidated so a changed
    model takes effect without requiring a re-login.
    """
    if not payload.user_ids:
        raise HTTPException(status_code=400, detail="No user IDs provided.")

    updates, rejected = _coerce_updates(_filter_valid_fields(payload.settings))
    if not updates:
        detail = "No valid settings provided."
        if rejected:
            detail = f"No valid settings provided. Rejected: {', '.join(sorted(rejected))}."
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    users = db.query(DBUser).filter(DBUser.id.in_(payload.user_ids)).all()
    if not users:
        raise HTTPException(status_code=404, detail="No matching users found.")

    for user in users:
        for key, value in updates.items():
            setattr(user, key, value)
        session = user_sessions.get(user.username)
        if session is not None:
            session["lollms_clients_cache"] = {}

    db.commit()
    return {
        "message": f"Applied {len(updates)} setting(s) to {len(users)} user(s).",
        "updated_users": len(users),
        "applied_fields": sorted(updates.keys()),
        "skipped_fields": sorted(rejected),
    }
