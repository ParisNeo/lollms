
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
    query: function (sql, params) { return request("POST", "/query", { sql: sql, params: params || [] }); }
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
  window.lollmsPowers = {
    status: function () { return request("GET", "/powers"); },
    text: function (options) { return powersText(options).then(function (r) { return r.text; }); },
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
const Database = require("better-sqlite3");

const APP_TITLE = __TITLE_JSON__;
const APP_SLUG = __SLUG_JSON__;
const ENTRY = __ENTRY_JSON__;
const EXPORTED_FROM = __OWNER_JSON__;
const ROOT = __dirname;
const DATA_DIR = path.join(ROOT, "data");
const DB_PATH = path.join(DATA_DIR, "app.db");
const SCHEMA_PATH = path.join(ROOT, "app.backend.json");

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

function loadSchema() {
  try {
    const raw = JSON.parse(fs.readFileSync(SCHEMA_PATH, "utf8"));
    if (!raw || typeof raw !== "object") return { scope: "user", tables: {} };
    const scope = String(raw.scope || "user").toLowerCase() === "shared" ? "shared" : "user";
    const tables = raw.tables && typeof raw.tables === "object" ? raw.tables : {};
    return { scope, tables };
  } catch (e) {
    return { scope: "user", tables: {} };
  }
}

function quote(identifier) { return '"' + String(identifier).replace(/"/g, '""') + '"'; }

let db = null;
function ensureDatabase() {
  const schema = loadSchema();
  if (!Object.keys(schema.tables).length) return;
  if (db) return;
  fs.mkdirSync(DATA_DIR, { recursive: true });
  db = new Database(DB_PATH);
  db.pragma("journal_mode = WAL");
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
  const schema = loadSchema();
  res.json({
    id: null, username: "local", is_admin: true, viewer: "local",
    data_scope: schema.scope, has_backend: Boolean(Object.keys(schema.tables).length),
    app: { owner: EXPORTED_FROM, slug: APP_SLUG, title: APP_TITLE }
  });
});

app.get("/api/schema", (req, res) => {
  const schema = loadSchema();
  res.json({
    declared: Boolean(Object.keys(schema.tables).length),
    scope: schema.scope,
    tables: Object.entries(schema.tables).map(([name, spec]) => ({
      name, columns: declaredColumns(spec)
    }))
  });
});

app.get("/api/tables/:table", (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const limit = Math.max(1, Math.min(parseInt(req.query.limit, 10) || 100, MAX_ROWS));
    const offset = Math.max(0, parseInt(req.query.offset, 10) || 0);
    const orderColumn = req.query.order || "id";
    const allowed = new Set([...Object.keys(declaredColumns(spec)), "id", "created_at", "updated_at", "created_by"]);
    if (!allowed.has(orderColumn)) return fail(res, 400, "Cannot order by '" + orderColumn + "'.");
    const direction = (req.query.desc === "false" || req.query.desc === "0") ? "ASC" : "DESC";
    ensureDatabase();
    const total = db.prepare("SELECT COUNT(*) AS n FROM " + quote(table)).get().n;
    const rows = db.prepare(
      "SELECT * FROM " + quote(table) + " ORDER BY " + quote(orderColumn) + " " + direction + " LIMIT ? OFFSET ?"
    ).all(limit, offset);
    res.json({ table, rows, total, limit, offset });
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.post("/api/tables/:table", (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const row = validateRow(spec, req.body, false);
    ensureDatabase();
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

app.get("/api/tables/:table/:id", (req, res) => {
  try {
    const table = req.params.table;
    tableSpec(table);
    ensureDatabase();
    const row = db.prepare("SELECT * FROM " + quote(table) + " WHERE id = ?").get(req.params.id);
    if (!row) return fail(res, 404, "Row not found.");
    res.json(row);
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.patch("/api/tables/:table/:id", (req, res) => {
  try {
    const table = req.params.table;
    const spec = tableSpec(table);
    const row = validateRow(spec, req.body, true);
    ensureDatabase();
    const columns = Object.keys(row);
    const info = db.prepare(
      "UPDATE " + quote(table) + " SET " + columns.map(c => quote(c) + " = ?").join(", ") +
      ", updated_at = (strftime('%Y-%m-%dT%H:%M:%fZ','now')) WHERE id = ?"
    ).run(...columns.map(c => row[c]), req.params.id);
    if (!info.changes) return fail(res, 404, "Row not found.");
    res.json(db.prepare("SELECT * FROM " + quote(table) + " WHERE id = ?").get(req.params.id) || {});
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.delete("/api/tables/:table/:id", (req, res) => {
  try {
    const table = req.params.table;
    tableSpec(table);
    ensureDatabase();
    const info = db.prepare("DELETE FROM " + quote(table) + " WHERE id = ?").run(req.params.id);
    if (!info.changes) return fail(res, 404, "Row not found.");
    res.json({ deleted: Number(req.params.id) });
  } catch (e) { fail(res, e.status || 500, e.message); }
});

app.post("/api/query", (req, res) => {
  try {
    const statement = String((req.body || {}).sql || "").trim().replace(/;+$/, "").trim();
    if (!/^(select|with)\b/i.test(statement)) return fail(res, 400, "Only SELECT queries are allowed.");
    const params = (req.body || {}).params || [];
    if (!Array.isArray(params)) return fail(res, 400, "'params' must be a list.");
    if (!fs.existsSync(DB_PATH)) return fail(res, 404, "This app has no data yet.");
    const ro = new Database(DB_PATH, { readonly: true });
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
ensureDatabase();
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

* Writes go to `data/app.db` (SQLite, created on first run).
* `/api/query` is read-only.
* Model `powers` proxy to a LoLLMs server when `LOLLMS_URL` and `LOLLMS_TOKEN`
  are set in the environment (the token never reaches the browser).
* __RESERVED__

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
define('SCHEMA_PATH', ROOT . DIRECTORY_SEPARATOR . 'app.backend.json');
define('MAX_ROWS', 500);

$RESERVED_TOP_LEVEL = ['data', 'node_modules', '__pycache__', '.git'];
$RESERVED_FILES = ['router.php', 'composer.json', 'app.backend.resolved.json', 'README.md'];

function json_out($payload, int $status = 200): void {
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}
function fail(int $status, string $detail): void {
    json_out(['detail' => $detail], $status);
}
function load_schema(): array {
    if (!is_file(SCHEMA_PATH)) return ['scope' => 'user', 'tables' => []];
    $raw = json_decode((string)@file_get_contents(SCHEMA_PATH), true);
    if (!is_array($raw)) return ['scope' => 'user', 'tables' => []];
    $scope = strtolower((string)($raw['scope'] ?? 'user')) === 'shared' ? 'shared' : 'user';
    $tables = (isset($raw['tables']) && is_array($raw['tables'])) ? $raw['tables'] : [];
    return ['scope' => $scope, 'tables' => $tables];
}
function ident_ok(string $name): bool {
    return (bool)preg_match('/^[a-z_][a-z0-9_]{0,62}$/', $name);
}
function pq(string $identifier): string { return '"' . str_replace('"', '""', $identifier) . '"'; }

function pdo(): PDO {
    if (!is_dir(DATA_DIR)) @mkdir(DATA_DIR, 0775, true);
    $pdo = new PDO('sqlite:' . DB_PATH);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
    return $pdo;
}

function ensure_database(): void {
    $schema = load_schema();
    if (!$schema['tables']) return;
    if (!is_dir(DATA_DIR)) @mkdir(DATA_DIR, 0775, true);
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

    if ($api === 'me' && $method === 'GET') {
        $schema = load_schema();
        json_out([
            'id' => null, 'username' => 'local', 'is_admin' => true, 'viewer' => 'local',
            'data_scope' => $schema['scope'], 'has_backend' => count($schema['tables']) > 0,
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
        json_out(['declared' => count($tables) > 0, 'scope' => $schema['scope'], 'tables' => $tables]);
        return true;
    }
    if ($api === 'query' && $method === 'POST') {
        $body = request_json();
        $statement = rtrim(trim((string)($body['sql'] ?? '')), '; ');
        if ($statement === '' || !preg_match('/^(select|with)\b/i', $statement)) {
            fail(400, 'Only SELECT queries are allowed.'); return true;
        }
        $params = $body['params'] ?? [];
        if (!is_array($params)) { fail(400, "'params' must be a list."); return true; }
        if (!is_file(DB_PATH)) { fail(404, 'This app has no data yet.'); return true; }
        try {
            $ro = new PDO('sqlite:' . DB_PATH, null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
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

* Writes go to `data/app.db` (SQLite, created on first run).
* `/api/query` is read-only (`PRAGMA query_only`).
* Model `powers` proxy to a LoLLMs server when `LOLLMS_URL` and `LOLLMS_TOKEN`
  are set in the environment (the token never reaches the browser).
* __RESERVED__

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


_TARGET_BUILDERS = {
    "nodejs": _build_nodejs,
    "php": _build_php,
    "desktop": _build_desktop,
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
