
# backend/routers/services_management.py
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from backend.db import get_db
from backend.db.models.service import MCP as DBMCP, App as DBApp
from backend.db.models.user import User as DBUser
from backend.session import get_current_active_user
from backend.secrets_store import store_mcp_credential, SecretStoreError





router = APIRouter(tags=["Services Management"])


def _persist_reference_only_secret(
    db: Session,
    owner_username: Optional[str],
    display_name: str,
    literal_key: Optional[str],
) -> Optional[str]:
    """Move a supplied literal credential into the tenant secret store.

    The mesh contract forbids storing a literal credential on a service row
    (LOLLMS_MESH_ARCHITECTURE §3.2/§7): the row carries a *reference* that the
    tools binding resolves at transport time. Returns the ``secret_ref`` to
    persist, or ``None`` when no literal was supplied.

    Raises HTTP 400 when a literal is supplied but cannot be vaulted (no
    verified owner / locked vault) — never silently falling back to plaintext.
    """
    if not literal_key:
        return None
    if not owner_username:
        raise HTTPException(
            status_code=400,
            detail=("A literal credential can only be stored for an owned "
                    "service; supply secret_ref instead."),
        )
    try:
        return store_mcp_credential(db, owner_username, display_name, literal_key)
    except SecretStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc




# --------------------------------------------------------------------------- #
# Input models (strict: these describe what a client may send)
# --------------------------------------------------------------------------- #
class ServiceBase(BaseModel):
    name: str
    url: str
    description: Optional[str] = None
    icon: Optional[str] = None
    authentication_type: Optional[str] = None
    authentication_key: Optional[str] = None
    secret_ref: Optional[str] = None
    secret_profile: Optional[str] = None
    secret_header_name: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: Optional[List[str]] = None
    client_id: Optional[str] = None


class MCPCreate(ServiceBase):
    pass


class MCPUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    active: Optional[bool] = None
    authentication_type: Optional[str] = None
    authentication_key: Optional[str] = None
    secret_ref: Optional[str] = None
    secret_profile: Optional[str] = None
    secret_header_name: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: Optional[List[str]] = None


class AppCreate(ServiceBase):
    pass


# --------------------------------------------------------------------------- #
# Output models (permissive: these describe what the database actually holds)
#
# Both ``mcps`` and ``apps`` use a *string* primary key (a UUID4), and the app
# table additionally allows a NULL ``url``/``status`` for rows that were
# registered without one. Output models must mirror that reality: an
# over-strict response model does not "protect" anything, it makes FastAPI's
# serialisation fail and turns every list request into a 500 -- which is
# precisely how a published app silently never reached the user menu.
# --------------------------------------------------------------------------- #
class MCPOut(BaseModel):
    id: str
    name: str
    url: str
    type: str
    active: bool
    owner_user_id: Optional[int] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    client_id: Optional[str] = None
    authentication_type: Optional[str] = None
    secret_ref: Optional[str] = None
    secret_profile: Optional[str] = None
    secret_header_name: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: Optional[List[str]] = None

    class Config:
        from_attributes = True


class AppOut(BaseModel):
    id: str
    name: str
    url: Optional[str] = None
    type: str
    active: bool
    owner_user_id: Optional[int] = None
    status: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    client_id: Optional[str] = None
    version: Optional[str] = None
    author: Optional[str] = None
    category: Optional[str] = None
    is_installed: bool = False
    authentication_type: Optional[str] = None
    sso_redirect_uri: Optional[str] = None

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _assert_can_manage(owner_user_id: Optional[int], current_user: DBUser, what: str) -> None:
    """Only the owner or an administrator may mutate a service row."""
    if owner_user_id != current_user.id and not current_user.is_admin:
        raise HTTPException(
            status_code=403,
            detail=f"Not authorized to manage this {what}",
        )


def _unique_client_id(db: Session, model, desired: str) -> str:
    """Derive a globally unique ``client_id`` from a display name."""
    base_slug = re.sub(r'[^a-z0-9_]+', '', desired.lower().replace(' ', '_')) or "service"
    candidate = base_slug
    counter = 1
    while db.query(model).filter(model.client_id == candidate).first():
        candidate = f"{base_slug}_{counter}"
        counter += 1
    return candidate


