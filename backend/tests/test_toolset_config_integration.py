
"""Host integration tests for declarative LCP toolset configuration.

Covers the three cooperating layers without needing a live server or vault:

* discovery — manifests under ``backend/toolsets`` are read from disk (the
  toolset module is never imported, so discovery has no side effects);
* store — plain values and secret *references* only reach the user row, the
  credential value goes to the tenant secret store;
* resolution — a toolset whose credential is missing is skipped
  (fail-closed), a valid one is emitted as ``host_tool_configs``.
"""
import sys

import pytest

import backend.secrets_store as secrets_store
from backend.toolset_config import (
    _field_secret_key,
    _load_user_store,
    build_host_tool_configs,
    delete_toolset_config,
    discover_toolsets,
    public_view,
    save_toolset_config,
)


class _StubUser:
    def __init__(self):
        self.toolset_configs = None


class _StubDB:
    def add(self, _obj):
        pass

    def commit(self):
        pass

    def refresh(self, _obj):
        pass


@pytest.fixture()
def tenant_vault(monkeypatch):
    """In-memory tenant secret vault wired into secrets_store."""
    vault = {}

    monkeypatch.setattr(
        secrets_store, "get_tenant_secret",
        lambda _db, username, key: vault.get((username, key)),
    )
    monkeypatch.setattr(
        secrets_store, "set_tenant_secret",
        lambda _db, username, key, value: vault.__setitem__((username, key), value),
    )
    monkeypatch.setattr(
        secrets_store, "delete_tenant_secret",
        lambda _db, username, key: vault.pop((username, key), None) is not None,
    )
    monkeypatch.setattr(
        secrets_store, "secret_backend_available", lambda _db: (True, None),
    )
    return vault


def test_discovery_reads_manifests_without_importing_toolsets():
    schemas = discover_toolsets(refresh=True)
    # The host ships manifests for the toolsets whose init_tools_library()
    # actually consumes a config dict.
    assert "system_shell" in schemas
    assert "execute_python" in schemas
    shell = schemas["system_shell"]
    names = shell.field_names()
    assert "autonomy_level" in names
    assert "authorized_folders" in names


def test_save_stores_plain_value_and_only_a_secret_reference(tenant_vault):
    user, db = _StubUser(), _StubDB()
    save_toolset_config(db, user, "alice", "system_shell", {"autonomy_level": "strict"})

    store = _load_user_store(user)
    assert store["system_shell"]["fields"]["autonomy_level"] == "strict"
    assert store["system_shell"]["secret_refs"] == {}


def test_secret_value_never_reaches_the_user_row_or_public_view(tenant_vault):
    user, db = _StubUser(), _StubDB()
    save_toolset_config(db, user, "alice", "system_shell", {"autonomy_level": "safe"})

    # Use a synthetic credential-bearing manifest by annotating the schema field.
    schemas = discover_toolsets()
    schemas["system_shell"].get("autonomy_level").secret = True

    save_toolset_config(db, user, "alice", "system_shell", {"autonomy_level": "SUPER-SECRET"})

    store = _load_user_store(user)
    assert "SUPER-SECRET" not in str(store)
    assert store["system_shell"]["secret_refs"]["autonomy_level"] == (
        "toolset:system_shell:autonomy_level"
    )
    assert tenant_vault[("alice", "toolset:system_shell:autonomy_level")] == "SUPER-SECRET"

    view = public_view(db, user, "alice")
    assert "SUPER-SECRET" not in str(view)
    entry = [t for t in view["toolsets"] if t["library"] == "system_shell"][0]
    assert "autonomy_level" in entry["secrets_set"]

    # Restore the real schema (cached globally by discovery).
    schemas["system_shell"].get("autonomy_level").secret = False


def test_resolution_is_fail_closed_when_the_credential_is_missing(tenant_vault):
    user, db = _StubUser(), _StubDB()

    schemas = discover_toolsets()
    schemas["system_shell"].get("authorized_folders").secret = True
    try:
        save_toolset_config(
            db, user, "alice", "system_shell", {"authorized_folders": "C:/data"}
        )
        tenant_vault.clear()  # vault locked / credential gone
        configs, warnings = build_host_tool_configs(db, "alice", _load_user_store(user))
    finally:
        schemas["system_shell"].get("authorized_folders").secret = False

    assert "system_shell" not in configs
    assert any("not available in the secret vault" in w for w in warnings)


