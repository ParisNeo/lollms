
"""User-facing endpoints for the built-in predefined MCP catalog.

Endpoints
---------
GET    /api/predefined-mcps                      catalog + per-user status
POST   /api/predefined-mcps/{id}/install         create the personal MCP row
GET    /api/predefined-mcps/{id}/oauth/authorize Google consent URL (+state)
GET    /api/predefined-mcps/oauth/callback       Google redirect target
POST   /api/predefined-mcps/{id}/disconnect      revoke + drop the tokens
DELETE /api/predefined-mcps/{id}                 uninstall the MCP row

Security notes
--------------
* `state` is a random CSRF token stored server-side with a short TTL and bound
  to (username, entry id); the callback verifies an exact match.
* The identity used to store tokens is always the *session* user — never a
  parameter from the request body or a tool call.
* Tokens land in the secret subsystem as tenant-scoped `SecretRef`s; the MCP
  row carries only a `secret_ref` pointer.

NOTE: the callback is reached by Google's browser redirect, so it is exempt
from the normal Bearer-token dependency. Authorisation is proven by the
single-use `state` token, which was minted for an authenticated session.
"""
from __future__ import annotations

import re
import secrets as _secrets
import time
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.service import MCP as DBMCP
from backend.db.models.user import User as DBUser
from backend.google_oauth import (
    GoogleOAuthError,
    OAuthConfig,
    TokenSet,
    build_authorization_url,
    exchange_code,
    fetch_user_email,
    refresh_access_token,
    revoke_token,
)
from backend.predefined_mcps import (
    TOKEN_SUFFIXES,
    PredefinedMCP,
    all_predefined,
    get_predefined,
    secret_key_for,
)
from backend.secrets_store import (
    SecretStoreError,
    delete_tenant_secret,
    get_tenant_secret,
    secret_backend_available,
    set_tenant_secret,
)
from backend.session import get_current_active_user

router = APIRouter(prefix="/api/predefined-mcps", tags=["Predefined MCPs"])

_STATE_TTL_SECONDS = 600
_PENDING_STATES: Dict[str, Tuple[str, str, float]] = {}   # state -> (user, id, expires)


# --------------------------------------------------------------------------- #
# Response models
# --------------------------------------------------------------------------- #
class PredefinedMCPStatus(BaseModel):
    id: str
    name: str
    description: str
    url: str
    category: str
    icon: Optional[str] = None
    oauth: bool
    scopes: str = ""
    required_apis: List[str] = []
    docs_url: Optional[str] = None
    recommended: bool = False
    installed: bool = False
    connected: bool = False
    account_email: Optional[str] = None


class PredefinedMCPList(BaseModel):
    items: List[PredefinedMCPStatus]
    oauth_configured: bool
    secrets_backend_available: bool
    secrets_backend_error: Optional[str] = None


class AuthorizeResponse(BaseModel):
    authorize_url: str


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "", name.lower().replace(" ", "_")) or "mcp"


def _unique_client_id(db: Session, base: str) -> str:
    candidate, counter = base, 1
    while db.query(DBMCP).filter(DBMCP.client_id == candidate).first():
        candidate = f"{base}_{counter}"
        counter += 1
    return candidate


def _find_user_mcp_row(db: Session, user: DBUser, entry: PredefinedMCP) -> Optional[DBMCP]:
    return (db.query(DBMCP)
              .filter(DBMCP.owner_user_id == user.id,
                      DBMCP.name == entry.name)
              .first())


def _is_connected(db: Session, user: DBUser, entry: PredefinedMCP) -> Tuple[bool, Optional[str]]:
    if not entry.oauth:
        return True, None
    token = get_tenant_secret(db, user.username, secret_key_for(entry, "access_token"))
    if not token:
        return False, None
    email = get_tenant_secret(db, user.username, secret_key_for(entry, "account_email"))
    return True, email


def _status_for(db: Session, user: DBUser, entry: PredefinedMCP) -> PredefinedMCPStatus:
    installed = _find_user_mcp_row(db, user, entry) is not None
    connected, email = _is_connected(db, user, entry)
    return PredefinedMCPStatus(
        id=entry.id, name=entry.name, description=entry.description, url=entry.url,
        category=entry.category, icon=entry.icon, oauth=entry.oauth, scopes=entry.scopes,
        required_apis=entry.required_apis, docs_url=entry.docs_url,
        recommended=entry.recommended, installed=installed, connected=connected,
        account_email=email,
    )


def _purge_expired_states() -> None:
    now = time.time()
    for state, (_u, _i, expires) in list(_PENDING_STATES.items()):
        if expires <= now:
            _PENDING_STATES.pop(state, None)


