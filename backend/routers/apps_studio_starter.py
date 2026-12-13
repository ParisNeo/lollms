
# backend/routers/apps_studio_starter.py
"""
The starter document for a brand-new Apps Studio project.

Kept in its own module so the reference implementation of the visual and
interaction standards has room to be readable. ``_starter_html()`` in
``backend.routers.apps_studio`` renders it.

This file is deliberately a *worked example*, not a placeholder:

* design tokens are declared once at ``:root`` and used everywhere,
* ``uiConfirm`` / ``uiPrompt`` implement the in-app modal shell that replaces
  the browser's ``confirm()`` / ``prompt()``,
* every interactive element has hover, focus-visible and disabled states,
* there is a real empty state, a loading skeleton and an inline error banner.

An app generated from this document already looks like a shipped product, so the
builder has a correct example to imitate instead of inventing chrome from
scratch.

ASCII only: this text is embedded in a Python string and served verbatim.
"""

__all__ = ["build_starter_html"]

_STARTER = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root {
    color-scheme: dark;
    --bg: #0b1020;
    --surface: #111c31;
    --surface-2: #16233b;
    --border: rgba(148, 163, 184, .22);
    --text: #e8eefc;
    --text-muted: #94a3b8;
    --accent: #6366f1;
    --accent-soft: rgba(99, 102, 241, .16);
    --danger: #ef4444;
    --radius: 14px;
    --shadow: 0 24px 60px -18px rgba(0, 0, 0, .65);
  }

  * { box-sizing: border-box; }

  body {
    margin: 0;
    min-height: 100vh;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.55;
    color: var(--text);
    background:
      radial-gradient(1100px 520px at 15% -10%, var(--accent-soft), transparent 70%),
      var(--bg);
    display: flex;
    justify-content: center;
    padding: 40px 20px;
  }

  main { width: min(720px, 100%); }

  header { margin-bottom: 24px; }

  h1 {
    margin: 0 0 6px;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -.015em;
  }

  .lede {
    margin: 0;
    color: var(--text-muted);
    font-size: 13.5px;
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 20px;
    box-shadow: 0 12px 32px -20px rgba(0, 0, 0, .8);
  }

  .row { display: flex; gap: 10px; align-items: center; }

  label.field { display: block; margin-bottom: 14px; }
  label.field span {
    display: block;
    margin-bottom: 6px;
    font-size: 11.5px;
    font-weight: 600;
    letter-spacing: .04em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  input[type="text"] {
    width: 100%;
    padding: 10px 12px;
    font: inherit;
    color: inherit;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    transition: border-color 150ms ease, box-shadow 150ms ease;
  }

  input[type="text"]:hover { border-color: rgba(148, 163, 184, .38); }

  input[type="text"]:focus-visible {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-soft);
  }

  button {
    font: inherit;
    font-weight: 600;
    border-radius: 10px;
    border: 1px solid transparent;
    padding: 9px 16px;
    cursor: pointer;
    transition: background-color 150ms ease, border-color 150ms ease,
                transform 120ms ease, opacity 150ms ease;
  }

  button:active:not(:disabled) { transform: translateY(1px); }

  button:focus-visible {
    outline: none;
    box-shadow: 0 0 0 3px var(--accent-soft);
  }

  button:disabled { opacity: .5; cursor: not-allowed; }

  .btn-primary {
    background: var(--accent);
    color: #fff;
  }
  .btn-primary:hover:not(:disabled) { background: #4f46e5; }

  .btn-ghost {
    background: transparent;
    color: var(--text);
    border-color: var(--border);
  }
  .btn-ghost:hover:not(:disabled) { background: var(--surface-2); }

  .btn-danger {
    background: var(--danger);
    color: #fff;
  }
  .btn-danger:hover:not(:disabled) { background: #dc2626; }

  .btn-icon {
    padding: 6px 10px;
    background: transparent;
    border-color: transparent;
    color: var(--text-muted);
    font-size: 12px;
  }
  .btn-icon:hover:not(:disabled) {
    background: var(--surface-2);
    color: var(--text);
  }

  ul.notes { list-style: none; margin: 18px 0 0; padding: 0; display: grid; gap: 8px; }

  ul.notes li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 11px 14px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    font-size: 13.5px;
    transition: border-color 150ms ease, transform 150ms ease;
  }
  ul.notes li:hover { border-color: rgba(148, 163, 184, .38); }

  .note-title { text-align: left; min-width: 0; overflow-wrap: anywhere; }

  /* Empty state: designed, never a bare sentence. */
  .empty {
    margin-top: 18px;
    padding: 34px 20px;
    text-align: center;
    border: 1px dashed var(--border);
    border-radius: 12px;
    color: var(--text-muted);
  }
  .empty .glyph { font-size: 22px; opacity: .8; display: block; margin-bottom: 8px; }
  .empty p { margin: 0; font-size: 13px; }

  /* Loading skeleton */
  .skeleton { display: grid; gap: 8px; margin-top: 18px; }
  .skeleton i {
    display: block;
    height: 42px;
    border-radius: 10px;
    background: linear-gradient(90deg, var(--surface-2) 25%, #1d2b45 37%, var(--surface-2) 63%);
    background-size: 400% 100%;
    animation: shimmer 1.4s ease-in-out infinite;
  }
  @keyframes shimmer {
    0% { background-position: 100% 0; }
    100% { background-position: 0 0; }
  }

  /* Inline banner: the styled replacement for a native browser dialog */
  .banner {
    display: none;
    margin-bottom: 14px;
    padding: 10px 13px;
    border-radius: 10px;
    font-size: 13px;
    background: rgba(239, 68, 68, .12);
    border: 1px solid rgba(239, 68, 68, .4);
    color: #fecaca;
  }
  .banner.show { display: block; }

  /* ---- In-app modal shell: the replacement for confirm() / prompt() ---- */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 1000;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 20px;
    background: rgba(2, 6, 23, .66);
    backdrop-filter: blur(4px);
    opacity: 0;
    transition: opacity 150ms ease;
  }
  .modal-backdrop.open { opacity: 1; }

  .modal-card {
    width: min(420px, 100%);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 22px 24px 18px;
    box-shadow: var(--shadow);
    transform: translateY(8px) scale(.97);
    transition: transform 150ms ease;
  }
  .modal-backdrop.open .modal-card { transform: translateY(0) scale(1); }

  .modal-card h2 {
    margin: 0 0 8px;
    font-size: 16px;
    font-weight: 650;
    letter-spacing: -.01em;
  }

  .modal-card p {
    margin: 0 0 18px;
    font-size: 13.5px;
    line-height: 1.55;
    color: var(--text-muted);
  }

  .modal-actions { display: flex; justify-content: flex-end; gap: 8px; }
</style>
</head>
<body>
<main>
  <header>
    <h1>__TITLE__</h1>
    <p class="lede" id="who">Connecting to the platform...</p>
  </header>

  <section class="panel">
    <div class="banner" id="banner" role="alert"></div>

    <form id="note-form" novalidate>
      <label class="field">
        <span>New note</span>
        <input id="note-title" type="text" placeholder="What should we remember?"
               autocomplete="off" maxlength="120">
      </label>
      <div class="row">
        <button type="submit" class="btn-primary" id="add-btn">Add note</button>
        <button type="button" class="btn-ghost" id="clear-all-btn">Clear all</button>
      </div>
    </form>

    <div id="list-region" aria-live="polite"></div>
  </section>
</main>

<script>
// window.appDB is injected by the platform into <head>, before this script runs.
// It resolves the current viewer and talks to this app's own backend.
(function () {
  "use strict";

  var listRegion = document.getElementById("list-region");
  var form = document.getElementById("note-form");
  var titleInput = document.getElementById("note-title");
  var who = document.getElementById("who");
  var banner = document.getElementById("banner");
  var addBtn = document.getElementById("add-btn");
  var clearBtn = document.getElementById("clear-all-btn");

  // ---------------------------------------------------------------------
  // Design-system dialog helpers. These REPLACE confirm() and prompt().
  // ---------------------------------------------------------------------

  /**
   * Open a styled modal. Resolves with the clicked action value, or null when
   * dismissed by Escape, backdrop click or Cancel.
   */
  function openModal(opts) {
    return new Promise(function (resolve) {
      var options = opts || {};
      var backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop";

      var card = document.createElement("div");
      card.className = "modal-card";
      card.setAttribute("role", "dialog");
      card.setAttribute("aria-modal", "true");

      var title = document.createElement("h2");
      title.textContent = options.title || "Are you sure?";
      card.appendChild(title);

      if (options.message) {
        var body = document.createElement("p");
        body.textContent = options.message;
        card.appendChild(body);
      }

      var input = null;
      if (options.input) {
        var label = document.createElement("label");
        label.className = "field";
        var caption = document.createElement("span");
        caption.textContent = options.inputLabel || "Value";
        input = document.createElement("input");
        input.type = "text";
        input.value = options.inputValue == null ? "" : String(options.inputValue);
        input.placeholder = options.inputPlaceholder || "";
        label.appendChild(caption);
        label.appendChild(input);
        card.appendChild(label);
      }

      var actions = document.createElement("div");
      actions.className = "modal-actions";

      var cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn-ghost";
      cancelBtn.textContent = options.cancelLabel || "Cancel";

      var confirmBtn = document.createElement("button");
      confirmBtn.type = "button";
      confirmBtn.className = options.danger ? "btn-danger" : "btn-primary";
      confirmBtn.textContent = options.confirmLabel || "Confirm";

      actions.appendChild(cancelBtn);
      actions.appendChild(confirmBtn);
      card.appendChild(actions);
      backdrop.appendChild(card);

      var settled = false;
      function close(value) {
        if (settled) { return; }
        settled = true;
        document.removeEventListener("keydown", onKey, true);
        backdrop.classList.remove("open");
        setTimeout(function () {
          if (backdrop.parentNode) { backdrop.parentNode.removeChild(backdrop); }
        }, 160);
        resolve(value);
      }

      function onKey(event) {
        if (event.key === "Escape") { event.preventDefault(); close(null); }
        if (event.key === "Enter" && (input || document.activeElement === confirmBtn)) {
          event.preventDefault();
          confirmBtn.click();
        }
      }

      cancelBtn.addEventListener("click", function () { close(null); });
      confirmBtn.addEventListener("click", function () {
        close(input ? input.value : true);
      });
      backdrop.addEventListener("mousedown", function (event) {
        if (event.target === backdrop) { close(null); }
      });
      document.addEventListener("keydown", onKey, true);

      document.body.appendChild(backdrop);
      // Next frame so the transition runs instead of snapping.
      requestAnimationFrame(function () { backdrop.classList.add("open"); });
      setTimeout(function () { (input || confirmBtn).focus(); }, 60);
    });
  }

  /** Styled replacement for confirm(). Resolves true/false. */
  function uiConfirm(message, opts) {
    var options = opts || {};
    return openModal({
      title: options.title || "Please confirm",
      message: message,
      confirmLabel: options.confirmLabel || "Confirm",
      cancelLabel: options.cancelLabel || "Cancel",
      danger: !!options.danger
    }).then(function (result) { return result === true; });
  }

  /** Styled replacement for prompt(). Resolves the string, or null. */
  function uiPrompt(message, opts) {
    var options = opts || {};
    return openModal({
      title: options.title || "Enter a value",
      message: message,
      input: true,
      inputLabel: options.inputLabel || "Value",
      inputValue: options.inputValue || "",
      inputPlaceholder: options.inputPlaceholder || "",
      confirmLabel: options.confirmLabel || "Save",
      cancelLabel: options.cancelLabel || "Cancel"
    });
  }

  // ---------------------------------------------------------------------
  // Data layer
  // ---------------------------------------------------------------------

  function showBanner(message) {
    banner.textContent = message;
    banner.classList.add("show");
  }

  function hideBanner() {
    banner.classList.remove("show");
    banner.textContent = "";
  }

  function showLoading() {
    listRegion.innerHTML = "";
    var skeleton = document.createElement("div");
    skeleton.className = "skeleton";
    for (var i = 0; i < 3; i += 1) { skeleton.appendChild(document.createElement("i")); }
    listRegion.appendChild(skeleton);
  }

  function showEmpty() {
    listRegion.innerHTML = "";
    var box = document.createElement("div");
    box.className = "empty";
    var glyph = document.createElement("span");
    glyph.className = "glyph";
    glyph.textContent = "\\u2630";
    var text = document.createElement("p");
    text.textContent = "No notes yet. Add your first one above.";
    box.appendChild(glyph);
    box.appendChild(text);
    listRegion.appendChild(box);
  }

  function renderRows(rows) {
    listRegion.innerHTML = "";
    var list = document.createElement("ul");
    list.className = "notes";

    rows.forEach(function (row) {
      var item = document.createElement("li");

      var label = document.createElement("span");
      label.className = "note-title";
      label.textContent = row.title;   // textContent only: never inject HTML

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn-icon";
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", "Delete note");
      remove.addEventListener("click", function () {
        uiConfirm("Delete this note? This cannot be undone.", {
          title: "Delete note", confirmLabel: "Delete", danger: true
        }).then(function (ok) {
          if (!ok) { return; }
          return appDB.table("notes").remove(row.id).then(refresh);
        }).catch(function (error) { showBanner(error.message); });
      });

      item.appendChild(label);
      item.appendChild(remove);
      list.appendChild(item);
    });

    listRegion.appendChild(list);
  }

  function refresh() {
    if (!window.appDB) {
      listRegion.innerHTML = "";
      showBanner("The app backend is not reachable. Reload this app from the platform.");
      return;
    }
    showLoading();
    return appDB.table("notes").list({ limit: 100, order: "id" }).then(function (page) {
      hideBanner();
      if (!page.rows || !page.rows.length) {
        showEmpty();
      } else {
        renderRows(page.rows);
      }
    }).catch(function (error) {
      listRegion.innerHTML = "";
      showBanner("Could not load notes: " + error.message);
    });
  }

  // ---------------------------------------------------------------------
  // Wiring
  // ---------------------------------------------------------------------

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var title = titleInput.value.trim();
    if (!title) {
      showBanner("The note needs a title.");
      titleInput.focus();
      return;
    }
    if (!window.appDB) {
      showBanner("The app backend is not reachable.");
      return;
    }
    addBtn.disabled = true;
    appDB.table("notes").create({ title: title }).then(function () {
      titleInput.value = "";
      hideBanner();
      return refresh();
    }).catch(function (error) {
      showBanner("Could not save the note: " + error.message);
    }).then(function () {
      addBtn.disabled = false;
      titleInput.focus();
    });
  });

  clearBtn.addEventListener("click", function () {
    if (!window.appDB) { return; }
    appDB.table("notes").list({ limit: 500, order: "id" }).then(function (page) {
      var count = (page.rows || []).length;
      if (!count) {
        showBanner("There is nothing to clear.");
        return;
      }
      uiConfirm("Delete all " + count + " note(s)? This cannot be undone.", {
        title: "Clear all notes", confirmLabel: "Delete all", danger: true
      }).then(function (ok) {
        if (!ok) { return; }
        var chain = Promise.resolve();
        (page.rows || []).forEach(function (row) {
          chain = chain.then(function () { return appDB.table("notes").remove(row.id); });
        });
        return chain.then(refresh);
      }).catch(function (error) { showBanner(error.message); });
    }).catch(function (error) { showBanner(error.message); });
  });

  // Identify the viewer through the platform (never a JWT in app code).
  if (window.appDB) {
    appDB.me().then(function (me) {
      who.textContent = "Signed in as " + me.username;
    }).catch(function () {
      who.textContent = "Not signed in";
    });
  } else {
    who.textContent = "Platform bridge unavailable";
  }

  refresh();
})();
</script>
</body>
</html>
"""


def build_starter_html(title: str) -> str:
    """Render the starter document for a new project."""
    safe_title = (title or "New App").strip() or "New App"
    return _STARTER.replace("__TITLE__", safe_title)
