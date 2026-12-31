
"""Per-user declarative configuration for LCP toolsets (host integration).

LCP toolsets declare their configurable parameters via `CONFIG_SCHEMA` /
`CONFIG_MODEL` / `get_config_schema()` (see lollms_client
`tools_bindings/lcp/tool_config.py`). This module is the host side:

* discovers the LCP toolsets available to the host and their schemas;
* stores each user's *plain* values and *secret references* in
  `users.toolset_configs` — credentials never land in the database: only the
  secret key (a reference) is stored, the value lives in the tenant-scoped
  secret vault (`backend.secrets_store`);
* resolves the referenced secrets at client-build time (tenant = verified
  username) and emits the `host_tool_configs` dict handed to the LCP binding.

Fail-closed rule: a required secret that cannot be resolved (vault locked,
missing credential) keeps the whole toolset out of `host_tool_configs` and is
reported in `warnings` — a toolset is never initialised with a blank
credential. Soft rule: an invalid plain value is reported and skipped the
same way (the LCP binding's own `_validate_tool_config` is a soft pass-through,
so a broken config would otherwise reach `init_tools_library`).

Security rules (mirrors the LCP guide §9):
* credential fields (`secret=True` in the schema) are written with
  `set_tenant_secret` and only their key is stored;
* `build_host_tool_configs` returns *resolved* credentials — callers must not
  log or persist it;
* `public_view` redacts every secret value.
"""
from __future__ import annotations

import copy
import json
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from ascii_colors import ASCIIColors

# Host-side cache of discovered toolset schemas: {library: ToolConfigSchema}
_SCHEMA_CACHE: Dict[str, Any] = {}
_SCHEMA_CACHE_LOCK = threading.Lock()

# Safe library identifier: a directory stem, used as a dict key and a vault
# secret-key component.
_SAFE_LIB_RE = re.compile(r"[^a-zA-Z0-9_\-]+")


def _safe_library(library: str) -> str:
    """Normalise a toolset library name into a safe identifier."""
    cleaned = _SAFE_LIB_RE.sub("_", (library or "").strip()).strip("_")
    return cleaned or "toolset"


def _secret_key_for(library: str, field: str) -> str:
    """Canonical tenant-vault key for one credential field of a toolset."""
    return f"toolset:{_safe_library(library)}:{field}"


def _field_secret_key(schema, library: str, field_name: str) -> str:
    """Resolve the vault key for a credential field.

    A manifest may pin the key with ``secret_key`` when the toolset reads its
    credential under its own convention (e.g. ``websearch:brave:api_key``).
    """
    for spec in getattr(schema, "fields", []) or []:
        if spec.name == field_name:
            key = getattr(spec, "secret_key", None)
            if key:
                return str(key)
            break
    return _secret_key_for(library, field_name)


# ── Toolset / schema discovery ───────────────────────────────────────────────


# Where the host keeps its per-toolset config manifests (`<library>.json`).
# A manifest declares which parameters a toolset accepts so the WebUI can
# configure it without importing — and possibly running the side effects of —
# the toolset module. Importing every TOOLS.py is unsafe here: several pull
# optional dependencies through pipmaster at import time.
def _host_manifest_folder():
    import os
    from pathlib import Path

    override = (os.environ.get("LOLLMS_TOOLSET_MANIFEST_FOLDER") or "").strip()
    if override:
        return Path(override)
    return Path(__file__).parent / "toolsets"


def _installed_tools_folders() -> List[str]:
    """Locate the LCP tools folders *without importing* lollms_client.

    Importing the package can trigger a runtime pip install of optional
    dependencies (pipmaster) — unacceptable during discovery. We resolve the
    distribution path instead.
    """
    import os
    from pathlib import Path

    folders: List[str] = []
    try:
        from importlib.metadata import distribution

        dist = distribution("lollms_client")
        root = Path(dist.locate_file("lollms_client/tools_bindings/lcp/default_tools"))
        if root.is_dir():
            folders.append(str(root))
    except Exception:
        # Fallback: sibling source checkout (developer layout) — no import.
        sibling = Path(os.getcwd()).parent / "lollms_client" / "src" / "lollms_client" / "tools_bindings" / "lcp" / "default_tools"
        if sibling.is_dir():
            folders.append(str(sibling))

    host_folder = (os.environ.get("LOLLMS_HOST_TOOLS_FOLDER") or "").strip()
    if host_folder and Path(host_folder).is_dir():
        folders.append(host_folder)
    return folders


