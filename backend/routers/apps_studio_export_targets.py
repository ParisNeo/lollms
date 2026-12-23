
# backend/routers/apps_studio_export_targets.py
"""
Export targets for Apps Studio bundles beyond the built-in FastAPI server.

Each builder returns the extra files a target needs (server code, manifest,
README) keyed by relative path. The app's own files are copied verbatim by the
caller; every server reimplements the SAME client contract as the hosted
studio and the FastAPI export:

    GET    /api/me
    GET    /api/schema
    GET    /api/tables/{table}            list (limit/offset/order/desc)
    POST   /api/tables/{table}            create
    GET    /api/tables/{table}/{id}
    PATCH  /api/tables/{table}/{id}
    DELETE /api/tables/{table}/{id}
    POST   /api/query                     read-only SELECT/WITH
    GET    /api/powers                    proxy status
    POST   /api/powers/{text,image,speech} proxied to LOLLMS_URL/LOLLMS_TOKEN
    GET    /*                             static app files + injected appDB SDK

Data (SQLite) is never shipped; each server creates its own ``data/app.db``.
"""

import json
from typing import Any, Dict

__all__ = [
    "EXPORT_TARGETS",
    "TARGET_LABELS",
    "DEFAULT_TARGET",
    "build_target_files",
]

DEFAULT_TARGET = "fastapi"
TARGET_LABELS = {
    "fastapi": "Python / FastAPI",
    "nodejs": "Node.js / Express",
    "php": "PHP (built-in server)",
    "desktop": "Desktop app (Electron)",
    "wordpress": "WordPress plugin",
}
EXPORT_TARGETS = tuple(TARGET_LABELS)

_RESERVED_NOTE = (
    "Never served: data/, node_modules/, __pycache__/, .git/, package.json, "
    "package-lock.json, server code, README and the resolved schema."
)

# Shared appDB client. Kept dependency-free and identical in behaviour across
# targets: fetch /api/... and expose window.appDB / window.lollmsPowers.
_SDK_JS_TEMPLATE = r"""
(function () {
  "use strict";
  var BASE = "/api";
  function request(method, path, body) {
    return fetch(BASE + path, {
      method: method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body)
    }).then(function (response) {
      return response.text().then(function (raw) {
        var payload = null;
        if (raw) { try { payload = JSON.parse(raw); } catch (e) { payload = raw; } }
        if (!response.ok) {
          throw new Error(method + " " + path + " -> " + response.status + ": " +
            ((payload && payload.detail) || response.statusText));
        }
        return payload;
      });
    });
  }
  function query(params) {
    var search = new URLSearchParams();
    Object.keys(params || {}).forEach(function (key) {
      var value = params[key];
      if (value !== undefined && value !== null) {
        search.set(key, typeof value === "object" ? JSON.stringify(value) : String(value));
      }
    });
    var text = search.toString();
    return text ? "?" + text : "";
  }
  function table(name) {
    var segment = "/tables/" + encodeURIComponent(name);
    return {
      list: function (options) { return request("GET", segment + query(options)); },
      get: function (id) { return request("GET", segment + "/" + encodeURIComponent(id)); },
      create: function (data) { return request("POST", segment, data); },
      update: function (id, data) { return request("PATCH", segment + "/" + encodeURIComponent(id), data); },
      remove: function (id) { return request("DELETE", segment + "/" + encodeURIComponent(id)); }
    };
  }
  var cachedMe = null;
  window.appDB = {
    base: BASE,
    me: function (force) { if (!cachedMe || force) { cachedMe = request("GET", "/me"); } return cachedMe; },
    schema: function () { return request("GET", "/schema"); },
    table: table,
    query: function (sql, params) { return request("POST", "/query", { sql: sql, params: params || [] }); },
    // Account helpers (only meaningful when the app declares auth required).
    register: function (username, password) {
      return request("POST", "/auth/register", { username: username, password: password })
        .then(function (u) { cachedMe = null; return u; });
    },
    login: function (username, password) {
      return request("POST", "/auth/login", { username: username, password: password })
        .then(function (u) { cachedMe = null; return u; });
    },
    logout: function () {
      return request("POST", "/auth/logout", {}).then(function (r) { cachedMe = null; return r; });
    }
  };
  function powersText(options) {
    return request("POST", "/powers/text", {
      prompt: (options || {}).prompt,
      systemPrompt: (options || {}).systemPrompt,
      temperature: (options || {}).temperature,
      maxTokens: (options || {}).maxTokens
    });
  }
  function powersImage(options) {
    return request("POST", "/powers/image", {
      prompt: (options || {}).prompt,
      width: (options || {}).width,
      height: (options || {}).height
    });
  }
  function powersSpeech(options) {
    return fetch(BASE + "/powers/speech", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: (options || {}).text,
        voice: (options || {}).voice,
        language: (options || {}).language
      })
    }).then(function (response) {
      if (!response.ok) { throw new Error("speech -> " + response.status); }
      return response.blob();
    });
  }
  function powersVision(prompt, options) {
    options = options || {};
    var images = options.images || (options.image ? [options.image] : []);
    return request("POST", "/powers/vision", {
      prompt: prompt, images: images, systemPrompt: options.systemPrompt,
      temperature: options.temperature, maxTokens: options.maxTokens
    }).then(function (r) { return r.text; });
  }
  window.lollmsPowers = {
    status: function () { return request("GET", "/powers"); },
    text: function (options) { return powersText(options).then(function (r) { return r.text; }); },
    vision: powersVision,
    visionStream: function (prompt, options, onDelta) {
      return powersVision(prompt, options).then(function (text) {
        if (typeof onDelta === "function" && text) { onDelta(text); }
        return text;
      });
    },
    image: function (options) { return powersImage(options); },
    speech: powersSpeech,
    ragDatastores: function () { return Promise.resolve({ datastores: [] }); },
    rag: function () { return Promise.reject(new Error("RAG is not available in a standalone export.")); }
  };
  window.appBackend = { owner: __OWNER__, slug: __SLUG__, base: BASE, me: window.appDB.me };
})();
"""


def _sdk_js(owner: str, slug: str) -> str:
    return (
        _SDK_JS_TEMPLATE
        .replace("__OWNER__", json.dumps(owner))
        .replace("__SLUG__", json.dumps(slug))
    )


