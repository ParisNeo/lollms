
"""Admin endpoints for server-wide LCP toolset configuration (and per-user view).

The admin surface is a superset of the user one (`/api/toolsets`):

* ``?username=`` selects a *user's effective* configuration (server defaults
  merged with that user's overrides); omitting it works on the server-wide
  defaults.
* Credentials always go to the tenant secret vault — never to a config row.

Routes are mounted under ``/api/admin`` (see ``backend/routers/admin/__init__.py``),
which already enforces the admin dependency.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.toolset_config import (
    admin_public_view,
    delete_server_toolset_config,
    discover_toolsets,
    save_server_toolset_config,
)

toolsets_admin_router = APIRouter(prefix="/toolsets", tags=["Admin — Toolsets"])


class AdminToolsetConfigUpdate(BaseModel):
    values: Dict[str, Any] = {}


@toolsets_admin_router.get("")
async def list_toolsets_admin(
    username: Optional[str] = Query(None, description="View a specific user's effective configuration"),
    db: Session = Depends(get_db),
):
    """List toolsets + declared schemas for the server defaults (or one user)."""
    try:
        return admin_public_view(db, username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@toolsets_admin_router.post("/refresh")
async def refresh_toolsets_admin(
    username: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Re-scan the installed toolsets for declared schemas."""
    discover_toolsets(refresh=True)
    try:
        return admin_public_view(db, username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@toolsets_admin_router.put("/{library}")
async def update_toolsets_admin(
    library: str,
    payload: AdminToolsetConfigUpdate,
    db: Session = Depends(get_db),
):
    """Save a toolset's *server-wide* default configuration."""
    try:
        save_server_toolset_config(db, library, payload.values or {})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # SecretStoreError and friends
        raise HTTPException(status_code=503, detail=str(exc))

    # Server defaults are embedded in every cached client: drop all per-user
    # tools caches so the next build picks the new defaults up.
    try:
        from backend.session import invalidate_all_user_mcp_caches
        invalidate_all_user_mcp_caches()
    except Exception:
        pass
    return admin_public_view(db, None)


@toolsets_admin_router.delete("/{library}")
async def delete_toolsets_admin(
    library: str,
    db: Session = Depends(get_db),
):
    """Remove a toolset's server-wide configuration and its credentials."""
    delete_server_toolset_config(db, library)
    try:
        from backend.session import invalidate_all_user_mcp_caches
        invalidate_all_user_mcp_caches()
    except Exception:
        pass
    return {"message": f"Server-wide configuration for '{library}' removed."}
