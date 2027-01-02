
"""
Admin control plane for the *Studios Controller*.

Exposes the studio catalog with each studio's global on/off flag and lets an
administrator toggle studios. The flag is stored as a ``{studio_id: bool}`` map
in ``global_configs`` (see ``backend.studios_catalog``) and is broadcast to the
frontend through ``/api/welcome-info`` so the Studio Dock, the studio tab bar
and the account menu hide deactivated studios for every user.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.session import get_current_admin_user
from backend.studios_catalog import get_studio_settings, save_enabled_map
from backend.ws_manager import manager

studios_admin_router = APIRouter(tags=["Admin: Studios"])


class StudiosUpdatePayload(BaseModel):
    """Partial enable map: ``{studio_id: bool}``."""

    model_config = ConfigDict(extra="ignore")

    enabled: Dict[str, Any]


@studios_admin_router.get("/studios")
async def admin_get_studios(
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """Return the studio catalog annotated with its global enable flag."""
    return get_studio_settings(db)


@studios_admin_router.put("/studios")
async def admin_update_studios(
    payload: StudiosUpdatePayload,
    db: Session = Depends(get_db),
    admin=Depends(get_current_admin_user),
):
    """Toggle one or more studios on/off globally."""
    if not payload.enabled:
        raise HTTPException(status_code=400, detail="No studio flags provided.")

    save_enabled_map(db, payload.enabled)

    # The welcome-info payload is read straight from the DB, so no in-process
    # cache needs invalidating; a sync push simply tells open WebUIs to refetch.
    manager.broadcast_sync({"type": "settings_updated"})
    return {**get_studio_settings(db), "message": "Studio configuration saved."}