# --------------------------------------------------------------------------- #
# Node.js / Express (also shared by the Electron desktop target)
# --------------------------------------------------------------------------- #
_NODE_SERVER_JS = r'''// __TITLE__ - standalone Node.js server (generated by LoLLMs Apps Studio).
// Run:  npm install && npm start   then open http://127.0.0.1:8000/
"use strict";
const express = require("express");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const Database = require("better-sqlite3");

const APP_TITLE = __TITLE_JSON__;
const APP_SLUG = __SLUG_JSON__;
const ENTRY = __ENTRY_JSON__;
const EXPORTED_FROM = __OWNER_JSON__;
const ROOT = __dirname;
const DATA_DIR = path.join(ROOT, "data");
const DB_PATH = path.join(DATA_DIR, "app.db");
const AUTH_DB_PATH = path.join(DATA_DIR, "auth.db");
const SCHEMA_PATH = path.join(ROOT, "app.backend.json");
const SESSION_COOKIE = "app_session";

const MAX_ROWS = 500;
const IDENTIFIER_RE = /^[a-z_][a-z0-9_]{0,62}$/;
const COLUMN_TYPES = {
  text: "TEXT", int: "INTEGER", float: "REAL",
  bool: "INTEGER", datetime: "TEXT", json: "TEXT"
};
const RESERVED_TOP_LEVEL = new Set(["data", "node_modules", "__pycache__", ".git"]);
const RESERVED_FILES = new Set([
  "server.js", "package.json", "package-lock.json",
  "app.backend.resolved.json", "README.md"
]);

function parseAuth(raw) {
  const value = raw && typeof raw === "object" ? raw.auth : null;
  let required = false;
  if (typeof value === "boolean") required = value;
  else if (typeof value === "string") required = ["required", "true", "on", "yes", "multi_user", "multi-user"].includes(value.trim().toLowerCase());
  else if (value && typeof value === "object") required = Boolean(value.required);
  return { required };
}

function loadSchema() {
  try {
    const raw = JSON.parse(fs.readFileSync(SCHEMA_PATH, "utf8"));
    if (!raw || typeof raw !== "object") return { scope: "user", auth: { required: false }, tables: {} };
    const scope = String(raw.scope || "user").toLowerCase() === "shared" ? "shared" : "user";
    const tables = raw.tables && typeof raw.tables === "object" ? raw.tables : {};
    return { scope, auth: parseAuth(raw), tables };
  } catch (e) {
    return { scope: "user", auth: { required: false }, tables: {} };
  }
}

const AUTH_REQUIRED = loadSchema().auth.required;
const DATA_SCOPE = loadSchema().scope;

function quote(identifier) { return '"' + String(identifier).replace(/"/g, '""') + '"'; }

// ---- Accounts + sessions (opt-in: only when app.backend.json declares auth) --
// Zero extra dependencies: scrypt password hashing (Node crypto), opaque
// session tokens stored in data/auth.db, delivered in an HttpOnly SameSite=Lax
// cookie. Passwords never leave the server in clear text.
let authDb = null;
function getAuthDb() {
  if (authDb) return authDb;
  fs.mkdirSync(DATA_DIR, { recursive: true });
  authDb = new Database(AUTH_DB_PATH);
  authDb.pragma("journal_mode = WAL");
  authDb.exec(
    "CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, " +
    "is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));" +
    "CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT NOT NULL, " +
    "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));"
  );
  return authDb;
}
function hashPassword(password, salt) {
  const derived = crypto.scryptSync(password, salt, 64).toString("hex");
  return salt.toString("hex") + "$" + derived;
}
function verifyPassword(password, stored) {
  const parts = String(stored).split("$");
  if (parts.length !== 2) return false;
  const candidate = crypto.scryptSync(password, Buffer.from(parts[0], "hex"), 64).toString("hex");
  const a = Buffer.from(candidate), b = Buffer.from(parts[1]);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}
function readSessionCookie(req) {
  const raw = req.headers.cookie || "";
  for (const part of raw.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    if (part.slice(0, idx).trim() === SESSION_COOKIE) return decodeURIComponent(part.slice(idx + 1).trim());
  }
  return null;
}
function currentUser(req) {
  if (!AUTH_REQUIRED) return { username: "local", is_admin: true, authenticated: false };
  const token = readSessionCookie(req);
  if (!token) return null;
  const row = getAuthDb().prepare(
    "SELECT u.username AS username, u.is_admin AS is_admin FROM sessions s " +
    "JOIN users u ON u.username = s.username WHERE s.token = ?"
  ).get(token);
  if (!row) return null;
  return { username: row.username, is_admin: Boolean(row.is_admin), authenticated: true };
}
function requireUser(req, res, next) {
  const user = currentUser(req);
  if (user === null) return res.status(401).json({ detail: "Authentication required." });
  req.user = user;
  next();
}
function safeUserSegment(username) {
  return String(username || "user").replace(/[^A-Za-z0-9_.-]/g, "_").replace(/^[._]+|[._]+$/g, "") || "user";
}

// Per-viewer database cache. scoped by the app's data scope.
const openDbs = new Map();
function ensureDatabase(user) {
  const schema = loadSchema();
  if (!Object.keys(schema.tables).length) return;
  let key, file;
  if (AUTH_REQUIRED && schema.scope !== "shared" && user) {
    file = path.join(DATA_DIR, "users", safeUserSegment(user.username) + ".db");
    key = "u:" + user.username;
  } else {
    file = DB_PATH;
    key = "single";
  }
  if (openDbs.has(key)) return;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const connection = new Database(file);
  connection.pragma("journal_mode = WAL");
  let db = connection;
  openDbs.set(key, db);
  for (const [name, spec] of Object.entries(schema.tables)) {
    if (!IDENTIFIER_RE.test(name)) continue;
    let columns = (spec || {}).columns || {};
    if (Array.isArray(columns)) {
      const mapped = {};
      for (const entry of columns) {
        if (entry && typeof entry === "object" && entry.name) {
          const copy = Object.assign({}, entry); delete copy.name; mapped[entry.name] = copy;
        }
      }
      columns = mapped;
    }
    const parts = [
      '"id" INTEGER PRIMARY KEY AUTOINCREMENT',
      '"created_at" TEXT NOT NULL DEFAULT (strftime(\'%Y-%m-%dT%H:%M:%fZ\',\'now\'))',
      '"updated_at" TEXT NOT NULL DEFAULT (strftime(\'%Y-%m-%dT%H:%M:%fZ\',\'now\'))'
    ];
    if (schema.scope === "shared") parts.push('"created_by" TEXT');
    for (const [colName, colSpecRaw] of Object.entries(columns || {})) {
      if (!IDENTIFIER_RE.test(String(colName))) continue;
      if (["id", "created_at", "updated_at", "created_by"].includes(colName)) continue;
      const colSpec = (colSpecRaw && typeof colSpecRaw === "object") ? colSpecRaw : { type: colSpecRaw };
      const ctype = String(colSpec.type || "text").toLowerCase();
      let clause = quote(colName) + " " + (COLUMN_TYPES[ctype] || "TEXT");
      if (colSpec.default !== undefined && colSpec.default !== null) {
        if (ctype === "bool") clause += " DEFAULT " + (colSpec.default ? "1" : "0");
        else if (ctype === "int" || ctype === "float") clause += " DEFAULT " + Number(colSpec.default);
        else clause += " DEFAULT '" + String(colSpec.default).replace(/'/g, "''") + "'";
      }
      parts.push(clause);
    }
    db.exec("CREATE TABLE IF NOT EXISTS " + quote(name) + " (" + parts.join(", ") + ")");
  }
}

function dbFor(user) {
  ensureDatabase(user);
  const schema = loadSchema();
  if (AUTH_REQUIRED && schema.scope !== "shared" && user) return openDbs.get("u:" + user.username);
  return openDbs.get("single");
}

function tableSpec(name) {
  const schema = loadSchema();
  if (!IDENTIFIER_RE.test(name) || !schema.tables[name]) {
    const err = new Error("Table '" + name + "' is not declared.");
    err.status = 404; throw err;
  }
  return schema.tables[name];
}

function declaredColumns(spec) {
  let columns = (spec || {}).columns || {};
  if (Array.isArray(columns)) {
    const mapped = {};
    for (const entry of columns) {
      if (entry && typeof entry === "object" && entry.name) {
        const copy = Object.assign({}, entry); delete copy.name; mapped[entry.name] = copy;
      }
    }
    columns = mapped;
  }
  const result = {};
  for (const [colName, colSpecRaw] of Object.entries(columns || {})) {
    if (!IDENTIFIER_RE.test(String(colName))) continue;
    if (["id", "created_at", "updated_at", "created_by"].includes(colName)) continue;
    const colSpec = (colSpecRaw && typeof colSpecRaw === "object") ? colSpecRaw : { type: colSpecRaw };
    result[colName] = {
      type: String(colSpec.type || "text").toLowerCase(),
      notNull: Boolean(colSpec.notNull || colSpec.not_null),
      default: colSpec.default
    };
  }
  return result;
}

function coerce(column, spec, value) {
  if (value === null || value === undefined) {
    if (spec.notNull) { const e = new Error("Column '" + column + "' cannot be null."); e.status = 400; throw e; }
    return null;
  }
  const ctype = spec.type;
  if (ctype === "bool") {
    if (typeof value === "boolean" || typeof value === "number") return value ? 1 : 0;
    const text = String(value).trim().toLowerCase();
    if (["1", "true", "yes", "on"].includes(text)) return 1;
    if (["0", "false", "no", "off", ""].includes(text)) return 0;
    const e = new Error("Column '" + column + "' expects a boolean."); e.status = 400; throw e;
  }
  if (ctype === "int") {
    const n = parseInt(value, 10);
    if (Number.isNaN(n)) { const e = new Error("Column '" + column + "' expects an integer."); e.status = 400; throw e; }
    return n;
  }
  if (ctype === "float") {
    const n = Number(value);
    if (Number.isNaN(n)) { const e = new Error("Column '" + column + "' expects a number."); e.status = 400; throw e; }
    return n;
  }
  if (ctype === "json") return typeof value === "string" ? value : JSON.stringify(value);
  return String(value);
}

function validateRow(spec, payload, partial) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    const e = new Error("The body must be a JSON object."); e.status = 400; throw e;
  }
  const columns = declaredColumns(spec);
  const unknown = Object.keys(payload).filter(k => !(k in columns));
  if (unknown.length) { const e = new Error("Unknown column(s): " + unknown.join(", ")); e.status = 400; throw e; }
  const row = {};
  for (const name of Object.keys(columns)) {
    if (name in payload) row[name] = coerce(name, columns[name], payload[name]);
  }
  if (!partial) {
    const missing = Object.keys(columns).filter(name =>
      columns[name].notNull && columns[name].default === undefined && !(name in row));
    if (missing.length) { const e = new Error("Missing required column(s): " + missing.join(", ")); e.status = 400; throw e; }
  } else if (!Object.keys(row).length) {
    const e = new Error("No updatable column supplied."); e.status = 400; throw e;
  }
  return row;
}

function fail(res, status, detail) { res.status(status).json({ detail }); }

const app = express();
app.use(express.json({ limit: "1mb" }));

app.get("/api/me", (req, res) => {
  const user = currentUser(req);
  if (AUTH_REQUIRED && user === null) return fail(res, 401, "Authentication required.");
  const schema = loadSchema();
  res.json({
    id: null,
    username: user ? user.username : "local",
    is_admin: user ? Boolean(user.is_admin) : true,
    authenticated: Boolean(user && user.authenticated),
    viewer: schema.scope === "shared" ? "shared" : (user ? user.username : "local"),
    data_scope: schema.scope,
    has_backend: Boolean(Object.keys(schema.tables).length),
    auth_required: AUTH_REQUIRED,
    app: { owner: EXPORTED_FROM, slug: APP_SLUG, title: APP_TITLE }
  });
});

app.post("/api/auth/register", (req, res) => {
  if (!AUTH_REQUIRED) return fail(res, 404, "This app does not use accounts.");
  const body = req.body || {};
  const username = String(body.username || "").trim();
  const password = String(body.password || "");
  if (username.length < 3 || username.length > 60 || !/^[A-Za-z0-9_.-]+$/.test(username)) {
    return fail(res, 400, "Username must be 3-60 characters (letters, digits, _ . -).");
  }
  if (password.length < 8) return fail(res, 400, "Password must be at least 8 characters.");
  const db = getAuthDb();
  if (db.prepare("SELECT 1 FROM users WHERE username = ?").get(username)) {
    return fail(res, 409, "That username is already taken.");
  }
  const isAdmin = db.prepare("SELECT 1 FROM users LIMIT 1").get() ? 0 : 1;
  const salt = crypto.randomBytes(16);
  db.prepare("INSERT INTO users (username, pw_hash, is_admin) VALUES (?, ?, ?)")
    .run(username, hashPassword(password, salt), isAdmin);
  const token = crypto.randomBytes(32).toString("base64url");
  db.prepare("INSERT INTO sessions (token, username) VALUES (?, ?)").run(token, username);
  res.cookie(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    secure: Boolean(req.secure) || String(req.headers["x-forwarded-proto"] || "").toLowerCase() === "https",
  });
  res.status(201).json({ username, is_admin: Boolean(isAdmin), authenticated: true });
});

app.post("/api/auth/login", (req, res) => {
  if (!AUTH_REQUIRED) return fail(res, 404, "This app does not use accounts.");
  const body = req.body || {};
  const username = String(body.username || "").trim();
  const password = String(body.password || "");
  const db = getAuthDb();
  const row = db.prepare("SELECT pw_hash, is_admin FROM users WHERE username = ?").get(username);
  if (!row || !verifyPassword(password, row.pw_hash)) {
    return fail(res, 401, "Invalid username or password.");
  }
  const token = crypto.randomBytes(32).toString("base64url");
  db.prepare("INSERT INTO sessions (token, username) VALUES (?, ?)").run(token, username);
  res.cookie(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    secure: Boolean(req.secure) || String(req.headers["x-forwarded-proto"] || "").toLowerCase() === "https",
  });
  res.json({ username, is_admin: Boolean(row.is_admin), authenticated: true });
});

app.post("/api/auth/logout", (req, res) => {
  const token = readSessionCookie(req);
  if (token) getAuthDb().prepare("DELETE FROM sessions WHERE token = ?").run(token);
  res.clearCookie(SESSION_COOKIE, { path: "/" });
  res.json({ ok: true });
});

app.get("/api/schema", (req, res) => {
  const schema = loadSchema();
  res.json({
    declared: Boolean(Object.keys(schema.tables).length),
    scope: schema.scope,
    auth: schema.auth,
    tables: Object.entries(schema.tables).map(([name, spec]) => ({
      name, columns: declaredColumns(spec)
    }))
  });
});

app.get("/api/tables/:table", requireUser, (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const limit = Math.max(1, Math.min(parseInt(req.query.limit, 10) || 100, MAX_ROWS));
    const offset = Math.max(0, parseInt(req.query.offset, 10) || 0);
    const orderColumn = req.query.order || "id";
    const allowed = new Set([...Object.keys(declaredColumns(spec)), "id", "created_at", "updated_at", "created_by"]);
    if (!allowed.has(orderColumn)) return fail(res, 400, "Cannot order by '" + orderColumn + "'.");
    const direction = (req.query.desc === "false" || req.query.desc === "0") ? "ASC" : "DESC";
    const db = dbFor(req.user);
    const total = db.prepare("SELECT COUNT(*) AS n FROM " + quote(table)).get().n;
    const rows = db.prepare(
      "SELECT * FROM " + quote(table) + " ORDER BY " + quote(orderColumn) + " " + direction + " LIMIT ? OFFSET ?"
    ).all(limit, offset);
    res.json({ table, rows, total, limit, offset });
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.post("/api/tables/:table", requireUser, (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const row = validateRow(spec, req.body, false);
    if (DATA_SCOPE === "shared") row.created_by = req.user.username;
    const db = dbFor(req.user);
    const columns = Object.keys(row);
    const stmt = columns.length
      ? db.prepare("INSERT INTO " + quote(table) + " (" + columns.map(quote).join(", ") +
          ") VALUES (" + columns.map(() => "?").join(", ") + ")")
      : db.prepare("INSERT INTO " + quote(table) + " DEFAULT VALUES");
    const info = stmt.run(...columns.map(c => row[c]));
    const created = db.prepare("SELECT * FROM " + quote(table) + " WHERE id = ?").get(info.lastInsertRowid);
    res.status(201).json(created || {});
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.get("/api/tables/:table/:id", requireUser, (req, res) => {
  try {
    const table = req.params.table;
    tableSpec(table);
    const db = dbFor(req.user);
    const row = db.prepare("SELECT * FROM " + quote(table) + " WHERE id = ?").get(req.params.id);
    if (!row) return fail(res, 404, "Row not found.");
    res.json(row);
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.patch("/api/tables/:table/:id", requireUser, (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const row = validateRow(spec, req.body, true);
    const db = dbFor(req.user);
    const columns = Object.keys(row);
    const info = db.prepare(
      "UPDATE " + quote(table) + " SET " + columns.map(c => quote(c) + " = ?").join(", ") +
      ", updated_at = (strftime('%Y-%m-%dT%H:%M:%fZ','now')) WHERE id = ?"
    ).run(...columns.map(c => row[c]), req.params.id);
    if (!info.changes) return fail(res, 404, "Row not found.");
    res.json(db.prepare("SELECT * FROM " + quote(table) + " WHERE id = ?").get(req.params.id) || {});
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.delete("/api/tables/:table/:id", requireUser, (req, res) => {
  try {
    const table = req.params.table;
    tableSpec(table);
    const db = dbFor(req.user);
    const info = db.prepare("DELETE FROM " + quote(table) + " WHERE id = ?").run(req.params.id);
    if (!info.changes) return fail(res, 404, "Row not found.");
    res.json({ deleted: Number(req.params.id) });
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.post("/api/query", requireUser, (req, res) => {
  try {
    const statement = String((req.body || {}).sql || "").trim().replace(/;+$/, "").trim();
    if (!/^(select|with)\b/i.test(statement)) return fail(res, 400, "Only SELECT queries are allowed.");
    const params = (req.body || {}).params || [];
    if (!Array.isArray(params)) return fail(res, 400, "'params' must be a list.");
    const db = dbFor(req.user);
    const dbFile = AUTH_REQUIRED && DATA_SCOPE !== "shared" && req.user
      ? path.join(DATA_DIR, "users", safeUserSegment(req.user.username) + ".db")
      : DB_PATH;
    if (!fs.existsSync(dbFile)) return fail(res, 404, "This app has no data yet.");
    const ro = new Database(dbFile, { readonly: true });
    try {
      // better-sqlite3 blocks non-SELECT in readonly mode; we also validate above.
      const rows = ro.prepare(statement).all(...params).slice(0, MAX_ROWS);
      res.json({ rows, count: rows.length });
    } finally { ro.close(); }
  } catch (e) { fail(res, 400, "Query failed: " + e.message); }
});

const LOLLMS_URL = (process.env.LOLLMS_URL || "").replace(/\/+$/, "");
const LOLLMS_TOKEN = process.env.LOLLMS_TOKEN || "";
function powersBase() { return LOLLMS_URL + "/api/apps-studio/remote-powers"; }

app.get("/api/powers", (req, res) => {
  res.json({ available: Boolean(LOLLMS_URL && LOLLMS_TOKEN),
    text: Boolean(LOLLMS_URL && LOLLMS_TOKEN), image: Boolean(LOLLMS_URL && LOLLMS_TOKEN),
    speech: Boolean(LOLLMS_URL && LOLLMS_TOKEN), transcribe: false, rag: false,
    hint: (LOLLMS_URL && LOLLMS_TOKEN) ? "" : "Set LOLLMS_URL and LOLLMS_TOKEN to enable model powers." });
});

async function proxyJson(res, url, body) {
  if (!LOLLMS_URL || !LOLLMS_TOKEN) return fail(res, 503, "LOLLMS powers are not configured. Set LOLLMS_URL and LOLLMS_TOKEN, then restart the server.");
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + LOLLMS_TOKEN },
      body: JSON.stringify(body)
    });
    const text = await response.text();
    res.status(response.status).type(response.headers.get("content-type") || "application/json").send(text);
  } catch (e) { fail(res, 502, "The LoLLMs server could not be reached: " + e.message); }
}

app.post("/api/powers/text", (req, res) => {
  const b = req.body || {};
  proxyJson(res, powersBase() + "/text", {
    prompt: b.prompt, system_prompt: b.systemPrompt, temperature: b.temperature, max_tokens: b.maxTokens
  });
});
app.post("/api/powers/vision", (req, res) => {
  const b = req.body || {};
  const images = Array.isArray(b.images) ? b.images : (b.image ? [b.image] : []);
  proxyJson(res, powersBase() + "/vision", {
    prompt: b.prompt, images: images, system_prompt: b.systemPrompt,
    temperature: b.temperature !== undefined ? b.temperature : 0.4, max_tokens: b.maxTokens
  });
});
app.post("/api/powers/image", (req, res) => {
  const b = req.body || {};
  proxyJson(res, powersBase() + "/image", { prompt: b.prompt, width: b.width, height: b.height });
});
app.post("/api/powers/speech", (req, res) => {
  const b = req.body || {};
  proxyJson(res, powersBase() + "/speech", { text: b.text, voice: b.voice, language: b.language });
});

const SDK_JS = __SDK_JS__;

function injectSdk(html) {
  const tag = "<script>" + SDK_JS + "</script>";
  if (/<\/body>/i.test(html)) return html.replace(/<\/body>/i, tag + "</body>");
  return html + tag;
}

app.get("*", (req, res) => {
  try {
    const requested = decodeURIComponent((req.path || "/").replace(/^\/+/, "")) || ENTRY;
    const candidate = path.resolve(ROOT, requested);
    if (!candidate.startsWith(ROOT + path.sep) && candidate !== ROOT) return fail(res, 403, "Path traversal detected.");
    let resolved = candidate;
    let stat = null;
    try { stat = fs.statSync(resolved); } catch (e) { stat = null; }
    if (stat && stat.isDirectory()) { resolved = path.join(resolved, ENTRY); }
    const rel = path.relative(ROOT, resolved).split(path.sep);
    if (rel[0] && RESERVED_TOP_LEVEL.has(rel[0])) return fail(res, 404, "Not found.");
    if (RESERVED_FILES.has(path.basename(resolved))) return fail(res, 404, "Not found.");
    if (!fs.existsSync(resolved) || !fs.statSync(resolved).isFile()) return fail(res, 404, "Not found.");
    if (/\.(html|htm)$/i.test(resolved)) {
      let html = fs.readFileSync(resolved, "utf8");
      if (/<head[^>]*>/i.test(html)) html = html.replace(/<head[^>]*>/i, '<base href="/">');
      else html = '<base href="/">' + html;
      res.set("Cache-Control", "no-cache, must-revalidate").type("text/html").send(injectSdk(html));
      return;
    }
    res.set("Cache-Control", "no-cache, must-revalidate");
    res.sendFile(resolved);
  } catch (e) { fail(res, 500, e.message); }
});

const PORT = parseInt(process.env.PORT, 10) || 8000;
if (AUTH_REQUIRED) getAuthDb();
if (DATA_SCOPE === "shared" || !AUTH_REQUIRED) ensureDatabase({ username: "local", is_admin: true });
app.listen(PORT, "127.0.0.1", () => {
  console.log(APP_TITLE + " listening on http://127.0.0.1:" + PORT + "/");
});
'''