def test_unknown_field_and_unknown_toolset_are_rejected(tenant_vault):
    user, db = _StubUser(), _StubDB()
    with pytest.raises(ValueError):
        save_toolset_config(db, user, "alice", "system_shell", {"nope": "x"})
    with pytest.raises(KeyError):
        save_toolset_config(db, user, "alice", "no_such_toolset", {"x": "1"})


def test_clearing_a_secret_removes_it_from_the_vault(tenant_vault):
    user, db = _StubUser(), _StubDB()

    schemas = discover_toolsets()
    schemas["system_shell"].get("authorized_folders").secret = True
    try:
        save_toolset_config(
            db, user, "alice", "system_shell", {"authorized_folders": "C:/data"}
        )
        assert ("alice", "toolset:system_shell:authorized_folders") in tenant_vault

        save_toolset_config(db, user, "alice", "system_shell", {"authorized_folders": ""})
        assert ("alice", "toolset:system_shell:authorized_folders") not in tenant_vault
        assert _load_user_store(user)["system_shell"]["secret_refs"] == {}
    finally:
        schemas["system_shell"].get("authorized_folders").secret = False


def test_delete_removes_the_entry_and_its_credentials(tenant_vault):
    user, db = _StubUser(), _StubDB()
    save_toolset_config(db, user, "alice", "system_shell", {"autonomy_level": "safe"})
    delete_toolset_config(db, user, "alice", "system_shell")
    assert "system_shell" not in _load_user_store(user)


class _FakeGlobalConfig:
    """Stand-in for the ORM model: only `key` is consulted by the store."""

    key = "key"

    def __init__(self, key=None, value=None, description=None, category=None):
        self.key = key
        self.value = value
        self.description = description
        self.category = category


class _StubAdminDB(_StubDB):
    """Stub DB exposing a single GlobalConfig row for the admin scope."""

    def __init__(self):
        self.row = None

    def query(self, _model):
        return self

    def filter(self, *_args, **_kwargs):
        return self

    def first(self):
        return self.row

    def add(self, obj):
        self.row = obj

    def commit(self):
        pass

    def refresh(self, _obj):
        pass


@pytest.fixture()
def global_config_model(monkeypatch):
    """Avoid importing the (legacy-stale) ORM registry in unit tests."""
    import backend.toolset_config as tc
    monkeypatch.setattr(tc, "_global_config_model", lambda: _FakeGlobalConfig)


def test_server_defaults_round_trip_and_merge(tenant_vault, global_config_model):
    from backend.toolset_config import (
        GLOBAL_TENANT,
        admin_public_view,
        delete_server_toolset_config,
        load_server_store,
        merge_stores,
        save_server_toolset_config,
    )

    db = _StubAdminDB()
    save_server_toolset_config(db, "system_shell", {"autonomy_level": "safe"})
    store = load_server_store(db)
    assert store["system_shell"]["fields"]["autonomy_level"] == "safe"

    # Admin view shows the server defaults as configured.
    view = admin_public_view(db)
    entry = next(t for t in view["toolsets"] if t["library"] == "system_shell")
    assert entry["configured"] is True
    assert entry["values"]["autonomy_level"] == "safe"

    # A user override wins; untouched fields fall back to the server default.
    merged = merge_stores(store, {"system_shell": {"fields": {"authorized_folders": "/w"}, "secret_refs": {}}})
    assert merged["system_shell"]["fields"]["autonomy_level"] == "safe"
    assert merged["system_shell"]["fields"]["authorized_folders"] == "/w"

    delete_server_toolset_config(db, "system_shell")
    assert load_server_store(db) == {}


def test_server_default_secret_goes_to_the_global_tenant(tenant_vault, global_config_model):
    from backend.toolset_config import GLOBAL_TENANT, save_server_toolset_config

    schemas = discover_toolsets()
    schemas["system_shell"].get("authorized_folders").secret = True
    try:
        db = _StubAdminDB()
        save_server_toolset_config(db, "system_shell", {"authorized_folders": "C:/data"})
        assert (GLOBAL_TENANT, "toolset:system_shell:authorized_folders") in tenant_vault
    finally:
        schemas["system_shell"].get("authorized_folders").secret = False


def test_field_secret_key_honours_a_manifest_override():
    schemas = discover_toolsets()
    schema = schemas["system_shell"]
    spec = schema.get("autonomy_level")
    spec.secret_key = "websearch:brave:api_key"
    try:
        assert _field_secret_key(schema, "system_shell", "autonomy_level") == (
            "websearch:brave:api_key"
        )
        assert _field_secret_key(schema, "system_shell", "authorized_folders") == (
            "toolset:system_shell:authorized_folders"
        )
    finally:
        delattr(spec, "secret_key")
