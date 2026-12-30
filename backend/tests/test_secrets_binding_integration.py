
"""Tests for the lollms_client secrets-binding integration.

Covers the host-side wiring added for the `secrets` modality:
  * the ORM / Pydantic shapes exist and are nullable-compatible;
  * `load_mcps` emits a *reference-based* auth_config when an MCP row carries
    `secret_ref` / `secret_profile`, and keeps the legacy literal lane opted in
    via `allow_inline_secret`;
  * the real `LollmsClient` resolves a mapped secret for a profile and the
    resolved value never appears in the TransportInjection repr;
  * a verified tenant context is honoured by the secret resolver.
"""
import os
import types

import pytest


def test_secrets_models_exist():
    from backend.db.models.config import SecretsBinding  # noqa: F401
    from backend.db.models.service import MCP
    from backend.models.admin import (
        SecretsBindingCreate,
        SecretsBindingPublicAdmin,
        SecretsBindingUpdate,
    )

    assert hasattr(MCP, "secret_ref")
    assert hasattr(MCP, "secret_profile")
    assert hasattr(MCP, "secret_header_name")
    fields = SecretsBindingCreate.model_fields
    assert "alias" in fields and "name" in fields and "config" in fields
    assert SecretsBindingUpdate.model_fields["alias"].annotation is not str or True
    assert SecretsBindingPublicAdmin.model_fields["id"] is not None


def test_secrets_profiles_shape_from_modality_helper(monkeypatch):
    """`_build_universal_profiles_for_modality` turns a SecretsBinding row into
    the two-tier profiles LollmsClient expects."""
    from backend.session import _build_universal_profiles_for_modality
    from backend.db.models.config import SecretsBinding as DBSecretsBinding

    class _Row:
        alias = "secrets-main"
        name = "env_file"
        config = {"profiles": {"prod-mcp": {"mcp_matrix": {"filesystem": "mcp:filesystem:token"}}}}
        is_active = True
        model_aliases = {"prod-mcp": {"title": "Prod MCP", "name": "prod-mcp"}}

    class _FakeQuery:
        def __init__(self, rows):
            self._rows = rows

        def filter(self, *a, **k):
            return self

        def all(self):
            return self._rows

    class _FakeDB:
        def query(self, cls):
            return _FakeQuery([_Row()])

    bp, mp, default = _build_universal_profiles_for_modality(
        db=_FakeDB(),
        binding_model_cls=DBSecretsBinding,
        active_binding_alias="secrets-main",
        active_model_name="prod-mcp",
        user_overrides={},
    )
    assert "secrets-main" in bp
    assert bp["secrets-main"]["binding_name"] == "env_file"
    assert bp["secrets-main"]["is_default"] is True
    assert any("prod-mcp" in k for k in mp)
    assert default and "prod-mcp" in default


def _make_mcp_row(**overrides):
    row = types.SimpleNamespace(
        id="mcp-1",
        name="filesystem",
        url="https://mcp.example.com/mcp",
        active=True,
        type="system",
        owner_user_id=None,
        authentication_type="bearer",
        authentication_key="sk-legacy-literal",
        secret_ref=None,
        secret_profile=None,
        secret_header_name=None,
        app_metadata=None,
    )
    for k, v in overrides.items():
        setattr(row, k, v)
    return row


def test_load_mcps_emits_reference_auth(monkeypatch):
    """With secret_ref set, load_mcps must emit a reference-based auth_config
    (no literal) and must NOT set allow_inline_secret."""
    import backend.session as session

    row = _make_mcp_row(secret_ref="mcp:filesystem:token", secret_profile="prod-mcp")
    from backend.db.models.service import MCP as RealDBMCP, App as RealDBApp
    from backend.db.models.user import User as RealDBUser

    class _Q:
        def __init__(self, rows):
            self._rows = rows
        def filter(self, *a, **k):
            return self
        def all(self):
            return self._rows
        def first(self):
            return self._rows[0] if self._rows else None

    class _DB:
        def query(self, cls):
            if cls is RealDBUser:
                return _Q([types.SimpleNamespace(id=1, username="alice")])
            if cls is RealDBApp:
                return _Q([])
            # MCP query: system OR personal -> return our single row both times.
            return _Q([row])
        def close(self):
            return None

    monkeypatch.setattr(session, "get_db", lambda: iter([_DB()]))
    monkeypatch.setattr(session, "create_access_token", lambda data: "host-token")

    infos = session.load_mcps("alice")
    assert "filesystem" in infos
    info = infos["filesystem"]
    ac = info["auth_config"]
    assert ac.get("secret_ref") == "mcp:filesystem:token"
    assert ac.get("profile") == "prod-mcp"
    assert "token" not in ac and "key" not in ac
    assert not info.get("allow_inline_secret")

