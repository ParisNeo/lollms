
"""Host access layer to the lollms_client secrets subsystem.

Predefined MCPs (Google Workspace OAuth, …) keep their per-user credentials in
the *secret subsystem* — the host never writes a token to the database or to a
log line. This module resolves the active secret binding (a `SecretsBinding`
row, auto-creating a default encrypted `vault_file` binding when none exists)
and exposes tenant-scoped read/write/delete helpers keyed by username.

Note the multi-user detail: the vault supports a native `tenant=` prefix, so
every helper passes the *verified session username* — never a value supplied by
the model or a tool call.
"""
from __future__ import annotations

import os
from pathlib import Path
from threading import Lock
from typing import Optional, Tuple

from ascii_colors import ASCIIColors
from sqlalchemy.orm import Session

from backend.db.models.config import SecretsBinding as DBSecretsBinding

_BINDING_CACHE: dict[str, object] = {}
_CACHE_LOCK = Lock()

_DEFAULT_VAULT_ALIAS = "default_vault"


class SecretStoreError(RuntimeError):
    """Raised when the secret backend is unavailable or locked."""


def _default_vault_path() -> str:
    """Resolve the host-local vault file path (outside the repo tree)."""
    env_path = (os.environ.get("LOLLMS_SECRET_VAULT_PATH") or "").strip()
    if env_path:
        return env_path
    try:
        from backend.config import get_config_dir  # local import: avoid cycles
        base = Path(get_config_dir())
    except Exception:
        base = Path.home() / ".lollms"
    return str(base / "secrets" / "vault.bin")


def _ensure_default_binding_row(db: Session) -> DBSecretsBinding:
    """Return the active secrets binding row, creating a vault_file one if needed."""
    row = (db.query(DBSecretsBinding)
             .filter(DBSecretsBinding.is_active == True)  # noqa: E712
             .order_by(DBSecretsBinding.id.asc())
             .first())
    if row:
        return row
    row = DBSecretsBinding(
        alias=_DEFAULT_VAULT_ALIAS,
        name="vault_file",
        config={"vault_path": _default_vault_path()},
        is_active=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _build_and_cache_binding(row: DBSecretsBinding):
    """Instantiate (or reuse) the secret binding for this row's backend+config."""
    from lollms_client.secret_bindings import LollmsSecretBindingManager

    config = dict(row.config or {}) if isinstance(row.config, dict) else {}
    cache_key = f"{row.name}:{row.config!r}"
    with _CACHE_LOCK:
        cached = _BINDING_CACHE.get(cache_key)
        if cached is not None:
            return cached
        manager = LollmsSecretBindingManager()
        binding = manager.create_binding(binding_name=row.name, **config)
        if binding is None:
            raise SecretStoreError(
                f"Unknown secret binding backend '{row.name}'."
            )
        _BINDING_CACHE[cache_key] = binding
        return binding


def get_secrets_binding(db: Session):
    """Resolve the active secret binding, unlocked when possible.

    Returns a 2-tuple ``(binding, unlock_error)``. ``unlock_error`` is ``None``
    when the binding is usable; otherwise it carries a human-readable reason
    (e.g. the vault needs ``LOLLMS_VAULT_PASSPHRASE``).
    """
    row = _ensure_default_binding_row(db)
    binding = _build_and_cache_binding(row)

    if getattr(binding, "is_locked", False):
        passphrase = (os.environ.get("LOLLMS_VAULT_PASSPHRASE") or "").strip()
        if passphrase:
            ok = binding.unlock(passphrase=passphrase)
            if ok:
                return binding, None
            return binding, "Vault unlock failed (bad LOLLMS_VAULT_PASSPHRASE?)."
        if binding.__class__.__name__ != "VaultFileSecretBinding":
            # env_file / os_keyring are unlocked by construction.
            return binding, None
        return binding, (
            "The secret vault is locked. Set the LOLLMS_VAULT_PASSPHRASE "
            "environment variable on the server so OAuth tokens can be stored."
        )
    return binding, None


def _ref(key: str):
    from lollms_client.secret_bindings import SecretRef
    return SecretRef(key=key, scope="tenant")


def set_tenant_secret(db: Session, username: str, key: str, value: str) -> None:
    binding, err = get_secrets_binding(db)
    if err:
        raise SecretStoreError(err)
    binding.set_secret(_ref(key), value, tenant=username)


def get_tenant_secret(db: Session, username: str, key: str) -> Optional[str]:
    binding, err = get_secrets_binding(db)
    if err:
        ASCIIColors.warning(f"[secrets_store] {err}")
        return None
    return binding.get_secret(_ref(key), tenant=username)


def delete_tenant_secret(db: Session, username: str, key: str) -> bool:
    binding, err = get_secrets_binding(db)
    if err:
        raise SecretStoreError(err)
    try:
        return bool(binding.delete_secret(_ref(key), tenant=username))
    except PermissionError as exc:
        raise SecretStoreError(str(exc)) from exc

def store_mcp_credential(db: Session, username: str, mcp_name: str,
                         value: str) -> str:
    """Persist an MCP credential in the tenant secret store, return its ref.

    The mesh contract (lollms_client LOLLMS_MESH_ARCHITECTURE §3.2) forbids a
    literal credential on a service row or in an MCP manifest: rows carry a
    *reference* only, resolved at transport time. This writes the value into
    the tenant-scoped vault and returns the canonical ``secret_ref`` string the
    host stores on the row.
    """
    safe_name = "".join(ch if (ch.isalnum() or ch in "-_") else "_"
                        for ch in (mcp_name or "mcp")).strip("_") or "mcp"
    key = f"mcp:{safe_name}:credential"
    set_tenant_secret(db, username, key, value)
    return key


def secret_backend_available(db: Session) -> Tuple[bool, Optional[str]]:


    """Non-throwing check used by UI status endpoints."""
    try:
        _binding, err = get_secrets_binding(db)
        return (err is None), err
    except Exception as exc:  # pragma: no cover - defensive
        return False, str(exc)