_NODE_PACKAGE_JSON = {
    "name": "__PKG_NAME__",
    "version": "1.0.0",
    "private": True,
    "description": "__TITLE__ - standalone export from LoLLMs Apps Studio",
    "main": "server.js",
    "scripts": {"start": "node server.js"},
    "dependencies": {"express": "^4.19.2", "better-sqlite3": "^9.6.0"},
}

_NODE_README = """# __TITLE__

Standalone **Node.js / Express** export from LoLLMs Apps Studio.

## Run

```bash
npm install
npm start
```

Then open http://127.0.0.1:8000/ .

## Backend contract

The generated server implements the same `window.appDB` API as the studio:

```js
await appDB.me();
await appDB.table('items').list();
await appDB.query('SELECT COUNT(*) FROM items');
```

* `/api/query` is read-only.
* Model `powers` proxy to a LoLLMs server when `LOLLMS_URL` and `LOLLMS_TOKEN`
  are set in the environment (the token never reaches the browser).
* __RESERVED__

## Accounts & multi-user

If `app.backend.json` declares `"auth": "required"` (or `"auth": {"required": true}`),
the server ships a built-in account system (no extra dependencies beyond those
already installed):

* `POST /api/auth/register` — create an account (first user is admin), starts a session.
* `POST /api/auth/login` / `POST /api/auth/logout` — session cookie (`app_session`,
  HttpOnly, SameSite=Lax). Passwords are salted + hashed with scrypt.
* `appDB.register(username, password)`, `appDB.login(...)`, `appDB.logout()` in the SDK.

Data scoping mirrors the platform (`app.backend.json` `scope`):

* `"scope": "user"` (default) — each account gets its own database at
  `data/users/<username>.db`; one user can never see another's rows.
* `"scope": "shared"` — one database at `data/app.db`; every row carries
  `created_by` (the authoring username).

No LoLLMs install is required. Per-user data is intentionally not exported.
"""


def _build_nodejs(title: str, slug: str, entry: str, owner: str) -> Dict[str, str]:
    pkg = dict(_NODE_PACKAGE_JSON)
    pkg["name"] = slug or "app"
    pkg["description"] = f"{title} - standalone export from LoLLMs Apps Studio"
    server = (
        _NODE_SERVER_JS
        .replace("__TITLE_JSON__", json.dumps(title))
        .replace("__SLUG_JSON__", json.dumps(slug))
        .replace("__ENTRY_JSON__", json.dumps(entry or "index.html"))
        .replace("__OWNER_JSON__", json.dumps(owner))
        .replace("__SDK_JS__", json.dumps(_sdk_js(owner, slug)))
        .replace("__TITLE__", title)
    )
    return {
        "server.js": server,
        "package.json": json.dumps(pkg, indent=2) + "\n",
        "README.md": (
            _NODE_README
            .replace("__TITLE__", title)
            .replace("__RESERVED__", _RESERVED_NOTE)
        ),
    }


