
# backend/routers/apps_studio_data.py
"""
App backend data service for the Apps Studio.

Apps are static HTML/JS bundles, so their "backend" is provided by the platform:
a real SQLite database whose shape the app *declares* in ``app.backend.json``.
The declaration is a normal project file (therefore an artefact: versioned,
editable, AI-authorable), and the platform turns it into actual tables.

Example ``app.backend.json``::

    {
      "scope": "user",
      "tables": {
        "notes": {
          "columns": {
            "title": { "type": "text", "notNull": true },
            "body": { "type": "text" },
            "done": { "type": "bool", "default": false }
          }
        }
      }
    }

Supported column types: ``text``, ``int``, ``float``, ``bool``, ``datetime``,
``json``. Every table gets ``id``, ``created_at`` and ``updated_at``
automatically (plus ``created_by`` for shared tables).

Scopes
------
``user`` (default)
    One database per app **per viewer**, so two users never see each other's
    rows.
``shared``
    One database per app, shared by every viewer; ``created_by`` records who
    wrote each row.

Security model
--------------
* Apps never run server code: the only backend they get is this data service.
* Identifiers and column types come from a strict allowlist and are rendered
  into DDL by this module, so a schema file can never inject SQL.
* Row access is always parameterised, and only declared columns are writable.
* ``/query`` executes **read-only** SQL: the file is opened with SQLite's
  ``mode=ro`` URI, ``PRAGMA query_only`` is set, an authorizer denies every
  action except plain reads, and a progress handler aborts runaway scans.
"""
import json
import contextlib
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ascii_colors import trace_exception
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.models import UserAuthDetails
from backend.routers.discussion.artefacts import _resolve_asset_user
from backend.session import get_user_discussion_assets_path

# The declaration lives with the app files, so it is versioned like any artefact.
BACKEND_SCHEMA_FILENAME = "app.backend.json"

# Database files live beside (never inside) the served tree: `app_files` is
# pruned to match the artefact set, and the database must not be served as a file.
DATA_DIRNAME = "app_data"

MAX_DB_BYTES = 64 * 1024 * 1024
MAX_TABLES = 32
MAX_COLUMNS = 64
MAX_ROWS = 500
QUERY_STEP_BUDGET = 200_000

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# Implicit columns are managed by the service and are not user-writable.
CREATED_BY_COLUMN = "created_by"
IMPLICIT_COLUMNS = ("id", "created_at", "updated_at")
RESERVED_COLUMNS = {"id", "created_at", "updated_at", CREATED_BY_COLUMN}

COLUMN_TYPES = {
    "text": "TEXT",
    "int": "INTEGER",
    "float": "REAL",
    "bool": "INTEGER",
    "datetime": "TEXT",
    "json": "TEXT",
}

NOW_EXPRESSION = "(strftime('%Y-%m-%dT%H:%M:%fZ','now'))"


class SchemaError(ValueError):
    """Raised when a declared backend schema cannot be used."""


# --------------------------------------------------------------------------- #
# Schema parsing / validation
# --------------------------------------------------------------------------- #
def _identifier(raw: Any, kind: str) -> str:
    """Normalise and validate a table or column name."""
    name = str(raw or "").strip().lower()
    if not IDENTIFIER_RE.match(name):
        raise SchemaError(
            f"Invalid {kind} name {raw!r}: use lowercase letters, digits and "
            f"underscores, starting with a letter (max 63 characters)."
        )
    return name


def _quote(identifier: str) -> str:
    """Quote an already-validated identifier for use in SQL."""
    return '"' + identifier.replace('"', '""') + '"'


def _sql_literal(column: Dict[str, Any], value: Any) -> str:
    """Render a declared default as a literal (never an expression)."""
    ctype = column["type"]
    if ctype == "bool":
        return "1" if value else "0"
    if ctype in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SchemaError(f"Default for '{column['name']}' must be a number.")
        return str(int(value) if ctype == "int" else float(value))
    if ctype == "json" and not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    return "'" + str(value).replace("'", "''") + "'"


