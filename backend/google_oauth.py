
"""Google OAuth 2.0 (authorization-code) helper for predefined MCPs.

Operator-owned configuration (never committed):

    GOOGLE_CLIENT_ID      public id of the deployment's OAuth Web Client
    GOOGLE_CLIENT_SECRET  its secret
    GOOGLE_REDIRECT_URI   the fully-qualified callback URL registered in GCP
    GOOGLE_MCP_SCOPES     optional space-separated scope override

Only stdlib is used (urllib / json / time) so the module has zero extra
dependencies. The tokens returned here are *material*: the caller stores them
in the secret subsystem and nowhere else (see ``backend.secrets_store``).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"

DEFAULT_SCOPES = ("https://www.googleapis.com/auth/gmail.readonly",
                  "https://www.googleapis.com/auth/userinfo.email")


class GoogleOAuthError(RuntimeError):
    """Raised when the deployment is not configured or Google refuses."""


@dataclass
class TokenSet:
    access_token: str
    refresh_token: Optional[str] = None
    expires_at: Optional[int] = None          # UTC epoch seconds
    scopes: str = ""
    account_email: Optional[str] = None

    @property
    def is_expired(self, margin_seconds: int = 60) -> bool:
        return bool(self.expires_at) and time.time() >= (self.expires_at - margin_seconds)


@dataclass
class OAuthConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    scopes: List[str] = field(default_factory=lambda: list(DEFAULT_SCOPES))

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "OAuthConfig":
        src = env if env is not None else os.environ
        client_id = (src.get("GOOGLE_CLIENT_ID") or "").strip()
        client_secret = (src.get("GOOGLE_CLIENT_SECRET") or "").strip()
        redirect_uri = (src.get("GOOGLE_REDIRECT_URI") or "").strip()
        missing = [k for k, v in (("GOOGLE_CLIENT_ID", client_id),
                                  ("GOOGLE_CLIENT_SECRET", client_secret),
                                  ("GOOGLE_REDIRECT_URI", redirect_uri)) if not v]
        if missing:
            raise GoogleOAuthError(
                "Google OAuth is not configured on this deployment; missing: "
                + ", ".join(missing)
            )
        override = (src.get("GOOGLE_MCP_SCOPES") or "").strip()
        scopes = override.split() if override else list(DEFAULT_SCOPES)
        return cls(client_id=client_id, client_secret=client_secret,
                   redirect_uri=redirect_uri, scopes=scopes)

    @staticmethod
    def is_configured(env: Optional[Dict[str, str]] = None) -> bool:
        try:
            OAuthConfig.from_env(env)
            return True
        except GoogleOAuthError:
            return False


def build_authorization_url(config: OAuthConfig, state: str,
                            scopes: Optional[List[str]] = None) -> str:
    """Build the consent URL (``access_type=offline`` + ``prompt=consent``)."""
    query = urlencode({
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes or config.scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    })
    return f"{GOOGLE_AUTH_ENDPOINT}?{query}"


def _post_form(url: str, payload: Dict[str, str]) -> Dict[str, Any]:
    data = urlencode(payload).encode("utf-8")
    req = Request(url, data=data, headers={
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    })
    try:
        with urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        raise GoogleOAuthError(f"Google token endpoint error {exc.code}: {detail}") from exc
    except URLError as exc:
        raise GoogleOAuthError(f"Google token endpoint unreachable: {exc}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise GoogleOAuthError(f"Invalid JSON from Google: {body[:200]}") from exc


def exchange_code(config: OAuthConfig, code: str) -> TokenSet:
    """Authorisation-code grant -> TokenSet."""
    data = _post_form(GOOGLE_TOKEN_ENDPOINT, {
        "code": code,
        "client_id": config.client_id,
        "client_secret": config.client_secret,
        "redirect_uri": config.redirect_uri,
        "grant_type": "authorization_code",
    })
    return _token_set_from_response(data)


def refresh_access_token(config: OAuthConfig, refresh_token: str) -> TokenSet:
    """Refresh-token grant -> fresh TokenSet (refresh_token preserved)."""
    data = _post_form(GOOGLE_TOKEN_ENDPOINT, {
        "refresh_token": refresh_token,
        "client_id": config.client_id,
        "client_secret": config.client_secret,
        "grant_type": "refresh_token",
    })
    token_set = _token_set_from_response(data)
    if not token_set.refresh_token:
        token_set.refresh_token = refresh_token
    return token_set


def _token_set_from_response(data: Dict[str, Any]) -> TokenSet:
    access_token = data.get("access_token")
    if not access_token:
        raise GoogleOAuthError(f"No access_token in Google response: {data}")
    expires_in = data.get("expires_in")
    try:
        expires_at = int(time.time() + int(expires_in)) if expires_in else None
    except (ValueError, TypeError):
        expires_at = None
    return TokenSet(
        access_token=access_token,
        refresh_token=data.get("refresh_token"),
        expires_at=expires_at,
        scopes=data.get("scope") or "",
    )


def fetch_user_email(access_token: str) -> Optional[str]:
    """Best-effort read of the authorised account's e-mail via userinfo."""
    req = Request(GOOGLE_USERINFO_ENDPOINT,
                  headers={"Authorization": f"Bearer {access_token}",
                           "Accept": "application/json"})
    try:
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("email")
    except (HTTPError, URLError, json.JSONDecodeError, TimeoutError):
        return None


def revoke_token(token: str) -> bool:
    """Revoke an access or refresh token at Google (disconnect flow)."""
    if not token:
        return False
    try:
        _post_form(GOOGLE_REVOKE_ENDPOINT, {"token": token})
        return True
    except GoogleOAuthError:
        return False