# --------------------------------------------------------------------------- #
# MCP endpoints
# --------------------------------------------------------------------------- #
@router.get("/api/mcps", response_model=List[MCPOut])
def list_mcps(
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """System MCPs plus the caller's own MCPs."""
    return db.query(DBMCP).filter(
        (DBMCP.type == 'system') |
        ((DBMCP.type == 'user') & (DBMCP.owner_user_id == current_user.id))
    ).all()


@router.post("/api/mcps", response_model=MCPOut)
def create_mcp(
    mcp_data: MCPCreate,current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Register a new personal MCP for the caller."""
    client_id = mcp_data.client_id or _unique_client_id(db, DBMCP, mcp_data.name)

    # Reference-only auth: a supplied literal credential is vaulted per tenant


    # and the row keeps only its `secret_ref` (never plaintext on the row).
    secret_ref = mcp_data.secret_ref or _persist_reference_only_secret(
        db, current_user.username, mcp_data.name, mcp_data.authentication_key
    )

    new_mcp = DBMCP(
        name=mcp_data.name,
        url=mcp_data.url,
        description=mcp_data.description,
        icon=mcp_data.icon,
        authentication_type=mcp_data.authentication_type,
        authentication_key=None,
        secret_ref=secret_ref,
        secret_profile=mcp_data.secret_profile,
        secret_header_name=mcp_data.secret_header_name,
        sso_redirect_uri=mcp_data.sso_redirect_uri,
        sso_user_infos_to_share=mcp_data.sso_user_infos_to_share,
        client_id=client_id,
        owner_user_id=current_user.id,
        type='user',  # Must be 'user' to appear under personal MCPs.
        active=True,
    )



    db.add(new_mcp)
    db.commit()
    db.refresh(new_mcp)
    return new_mcp


@router.put("/api/mcps/{mcp_id}", response_model=MCPOut)
def update_mcp(
    mcp_id: str,
    mcp_update: MCPUpdate,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    mcp = db.query(DBMCP).filter(DBMCP.id == mcp_id).first()
    if not mcp:raise HTTPException(status_code=404, detail="MCP not found")

    _assert_can_manage(mcp.owner_user_id, current_user, "MCP")

    payload = mcp_update.model_dump(exclude_unset=True)



    # A literal credential on update is vaulted per tenant; the row stores only
    # an opaque `secret_ref` (mesh contract §3.2/§7 — never plaintext on a row).
    literal_key = payload.pop("authentication_key", None)
    if literal_key:
        owner = db.query(DBUser).filter(DBUser.id == mcp.owner_user_id).first()
        owner_username = owner.username if owner else current_user.username
        payload["secret_ref"] = _persist_reference_only_secret(
            db, owner_username, mcp.name, literal_key
        )
        payload["authentication_key"] = None

    for key, value in payload.items():
        setattr(mcp, key, value)

    db.commit()
    db.refresh(mcp)
    return mcp




@router.delete("/api/mcps/{mcp_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mcp(
    mcp_id: str,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    mcp = db.query(DBMCP).filter(DBMCP.id == mcp_id).first()
    if not mcp:
        raise HTTPException(status_code=404, detail="MCP not found")

    _assert_can_manage(mcp.owner_user_id, current_user, "MCP")

    db.delete(mcp)
    db.commit()


# --------------------------------------------------------------------------- #
# App endpoints
# --------------------------------------------------------------------------- #
@router.get("/api/apps", response_model=List[AppOut])
def list_apps(
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """System apps plus the caller's own apps (this feeds the user menu)."""
    return db.query(DBApp).filter(
        (DBApp.type == 'system') |
        ((DBApp.type == 'user') & (DBApp.owner_user_id == current_user.id))
    ).all()


@router.post("/api/apps", response_model=AppOut)
def create_app(
    app_data: AppCreate,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    client_id = app_data.client_id or _unique_client_id(db, DBApp, app_data.name)

    new_app = DBApp(
        name=app_data.name,
        url=app_data.url,
        description=app_data.description,
        icon=app_data.icon,
        authentication_type=app_data.authentication_type,
        authentication_key=app_data.authentication_key,
        sso_redirect_uri=app_data.sso_redirect_uri,
        sso_user_infos_to_share=app_data.sso_user_infos_to_share,
        client_id=client_id,
        owner_user_id=current_user.id,
        type='user',
        active=True,
        is_installed=True,
        status='running',
    )

    db.add(new_app)
    db.commit()
    db.refresh(new_app)
    return new_app


@router.delete("/api/apps/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_app(
    app_id: str,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    app = db.query(DBApp).filter(DBApp.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="App not found")

    _assert_can_manage(app.owner_user_id, current_user, "App")

    db.delete(app)
    db.commit()