def _parse_column(name: Any, spec: Any) -> Dict[str, Any]:
    column_name = _identifier(name, "column")
    if column_name in RESERVED_COLUMNS:
        raise SchemaError(f"'{column_name}' is managed by the service and cannot be declared.")
    if isinstance(spec, str):
        spec = {"type": spec}
    if not isinstance(spec, dict):
        raise SchemaError(f"Column '{column_name}' must map to a type or an object.")
    column_type = str(spec.get("type") or "text").strip().lower()
    if column_type not in COLUMN_TYPES:
        raise SchemaError(
            f"Column '{column_name}' has unknown type '{column_type}'. "
            f"Use one of: {', '.join(sorted(COLUMN_TYPES))}."
        )
    return {
        "name": column_name,
        "type": column_type,
        "notNull": bool(spec.get("notNull") or spec.get("not_null")),
        "default": spec.get("default"),
    }


def _parse_table(name: Any, spec: Any) -> Dict[str, Any]:
    table_name = _identifier(name, "table")
    if not isinstance(spec, dict):
        raise SchemaError(f"Table '{table_name}' must map to an object with 'columns'.")

    raw_columns = spec.get("columns")
    if isinstance(raw_columns, list):
        # List form: [{"name": "title", "type": "text"}]
        collected = {}
        for entry in raw_columns:
            if not isinstance(entry, dict) or not entry.get("name"):
                raise SchemaError(f"Table '{table_name}' has a column entry without a name.")
            collected[str(entry["name"])] = {k: v for k, v in entry.items() if k != "name"}
        raw_columns = collected
    if not isinstance(raw_columns, dict) or not raw_columns:
        raise SchemaError(f"Table '{table_name}' must declare at least one column.")
    if len(raw_columns) > MAX_COLUMNS:
        raise SchemaError(f"Table '{table_name}' declares more than {MAX_COLUMNS} columns.")

    columns = [_parse_column(col_name, col_spec) for col_name, col_spec in raw_columns.items()]
    names = [column["name"] for column in columns]
    if len(set(names)) != len(names):
        raise SchemaError(f"Table '{table_name}' declares duplicate column names.")
    return {"name": table_name, "columns": columns}