def _schema_from_manifest(library: str, manifest: Dict[str, Any]):
    """Build a ToolConfigSchema from a host manifest.

    In addition to the LCP field keys (``name``/``type``/``default``/
    ``required``/``description``/``secret``) a manifest field may pin the
    tenant-vault key with ``secret_key`` (used when the toolset reads its
    credential under its own key convention). ``secret_key`` is a host-only
    extension: it is attached to the normalised field spec and never emitted
    by ``ToolConfigSchema.to_dict()``.
    """
    from lollms_client.tools_bindings.lcp.tool_config import schema_from_dict

    schema_dict = manifest.get("schema") if isinstance(manifest.get("schema"), dict) else manifest
    if not isinstance(schema_dict, dict):
        return None
    if "fields" not in schema_dict and "properties" not in schema_dict:
        return None
    schema = schema_from_dict(library, schema_dict)

    raw_fields = schema_dict.get("fields") if isinstance(schema_dict.get("fields"), list) else []
    for raw in raw_fields:
        if not isinstance(raw, dict) or not raw.get("name"):
            continue
        secret_key = raw.get("secret_key")
        if secret_key:
            spec = schema.get(str(raw["name"]))
            if spec is not None:
                setattr(spec, "secret_key", str(secret_key))
    return schema


def discover_toolsets(refresh: bool = False) -> Dict[str, Any]:
    """Map ``{library: ToolConfigSchema}`` for every *declared* configurable toolset.

    Source of truth = the host manifest folder (``backend/toolsets/<library>.json``
    or ``LOLLMS_TOOLSET_MANIFEST_FOLDER``). Manifests are read from disk and
    never execute the toolset module, so discovery is fast and side-effect free.

    Only toolset libraries that actually exist in an installed LCP tools folder
    are exposed (a manifest for a toolset that is not installed is ignored).
    """
    with _SCHEMA_CACHE_LOCK:
        if _SCHEMA_CACHE and not refresh:
            return dict(_SCHEMA_CACHE)

        import json
        from pathlib import Path

        manifest_dir = _host_manifest_folder()
        available_dirs = set()
        for folder in _installed_tools_folders():
            root = Path(folder)
            if root.is_dir():
                available_dirs.update(p.name for p in root.iterdir() if p.is_dir())

        found: Dict[str, Any] = {}
        if manifest_dir.is_dir():
            for path in sorted(manifest_dir.glob("*.json")):
                lib_name = _safe_library(path.stem)
                if available_dirs and path.stem not in available_dirs and lib_name not in available_dirs:
                    continue
                try:
                    manifest = json.loads(path.read_text(encoding="utf-8"))
                except Exception as exc:
                    ASCIIColors.warning(f"[toolsets] invalid manifest '{path.name}': {exc}")
                    continue
                schema = _schema_from_manifest(lib_name, manifest)
                if schema is not None and schema.fields:
                    found[lib_name] = schema
        _SCHEMA_CACHE.clear()
        _SCHEMA_CACHE.update(found)
        return dict(_SCHEMA_CACHE)


# ── Per-user store (users.toolset_configs) ───────────────────────────────────


def _load_user_store(db_user: Any) -> Dict[str, Dict[str, Any]]:
    raw = getattr(db_user, "toolset_configs", None)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = None
    if not isinstance(raw, dict):
        return {}
    # Normalise: {library: {"fields": {...}, "secret_refs": {...}}}
    store: Dict[str, Dict[str, Any]] = {}
    for lib, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        store[_safe_library(lib)] = {
            "fields": dict(entry.get("fields") or {}),
            "secret_refs": dict(entry.get("secret_refs") or {}),
        }
    return store


def _save_user_store(db, db_user: Any, store: Dict[str, Dict[str, Any]]) -> None:
    # Re-assign (not mutate) so SQLAlchemy's JSON column change is detected.
    db_user.toolset_configs = copy.deepcopy(store)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)


def _drop_secret_keys(db, username: str, library: str, keep: Optional[set] = None) -> None:
    """Delete the tenant vault entries for a toolset (except the ones kept)."""
    from backend.secrets_store import delete_tenant_secret, SecretStoreError

    schema = discover_toolsets().get(library)
    if schema is None:
        return
    for field in schema.secret_fields():
        key = _field_secret_key(schema, library, field.name)
        if keep and key in keep:
            continue
        try:
            delete_tenant_secret(db, username, key)
        except SecretStoreError:
            pass