# --------------------------------------------------------------------------- #
# PHP (built-in server, zero dependencies beyond PDO sqlite)
# --------------------------------------------------------------------------- #
_PHP_ROUTER = r'''<?php
// __TITLE__ - standalone PHP server (generated by LoLLMs Apps Studio).
// Run:  php -S 127.0.0.1:8000 router.php   then open http://127.0.0.1:8000/

declare(strict_types=1);

const APP_TITLE = __TITLE_JSON__;
const APP_SLUG = __SLUG_JSON__;
const ENTRY = __ENTRY_JSON__;
const EXPORTED_FROM = __OWNER_JSON__;

define('ROOT', __DIR__);
define('DATA_DIR', ROOT . DIRECTORY_SEPARATOR . 'data');
define('DB_PATH', DATA_DIR . DIRECTORY_SEPARATOR . 'app.db');
define('AUTH_DB_PATH', DATA_DIR . DIRECTORY_SEPARATOR . 'auth.db');
define('SCHEMA_PATH', ROOT . DIRECTORY_SEPARATOR . 'app.backend.json');
define('SESSION_COOKIE', 'app_session');
define('MAX_ROWS', 500);

$RESERVED_TOP_LEVEL = ['data', 'node_modules', '__pycache__', '.git'];
$RESERVED_FILES = ['router.php', 'composer.json', 'app.backend.resolved.json', 'README.md', 'auth.db'];

function json_out($payload, int $status = 200): void {
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}
function fail(int $status, string $detail): void {
    json_out(['detail' => $detail], $status);
}
function parse_auth($raw): array {
    $value = is_array($raw) ? ($raw['auth'] ?? null) : null;
    $required = false;
    if (is_bool($value)) $required = $value;
    elseif (is_string($value)) $required = in_array(strtolower(trim($value)), ['required', 'true', 'on', 'yes', 'multi_user', 'multi-user'], true);
    elseif (is_array($value)) $required = (bool)($value['required'] ?? false);
    return ['required' => $required];
}

function load_schema(): array {
    if (!is_file(SCHEMA_PATH)) return ['scope' => 'user', 'auth' => ['required' => false], 'tables' => []];
    $raw = json_decode((string)@file_get_contents(SCHEMA_PATH), true);
    if (!is_array($raw)) return ['scope' => 'user', 'auth' => ['required' => false], 'tables' => []];
    $scope = strtolower((string)($raw['scope'] ?? 'user')) === 'shared' ? 'shared' : 'user';
    $tables = (isset($raw['tables']) && is_array($raw['tables'])) ? $raw['tables'] : [];
    return ['scope' => $scope, 'auth' => parse_auth($raw), 'tables' => $tables];
}

$SCHEMA_CACHE = null;
function schema_info(): array {
    global $SCHEMA_CACHE;
    if ($SCHEMA_CACHE === null) $SCHEMA_CACHE = load_schema();
    return $SCHEMA_CACHE;
}
function auth_required(): bool { return (bool)(schema_info()['auth']['required'] ?? false); }
function data_scope(): string { return (string)(schema_info()['scope'] ?? 'user'); }

// ---------------------------------------------------------------------------
// Accounts + sessions (opt-in: only when app.backend.json declares auth)
// ---------------------------------------------------------------------------
function auth_db(): PDO {
    if (!is_dir(DATA_DIR)) @mkdir(DATA_DIR, 0775, true);
    $pdo = new PDO('sqlite:' . AUTH_DB_PATH);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
    $pdo->exec("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))");
    $pdo->exec("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))");
    return $pdo;
}
function current_user(): ?array {
    if (!auth_required()) return ['username' => 'local', 'is_admin' => true, 'authenticated' => false];
    $token = $_COOKIE[SESSION_COOKIE] ?? '';
    if (!$token) return null;
    $pdo = auth_db();
    $stmt = $pdo->prepare("SELECT u.username AS username, u.is_admin AS is_admin FROM sessions s JOIN users u ON u.username = s.username WHERE s.token = ?");
    $stmt->execute([$token]);
    $row = $stmt->fetch();
    if (!$row) return null;
    return ['username' => $row['username'], 'is_admin' => (bool)$row['is_admin'], 'authenticated' => true];
}
function require_user(): array {
    $user = current_user();
    if ($user === null) { fail(401, 'Authentication required.'); exit; }
    return $user;
}
function safe_user_segment(string $name): string {
    $s = preg_replace('/[^A-Za-z0-9_.-]/', '_', $name ?: 'user');
    return trim((string)$s, '._') ?: 'user';
}
function viewer_db_path(array $user): string {
    if (!auth_required() || data_scope() === 'shared') return DB_PATH;
    $dir = DATA_DIR . DIRECTORY_SEPARATOR . 'users';
    if (!is_dir($dir)) @mkdir($dir, 0775, true);
    return $dir . DIRECTORY_SEPARATOR . safe_user_segment((string)$user['username']) . '.db';
}
function ident_ok(string $name): bool {
    return (bool)preg_match('/^[a-z_][a-z0-9_]{0,62}$/', $name);
}
function pq(string $identifier): string { return '"' . str_replace('"', '""', $identifier) . '"'; }

// The resolved caller for the current request (set once at the top of the API
// branch). pdo()/ensure_database() read it so every call site is viewer-aware
// without threading the user through each function.
$ACTIVE_USER = null;
function active_db_path(): string {
    global $ACTIVE_USER;
    if ($ACTIVE_USER !== null && auth_required()) return viewer_db_path($ACTIVE_USER);
    return DB_PATH;
}

function pdo(): PDO {
    $dbFile = active_db_path();
    if (!is_dir(dirname($dbFile))) @mkdir(dirname($dbFile), 0775, true);
    $pdo = new PDO('sqlite:' . $dbFile);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
    return $pdo;
}

function ensure_database(): void {
    $schema = load_schema();
    if (!$schema['tables']) return;
    $pdo = pdo();
    $pdo->exec('PRAGMA journal_mode = WAL');
    $types = ['text' => 'TEXT', 'int' => 'INTEGER', 'float' => 'REAL',
              'bool' => 'INTEGER', 'datetime' => 'TEXT', 'json' => 'TEXT'];
    foreach ($schema['tables'] as $name => $spec) {
        if (!ident_ok((string)$name)) continue;
        $columns = $spec['columns'] ?? [];
        if (isset($columns[0]) || (!is_array($columns) || array_is_list($columns))) {
            $mapped = [];
            foreach ($columns as $entry) {
                if (is_array($entry) && isset($entry['name'])) {
                    $n = $entry['name']; unset($entry['name']); $mapped[$n] = $entry;
                }
            }
            $columns = $mapped;
        }
        $parts = [
            '"id" INTEGER PRIMARY KEY AUTOINCREMENT',
            '"created_at" TEXT NOT NULL DEFAULT (strftime(\'%Y-%m-%dT%H:%M:%fZ\',\'now\'))',
            '"updated_at" TEXT NOT NULL DEFAULT (strftime(\'%Y-%m-%dT%H:%M:%fZ\',\'now\'))',
        ];
        if ($schema['scope'] === 'shared') $parts[] = '"created_by" TEXT';
        foreach ($columns as $colName => $colSpec) {
            if (!ident_ok((string)$colName)) continue;
            if (in_array($colName, ['id', 'created_at', 'updated_at', 'created_by'], true)) continue;
            if (!is_array($colSpec)) $colSpec = ['type' => $colSpec];
            $ctype = strtolower((string)($colSpec['type'] ?? 'text'));
            $clause = pq((string)$colName) . ' ' . ($types[$ctype] ?? 'TEXT');
            if (array_key_exists('default', $colSpec) && $colSpec['default'] !== null) {
                $def = $colSpec['default'];
                if ($ctype === 'bool') $clause .= ' DEFAULT ' . ($def ? '1' : '0');
                elseif ($ctype === 'int' || $ctype === 'float') $clause .= ' DEFAULT ' . (0 + $def);
                else $clause .= " DEFAULT '" . str_replace("'", "''", (string)$def) . "'";
            }
            $parts[] = $clause;
        }
        $pdo->exec('CREATE TABLE IF NOT EXISTS ' . pq((string)$name) . ' (' . implode(', ', $parts) . ')');
    }
}

function table_spec(string $name): array {
    $schema = load_schema();
    if (!ident_ok($name) || !isset($schema['tables'][$name])) {
        fail(404, "Table '$name' is not declared.");
        exit;
    }
    return $schema['tables'][$name];
}

function declared_columns(array $spec): array {
    $columns = $spec['columns'] ?? [];
    if (!is_array($columns)) return [];
    if (array_is_list($columns)) {
        $mapped = [];
        foreach ($columns as $entry) {
            if (is_array($entry) && isset($entry['name'])) {
                $n = $entry['name']; unset($entry['name']); $mapped[$n] = $entry;
            }
        }
        $columns = $mapped;
    }
    $result = [];
    foreach ($columns as $colName => $colSpec) {
        if (!ident_ok((string)$colName)) continue;
        if (in_array($colName, ['id', 'created_at', 'updated_at', 'created_by'], true)) continue;
        if (!is_array($colSpec)) $colSpec = ['type' => $colSpec];
        $result[(string)$colName] = [
            'type' => strtolower((string)($colSpec['type'] ?? 'text')),
            'notNull' => (bool)($colSpec['notNull'] ?? $colSpec['not_null'] ?? false),
            'default' => $colSpec['default'] ?? null,
        ];
    }
    return $result;
}

function coerce_value(string $column, array $spec, $value) {
    if ($value === null) {
        if ($spec['notNull']) { fail(400, "Column '$column' cannot be null."); exit; }
        return null;
    }
    $ctype = $spec['type'];
    if ($ctype === 'bool') {
        if (is_bool($value) || is_int($value) || is_float($value)) return $value ? 1 : 0;
        $text = strtolower(trim((string)$value));
        if (in_array($text, ['1', 'true', 'yes', 'on'], true)) return 1;
        if (in_array($text, ['0', 'false', 'no', 'off', ''], true)) return 0;
        fail(400, "Column '$column' expects a boolean."); exit;
    }
    if ($ctype === 'int') {
        if (!is_numeric($value)) { fail(400, "Column '$column' expects an integer."); exit; }
        return (int)$value;
    }
    if ($ctype === 'float') {
        if (!is_numeric($value)) { fail(400, "Column '$column' expects a number."); exit; }
        return (float)$value;
    }
    if ($ctype === 'json') return is_string($value) ? $value : json_encode($value);
    return (string)$value;
}

function validate_row(array $spec, $payload, bool $partial): array {
    if (!is_array($payload) || array_is_list($payload) && $payload !== []) {
        fail(400, 'The body must be a JSON object.'); exit;
    }
    $columns = declared_columns($spec);
    $unknown = array_values(array_diff(array_keys($payload), array_keys($columns)));
    if ($unknown) { fail(400, 'Unknown column(s): ' . implode(', ', $unknown)); exit; }
    $row = [];
    foreach ($columns as $name => $colSpec) {
        if (array_key_exists($name, $payload)) {
            $row[$name] = coerce_value($name, $colSpec, $payload[$name]);
        }
    }
    if (!$partial) {
        $missing = [];
        foreach ($columns as $name => $colSpec) {
            if ($colSpec['notNull'] && $colSpec['default'] === null && !array_key_exists($name, $row)) {
                $missing[] = $name;
            }
        }
        if ($missing) { fail(400, 'Missing required column(s): ' . implode(', ', $missing)); exit; }
    } elseif (!$row) {
        fail(400, 'No updatable column supplied.'); exit;
    }
    return $row;
}

function request_json(): array {
    $raw = (string)@file_get_contents('php://input');
    $data = $raw === '' ? [] : json_decode($raw, true);
    return is_array($data) ? $data : [];
}

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';

if (strpos($path, '/api/') === 0) {
    $api = substr($path, 5);
    $segments = array_values(array_filter(explode('/', $api), fn($p) => $p !== ''));

    // ---- Accounts (only when the app declares auth required) --------------
    if ($api === 'auth/register' && $method === 'POST') {
        if (!auth_required()) { fail(404, 'This app does not use accounts.'); return true; }
        $body = request_json();
        $username = trim((string)($body['username'] ?? ''));
        $password = (string)($body['password'] ?? '');
        if (strlen($username) < 3 || strlen($username) > 60 || !preg_match('/^[A-Za-z0-9_.-]+$/', $username)) {
            fail(400, 'Username must be 3-60 characters (letters, digits, _ . -).'); return true;
        }
        if (strlen($password) < 8) { fail(400, 'Password must be at least 8 characters.'); return true; }
        $adb = auth_db();
        $exists = $adb->prepare('SELECT 1 FROM users WHERE username = ?');
        $exists->execute([$username]);
        if ($exists->fetch()) { fail(409, 'That username is already taken.'); return true; }
        $isAdmin = $adb->query('SELECT 1 FROM users LIMIT 1')->fetch() ? 0 : 1;
        $adb->prepare('INSERT INTO users (username, pw_hash, is_admin) VALUES (?, ?, ?)')
            ->execute([$username, password_hash($password, PASSWORD_DEFAULT), $isAdmin]);
        $token = bin2hex(random_bytes(32));
        $adb->prepare('INSERT INTO sessions (token, username) VALUES (?, ?)')->execute([$token, $username]);
        setcookie(SESSION_COOKIE, $token, ['httponly' => true, 'samesite' => 'Lax', 'path' => '/', 'secure' => (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')]);
        json_out(['username' => $username, 'is_admin' => (bool)$isAdmin, 'authenticated' => true], 201);
        return true;
    }
    if ($api === 'auth/login' && $method === 'POST') {
        if (!auth_required()) { fail(404, 'This app does not use accounts.'); return true; }
        $body = request_json();
        $username = trim((string)($body['username'] ?? ''));
        $password = (string)($body['password'] ?? '');
        $adb = auth_db();
        $stmt = $adb->prepare('SELECT pw_hash, is_admin FROM users WHERE username = ?');
        $stmt->execute([$username]);
        $row = $stmt->fetch();
        if (!$row || !password_verify($password, (string)$row['pw_hash'])) {
            fail(401, 'Invalid username or password.'); return true;
        }
        $token = bin2hex(random_bytes(32));
        $adb->prepare('INSERT INTO sessions (token, username) VALUES (?, ?)')->execute([$token, $username]);
        setcookie(SESSION_COOKIE, $token, ['httponly' => true, 'samesite' => 'Lax', 'path' => '/', 'secure' => (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')]);
        json_out(['username' => $username, 'is_admin' => (bool)$row['is_admin'], 'authenticated' => true]);
        return true;
    }
    if ($api === 'auth/logout' && $method === 'POST') {
        $token = $_COOKIE[SESSION_COOKIE] ?? '';
        if ($token && is_file(AUTH_DB_PATH)) {
            auth_db()->prepare('DELETE FROM sessions WHERE token = ?')->execute([$token]);
        }
        setcookie(SESSION_COOKIE, '', ['expires' => time() - 3600, 'path' => '/']);
        json_out(['ok' => true]);
        return true;
    }

    if ($api === 'me' && $method === 'GET') {
        $user = current_user();
        if (auth_required() && $user === null) { fail(401, 'Authentication required.'); return true; }
        $schema = load_schema();
        json_out([
            'id' => null,
            'username' => $user ? $user['username'] : 'local',
            'is_admin' => $user ? (bool)$user['is_admin'] : true,
            'authenticated' => (bool)($user['authenticated'] ?? false),
            'viewer' => $schema['scope'] === 'shared' ? 'shared' : ($user ? $user['username'] : 'local'),
            'data_scope' => $schema['scope'], 'has_backend' => count($schema['tables']) > 0,
            'auth_required' => auth_required(),
            'app' => ['owner' => EXPORTED_FROM, 'slug' => APP_SLUG, 'title' => APP_TITLE],
        ]);
        return true;
    }
    if ($api === 'schema' && $method === 'GET') {
        $schema = load_schema();
        $tables = [];
        foreach ($schema['tables'] as $name => $spec) {
            $tables[] = ['name' => (string)$name, 'columns' => declared_columns($spec)];
        }
        json_out(['declared' => count($tables) > 0, 'scope' => $schema['scope'], 'auth' => $schema['auth'], 'tables' => $tables]);
        return true;
    }

    // Resolve the caller for every data route (require a user when auth is on).
    $ACTIVE_USER = current_user();
    if (auth_required() && $ACTIVE_USER === null && $segments[0] === 'tables') {
        fail(401, 'Authentication required.'); return true;
    }

    if ($api === 'query' && $method === 'POST') {
        if (auth_required() && $ACTIVE_USER === null) { fail(401, 'Authentication required.'); return true; }
        $body = request_json();
        $statement = rtrim(trim((string)($body['sql'] ?? '')), '; ');
        if ($statement === '' || !preg_match('/^(select|with)\b/i', $statement)) {
            fail(400, 'Only SELECT queries are allowed.'); return true;
        }
        $params = $body['params'] ?? [];
        if (!is_array($params)) { fail(400, "'params' must be a list."); return true; }
        $qdb = active_db_path();
        if (!is_file($qdb)) { fail(404, 'This app has no data yet.'); return true; }
        try {
            $ro = new PDO('sqlite:' . $qdb, null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
            $ro->exec('PRAGMA query_only = ON');
            $stmt = $ro->prepare($statement);
            $stmt->execute(array_values($params));
            $rows = $stmt->fetchAll(PDO::FETCH_ASSOC);
            $rows = array_slice($rows, 0, MAX_ROWS);
            json_out(['rows' => $rows, 'count' => count($rows)]);
        } catch (Throwable $e) {
            fail(400, 'Query failed: ' . $e->getMessage());
        }
        return true;
    }
    if ($api === 'powers' && $method === 'GET') {
        $url = rtrim((string)getenv('LOLLMS_URL'), '/');
        $token = (string)getenv('LOLLMS_TOKEN');
        $ready = $url !== '' && $token !== '';
        json_out([
            'available' => $ready, 'text' => $ready, 'image' => $ready, 'speech' => $ready,
            'transcribe' => false, 'rag' => false,
            'hint' => $ready ? '' : 'Set LOLLMS_URL and LOLLMS_TOKEN to enable model powers.',
        ]);
        return true;
    }
    if (count($segments) >= 2 && $segments[0] === 'powers' && $method === 'POST') {
        $url = rtrim((string)getenv('LOLLMS_URL'), '/');
        $token = (string)getenv('LOLLMS_TOKEN');
        if ($url === '' || $token === '') {
            fail(503, 'LOLLMS powers are not configured. Set LOLLMS_URL and LOLLMS_TOKEN, then restart the server.');
            return true;
        }
        $body = request_json();
        $kind = $segments[1];
        if ($kind === 'text') {
            $payload = ['prompt' => $body['prompt'] ?? '', 'system_prompt' => $body['systemPrompt'] ?? null,
                        'temperature' => $body['temperature'] ?? null, 'max_tokens' => $body['maxTokens'] ?? null];
        } elseif ($kind === 'vision') {
            $images = (isset($body['images']) && is_array($body['images'])) ? $body['images'] : (isset($body['image']) ? [$body['image']] : []);
            $payload = ['prompt' => $body['prompt'] ?? '', 'images' => $images, 'system_prompt' => $body['systemPrompt'] ?? null,
                        'temperature' => $body['temperature'] ?? 0.4, 'max_tokens' => $body['maxTokens'] ?? null];
        } elseif ($kind === 'image') {
            $payload = ['prompt' => $body['prompt'] ?? '', 'width' => $body['width'] ?? null, 'height' => $body['height'] ?? null];
        } elseif ($kind === 'speech') {
            $payload = ['text' => $body['text'] ?? '', 'voice' => $body['voice'] ?? null, 'language' => $body['language'] ?? null];
        } else { fail(404, 'Unknown power.'); return true; }
        $target = $url . '/api/apps-studio/remote-powers/' . $kind;
        $context = stream_context_create(['http' => [
            'method' => 'POST', 'ignore_errors' => true, 'timeout' => 120,
            'header' => "Content-Type: application/json\r\nAuthorization: Bearer $token\r\n",
            'content' => json_encode($payload),
        ]]);
        $response = @file_get_contents($target, false, $context);
        $status = 502;
        $contentType = 'application/json';
        foreach (($http_response_header ?? []) as $line) {
            if (preg_match('#^HTTP/\S+\s+(\d{3})#', $line, $m)) $status = (int)$m[1];
            if (stripos($line, 'content-type:') === 0) $contentType = trim(substr($line, 13));
        }
        if ($response === false) { fail(502, 'The LoLLMs server could not be reached.'); return true; }
        http_response_code($status);
        header('Content-Type: ' . $contentType);
        echo $response;
        return true;
    }
    if ($segments[0] === 'tables' && isset($segments[1])) {
        $table = $segments[1];
        $rowId = $segments[2] ?? null;
        try {
            if ($rowId === null && $method === 'GET') {
                $spec = table_spec($table);
                $limit = max(1, min((int)($_GET['limit'] ?? 100), MAX_ROWS));
                $offset = max(0, (int)($_GET['offset'] ?? 0));
                $order = (string)($_GET['order'] ?? 'id');
                $allowed = array_merge(array_keys(declared_columns($spec)), ['id', 'created_at', 'updated_at', 'created_by']);
                if (!in_array($order, $allowed, true)) { fail(400, "Cannot order by '$order'."); return true; }
                $desc = !in_array(strtolower((string)($_GET['desc'] ?? 'true')), ['false', '0'], true);
                $direction = $desc ? 'DESC' : 'ASC';
                ensure_database();
                $pdo = pdo();
                $total = (int)$pdo->query('SELECT COUNT(*) FROM ' . pq($table))->fetchColumn();
                $stmt = $pdo->prepare('SELECT * FROM ' . pq($table) . ' ORDER BY ' . pq($order) . " $direction LIMIT ? OFFSET ?");
                $stmt->bindValue(1, $limit, PDO::PARAM_INT);
                $stmt->bindValue(2, $offset, PDO::PARAM_INT);
                $stmt->execute();
                json_out(['table' => $table, 'rows' => $stmt->fetchAll(), 'total' => $total, 'limit' => $limit, 'offset' => $offset]);
                return true;
            }
            if ($rowId === null && $method === 'POST') {
                $spec = table_spec($table);
                $row = validate_row($spec, request_json(), false);
                if (data_scope() === 'shared' && $ACTIVE_USER !== null) {
                    $row['created_by'] = $ACTIVE_USER['username'];
                }
                ensure_database();
                $pdo = pdo();
                $columns = array_keys($row);
                if ($columns) {
                    $placeholders = implode(', ', array_fill(0, count($columns), '?'));
                    $stmt = $pdo->prepare('INSERT INTO ' . pq($table) . ' (' . implode(', ', array_map('pq', $columns)) . ") VALUES ($placeholders)");
                    $stmt->execute(array_values($row));
                } else {
                    $pdo->exec('INSERT INTO ' . pq($table) . ' DEFAULT VALUES');
                }
                $id = (int)$pdo->lastInsertId();
                $stmt = $pdo->prepare('SELECT * FROM ' . pq($table) . ' WHERE id = ?');
                $stmt->execute([$id]);
                json_out($stmt->fetch() ?: [], 201);
                return true;
            }
            if ($rowId !== null && $method === 'GET') {
                table_spec($table);
                ensure_database();
                $stmt = pdo()->prepare('SELECT * FROM ' . pq($table) . ' WHERE id = ?');
                $stmt->execute([(int)$rowId]);
                $row = $stmt->fetch();
                if (!$row) { fail(404, 'Row not found.'); return true; }
                json_out($row);
                return true;
            }
            if ($rowId !== null && $method === 'PATCH') {
                $spec = table_spec($table);
                $row = validate_row($spec, request_json(), true);
                ensure_database();
                $columns = array_keys($row);
                $assignments = implode(', ', array_map(fn($c) => pq($c) . ' = ?', $columns));
                $params = array_values($row);
                $params[] = (int)$rowId;
                $pdo = pdo();
                $stmt = $pdo->prepare('UPDATE ' . pq($table) . " SET $assignments, updated_at = (strftime('%Y-%m-%dT%H:%M:%fZ','now')) WHERE id = ?");
                $stmt->execute($params);
                if ($stmt->rowCount() === 0) { fail(404, 'Row not found.'); return true; }
                $stmt = $pdo->prepare('SELECT * FROM ' . pq($table) . ' WHERE id = ?');
                $stmt->execute([(int)$rowId]);
                json_out($stmt->fetch() ?: []);
                return true;
            }
            if ($rowId !== null && $method === 'DELETE') {
                table_spec($table);
                ensure_database();
                $stmt = pdo()->prepare('DELETE FROM ' . pq($table) . ' WHERE id = ?');
                $stmt->execute([(int)$rowId]);
                if ($stmt->rowCount() === 0) { fail(404, 'Row not found.'); return true; }
                json_out(['deleted' => (int)$rowId]);
                return true;
            }
        } catch (Throwable $e) {
            fail(500, $e->getMessage());
            return true;
        }
    }
    fail(404, 'Not found.');
    return true;
}

// ---------------------------------------------------------------------------
// Static app files + injected appDB SDK
// ---------------------------------------------------------------------------
$SDK_JS = <<<'SDK'
__SDK_JS_PLACEHOLDER__
SDK;

function inject_sdk(string $html, string $sdk): string {
    $tag = '<script>' . $sdk . '</script>';
    $count = 0;
    $out = preg_replace('#</body>#i', $tag . '</body>', $html, 1, $count);
    return $count ? (string)$out : $html . $tag;
}

$requested = ltrim(urldecode($path), '/');
if ($requested === '') $requested = ENTRY;
$candidate = realpath(ROOT . DIRECTORY_SEPARATOR . $requested);
$rootReal = realpath(ROOT);
if ($candidate === false) {
    // Fall back to a literal join for the not-found check so traversal is still judged.
    $candidate = ROOT . DIRECTORY_SEPARATOR . $requested;
}
if ($rootReal !== false && strpos($candidate, $rootReal) !== 0) { fail(403, 'Path traversal detected.'); return true; }
if (is_dir($candidate)) $candidate = $candidate . DIRECTORY_SEPARATOR . ENTRY;
$rel = ltrim(str_replace($rootReal ?: ROOT, '', $candidate), DIRECTORY_SEPARATOR);
$top = explode(DIRECTORY_SEPARATOR, $rel)[0] ?? '';
if (in_array($top, $RESERVED_TOP_LEVEL, true) || in_array(basename($candidate), $RESERVED_FILES, true)) {
    fail(404, 'Not found.'); return true;
}
if (!is_file($candidate)) { fail(404, 'Not found.'); return true; }

header('Cache-Control: no-cache, must-revalidate');
if (preg_match('/\.(html|htm)$/i', $candidate)) {
    $html = (string)file_get_contents($candidate);
    if (preg_match('/<head[^>]*>/i', $html)) {
        $html = (string)preg_replace('/<head[^>]*>/i', '<base href="/">', $html, 1);
    } else {
        $html = '<base href="/">' . $html;
    }
    header('Content-Type: text/html; charset=utf-8');
    echo inject_sdk($html, $SDK_JS);
    return true;
}

$mime = function (string $file): string {
    $ext = strtolower(pathinfo($file, PATHINFO_EXTENSION));
    $map = ['html' => 'text/html', 'htm' => 'text/html', 'js' => 'application/javascript',
        'mjs' => 'application/javascript', 'css' => 'text/css', 'json' => 'application/json',
        'png' => 'image/png', 'jpg' => 'image/jpeg', 'jpeg' => 'image/jpeg', 'gif' => 'image/gif',
        'webp' => 'image/webp', 'svg' => 'image/svg+xml', 'ico' => 'image/x-icon',
        'mp3' => 'audio/mpeg', 'wav' => 'audio/wav', 'ogg' => 'audio/ogg',
        'mp4' => 'video/mp4', 'webm' => 'video/webm', 'glb' => 'model/gltf-binary',
        'gltf' => 'model/gltf+json', 'woff' => 'font/woff', 'woff2' => 'font/woff2',
        'wasm' => 'application/wasm', 'txt' => 'text/plain', 'md' => 'text/markdown'];
    return $map[$ext] ?? 'application/octet-stream';
};
header('Content-Type: ' . $mime($candidate));
header('Content-Length: ' . (string)filesize($candidate));
readfile($candidate);
return true;
'''