def _parse_auth(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Read the app's opt-in authentication declaration.

    ``"auth": "required"`` (or a truthy bool / ``{"required": true}``) marks an
    app that needs per-user identity. The hosted studio already authenticates
    every viewer; standalone exports read this flag to decide whether to ship a
    built-in account system.
    """
    value = raw.get("auth") if isinstance(raw, dict) else None
    required = False
    if isinstance(value, bool):
        required = value
    elif isinstance(value, str):
        required = value.strip().lower() in (
            "required", "true", "on", "yes", "multi_user", "multi-user",
        )
    elif isinstance(value, dict):
        required = bool(value.get("required"))
    return {"required": required}


def parse_backend_schema(text: Optional[str]) -> Dict[str, Any]:
    """Parse and validate an ``app.backend.json`` payload."""
    if not text or not text.strip():
        return {"scope": "user", "auth": {"required": False}, "tables": {}}

    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise SchemaError(f"{BACKEND_SCHEMA_FILENAME} is not valid JSON: {exc}")

    if not isinstance(raw, dict):
        raise SchemaError(f"{BACKEND_SCHEMA_FILENAME} must contain a JSON object.")

    scope = "shared" if str(raw.get("scope") or "user").strip().lower() == "shared" else "user"
    raw_tables = raw.get("tables") or {}
    if not isinstance(raw_tables, dict):
        raise SchemaError("'tables' must be an object mapping table names to definitions.")
    if len(raw_tables) > MAX_TABLES:
        raise SchemaError(f"An app may declare at most {MAX_TABLES} tables.")

    return {
        "scope": scope,
        "auth": _parse_auth(raw),
        "tables": {_identifier(name, "table"): _parse_table(name, spec)
                   for name, spec in raw_tables.items()},
    }


# --------------------------------------------------------------------------- #
# DDL generation and (additive) migration
# --------------------------------------------------------------------------- #
def _column_ddl(column: Dict[str, Any], *, allow_not_null: bool = True) -> str:
    clause = f"{_quote(column['name'])} {COLUMN_TYPES[column['type']]}"
    if allow_not_null and column["notNull"]:
        clause += " NOT NULL"
    if column["default"] is not None:
        clause += f" DEFAULT {_sql_literal(column, column['default'])}"
    return clause


def _create_table_sql(table: Dict[str, Any], scope: str) -> str:
    parts = [
        f'{_quote("id")} INTEGER PRIMARY KEY AUTOINCREMENT',
        f'{_quote("created_at")} TEXT NOT NULL DEFAULT {NOW_EXPRESSION}',
        f'{_quote("updated_at")} TEXT NOT NULL DEFAULT {NOW_EXPRESSION}',
    ]
    if scope == "shared":
        # Shared tables need an audit trail: who wrote this row?
        parts.append(f'{_quote(CREATED_BY_COLUMN)} TEXT')
    parts.extend(_column_ddl(column) for column in table["columns"])
    return f'CREATE TABLE IF NOT EXISTS {_quote(table["name"])} ({", ".join(parts)})'


def _existing_columns(connection: sqlite3.Connection, table_name: str) -> List[str]:
    try:
        return [row[1] for row in connection.execute(f"PRAGMA table_info({_quote(table_name)})")]
    except sqlite3.DatabaseError:
        return []


def _ensure_database(db_path: Path, schema: Dict[str, Any]) -> None:
    """
    Create declared tables and additively migrate missing columns.

    Removed tables/columns are never dropped: data loss on a schema edit would
    be user-hostile, and the API only ever exposes what the declaration lists.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        for table in schema["tables"].values():
            connection.execute(_create_table_sql(table, schema["scope"]))
            existing = set(_existing_columns(connection, table["name"]))
            for column in table["columns"]:
                if column["name"] in existing:
                    continue
                # SQLite cannot add a NOT NULL column without a default.
                connection.execute(
                    f'ALTER TABLE {_quote(table["name"])} ADD COLUMN '
                    f'{_column_ddl(column, allow_not_null=False)}'
                )
        connection.commit()
    finally:
        connection.close()


# --------------------------------------------------------------------------- #
# Connection handling
# --------------------------------------------------------------------------- #
_DB_LOCKS: Dict[str, threading.Lock] = {}
_DB_LOCKS_GUARD = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _DB_LOCKS_GUARD:
        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DB_LOCKS[key] = lock
        return lock


def _connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(db_path), timeout=5.0, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA foreign_keys = ON")
    # WAL is what lets readers proceed while a writer holds the lock. Without it
    # every concurrent read contends for the same exclusive lock, which is why
    # a handful of parallel requests used to serialise into seconds.
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.DatabaseError:
        # Best effort: a read-only or exotic filesystem simply stays in the
        # default journal mode and keeps working, only slower under contention.
        pass
    return connection


def _run_with_lock_retry(db_path: Path, action, serialise: bool = True):
    """
    Run ``action``, retrying briefly on SQLite lock contention.

    ``serialise=True`` takes the per-database mutex (writes must not overlap).
    Reads pass ``serialise=False``: WAL already gives them a consistent snapshot,
    so making every GET queue behind a global lock was pure added latency.
    """
    if serialise:
        lock = _lock_for(str(db_path))
    else:
        lock = contextlib.nullcontext()

    with lock:
        delay = 0.15
        for attempt in range(3):
            try:
                return action()
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() or attempt == 2:
                    raise
                time.sleep(delay)
                delay *= 2
    return None


def _ensure_capacity(db_path: Path) -> None:
    try:
        size = db_path.stat().st_size
    except OSError:
        return
    if size > MAX_DB_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"This app's data exceeds the {MAX_DB_BYTES // (1024 * 1024)} MB limit.",
        )


# --------------------------------------------------------------------------- #
# Paths and request context
# --------------------------------------------------------------------------- #
def _safe_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(value or "")).strip("._") or "user"


def _db_path(owner: str, project_id: str, viewer_key: str) -> Path:
    return (
        get_user_discussion_assets_path(owner)
        / project_id
        / DATA_DIRNAME
        / f"{_safe_segment(viewer_key)}.db"
    )


@dataclass(frozen=True)
class DataContext:
    """Everything an endpoint needs to reach one app's database."""
    owner: str
    project_id: str
    viewer: str
    schema: Dict[str, Any]
    db_path: Path
    title: str = ""
    slug: str = ""


def _project_id_for_slug(owner: str, slug: str) -> str:
    from backend.routers.apps_studio import _find_project_id_by_slug

    project_id = _find_project_id_by_slug(owner, slug)
    if not project_id:
        raise HTTPException(status_code=404, detail=f"App '{slug}' not found for user '{owner}'.")
    return project_id


def _read_schema_file(discussion) -> str:
    try:
        artefact = discussion.get_artefact(title=BACKEND_SCHEMA_FILENAME)
    except Exception as exc:
        trace_exception(exc)
        return ""
    return (artefact or {}).get("content") or ""