def save_toolset_config(
    db,
    db_user: Any,
    username: str,
    library: str,
    values: Dict[str, Any],
) -> Dict[str, Any]:
    """Persist one toolset's configuration for a user.

    ``values`` is ``{field: value}``. For a credential field the value is
    written to the tenant secret vault and only the key is stored; a field
    sent as an empty string clears the stored reference. Plain fields are
    validated field-by-field against the schema and stored verbatim.

    Returns the store entry ``{"fields": {...}, "secret_refs": {...}}``.
    """
    schema = discover_toolsets().get(library)
    if schema is None:
        raise KeyError(f"Unknown toolset '{library}' (no declared configuration).")

    from backend.secrets_store import set_tenant_secret, SecretStoreError

    store = _load_user_store(db_user)
    entry = store.get(library) or {"fields": {}, "secret_refs": {}}
    fields: Dict[str, Any] = dict(entry.get("fields") or {})
    refs: Dict[str, str] = dict(entry.get("secret_refs") or {})

    errors: List[str] = []
    for name, raw_value in (values or {}).items():
        spec = schema.get(name)
        if spec is None:
            errors.append(f"unknown field '{name}'")  # noqa: E701
            continue
        if spec.secret:
            text = "" if raw_value is None else str(raw_value).strip()
            key = _field_secret_key(schema, library, name)
            if not text:
                # Explicit clear.
                refs.pop(name, None)
                try:
                    from backend.secrets_store import delete_tenant_secret
                    delete_tenant_secret(db, username, key)
                except SecretStoreError:
                    pass
            else:
                try:
                    set_tenant_secret(db, username, key, text)
                except SecretStoreError as exc:
                    errors.append(f"{name}: {exc}")
                    continue
                refs[name] = key
        else:
            # Plain value: coerce the obvious scalar types, keep the rest as-is.
            if isinstance(raw_value, str) and raw_value.strip() == "" and spec.default is not None:
                fields.pop(name, None)
            else:
                fields[name] = raw_value

    if errors:
        raise ValueError("; ".join(errors))

    store[library] = {"fields": fields, "secret_refs": refs}
    _save_user_store(db, db_user, store)
    return store[library]


def delete_toolset_config(db, db_user: Any, username: str, library: str) -> None:
    """Remove a toolset's configuration (and its vault credentials)."""
    store = _load_user_store(db_user)
    store.pop(_safe_library(library), None)
    _drop_secret_keys(db, username, _safe_library(library))
    _save_user_store(db, db_user, store)


# ── Resolution → host_tool_configs ───────────────────────────────────────────


