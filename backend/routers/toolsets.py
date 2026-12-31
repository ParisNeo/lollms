
"""Per-user configuration endpoints for LCP toolsets.

GET    /api/toolsets                list toolsets + declared schemas (values redacted)
GET    /api/toolsets/{library}      one toolset's schema + redacted values
PUT    /api/toolsets/{library}      set plain values / secrets for one toolset
DELETE /api/toolsets/{library}      clear one toolset's configuration (and its secrets)
POST   /api/toolsets/refresh        re-scan the toolset folders for schemas

Security: credential fields are written to the tenant-scoped secret vault via
`backend.secrets_store` — only the secret *key* is stored on the user row, and
a credential value is never returned by any endpoint.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.session import get_current_active_user
from backend.toolset_config import (
    delete_toolset_config,
    discover_toolsets,
    public_view,
    save_toolset_config,
)
from backend.models.user import UserAuthDetails

toolsets_router = APIRouter(prefix="/api/toolsets", tags=["Toolsets"])


class ToolsetConfigUpdate(BaseModel):
    values: Dict[str, Any] = {}


def _db_user(db: Session, current_user: UserAuthDetails) -> DBUser:
    row = db.query(DBUser).filter(DBUser.username == current_user.username).first()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return row


@toolsets_router.get("")
async def list_toolsets(
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    return public_view(db, _db_user(db, current_user), current_user.username)


@toolsets_router.post("/refresh")
async def refresh_toolsets(
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    discover_toolsets(refresh=True)
    return public_view(db, _db_user(db, current_user), current_user.username)


@toolsets_router.get("/{library}")
async def get_toolset(
    library: str,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    view = public_view(db, _db_user(db, current_user), current_user.username)
    for item in view["toolsets"]:
        if item["library"] == library:
            return item
    raise HTTPException(status_code=404, detail="Unknown toolset.")


@toolsets_router.put("/{library}")
async def update_toolset(
    library: str,
    payload: ToolsetConfigUpdate,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    db_user = _db_user(db, current_user)
    try:
        save_toolset_config(
            db, db_user, current_user.username, library, payload.values or {}
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # SecretStoreError and friends
        raise HTTPException(status_code=503, detail=str(exc))

    # The resolved config is embedded in the tools binding profile of the
    # cached LollmsClient: drop the user's cached tools state so the next
    # request rebuilds with the new configuration.
    try:
        from backend.session import invalidate_user_mcp_cache
        invalidate_user_mcp_cache(current_user.username)
    except Exception:
        pass

    view = public_view(db, db_user, current_user.username)
    for item in view["toolsets"]:
        if item["library"] == library:
            return item
    raise HTTPException(status_code=404, detail="Unknown toolset.")


@toolsets_router.delete("/{library}")
async def remove_toolset_config(
    library: str,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    db_user = _db_user(db, current_user)
    delete_toolset_config(db, db_user, current_user.username, library)
    # The LollmsClient embeds the resolved config: force a rebuild on next use.
    try:
        from backend.session import invalidate_user_mcp_cache
        invalidate_user_mcp_cache(current_user.username)
    except Exception:
        pass
    return {"message": f"Configuration for '{library}' removed."}