_PHP_README = """# __TITLE__

Standalone **PHP** export from LoLLMs Apps Studio.

## Run

```bash
php -S 127.0.0.1:8000 router.php
```

Then open http://127.0.0.1:8000/ .

Requirements: PHP 8.1+ with the `pdo_sqlite` extension (bundled with most builds).

## Backend contract

The router implements the same `window.appDB` API as the studio:

* `/api/query` is read-only (`PRAGMA query_only`).
* Model `powers` proxy to a LoLLMs server when `LOLLMS_URL` and `LOLLMS_TOKEN`
  are set in the environment (the token never reaches the browser).
* __RESERVED__

## Accounts & multi-user

If `app.backend.json` declares `"auth": "required"` (or `"auth": {"required": true}`),
the router ships a built-in account system (PHP's own `password_hash`):

* `POST /api/auth/register` — create an account (first user is admin), starts a session.
* `POST /api/auth/login` / `POST /api/auth/logout` — session cookie (`app_session`,
  HttpOnly, SameSite=Lax).
* `appDB.register(username, password)`, `appDB.login(...)`, `appDB.logout()` in the SDK.

Data scoping mirrors the platform (`app.backend.json` `scope`):

* `"scope": "user"` (default) — each account gets its own database at
  `data/users/<username>.db`.
* `"scope": "shared"` — one database at `data/app.db`; every row carries
  `created_by` (the authoring username).

No LoLLMs install is required. Per-user data is intentionally not exported.
"""