def build_host_tool_configs(
    db,
    username: str,
    stored_store: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Resolve a *stored store* into ``host_tool_configs`` (see
    ``build_effective_host_tool_configs`` for the admin-aware entry point).
    """
    return _build_for_tenant(db, username, stored_store)


def _build_for_tenant(
    db,
    tenant: str,
    stored_store: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Resolve a user's stored toolset config into ``host_tool_configs``.

    Returns ``(configs, warnings)``. For each configured library the stored
    plain values plus the *resolved* tenant credentials are validated against
    the declared schema. A library whose configuration is invalid or whose
    required credential is missing is skipped with a warning (fail-closed: no
    half-configured toolset is mounted).
    """
    from backend.secrets_store import get_tenant_secret

    schemas = discover_toolsets()
    configs: Dict[str, Dict[str, Any]] = {}
    warnings: List[str] = []

    for library, entry in (stored_store or {}).items():
        schema = schemas.get(library)
        if schema is None:
            # The toolset is no longer installed/declares no schema: pass the
            # plain values through unchanged (backward compatible behaviour).
            plain = dict((entry or {}).get("fields") or {})
            if plain:
                configs[library] = plain
            continue

        merged: Dict[str, Any] = {}
        for k, v in ((entry or {}).get("fields") or {}).items():
            if schema.get(k) is not None:
                merged[k] = v

        refs = (entry or {}).get("secret_refs") or {}
        missing_secret = False
        for spec in schema.secret_fields():
            ref_key = refs.get(spec.name)
            if not ref_key:
                continue
            value = get_tenant_secret(db, tenant, ref_key)
            if value is None:
                warnings.append(
                    f"toolset '{library}': credential '{spec.name}' is not "
                    f"available in the secret vault (locked or missing)."
                )
                missing_secret = True
                break
            merged[spec.name] = value
        if missing_secret:
            continue

        try:
            configs[library] = schema.validate(merged)
        except ValueError as exc:
            warnings.append(str(exc))
    return configs, warnings


# ── Server-wide defaults (admin scope) ──────────────────────────────────────
#
# An administrator can configure a toolset once for the whole server. Those
# values live in `GlobalConfig` under TOOLSET_DEFAULTS_KEY and their
# credentials in the tenant vault under the reserved tenant ``__global__``.
# A user's own configuration (users.toolset_configs) overrides the defaults
# field-by-field, so "server default + my override" is the effective config.

TOOLSET_DEFAULTS_KEY = "toolset_configs"
GLOBAL_TENANT = "__global__"


def _global_config_model():
    """Resolve the ``GlobalConfig`` ORM model lazily.

    Importing the model registers the *whole* ORM metadata (including legacy
    relationships that may not be loaded in a minimal test context), so the
    import is deferred to the one place that actually needs the class.
    """
    from backend.db.models.config import GlobalConfig

    return GlobalConfig


def _global_config_row(db):
    return (
        db.query(_global_config_model())
        .filter(_global_config_model().key == TOOLSET_DEFAULTS_KEY)
        .first()
    )


def load_server_store(db) -> Dict[str, Dict[str, Any]]:
    """Read the admin-configured server-wide defaults."""
    row = _global_config_row(db)
    if row is None:
        return {}
    raw = row.value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return {}
    if isinstance(raw, dict) and "value" in raw:
        raw = raw.get("value")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                return {}
    if not isinstance(raw, dict):
        return {}
    store: Dict[str, Dict[str, Any]] = {}
    for lib, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        store[_safe_library(lib)] = {
            "fields": dict(entry.get("fields") or {}),
            "secret_refs": dict(entry.get("secret_refs") or {}),
        }
    return store


def _save_server_store(db, store: Dict[str, Dict[str, Any]]) -> None:
    GlobalConfig = _global_config_model()

    row = _global_config_row(db)
    payload = json.dumps({"value": copy.deepcopy(store), "type": "json"})
    if row is None:
        row = GlobalConfig(
            key=TOOLSET_DEFAULTS_KEY,
            value=payload,
            description="Server-wide LCP toolset defaults (admin-configured).",
            category="tools",
        )
        db.add(row)
    else:
        row.value = payload
    db.commit()


def save_server_toolset_config(
    db,
    library: str,
    values: Dict[str, Any],
) -> Dict[str, Any]:
    """Persist one toolset's *server-wide* configuration.

    Mirrors ``save_toolset_config`` with two differences: the record is stored
    in ``GlobalConfig`` and credentials are written to the ``__global__``
    tenant of the secret vault.
    """
    schema = discover_toolsets().get(library)
    if schema is None:
        raise KeyError(f"Unknown toolset '{library}' (no declared configuration).")

    from backend.secrets_store import set_tenant_secret, delete_tenant_secret, SecretStoreError

    store = load_server_store(db)
    entry = store.get(library) or {"fields": {}, "secret_refs": {}}
    fields: Dict[str, Any] = dict(entry.get("fields") or {})
    refs: Dict[str, str] = dict(entry.get("secret_refs") or {})

    errors: List[str] = []
    for name, raw_value in (values or {}).items():
        spec = schema.get(name)
        if spec is None:
            errors.append(f"unknown field '{name}'")
            continue
        if spec.secret:
            text = "" if raw_value is None else str(raw_value).strip()
            key = _field_secret_key(schema, library, name)
            if not text:
                refs.pop(name, None)
                try:
                    delete_tenant_secret(db, GLOBAL_TENANT, key)
                except SecretStoreError:
                    pass
            else:
                try:
                    set_tenant_secret(db, GLOBAL_TENANT, key, text)
                except SecretStoreError as exc:
                    errors.append(f"{name}: {exc}")
                    continue
                refs[name] = key
        else:
            if isinstance(raw_value, str) and raw_value.strip() == "" and spec.default is not None:
                fields.pop(name, None)
            else:
                fields[name] = raw_value

    if errors:
        raise ValueError("; ".join(errors))

    store[library] = {"fields": fields, "secret_refs": refs}
    _save_server_store(db, store)
    return store[library]


def delete_server_toolset_config(db, library: str) -> None:
    """Remove a toolset's server-wide configuration and its vault credentials."""
    store = load_server_store(db)
    safe = _safe_library(library)
    store.pop(safe, None)
    schema = discover_toolsets().get(safe)
    if schema is not None:
        from backend.secrets_store import delete_tenant_secret, SecretStoreError

        for spec in schema.secret_fields():
            try:
                delete_tenant_secret(db, GLOBAL_TENANT, _field_secret_key(schema, safe, spec.name))
            except SecretStoreError:
                pass
    _save_server_store(db, store)


def merge_stores(
    server_store: Dict[str, Dict[str, Any]],
    user_store: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Merge server defaults with a user's overrides (user wins per field).

    Plain values and secret references are merged independently so a user can
    override one field (or one credential) without restating the rest.
    """
    merged: Dict[str, Dict[str, Any]] = {}
    for library in set(server_store or {}) | set(user_store or {}):
        base = (server_store or {}).get(library) or {}
        over = (user_store or {}).get(library) or {}
        fields = dict(base.get("fields") or {})
        fields.update(over.get("fields") or {})
        refs = dict(base.get("secret_refs") or {})
        refs.update(over.get("secret_refs") or {})
        if fields or refs:
            merged[library] = {"fields": fields, "secret_refs": refs}
    return merged


def resolve_effective_store(db, db_user: Any) -> Dict[str, Dict[str, Any]]:
    """Effective configuration store for a user: server defaults ⊕ overrides."""
    return merge_stores(load_server_store(db), _load_user_store(db_user))


def _public_toolsets_view(db, store: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Redacted view of an arbitrary store (shared by user and admin views)."""
    from backend.secrets_store import secret_backend_available

    schemas = discover_toolsets()
    available, backend_error = secret_backend_available(db)

    toolsets: List[Dict[str, Any]] = []
    for library, schema in sorted(schemas.items()):
        entry = store.get(library) or {"fields": {}, "secret_refs": {}}
        fields_out = []
        secrets_set: List[str] = []
        values: Dict[str, Any] = {}
        refs = entry.get("secret_refs") or {}
        stored_fields = entry.get("fields") or {}
        for spec in schema.fields:
            fields_out.append(spec.to_dict())
            if spec.secret:
                if refs.get(spec.name):
                    secrets_set.append(spec.name)
            elif spec.name in stored_fields:
                values[spec.name] = stored_fields[spec.name]
        toolsets.append({
            "library": library,
            "fields": fields_out,
            "values": values,
            "secrets_set": secrets_set,
            "configured": bool(stored_fields or refs),
        })

    return {
        "toolsets": toolsets,
        "secrets_backend_available": available,
        "error": backend_error,
    }


def admin_public_view(db, username: Optional[str] = None) -> Dict[str, Any]:
    """Admin view: server defaults when ``username`` is None, else a user's
    *effective* configuration (defaults merged with that user's overrides)."""
    if username:
        from backend.db.models.user import User as DBUser

        user_row = db.query(DBUser).filter(DBUser.username == username).first()
        if user_row is None:
            raise KeyError(f"User '{username}' was not found.")
        store = resolve_effective_store(db, user_row)
        view = _public_toolsets_view(db, store)
        view["scope"] = "user"
        view["username"] = username
        return view

    view = _public_toolsets_view(db, load_server_store(db))
    view["scope"] = "global"
    return view


def public_view(db, db_user: Any, username: str) -> Dict[str, Any]:
    """Redacted view for the WebUI: schemas + values, secrets masked.

    Returns ``{"toolsets": [{library, fields:[...], values:{...}, secrets_set:[...],
    configured: bool}], "secrets_backend_available": bool, "error": str|None}``.
    A credential value is **never** returned — only whether it is set.
    """
    from backend.secrets_store import secret_backend_available

    schemas = discover_toolsets()
    store = _load_user_store(db_user)
    available, backend_error = secret_backend_available(db)

    toolsets: List[Dict[str, Any]] = []
    for library, schema in sorted(schemas.items()):
        entry = store.get(library) or {"fields": {}, "secret_refs": {}}
        fields_out = []
        secrets_set: List[str] = []
        values: Dict[str, Any] = {}
        refs = entry.get("secret_refs") or {}
        stored_fields = entry.get("fields") or {}
        for spec in schema.fields:
            fields_out.append(spec.to_dict())
            if spec.secret:
                if refs.get(spec.name):
                    secrets_set.append(spec.name)
            elif spec.name in stored_fields:
                values[spec.name] = stored_fields[spec.name]
        toolsets.append({
            "library": library,
            "fields": fields_out,
            "values": values,
            "secrets_set": secrets_set,
            "configured": bool(stored_fields or refs),
        })

    return {
        "toolsets": toolsets,
        "secrets_backend_available": available,
        "error": backend_error,
    }