# --------------------------------------------------------------------------- #
# Catalog
# --------------------------------------------------------------------------- #
@router.get("", response_model=PredefinedMCPList)
def list_predefined_mcps(
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    ok, err = secret_backend_available(db)
    return PredefinedMCPList(
        items=[_status_for(db, current_user, e) for e in all_predefined()],
        oauth_configured=OAuthConfig.is_configured(),
        secrets_backend_available=ok,
        secrets_backend_error=err,
    )


# --------------------------------------------------------------------------- #
# Install / uninstall
# --------------------------------------------------------------------------- #
@router.post("/{mcp_id}/install", response_model=PredefinedMCPStatus)
def install_predefined_mcp(
    mcp_id: str,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    entry = get_predefined(mcp_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown predefined MCP.")

    existing = _find_user_mcp_row(db, current_user, entry)
    if existing:
        existing.active = True
        db.commit()
        db.refresh(existing)
        return _status_for(db, current_user, entry)

    row = DBMCP(
        name=entry.name,
        url=entry.url,
        icon=entry.icon,
        client_id=_unique_client_id(db, _slug(entry.id)),
        owner_user_id=current_user.id,
        type="user",
        active=True,
        authentication_type="oauth" if entry.oauth else "none",
        secret_ref=f"tenant:{secret_key_for(entry, 'access_token')}" if entry.oauth else None,
        secret_header_name="Authorization" if entry.oauth else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _status_for(db, current_user, entry)


@router.delete("/{mcp_id}", status_code=status.HTTP_204_NO_CONTENT)
def uninstall_predefined_mcp(
    mcp_id: str,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    entry = get_predefined(mcp_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown predefined MCP.")
    row = _find_user_mcp_row(db, current_user, entry)
    if row:
        db.delete(row)
        db.commit()


# --------------------------------------------------------------------------- #
# OAuth: authorize -> callback
# --------------------------------------------------------------------------- #
@router.get("/{mcp_id}/oauth/authorize", response_model=AuthorizeResponse)
def begin_oauth(
    mcp_id: str,
    current_user: DBUser = Depends(get_current_active_user),
):
    entry = get_predefined(mcp_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown predefined MCP.")
    if not entry.oauth:
        raise HTTPException(status_code=400, detail="This MCP does not use OAuth.")

    try:
        config = OAuthConfig.from_env()
    except GoogleOAuthError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    _purge_expired_states()
    state = _secrets.token_urlsafe(32)
    _PENDING_STATES[state] = (current_user.username, entry.id, time.time() + _STATE_TTL_SECONDS)
    scopes = entry.scopes.split() if entry.scopes else None
    return AuthorizeResponse(authorize_url=build_authorization_url(config, state, scopes=scopes))


def _html_page(title: str, message: str) -> HTMLResponse:
    body = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head>"
        "<body style='font-family:system-ui,sans-serif;display:flex;align-items:center;"
        "justify-content:center;height:100vh;margin:0;background:#0f172a;color:#e2e8f0'>"
        f"<div style='max-width:520px;text-align:center;padding:24px'>"
        f"<h2 style='margin:0 0 12px'>{title}</h2>"
        f"<p style='margin:0;opacity:.85'>{message}</p>"
        "<p style='margin-top:20px;opacity:.6;font-size:13px'>You can close this tab and return to the app.</p>"
        "</div></body></html>"
    )
    return HTMLResponse(content=body)


@router.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if error:
        return _html_page("Authorization cancelled", f"Google returned: {error}")
    if not code or not state:
        return _html_page("Invalid callback", "Missing code or state parameter.")

    _purge_expired_states()
    pending = _PENDING_STATES.pop(state, None)
    if not pending:
        return _html_page("Authorization expired", "The authorization session is invalid or expired. Please retry.")

    username, entry_id, _expires = pending
    entry = get_predefined(entry_id)
    if not entry:
        return _html_page("Unknown service", "The requested service is no longer available.")

    user = db.query(DBUser).filter(DBUser.username == username).first()
    if not user:
        return _html_page("Unknown user", "The authorizing account no longer exists.")

    try:
        config = OAuthConfig.from_env()
        tokens = exchange_code(config, code)
        tokens.account_email = fetch_user_email(tokens.access_token)
    except GoogleOAuthError as exc:
        return _html_page("Authorization failed", str(exc))

    try:
        set_tenant_secret(db, username, secret_key_for(entry, "access_token"), tokens.access_token)
        if tokens.refresh_token:
            set_tenant_secret(db, username, secret_key_for(entry, "refresh_token"), tokens.refresh_token)
        if tokens.expires_at is not None:
            set_tenant_secret(db, username, secret_key_for(entry, "expires_at"), str(tokens.expires_at))
        if tokens.scopes:
            set_tenant_secret(db, username, secret_key_for(entry, "scopes"), tokens.scopes)
        if tokens.account_email:
            set_tenant_secret(db, username, secret_key_for(entry, "account_email"), tokens.account_email)
    except SecretStoreError as exc:
        return _html_page("Token storage failed", str(exc))

    return _html_page("Connected", f"{entry.name} is now connected"
                      + (f" for {tokens.account_email}." if tokens.account_email else "."))


# --------------------------------------------------------------------------- #
# Disconnect
# --------------------------------------------------------------------------- #
@router.post("/{mcp_id}/disconnect")
def disconnect_predefined_mcp(
    mcp_id: str,
    current_user: DBUser = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    entry = get_predefined(mcp_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown predefined MCP.")

    for suffix in ("access_token", "refresh_token"):
        token = get_tenant_secret(db, current_user.username, secret_key_for(entry, suffix))
        if token:
            revoke_token(token)
            try:
                delete_tenant_secret(db, current_user.username, secret_key_for(entry, suffix))
            except SecretStoreError:
                pass
    for suffix in ("expires_at", "scopes", "account_email"):
        try:
            delete_tenant_secret(db, current_user.username, secret_key_for(entry, suffix))
        except SecretStoreError:
            pass

    return {"status": "disconnected", "id": entry.id}