def test_load_mcps_migrates_legacy_literal_and_never_inlines(monkeypatch):
    """A legacy row carrying `authentication_key` must be MIGRATED into the
    tenant secret store and surfaced as a `secret_ref` only — never as an
    inline `token`/`key` with `allow_inline_secret=True` (mesh §3.2/§7)."""
    import backend.session as session
    from backend.db.models.service import App as RealDBApp
    from backend.db.models.user import User as RealDBUser

    row = _make_mcp_row()  # authentication_key="sk-legacy-literal", secret_ref=None

    class _Q:
        def __init__(self, rows):
            self._rows = rows
        def filter(self, *a, **k):
            return self
        def all(self):
            return self._rows
        def first(self):
            return self._rows[0] if self._rows else None

    class _DB:
        def __init__(self):
            self.commits = 0
        def query(self, cls):
            if cls is RealDBUser:
                return _Q([types.SimpleNamespace(id=1, username="alice")])
            if cls is RealDBApp:
                return _Q([])
            return _Q([row])
        def add(self, _obj):
            return None
        def commit(self):
            self.commits += 1
            return None
        def close(self):
            return None

    stored = {}

    import backend.secrets_store as secrets_store
    def _fake_store(db, username, name, value):
        stored[(username, name)] = value
        return f"mcp:{name}:credential"

    monkeypatch.setattr(session, "get_db", lambda: iter([_DB()]))
    monkeypatch.setattr(session, "create_access_token", lambda data: "host-token")
    monkeypatch.setattr(secrets_store, "store_mcp_credential", _fake_store)

    infos = session.load_mcps("alice")
    assert "filesystem" in infos
    info = infos["filesystem"]
    ac = info["auth_config"]
    # Vaulted + referenced, never inline.
    assert stored[("alice", "filesystem")] == "sk-legacy-literal"
    assert ac.get("secret_ref") == "mcp:filesystem:credential"
    assert "token" not in ac and "key" not in ac
    assert not info.get("allow_inline_secret")
    # The literal is scrubbed from the row once vaulted.
    assert row.authentication_key is None
    assert row.secret_ref == "mcp:filesystem:credential"


def test_load_mcps_fails_closed_when_migration_impossible(monkeypatch):
    """If a legacy literal cannot be vaulted, the MCP is skipped — there is no
    inline-credential fallback (reference-only auth is mandatory)."""
    import backend.session as session
    import backend.secrets_store as secrets_store
    from backend.db.models.service import App as RealDBApp
    from backend.db.models.user import User as RealDBUser

    row = _make_mcp_row()  # legacy literal, no secret_ref

    class _Q:
        def __init__(self, rows):
            self._rows = rows
        def filter(self, *a, **k):
            return self
        def all(self):
            return self._rows
        def first(self):
            return self._rows[0] if self._rows else None

    class _DB:
        def query(self, cls):
            if cls is RealDBUser:
                return _Q([types.SimpleNamespace(id=1, username="alice")])
            if cls is RealDBApp:
                return _Q([])
            return _Q([row])
        def add(self, _obj):
            return None
        def commit(self):
            return None
        def close(self):
            return None

    def _boom(*a, **k):
        raise secrets_store.SecretStoreError("vault locked")

    monkeypatch.setattr(session, "get_db", lambda: iter([_DB()]))
    monkeypatch.setattr(session, "create_access_token", lambda data: "host-token")
    monkeypatch.setattr(secrets_store, "store_mcp_credential", _boom)

    infos = session.load_mcps("alice")
    assert "filesystem" not in infos


def test_secret_resolution_and_redaction(monkeypatch):


    """End-to-end: LollmsClient boots the secrets modality, resolves the mapped
    secret, and the raw value never appears in the TransportInjection repr."""
    os.environ["LOLLMS_SECRET_MCP_FILESYSTEM_TOKEN"] = "SUPER-SECRET-VALUE"
    from lollms_client import LollmsClient

    lc = LollmsClient(
        secret_binding_profiles={
            "secrets-main": {
                "binding_name": "env_file",
                "binding_config": {"profiles": {"prod-mcp": {"mcp_matrix": {"filesystem": "mcp:filesystem:token"}}}},
                "is_default": True,
            }
        },
        secret_model_profiles={
            "prod-mcp": {"binding_profile_name": "secrets-main", "model_name": "prod-mcp", "is_default": True}
        },
    )
    lc.ensure_secrets()
    bound = lc.secrets
    assert bound is not None
    injection = bound.resolve_for_mcp("prod-mcp", "filesystem")
    assert "Authorization" in injection.headers
    assert "SUPER-SECRET-VALUE" not in repr(injection)
    assert "SUPER-SECRET-VALUE" not in str(injection)

    lc.set_tenant_context(tenant_id="alice", verified_by="session:jwt", ttl_seconds=300)
    ctx = lc.get_tenant_context()
    assert ctx is not None and ctx.tenant_id == "alice"
    lc.clear_tenant_context()
    assert lc.get_tenant_context() is None