# Prepared-database cache: ``_ensure_database`` runs CREATE TABLE + PRAGMA
# ``table_info`` for every declared table. That is idempotent but *not* free, and
# it used to run on every single data request. Keying on the schema text means it
# runs once and again only when the app's schema file actually changes.
_ENSURED_DATABASES: Dict[str, str] = {}
_ENSURED_GUARD = threading.Lock()


def _mark_database_ready(db_path: Path, schema_text: str) -> bool:
    """True when this exact schema was already applied to this exact file."""
    key = str(db_path)
    with _ENSURED_GUARD:
        if _ENSURED_DATABASES.get(key) == schema_text:
            return True
    return False


def _remember_database(db_path: Path, schema_text: str) -> None:
    with _ENSURED_GUARD:
        _ENSURED_DATABASES[str(db_path)] = schema_text


def forget_database(db_path: Path) -> None:
    """Drop the readiness marker (used when an app's database is recreated)."""
    with _ENSURED_GUARD:
        _ENSURED_DATABASES.pop(str(db_path), None)


def load_data_context(
    owner: str,
    slug: str,
    current_user: UserAuthDetails,
    require_schema: bool = True,
) -> DataContext:
    """
    Resolve the caller's database for one app (created on first use).

    ``require_schema=False`` is used by identity/endpoint discovery, which must
    work for an app that declares no database at all.
    """
    from backend.routers.apps_studio import (
        _load_project_for_any_user,
        _owner_of,
        _read_settings,
    )

    project_id = _project_id_for_slug(owner, slug)
    discussion = _load_project_for_any_user(project_id, current_user)
    resolved_owner = _owner_of(discussion)
    title = _read_settings(discussion)["title"]

    schema_text = _read_schema_file(discussion)
    try:
        schema = parse_backend_schema(schema_text)
    except SchemaError as exc:
        if require_schema:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {BACKEND_SCHEMA_FILENAME}: {exc}",
            )
        schema = {"scope": "user", "auth": {"required": False}, "tables": {}}

    viewer_key = "__shared__" if schema["scope"] == "shared" else current_user.username
    db_path = _db_path(resolved_owner, project_id, viewer_key)

    if schema["tables"] and not _mark_database_ready(db_path, schema_text):
        try:
            _ensure_database(db_path, schema)
            _remember_database(db_path, schema_text)
        except sqlite3.DatabaseError as exc:
            trace_exception(exc)
            raise HTTPException(status_code=500, detail=f"Could not prepare the app database: {exc}")

    return DataContext(
        owner=resolved_owner,
        project_id=project_id,
        viewer=current_user.username,
        schema=schema,
        db_path=db_path,
        title=title,
        slug=slug,
    )


def _enforce_data_limit(context: DataContext, kind: str) -> None:
    """
    Apply the per-viewer rate limit for an app data operation.

    `kind` is one of ``read``, ``write`` or ``query``. The limiter is shared with
    the powers surface so a runaway app cannot hammer the data service either.
    """
    from backend.routers.apps_studio_security import enforce_data_rate_limit

    enforce_data_rate_limit(context.viewer, context.owner, context.slug, kind)


def _table_spec(context: DataContext, table: str) -> Dict[str, Any]:
    name = _identifier(table, "table")
    spec = context.schema["tables"].get(name)
    if not spec:
        raise HTTPException(
            status_code=404,
            detail=f"Table '{name}' is not declared in {BACKEND_SCHEMA_FILENAME}.",
        )
    return spec


# --------------------------------------------------------------------------- #
# Row validation
# --------------------------------------------------------------------------- #
def _coerce_value(column: Dict[str, Any], value: Any) -> Any:
    column_type = column["type"]
    if value is None:
        if column["notNull"]:
            raise SchemaError(f"Column '{column['name']}' cannot be null.")
        return None

    if column_type == "bool":
        if isinstance(value, bool):
            return 1 if value else 0
        if isinstance(value, (int, float)):
            return 1 if value else 0
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return 1
        if text in {"0", "false", "no", "off", ""}:
            return 0
        raise SchemaError(f"Column '{column['name']}' expects a boolean.")

    if column_type == "int":
        try:
            return int(value)
        except (TypeError, ValueError):
            raise SchemaError(f"Column '{column['name']}' expects an integer.")

    if column_type == "float":
        try:
            return float(value)
        except (TypeError, ValueError):
            raise SchemaError(f"Column '{column['name']}' expects a number.")

    if column_type == "json":
        if isinstance(value, str):
            try:
                json.loads(value)
            except ValueError:
                raise SchemaError(f"Column '{column['name']}' expects valid JSON text.")
            return value
        return json.dumps(value, ensure_ascii=False)

    return str(value)