def _build_php(title: str, slug: str, entry: str, owner: str) -> Dict[str, str]:
    router = (
        _PHP_ROUTER
        .replace("__TITLE_JSON__", json.dumps(title))
        .replace("__SLUG_JSON__", json.dumps(slug))
        .replace("__ENTRY_JSON__", json.dumps(entry or "index.html"))
        .replace("__OWNER_JSON__", json.dumps(owner))
        .replace("__SDK_JS_PLACEHOLDER__", _sdk_js(owner, slug))
        .replace("__TITLE__", title)
    )
    return {
        "router.php": router,
        "README.md": _PHP_README.replace("__TITLE__", title).replace("__RESERVED__", _RESERVED_NOTE),
    }


# --------------------------------------------------------------------------- #
# Desktop app (Electron, reuses the Node server as its backend)
# --------------------------------------------------------------------------- #
_DESKTOP_MAIN_JS = r'''// __TITLE__ - desktop app (Electron), generated by LoLLMs Apps Studio.
"use strict";
const { app, BrowserWindow } = require("electron");
const path = require("path");
const { spawn } = require("child_process");

let serverProcess = null;
let mainWindow = null;

function startServer() {
  return new Promise((resolve, reject) => {
    const port = 8391;
    serverProcess = spawn(process.execPath, [path.join(__dirname, "server.js")], {
      env: Object.assign({}, process.env, { PORT: String(port), ELECTRON_RUN_AS_NODE: "1" }),
      stdio: ["ignore", "pipe", "pipe"]
    });
    let settled = false;
    const timer = setTimeout(() => {
      if (!settled) { settled = true; resolve(port); }
    }, 4000);
    serverProcess.stdout.on("data", chunk => {
      process.stdout.write(chunk);
      if (!settled && String(chunk).includes("listening")) {
        settled = true; clearTimeout(timer); resolve(port);
      }
    });
    serverProcess.stderr.on("data", chunk => process.stderr.write(chunk));
    serverProcess.on("exit", code => {
      if (!settled) { settled = true; clearTimeout(timer); reject(new Error("Server exited with code " + code)); }
    });
  });
}

async function createWindow() {
  const port = await startServer();
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    title: __TITLE_JSON__,
    webPreferences: { contextIsolation: true, nodeIntegration: false }
  });
  mainWindow.loadURL("http://127.0.0.1:" + port + "/");
}

app.whenReady().then(createWindow);
app.on("window-all-closed", () => {
  if (serverProcess) { try { serverProcess.kill(); } catch (e) {} }
  if (process.platform !== "darwin") app.quit();
});
app.on("before-quit", () => {
  if (serverProcess) { try { serverProcess.kill(); } catch (e) {} }
});
'''

_DESKTOP_PACKAGE_JSON = {
    "name": "__PKG_NAME__",
    "version": "1.0.0",
    "private": True,
    "description": "__TITLE__ - desktop export from LoLLMs Apps Studio",
    "main": "main.js",
    "scripts": {"start": "electron ."},
    "devDependencies": {"electron": "^31.0.0"},
    "dependencies": {"express": "^4.19.2", "better-sqlite3": "^9.6.0"},
}

_DESKTOP_README = """# __TITLE__

**Desktop** export (Electron) from LoLLMs Apps Studio.

## Run

```bash
npm install
npm start
```

The Electron main process starts the bundled Node/Express server on a local
port and opens it in a native window. The app's backend is the same `window.appDB`
contract as the studio (SQLite in `data/app.db`).

## Package as an installer

Use `electron-builder` or `electron-forge` against this folder to produce a
platform installer.

* Model `powers` proxy to LoLLMs when `LOLLMS_URL` and `LOLLMS_TOKEN` are set.
* __RESERVED__
* Per-user data is intentionally not exported.
"""


def _build_desktop(title: str, slug: str, entry: str, owner: str) -> Dict[str, str]:
    files = _build_nodejs(title, slug, entry, owner)
    files.pop("README.md", None)
    pkg = dict(_DESKTOP_PACKAGE_JSON)
    pkg["name"] = slug or "app"
    pkg["description"] = f"{title} - desktop export from LoLLMs Apps Studio"
    files["package.json"] = json.dumps(pkg, indent=2) + "\n"
    files["main.js"] = _DESKTOP_MAIN_JS.replace("__TITLE_JSON__", json.dumps(title)).replace("__TITLE__", title)
    files["README.md"] = (
        _DESKTOP_README.replace("__TITLE__", title).replace("__RESERVED__", _RESERVED_NOTE)
    )
    return files


