
"""Tests for the predefined MCP catalog + Google OAuth wiring.

Covers:
  * catalog integrity (Google Workspace entries, scopes, required APIs)
  * OAuthConfig.from_env validation + authorization URL shape
  * the install endpoint creating a personal MCP row with reference-only auth
  * token storage round-trip through the secret store (tenant-scoped)
  * the OAuth callback rejecting an unknown/expired state
"""
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.predefined_mcps import all_predefined, get_predefined, secret_key_for
from backend import google_oauth, secrets_store
from backend.routers import predefined_mcps as pm_router


# --------------------------------------------------------------------------- #
# Catalog
# --------------------------------------------------------------------------- #
def test_catalog_has_google_workspace_entries():
    ids = {m.id for m in all_predefined()}
    assert {"google_gmail", "google_drive", "google_calendar"} <= ids
    gmail = get_predefined("google_gmail")
    assert gmail.oauth and gmail.url.endswith("/mcp/v1self")
    assert "gmailmcp.googleapis.com" in gmail.required_apis
    assert secret_key_for(gmail, "access_token") == "mcp:google_gmail:access_token"


def test_every_google_entry_declares_scopes_and_apis():
    for entry in all_predefined():
        if not entry.oauth:
            continue
        assert entry.scopes.strip(), f"{entry.id} has no scopes"
        assert entry.required_apis, f"{entry.id} has no required_apis"
        assert entry.url.startswith("https://")


# --------------------------------------------------------------------------- #
# OAuth config / URL
# --------------------------------------------------------------------------- #
def test_oauth_config_requires_three_vars(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_REDIRECT_URI", raising=False)
    with pytest.raises(google_oauth.GoogleOAuthError):
        google_oauth.OAuthConfig.from_env()
    assert google_oauth.OAuthConfig.is_configured() is False


def test_authorization_url_shape(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "https://host/cb")
    cfg = google_oauth.OAuthConfig.from_env()
    url = google_oauth.build_authorization_url(cfg, "STATE123", scopes=["scope.a"])
    assert url.startswith(google_oauth.GOOGLE_AUTH_ENDPOINT)
    assert "client_id=cid" in url
    assert "state=STATE123" in url
    assert "access_type=offline" in url
    assert "prompt=consent" in url


# --------------------------------------------------------------------------- #
# Router: install + secret round-trip
# --------------------------------------------------------------------------- #
class _FakeBinding:
    """In-memory stand-in for a secret binding (tenant-scoped)."""
    is_locked = False

    def __init__(self):
        self.store = {}

    def set_secret(self, ref, value, *, tenant=None):
        self.store[(tenant, ref.key)] = value

    def get_secret(self, ref, *, tenant=None):
        return self.store.get((tenant, ref.key))

    def delete_secret(self, ref, *, tenant=None):
        return self.store.pop((tenant, ref.key), None) is not None


def _make_app(db, user):
    app = FastAPI()
    app.include_router(pm_router.router)
    app.dependency_overrides[pm_router.get_db] = lambda: db
    app.dependency_overrides[pm_router.get_current_active_user] = lambda: user
    return TestClient(app)


class _FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return list(self.rows)


class _FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.added = []
        self.committed = False

    def query(self, model):
        return _FakeQuery(self.rows)

    def add(self, obj):
        self.added.append(obj)
        self.rows.append(obj)      # make the new row visible to later queries

    def delete(self, obj):
        if obj in self.rows:
            self.rows.remove(obj)

    def commit(self):
        self.committed = True

    def refresh(self, obj):
        pass


def test_install_creates_personal_mcp_with_reference_auth(monkeypatch):
    binding = _FakeBinding()
    monkeypatch.setattr(secrets_store, "get_secrets_binding", lambda db: (binding, None))
    monkeypatch.setattr(pm_router, "secret_backend_available", lambda db: (True, None))

    user = types.SimpleNamespace(username="alice", id=1, is_admin=False)
    db = _FakeDB()
    client = _make_app(db, user)

    resp = client.post("/api/predefined-mcps/google_gmail/install")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["installed"] is True
    assert body["oauth"] is True

    assert db.added, "an MCP row should have been created"
    row = db.added[0]
    assert row.owner_user_id == user.id
    assert row.type == "user"
    assert row.authentication_type == "oauth"
    # reference-only: a pointer, never a literal credential
    assert row.secret_ref == "tenant:mcp:google_gmail:access_token"
    assert row.secret_header_name == "Authorization"
    assert not getattr(row, "authentication_key", None)


def test_token_roundtrip_is_tenant_scoped(monkeypatch):
    binding = _FakeBinding()
    monkeypatch.setattr(secrets_store, "get_secrets_binding", lambda db: (binding, None))
    db = _FakeDB()
    entry = get_predefined("google_gmail")

    secrets_store.set_tenant_secret(db, "alice", secret_key_for(entry, "access_token"), "tok-a")
    secrets_store.set_tenant_secret(db, "bob", secret_key_for(entry, "access_token"), "tok-b")

    assert secrets_store.get_tenant_secret(db, "alice", secret_key_for(entry, "access_token")) == "tok-a"
    assert secrets_store.get_tenant_secret(db, "bob", secret_key_for(entry, "access_token")) == "tok-b"
    assert secrets_store.get_tenant_secret(db, "carol", secret_key_for(entry, "access_token")) is None


def test_callback_rejects_unknown_state():
    db = _FakeDB()
    app = FastAPI()
    app.include_router(pm_router.router)
    app.dependency_overrides[pm_router.get_db] = lambda: db
    client = TestClient(app)

    resp = client.get("/api/predefined-mcps/oauth/callback", params={"code": "x", "state": "bogus"})
    assert resp.status_code == 200
    assert "expired" in resp.text.lower() or "invalid" in resp.text.lower()