def _validate_row(table: Dict[str, Any], payload: Any, *, partial: bool) -> Dict[str, Any]:
    """Coerce a client payload to declared columns only."""
    if not isinstance(payload, dict):
        raise SchemaError("The request body must be a JSON object of column values.")
    if not payload and not partial:
        raise SchemaError("The request body must contain at least one column value.")

    declared = {column["name"]: column for column in table["columns"]}
    unknown = sorted(set(payload) - set(declared))
    if unknown:
        raise SchemaError(
            f"Unknown column(s) for table '{table['name']}': {', '.join(unknown)}. "
            f"Declared: {', '.join(sorted(declared))}."
        )

    row = {
        name: _coerce_value(declared[name], payload[name])
        for name in declared
        if name in payload
    }

    if partial:
        if not row:
            raise SchemaError("No updatable column value was supplied.")
    else:
        missing = [
            name for name, column in declared.items()
            if column["notNull"] and column["default"] is None and name not in row
        ]
        if missing:
            raise SchemaError(f"Missing required column(s): {', '.join(missing)}.")
    return row


def _http_error(exc: SchemaError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


# --------------------------------------------------------------------------- #
# Read-only SQL
# --------------------------------------------------------------------------- #
_ALLOWED_AUTHORIZER_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


def _authorizer(action, arg1, arg2, db_name, trigger):
    """Deny everything except plain reads (blocks writes, ATTACH, PRAGMA, ...)."""
    return sqlite3.SQLITE_OK if action in _ALLOWED_AUTHORIZER_ACTIONS else sqlite3.SQLITE_DENY


def run_readonly_query(db_path: Path, sql: str, params: List[Any]) -> List[Dict[str, Any]]:
    """
    Execute one read-only statement against a snapshot-safe view of the database.

    Defence in depth: ``mode=ro`` makes the file unwritable at the SQLite level,
    ``query_only`` rejects writes at the connection level, the authorizer refuses
    every non-read opcode, and a progress handler aborts runaway scans.
    """
    if not db_path.is_file():
        raise HTTPException(status_code=404, detail="This app has no data yet.")

    statement = (sql or "").strip().rstrip(";").strip()
    if not statement:
        raise HTTPException(status_code=400, detail="A SQL statement is required.")
    if not re.match(r"^(select|with)\b", statement, re.IGNORECASE):
        raise HTTPException(status_code=400, detail="Only SELECT (or WITH ... SELECT) queries are allowed.")

    uri = db_path.resolve().as_uri() + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
    except sqlite3.DatabaseError as exc:
        raise HTTPException(status_code=500, detail=f"Could not open the app database: {exc}")

    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        connection.set_authorizer(_authorizer)

        steps = {"count": 0}

        def _progress():
            steps["count"] += 1
            return 1 if steps["count"] > QUERY_STEP_BUDGET // 1000 else 0

        connection.set_progress_handler(_progress, 1000)
        try:
            cursor = connection.execute(statement, params or [])
            rows = [dict(row) for row in cursor.fetchmany(MAX_ROWS)]
        except sqlite3.OperationalError as exc:
            if "interrupt" in str(exc).lower():
                raise HTTPException(status_code=400, detail="The query took too long and was aborted.")
            raise HTTPException(status_code=400, detail=f"Query failed: {exc}")
        except sqlite3.DatabaseError as exc:
            raise HTTPException(status_code=400, detail=f"Query failed: {exc}")
        return rows
    finally:
        connection.set_progress_handler(None, 0)
        connection.close()


# --------------------------------------------------------------------------- #
# Client SDK (served to the app itself)
# --------------------------------------------------------------------------- #
_SDK_TEMPLATE = """
(function () {
  "use strict";
  var BASE = "__BASE__";
  function queryString(params) {
    var search = new URLSearchParams();
    Object.keys(params || {}).forEach(function (key) {
      var value = params[key];
      if (value === undefined || value === null) return;
      search.set(key, typeof value === "object" ? JSON.stringify(value) : String(value));
    });
    var text = search.toString();
    return text ? "?" + text : "";
  }
  function request(method, path, body) {
    return fetch(BASE + path, {
      method: method,
      credentials: "include",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body)
    }).then(function (response) {
      return response.text().then(function (raw) {
        var payload = null;
        if (raw) {
          try { payload = JSON.parse(raw); } catch (error) { payload = raw; }
        }
        if (!response.ok) {
          var detail = (payload && payload.detail) || response.statusText || "request failed";
          throw new Error(method + " " + path + " -> " + response.status + ": " + detail);
        }
        return payload;
      });
    });
  }
  function table(name) {
    var segment = "/tables/" + encodeURIComponent(name);
    return {
      list: function (options) { return request("GET", segment + queryString(options)); },
      get: function (id) { return request("GET", segment + "/" + encodeURIComponent(id)); },
      create: function (data) { return request("POST", segment, data); },
      update: function (id, data) { return request("PATCH", segment + "/" + encodeURIComponent(id), data); },
      remove: function (id) { return request("DELETE", segment + "/" + encodeURIComponent(id)); }
    };
  }
  var cachedMe = null;
  window.appDB = {
    base: BASE,
    // Who is using the app right now? Resolved by the platform from the
    // session cookie — the app never handles a JWT itself.
    me: function (force) {
      if (!cachedMe || force) {
        cachedMe = request("GET", "/me");
      }
      return cachedMe;
    },
    schema: function () { return request("GET", "/schema"); },
    table: table,
    query: function (sql, params) { return request("POST", "/query", { sql: sql, params: params || [] }); }
  };
  // Convenience: apps can await appBackend.me() as well.
  window.appBackend = {
    owner: "__OWNER__",
    slug: "__SLUG__",
    base: BASE,
    me: window.appDB.me
  };
})();
"""


def sdk_script(owner: str, slug: str) -> str:
    base = f"/api/apps-studio/data/{owner}/{slug}"
    return (
        _SDK_TEMPLATE
        .replace("__BASE__", base)
        .replace("__OWNER__", json.dumps(owner)[1:-1])
        .replace("__SLUG__", json.dumps(slug)[1:-1])
    )


# --------------------------------------------------------------------------- #
# HTTP surface
# --------------------------------------------------------------------------- #
apps_studio_data_router = APIRouter(prefix="/data", tags=["Apps Studio Data"])


@apps_studio_data_router.get("/{owner_username}/{slug}/me")
async def get_current_viewer(
    owner_username: str,
    slug: str,
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """
    Identify the caller for the app.

    The app never sees a JWT: the platform authenticates the request (cookie or
    ``?token=``) and returns the resolved identity. Combined with the auto-minted
    path-scoped cookie this is all an app needs for user-aware behaviour.
    """
    context = load_data_context(owner_username, slug, current_user, require_schema=False)
    return {
        "id": getattr(current_user, "id", None),
        "username": context.viewer,
        "is_admin": bool(getattr(current_user, "is_admin", False)),
        "viewer": "shared" if context.schema["scope"] == "shared" else "private",
        "app": {"owner": context.owner, "slug": slug, "title": context.title},
        "data_scope": context.schema["scope"],
        "has_backend": bool(context.schema["tables"]),
        "auth_required": bool(context.schema.get("auth", {}).get("required")),
    }


@apps_studio_data_router.get("/{owner_username}/{slug}/schema")
async def get_backend_schema(
    owner_username: str,
    slug: str,
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """The effective schema an app can use, plus its storage scope."""
    context = load_data_context(owner_username, slug, current_user)
    return {
        "declared": bool(context.schema["tables"]),
        "scope": context.schema["scope"],
        "auth": context.schema.get("auth", {"required": False}),
        "schema_file": BACKEND_SCHEMA_FILENAME,
        "implicit_columns": list(IMPLICIT_COLUMNS)
        + ([CREATED_BY_COLUMN] if context.schema["scope"] == "shared" else []),
        "tables": [
            {
                "name": table["name"],
                "columns": [
                    {**column, "sqlType": COLUMN_TYPES[column["type"]]}
                    for column in table["columns"]
                ],
            }
            for table in context.schema["tables"].values()
        ],
    }


@apps_studio_data_router.get("/{owner_username}/{slug}/sdk.js")
async def get_backend_sdk(
    owner_username: str,
    slug: str,
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Serve the `window.appDB` client for this app."""
    return Response(
        content=sdk_script(owner_username, slug),
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@apps_studio_data_router.get("/{owner_username}/{slug}/tables/{table}")
async def list_table_rows(
    owner_username: str,
    slug: str,
    table: str,
    limit: int = Query(default=100, ge=1, le=MAX_ROWS),
    offset: int = Query(default=0, ge=0),
    order: Optional[str] = Query(default=None),
    desc: bool = Query(default=True),
    filter: Optional[str] = Query(default=None),
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """List rows of one declared table (equality filters via `filter` JSON)."""
    context = load_data_context(owner_username, slug, current_user)
    _enforce_data_limit(context, "read")
    try:
        spec = _table_spec(context, table)
    except SchemaError as exc:
        raise _http_error(exc)

    order_column = "id"
    if order:
        try:
            order_column = _identifier(order, "column")
        except SchemaError as exc:
            raise _http_error(exc)
        allowed = {column["name"] for column in spec["columns"]} | set(IMPLICIT_COLUMNS) | {CREATED_BY_COLUMN}
        if order_column not in allowed:
            raise HTTPException(status_code=400, detail=f"Cannot order by undeclared column '{order_column}'.")

    where_sql, where_params = "", []
    if filter:
        try:
            criteria = json.loads(filter)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"'filter' must be valid JSON: {exc}")
        if not isinstance(criteria, dict):
            raise HTTPException(status_code=400, detail="'filter' must be a JSON object of equality matches.")
        clauses = []
        for raw_column, value in criteria.items():
            try:
                column_name = _identifier(raw_column, "column")
            except SchemaError as exc:
                raise _http_error(exc)
            if column_name not in {column["name"] for column in spec["columns"]} | {CREATED_BY_COLUMN}:
                raise HTTPException(status_code=400, detail=f"Cannot filter on undeclared column '{column_name}'.")
            clauses.append(f"{_quote(column_name)} = ?")
            where_params.append(value)
        if clauses:
            where_sql = " WHERE " + " AND ".join(clauses)

    quoted_table = _quote(spec["name"])
    direction = "DESC" if desc else "ASC"

    def _read():
        connection = _connect(context.db_path)
        try:
            total = connection.execute(
                f"SELECT COUNT(*) FROM {quoted_table}{where_sql}", where_params
            ).fetchone()[0]
            cursor = connection.execute(
                f"SELECT * FROM {quoted_table}{where_sql} "
                f"ORDER BY {_quote(order_column)} {direction} LIMIT ? OFFSET ?",
                [*where_params, limit, offset],
            )
            return [dict(row) for row in cursor.fetchall()], int(total)
        finally:
            connection.close()

    try:
        # Reads hold a WAL snapshot, so they must not queue behind the writer lock.
        rows, total = _run_with_lock_retry(context.db_path, _read, serialise=False)
    except sqlite3.DatabaseError as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Could not read table '{spec['name']}': {exc}")

    return {
        "table": spec["name"],
        "rows": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@apps_studio_data_router.post("/{owner_username}/{slug}/tables/{table}", status_code=201)
async def create_table_row(
    owner_username: str,
    slug: str,
    table: str,
    payload: Dict[str, Any] = Body(...),
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Insert one row into a declared table."""
    context = load_data_context(owner_username, slug, current_user)
    _enforce_data_limit(context, "write")
    try:
        spec = _table_spec(context, table)
        row = _validate_row(spec, payload, partial=False)
    except SchemaError as exc:
        raise _http_error(exc)

    _ensure_capacity(context.db_path)
    columns = list(row)
    placeholders = ", ".join("?" for _ in columns)
    column_sql = ", ".join(_quote(column) for column in columns)
    values = [row[column] for column in columns]

    if context.schema["scope"] == "shared":
        columns.append(CREATED_BY_COLUMN)
        column_sql += f", {_quote(CREATED_BY_COLUMN)}"
        placeholders += ", ?"
        values.append(context.viewer)

    def _insert():
        connection = _connect(context.db_path)
        try:
            cursor = connection.execute(
                f'INSERT INTO {_quote(spec["name"])} ({column_sql}) VALUES ({placeholders})',
                values,
            )
            connection.commit()
            created = connection.execute(
                f'SELECT * FROM {_quote(spec["name"])} WHERE {_quote("id")} = ?',
                [cursor.lastrowid],
            ).fetchone()
            return dict(created) if created else {}
        finally:
            connection.close()

    try:
        return _run_with_lock_retry(context.db_path, _insert)
    except sqlite3.DatabaseError as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Could not insert into '{spec['name']}': {exc}")


@apps_studio_data_router.get("/{owner_username}/{slug}/tables/{table}/{row_id}")
async def get_table_row(
    owner_username: str,
    slug: str,
    table: str,
    row_id: int,
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Fetch a single row by id."""
    context = load_data_context(owner_username, slug, current_user)
    try:
        spec = _table_spec(context, table)
    except SchemaError as exc:
        raise _http_error(exc)
    _enforce_data_limit(context, "read")

    def _read():
        connection = _connect(context.db_path)
        try:
            row = connection.execute(
                f'SELECT * FROM {_quote(spec["name"])} WHERE {_quote("id")} = ?',
                [row_id],
            ).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    try:
        found = _run_with_lock_retry(context.db_path, _read, serialise=False)
    except sqlite3.DatabaseError as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Could not read '{spec['name']}': {exc}")

    if not found:
        raise HTTPException(status_code=404, detail=f"Row {row_id} not found in '{spec['name']}'.")
    return found


@apps_studio_data_router.patch("/{owner_username}/{slug}/tables/{table}/{row_id}")
async def update_table_row(
    owner_username: str,
    slug: str,
    table: str,
    row_id: int,
    payload: Dict[str, Any] = Body(...),
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Update declared columns of one row."""
    context = load_data_context(owner_username, slug, current_user)
    _enforce_data_limit(context, "write")
    try:
        spec = _table_spec(context, table)
        row = _validate_row(spec, payload, partial=True)
    except SchemaError as exc:
        raise _http_error(exc)

    _ensure_capacity(context.db_path)
    assignments = ", ".join(f"{_quote(column)} = ?" for column in row)
    values = [*row.values(), row_id]

    def _update():
        connection = _connect(context.db_path)
        try:
            cursor = connection.execute(
                f'UPDATE {_quote(spec["name"])} SET {assignments}, '
                f'{_quote("updated_at")} = {NOW_EXPRESSION} WHERE {_quote("id")} = ?',
                values,
            )
            connection.commit()
            if cursor.rowcount == 0:
                return None
            updated = connection.execute(
                f'SELECT * FROM {_quote(spec["name"])} WHERE {_quote("id")} = ?',
                [row_id],
            ).fetchone()
            return dict(updated) if updated else None
        finally:
            connection.close()

    try:
        updated = _run_with_lock_retry(context.db_path, _update)
    except sqlite3.DatabaseError as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Could not update '{spec['name']}': {exc}")

    if updated is None:
        raise HTTPException(status_code=404, detail=f"Row {row_id} not found in '{spec['name']}'.")
    return updated


@apps_studio_data_router.delete("/{owner_username}/{slug}/tables/{table}/{row_id}", status_code=200)
async def delete_table_row(
    owner_username: str,
    slug: str,
    table: str,
    row_id: int,
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Delete one row by id."""
    context = load_data_context(owner_username, slug, current_user)
    _enforce_data_limit(context, "write")
    try:
        spec = _table_spec(context, table)
    except SchemaError as exc:
        raise _http_error(exc)

    def _delete():
        connection = _connect(context.db_path)
        try:
            cursor = connection.execute(
                f'DELETE FROM {_quote(spec["name"])} WHERE {_quote("id")} = ?',
                [row_id],
            )
            connection.commit()
            return cursor.rowcount
        finally:
            connection.close()

    try:
        deleted = _run_with_lock_retry(context.db_path, _delete)
    except sqlite3.DatabaseError as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Could not delete from '{spec['name']}': {exc}")

    if not deleted:
        raise HTTPException(status_code=404, detail=f"Row {row_id} not found in '{spec['name']}'.")
    return {"deleted": row_id, "table": spec["name"]}


@apps_studio_data_router.post("/{owner_username}/{slug}/query")
async def run_query(
    owner_username: str,
    slug: str,
    payload: Dict[str, Any] = Body(...),
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
):
    """Run one read-only SELECT/WITH query (aggregations, joins, reports)."""
    context = load_data_context(owner_username, slug, current_user)
    _enforce_data_limit(context, "query")
    params = payload.get("params") or []
    if not isinstance(params, list):
        raise HTTPException(status_code=400, detail="'params' must be a list of values.")
    rows = run_readonly_query(context.db_path, str(payload.get("sql") or ""), params)
    return {"rows": rows, "count": len(rows), "limit": MAX_ROWS}