# --------------------------------------------------------------------------- #
# WordPress plugin
# --------------------------------------------------------------------------- #
# A WordPress plugin is a folder under wp-content/plugins/<slug>/ with a main
# PHP file carrying the plugin header. The app's own files are already copied to
# that folder by the caller and are served directly by the web server as static
# assets; the plugin only adds:
#   * the plugin header + a [lollms_app] shortcode that renders the app inline
#     in any page/post with a <base href> pointing at the plugin URL and a
#     window.appDB shim bound to a WP REST namespace;
#   * a REST namespace (lollms-app/v1) implementing the same appDB contract
#     (/me, /schema, /tables/..., /query) backed by $wpdb tables created from
#     app.backend.json on activation.
_WP_SDK_SHIM = r"""
(function () {
  "use strict";
  var CFG = window.__LOLLMS_APP__ || {};
  var BASE = CFG.rest || "/wp-json/lollms-app/v1";
  var NONCE = CFG.nonce || "";
  function request(method, path, body) {
    return fetch(BASE + path, {
      method: method,
      credentials: "same-origin",
      headers: Object.assign(
        { "X-WP-Nonce": NONCE },
        body === undefined ? {} : { "Content-Type": "application/json" }
      ),
      body: body === undefined ? undefined : JSON.stringify(body)
    }).then(function (response) {
      var ct = response.headers.get("content-type") || "";
      var parsed = ct.indexOf("json") !== -1 ? response.json() : response.text();
      return parsed.then(function (data) {
        if (!response.ok) {
          var detail = data && data.detail ? data.detail : ("HTTP " + response.status);
          throw new Error(detail);
        }
        return data;
      });
    });
  }
  function qs(params) {
    var parts = [];
    Object.keys(params || {}).forEach(function (k) {
      if (params[k] !== undefined && params[k] !== null && params[k] !== "") {
        parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(params[k]));
      }
    });
    return parts.length ? ("?" + parts.join("&")) : "";
  }
  window.appDB = {
    me: function () { return request("GET", "/me"); },
    schema: function () { return request("GET", "/schema"); },
    list: function (table, opts) { return request("GET", "/tables/" + encodeURIComponent(table) + qs(opts)); },
    get: function (table, id) { return request("GET", "/tables/" + encodeURIComponent(table) + "/" + encodeURIComponent(id)); },
    create: function (table, row) { return request("POST", "/tables/" + encodeURIComponent(table), row); },
    update: function (table, id, patch) { return request("PATCH", "/tables/" + encodeURIComponent(table) + "/" + encodeURIComponent(id), patch); },
    remove: function (table, id) { return request("DELETE", "/tables/" + encodeURIComponent(table) + "/" + encodeURIComponent(id)); },
    query: function (sql) { return request("POST", "/query", { sql: sql }); }
  };
  function unavailable(feature) {
    return Promise.reject(new Error("The '" + feature + "' power is not available in the WordPress plugin export."));
  }
  window.lollmsPowers = {
    status: function () { return request("GET", "/powers"); },
    text: function () { return unavailable("text"); },
    vision: function () { return unavailable("vision"); },
    visionStream: function () { return unavailable("vision"); },
    image: function () { return unavailable("image"); },
    speech: function () { return unavailable("speech"); },
    transcribe: function () { return unavailable("transcribe"); }
  };
})();
"""

_WP_PLUGIN_PHP = r'''<?php
/**
 * Plugin Name: __TITLE__
 * Description: __TITLE__ - exported from LoLLMs Apps Studio as a WordPress plugin.
 * Version: 1.0.0
 * Author: __OWNER__
 * License: GPL-2.0-or-later
 * Text Domain: __SLUG__
 * Requires at least: 5.8
 * Requires PHP: 7.4
 *
 * Exported from LoLLMs Apps Studio. Renders the app through the [lollms_app]
 * shortcode and implements the window.appDB contract over WordPress REST.
 */

if (!defined('ABSPATH')) { exit; }

define('LOLLMS_APP_SLUG', __SLUG_JSON__);
define('LOLLMS_APP_TITLE', __TITLE_JSON__);
define('LOLLMS_APP_ENTRY', __ENTRY_JSON__);
define('LOLLMS_APP_DIR', plugin_dir_path(__FILE__));
define('LOLLMS_APP_URL', plugin_dir_url(__FILE__));
define('LOLLMS_APP_REST', 'lollms-app/v1');

// --------------------------------------------------------------------------- //
// Schema + activation: create one wpdb table per declared app table.
// --------------------------------------------------------------------------- //
function lollms_app_schema(): array {
    $path = LOLLMS_APP_DIR . 'app.backend.json';
    if (!is_file($path)) { return ['scope' => 'user', 'tables' => []]; }
    $raw = json_decode((string) @file_get_contents($path), true);
    if (!is_array($raw)) { return ['scope' => 'user', 'tables' => []]; }
    $scope = strtolower((string) ($raw['scope'] ?? 'user')) === 'shared' ? 'shared' : 'user';
    $tables = (isset($raw['tables']) && is_array($raw['tables'])) ? $raw['tables'] : [];
    return ['scope' => $scope, 'tables' => $tables];
}

function lollms_app_ident_ok(string $name): bool {
    return (bool) preg_match('/^[a-z_][a-z0-9_]{0,62}$/', $name);
}

function lollms_app_table_name(string $table): string {
    global $wpdb;
    return $wpdb->prefix . 'lollms_' . LOLLMS_APP_SLUG . '_' . $table;
}

function lollms_app_norm_columns($columns): array {
    if (!is_array($columns)) { return []; }
    $out = [];
    if (array_is_list($columns)) {
        foreach ($columns as $entry) {
            if (is_array($entry) && isset($entry['name'])) {
                $n = (string) $entry['name']; unset($entry['name']); $out[$n] = $entry;
            }
        }
    } else {
        $out = $columns;
    }
    return $out;
}

function lollms_app_activate(): void {
    global $wpdb;
    $schema = lollms_app_schema();
    $types = ['text' => 'LONGTEXT', 'int' => 'BIGINT', 'float' => 'DOUBLE',
              'bool' => 'TINYINT(1)', 'datetime' => 'DATETIME', 'json' => 'LONGTEXT'];
    require_once ABSPATH . 'wp-admin/includes/upgrade.php';
    foreach ($schema['tables'] as $name => $spec) {
        if (!lollms_app_ident_ok((string) $name)) { continue; }
        $table = lollms_app_table_name((string) $name);
        $collate = $wpdb->get_charset_collate();
        $sql = "CREATE TABLE {$table} (
            id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
            user_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY  (id),
            KEY user_id (user_id)
        ) {$collate};";
        dbDelta($sql);
        $columns = lollms_app_norm_columns($spec['columns'] ?? []);
        foreach ($columns as $colName => $colSpec) {
            $colName = (string) $colName;
            if (!lollms_app_ident_ok($colName) || in_array($colName, ['id', 'user_id', 'created_at', 'updated_at'], true)) { continue; }
            if (!is_array($colSpec)) { $colSpec = ['type' => $colSpec]; }
            $ctype = strtolower((string) ($colSpec['type'] ?? 'text'));
            $sqlType = $types[$ctype] ?? 'LONGTEXT';
            $exists = $wpdb->get_var($wpdb->prepare(
                "SHOW COLUMNS FROM {$table} LIKE %s", $colName
            ));
            if (!$exists) {
                $wpdb->query("ALTER TABLE {$table} ADD COLUMN `{$colName}` {$sqlType} NULL");
            }
        }
    }
}
register_activation_hook(__FILE__, 'lollms_app_activate');

// --------------------------------------------------------------------------- //
// REST: window.appDB contract (mirrors the studio client).
// --------------------------------------------------------------------------- //
function lollms_app_permission(): bool {
    // Any authenticated WP user may use the app; granular per-user rows are
    // scoped by user_id so one user never sees another's data.
    return is_user_logged_in();
}

function lollms_app_declared_columns(array $spec): array {
    $columns = lollms_app_norm_columns($spec['columns'] ?? []);
    $out = [];
    foreach ($columns as $colName => $colSpec) {
        $colName = (string) $colName;
        if (!lollms_app_ident_ok($colName) || in_array($colName, ['id', 'user_id', 'created_at', 'updated_at'], true)) { continue; }
        if (!is_array($colSpec)) { $colSpec = ['type' => $colSpec]; }
        $out[$colName] = [
            'type' => strtolower((string) ($colSpec['type'] ?? 'text')),
            'notNull' => (bool) ($colSpec['notNull'] ?? $colSpec['not_null'] ?? false),
            'default' => $colSpec['default'] ?? null,
        ];
    }
    return $out;
}

function lollms_app_coerce(string $column, array $spec, $value) {
    if ($value === null) { return null; }
    $ctype = $spec['type'];
    if ($ctype === 'bool') {
        if (is_bool($value) || is_int($value) || is_float($value)) { return $value ? 1 : 0; }
        $text = strtolower(trim((string) $value));
        if (in_array($text, ['1', 'true', 'yes', 'on'], true)) { return 1; }
        if (in_array($text, ['0', 'false', 'no', 'off', ''], true)) { return 0; }
        return 0;
    }
    if ($ctype === 'int') { return (int) $value; }
    if ($ctype === 'float') { return (float) $value; }
    if ($ctype === 'json') { return is_string($value) ? $value : wp_json_encode($value); }
    return (string) $value;
}

function lollms_app_row_out(array $row): array {
    foreach (['user_id'] as $hide) { unset($row[$hide]); }
    return $row;
}

function lollms_app_rest_me() {
    $user = wp_get_current_user();
    return rest_ensure_response([
        'username' => $user->user_login,
        'display_name' => $user->display_name,
        'is_admin' => current_user_can('manage_options'),
        'user_id' => get_current_user_id(),
    ]);
}

function lollms_app_rest_schema() {
    return rest_ensure_response(lollms_app_schema());
}

function lollms_app_rest_table_spec(string $name): array {
    $schema = lollms_app_schema();
    if (!lollms_app_ident_ok($name) || !isset($schema['tables'][$name])) {
        return new WP_Error('not_found', "Table '{$name}' is not declared.", ['status' => 404]);
    }
    return $schema['tables'][$name];
}

function lollms_app_rest_list(WP_REST_Request $req) {
    global $wpdb;
    $name = (string) $req['table'];
    $spec = lollms_app_rest_table_spec($name);
    if (is_wp_error($spec)) { return $spec; }
    $table = lollms_app_table_name($name);
    $limit = max(1, min((int) ($req['limit'] ?? 100), 500));
    $offset = max(0, (int) ($req['offset'] ?? 0));
    $order = preg_replace('/[^a-zA-Z0-9_]/', '', (string) ($req['order'] ?? 'id')) ?: 'id';
    $desc = strtolower((string) ($req['desc'] ?? 'true')) !== 'false';
    $rows = $wpdb->get_results($wpdb->prepare(
        "SELECT * FROM {$table} WHERE user_id = %d ORDER BY {$order} " . ($desc ? 'DESC' : 'ASC') . ' LIMIT %d OFFSET %d',
        get_current_user_id(), $limit, $offset
    ), ARRAY_A);
    return rest_ensure_response(array_map('lollms_app_row_out', $rows ?: []));
}

function lollms_app_rest_create(WP_REST_Request $req) {
    global $wpdb;
    $name = (string) $req['table'];
    $spec = lollms_app_rest_table_spec($name);
    if (is_wp_error($spec)) { return $spec; }
    $payload = $req->get_json_params() ?: [];
    $columns = lollms_app_declared_columns($spec);
    $data = ['user_id' => get_current_user_id()];
    foreach ($columns as $col => $csrf) {
        if (array_key_exists($col, $payload)) { $data[$col] = lollms_app_coerce($col, $csrf, $payload[$col]); }
    }
    $table = lollms_app_table_name($name);
    $wpdb->insert($table, $data);
    $id = (int) $wpdb->insert_id;
    $row = $wpdb->get_row($wpdb->prepare("SELECT * FROM {$table} WHERE id = %d", $id), ARRAY_A);
    return rest_ensure_response(lollms_app_row_out($row ?: []));
}

function lollms_app_rest_get(WP_REST_Request $req) {
    global $wpdb;
    $name = (string) $req['table'];
    $spec = lollms_app_rest_table_spec($name);
    if (is_wp_error($spec)) { return $spec; }
    $table = lollms_app_table_name($name);
    $row = $wpdb->get_row($wpdb->prepare(
        "SELECT * FROM {$table} WHERE id = %d AND user_id = %d", (int) $req['id'], get_current_user_id()
    ), ARRAY_A);
    if (!$row) { return new WP_Error('not_found', 'Row not found.', ['status' => 404]); }
    return rest_ensure_response(lollms_app_row_out($row));
}

function lollms_app_rest_update(WP_REST_Request $req) {
    global $wpdb;
    $name = (string) $req['table'];
    $spec = lollms_app_rest_table_spec($name);
    if (is_wp_error($spec)) { return $spec; }
    $payload = $req->get_json_params() ?: [];
    $columns = lollms_app_declared_columns($spec);
    $data = ['updated_at' => current_time('mysql', true)];
    foreach ($columns as $col => $csrf) {
        if (array_key_exists($col, $payload)) { $data[$col] = lollms_app_coerce($col, $csrf, $payload[$col]); }
    }
    $table = lollms_app_table_name($name);
    $wpdb->update($table, $data, ['id' => (int) $req['id'], 'user_id' => get_current_user_id()]);
    $row = $wpdb->get_row($wpdb->prepare(
        "SELECT * FROM {$table} WHERE id = %d AND user_id = %d", (int) $req['id'], get_current_user_id()
    ), ARRAY_A);
    if (!$row) { return new WP_Error('not_found', 'Row not found.', ['status' => 404]); }
    return rest_ensure_response(lollms_app_row_out($row));
}

function lollms_app_rest_delete(WP_REST_Request $req) {
    global $wpdb;
    $name = (string) $req['table'];
    $spec = lollms_app_rest_table_spec($name);
    if (is_wp_error($spec)) { return $spec; }
    $table = lollms_app_table_name($name);
    $wpdb->delete($table, ['id' => (int) $req['id'], 'user_id' => get_current_user_id()]);
    return rest_ensure_response(['deleted' => (int) $req['id']]);
}

function lollms_app_rest_query(WP_REST_Request $req) {
    global $wpdb;
    $sql = trim((string) (($req->get_json_params() ?: [])['sql'] ?? ''));
    // Read-only: only a single SELECT/WITH statement is allowed, and every
    // referenced lollms table must be scoped to the current user.
    if ($sql === '' || preg_match('/;\s*\S/', $sql)) {
        return new WP_Error('bad_request', 'Only a single read-only SELECT is allowed.', ['status' => 400]);
    }
    if (!preg_match('/^\s*(SELECT|WITH)\b/i', $sql) || preg_match('/\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE)\b/i', $sql)) {
        return new WP_Error('bad_request', 'Query must be a read-only SELECT.', ['status' => 400]);
    }
    $prefix = $wpdb->prefix . 'lollms_' . LOLLMS_APP_SLUG . '_';
    if (strpos($sql, $prefix) === false || preg_match('/\b(wp_users|wp_usermeta|wp_options)\b/i', $sql)) {
        return new WP_Error('bad_request', 'Query must target this app\'s tables only.', ['status' => 400]);
    }
    $rows = $wpdb->get_results($sql, ARRAY_A);
    if ($wpdb->last_error) {
        return new WP_Error('bad_request', $wpdb->last_error, ['status' => 400]);
    }
    return rest_ensure_response($rows ?: []);
}

function lollms_app_register_rest(): void {
    register_rest_route(LOLLMS_APP_REST, '/me', [
        'methods' => 'GET', 'callback' => 'lollms_app_rest_me', 'permission_callback' => 'lollms_app_permission',
    ]);
    register_rest_route(LOLLMS_APP_REST, '/schema', [
        'methods' => 'GET', 'callback' => 'lollms_app_rest_schema', 'permission_callback' => '__return_true',
    ]);
    register_rest_route(LOLLMS_APP_REST, '/tables/(?P<table>[a-z_][a-z0-9_]*)', [
        ['methods' => 'GET', 'callback' => 'lollms_app_rest_list', 'permission_callback' => 'lollms_app_permission'],
        ['methods' => 'POST', 'callback' => 'lollms_app_rest_create', 'permission_callback' => 'lollms_app_permission'],
    ]);
    register_rest_route(LOLLMS_APP_REST, '/tables/(?P<table>[a-z_][a-z0-9_]*)/(?P<id>\d+)', [
        ['methods' => 'GET', 'callback' => 'lollms_app_rest_get', 'permission_callback' => 'lollms_app_permission'],
        ['methods' => 'PATCH', 'callback' => 'lollms_app_rest_update', 'permission_callback' => 'lollms_app_permission'],
        ['methods' => 'DELETE', 'callback' => 'lollms_app_rest_delete', 'permission_callback' => 'lollms_app_permission'],
    ]);
    register_rest_route(LOLLMS_APP_REST, '/query', [
        'methods' => 'POST', 'callback' => 'lollms_app_rest_query', 'permission_callback' => 'lollms_app_permission',
    ]);
    register_rest_route(LOLLMS_APP_REST, '/powers', [
        'methods' => 'GET', 'permission_callback' => 'lollms_app_permission',
        'callback' => function () { return rest_ensure_response(['available' => false]); },
    ]);
}
add_action('rest_api_init', 'lollms_app_register_rest');

// --------------------------------------------------------------------------- //
// Shortcode: render the app inline (assets served directly from the plugin URL).
// --------------------------------------------------------------------------- //
function lollms_app_shortcode($atts): string {
    $atts = shortcode_atts(['height' => '720px', 'width' => '100%'], $atts, 'lollms_app');
    $entry = is_file(LOLLMS_APP_DIR . LOLLMS_APP_ENTRY)
        ? (string) @file_get_contents(LOLLMS_APP_DIR . LOLLMS_APP_ENTRY)
        : '<p>App entry not found.</p>';

    $rest = esc_url_raw(rest_url(LOLLMS_APP_REST));
    $nonce = wp_create_nonce('wp_rest');
    $cfg = wp_json_encode(['rest' => $rest, 'nonce' => $nonce]);

    // <base> makes the app's relative asset paths (styles/, app.js, textures/)
    // resolve against the plugin folder on this WordPress site.
    $base = '<base href="' . esc_url(LOLLMS_APP_URL) . '">';
    $shim = '<script>window.__LOLLMS_APP__=' . $cfg . ';</script><script>' . __WP_SDK_SHIM__ . '</script>';

    if (preg_match('/<head[^>]*>/i', $entry)) {
        $entry = preg_replace('/<head[^>]*>/i', '$0' . $base, $entry, 1);
    } else {
        $entry = $base . $entry;
    }
    if (preg_match('/<\/body>/i', $entry)) {
        $entry = preg_replace('/<\/body>/i', $shim . '</body>', $entry, 1);
    } else {
        $entry .= $shim;
    }
    return $entry;
}
add_shortcode('lollms_app', 'lollms_app_shortcode');
'''

_WP_README = """# __TITLE__

WordPress **plugin** export from LoLLMs Apps Studio.

## Install

1. Zip the `__SLUG__/` folder (or upload the download directly) in
   **Plugins -> Add New -> Upload Plugin**.
2. Activate **__TITLE__**.
3. Add the shortcode `[lollms_app]` to any page or post (optionally
   `[lollms_app height="720px" width="100%"]`).

## What the plugin does

* Renders the app's `index.html` inline; the app's CSS/JS/images are served
  directly from the plugin folder (relative paths work via a `<base href>`).
* Registers the `lollms-app/v1` REST namespace implementing the same
  `window.appDB` client contract as the studio (`/me`, `/schema`, `/tables/...`,
  `/query`), scoped per WordPress user. Tables are created from
  `app.backend.json` on activation.
* `window.appDB` inside the app talks to those REST routes (nonce-authenticated).

## Users & multi-user

Unlike the standalone exports, a WordPress plugin does **not** ship its own
account system: it uses the site's **WordPress users** natively. `window.appDB.me()`
returns the signed-in WordPress user, every REST route requires `is_user_logged_in`,
and rows are scoped per `user_id`. For `"scope": "user"`, each WordPress user only
ever sees their own rows; for `"scope": "shared"`, all signed-in users share the
rows (each stamped with its author).

## Notes

* Model `powers` are not available in the plugin export.
* __RESERVED__
* Per-user data is stored in the site database, never shipped in the ZIP.
"""


def _build_wordpress(title: str, slug: str, entry: str, owner: str) -> Dict[str, str]:
    plugin_slug = _wp_plugin_slug(slug or title)
    main_file = f"{plugin_slug}.php"
    plugin = (
        _WP_PLUGIN_PHP
        .replace("__TITLE_JSON__", json.dumps(title))
        .replace("__SLUG_JSON__", json.dumps(plugin_slug))
        .replace("__ENTRY_JSON__", json.dumps(entry or "index.html"))
        .replace("__OWNER__", owner or "LoLLMs")
        .replace("__SLUG__", plugin_slug)
        .replace("__TITLE__", title)
        .replace("__WP_SDK_SHIM__", json.dumps(_WP_SDK_SHIM))
    )
    return {
        main_file: plugin,
        "README.md": _WP_README.replace("__TITLE__", title).replace("__SLUG__", plugin_slug).replace("__RESERVED__", _RESERVED_NOTE),
    }


def _wp_plugin_slug(value: str) -> str:
    """WordPress plugin folder/file slug: lowercase, dash-separated."""
    import re as _re

    cleaned = _re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return (cleaned or "lollms-app")[:60]


_TARGET_BUILDERS = {
    "nodejs": _build_nodejs,
    "php": _build_php,
    "desktop": _build_desktop,
    "wordpress": _build_wordpress,
}


def build_target_files(
    target: str,
    *,
    title: str,
    slug: str,
    entry: str,
    owner: str,
) -> Dict[str, str]:
    """Return the extra files for ``target`` (raise ValueError on unknown)."""
    key = str(target or DEFAULT_TARGET).strip().lower()
    if key == DEFAULT_TARGET:
        return {}
    builder = _TARGET_BUILDERS.get(key)
    if builder is None:
        raise ValueError(
            f"Unknown export target '{target}'. Supported: {', '.join(EXPORT_TARGETS)}."
        )
    return builder(title, slug, entry, owner)
