---
title: Apps Studio
summary: Describe an app in plain language and get a real multi-file web app with backend, AI powers, multiplayer and export.
group: studios
order: 5
audience: intermediate
icon: squares
aliases: apps studio, apps, app builder
---
# Apps Studio - Complete Guide

Apps Studio lets you describe an app in plain language and get a real, working, multi-file web app - with a live preview, a SQLite backend, AI powers (text, vision, image, speech, RAG), multiplayer, and one-click export to a standalone project or WordPress plugin. You never write boilerplate: you chat with the **Companion** and it writes the code for you.

---

## 1. Create your first app

1. Open **Apps Studio** from the Studios menu (or the Apps tab).
2. Click the **+** button (left panel). The **New App** wizard opens.
3. Fill in three quick steps:
   - **Foundation** - pick a *template* (e.g. Chat, Dashboard, To-Do list, 3D game, Landing page). Templates set the theme, layout and starter files. You can also start blank.
   - **Features** - tick the build features you want (backend database, AI powers, multiplayer, accessibility, self-verify...). Whatever you tick is written into the app as a requirement the Companion always honours.
   - **Review** - name the app and confirm.
4. The app is created with real starter files and opens in the **Companion + UI** layout: the chat on the left, the live app on the right.

**Tip:** You can always refine later. Restyling an existing app is just a prompt to the Companion ("restyle with a dark neon theme").

---

## 2. The workspace at a glance

The top bar has the buttons you need most:

| Button | What it does |
|---|---|
| **+** (left panel) | Create a new app (opens the wizard) |
| **Companion** | Open the AI chat that writes and edits the app's files |
| **Open App** | Open the running app full-screen in a new tab |
| **Export** | Download the app as a standalone project (FastAPI, Node.js, PHP) or a WordPress plugin |
| **Share** | Let a friend use your app (read-only, per-viewer data) |
| **Test** | Statically validate the app (missing files, broken contract) |
| **Full Page** | Audit that every asset (CSS, JS, image, audio) loads full-page |
| **Publish** | Publish the app into your app menu for everyone |
| **Refresh** | Re-read files from the server and reload the preview |
| **? Guide** | Open this documentation drawer inside the studio |

The centre is split into panes: **Editor** (edit any file by hand), **Preview** (run the app), **Companion** (chat only) and **Companion + UI** (the default side-by-side build view).

---

## 3. Talking to the Companion

- Just describe what you want: *"Add a scoreboard that keeps the top 10 players in a database"*.
- The Companion reads the app's files, edits them, and the preview refreshes.
- It can **see** the running UI (screenshots) and **read the browser console**, so when something is broken, ask it to *"check the console and fix the error"*.
- Every edit is versioned: use the **History** button in the editor to diff and restore any file version.
- The companion's **Settings → Capabilities** panel exposes the *same* AI capability flags as the chat composer plus app-build switches (backend, multi-file, accessibility, self-verify, console reader, art assets, multiplayer). A companion switch overrides your account flag for that app's turns only — it never affects your other chats.

---

## 4. The backend: a real SQLite database

Any app can persist data. Declare your tables in `app.backend.json` at the app root, then use the `window.appDB` SDK (injected into every app automatically):

```js
await appDB.me();                              // the signed-in user
await appDB.table('notes').list({ limit: 50 });// read rows
await appDB.table('notes').create({ text: 'hi' });
await appDB.table('notes').update(id, { text: 'edited' });
await appDB.table('notes').remove(id);
await appDB.query('SELECT COUNT(*) AS n FROM notes'); // read-only SQL
```

### app.backend.json

```json
{
  "scope": "user",
  "auth": "required",
  "tables": {
    "notes": {
      "columns": {
        "text": { "type": "text", "notNull": true },
        "done": { "type": "bool", "default": false }
      }
    }
  }
}
```

- **`scope: "user"`** (default) - every viewer gets their own private rows.
- **`scope: "shared"`** - one shared dataset; each row is stamped with `created_by`.
- **`auth: "required"`** - the app needs its own accounts. In the hosted studio the viewer is already identified (`appDB.me()`); **exported** apps ship a built-in register/login system (see Export below).
- Column types: `text`, `int`, `float`, `bool`, `datetime`, `json`.

**Security:** an app never sees a token. `appDB.me()` resolves the viewer server-side from the session cookie set when the app is served.

---

## 5. Platform powers (AI features for free)

Apps call the platform's configured AI bindings through `window.lollmsPowers` - no API keys ever shipped. Each power can be enabled/disabled per app.

| Power | Call | Use it for |
|---|---|---|
| **text** | `await lollmsPowers.text(prompt, { systemPrompt, maxTokens, temperature })` | LLM reasoning, chat, storytelling, NPC dialogue |
| **vision** | `await lollmsPowers.vision(prompt, { images: [dataUrl] })` | Look at photos or **live webcam frames** |
| **image** | `await lollmsPowers.image(prompt, { width, height })` | Generate images (returns a data URI) |
| **speech** | `await lollmsPowers.speech(text, { voice, language })` | Text-to-speech (returns a Blob) |
| **transcribe** | `await lollmsPowers.transcribe(fileBlob, language)` | Speech-to-text (dictation) |
| **rag** | `await lollmsPowers.rag({ datastoreId, query, topK })` | Answer from your private documents |
| **video / music** | `await lollmsPowers.video(...)` / `.music(...)` | Slow generation (off by default) |

### Live vision (webcam) apps

The preview grants camera/microphone access. Capture a frame and ask the vision model:

```js
const stream = await navigator.mediaDevices.getUserMedia({ video: true });
// draw a video frame to a canvas, then:
const frame = canvas.toDataURL('image/jpeg', 0.6);
const answer = await lollmsPowers.vision('What do you see?', { images: [frame] });
```

Poll at a modest rate (<= 1 frame/second) and show a live status. `lollmsPowers.visionStream(prompt, options, onDelta)` streams tokens where the binding supports it.

---

## 6. Design system, assets and icons

- **Design tokens** - every app gets a theme (`styles/tokens.css`) with light and dark variables (`--bg`, `--surface`, `--accent`...). Reuse them; never hardcode colours.
- **Templates** - chosen at creation (theme x blueprint x device). They are binding, and the Companion is told to reuse their tokens and primitives.
- **Assets** - add images, audio or textures. The Companion can generate textures (`tileable`, `sprite`, `skybox`, `ui`, `concept`) and inspect them.
- **Icons** - an app can have an `icon.png` (generated) or an `icon.svg`. The icon travels with export and published apps.

---

## 7. Multiplayer

Games and shared apps can use the platform WebSocket for real-time play between signed-in users - no extra login:

```js
const ws = new WebSocket(
  (location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host +
  '/api/apps-studio/rt/OWNER/SLUG/ws?room=lobby'
);
```

The server names you in a `welcome` frame and relays frames to the room. Every relayed frame carries a server-set `from` - never trust client-supplied identity. Persist scores in `appDB`, not in the ephemeral room.

---

## 8. Publishing and sharing

- **Publish** adds the app to your app menu (the "Running Apps" submenu). Published apps open full-screen for any signed-in user.
- **Share** (owner only) grants a friend read-only *use* of the app. Because data is keyed per viewer, each friend gets their own private rows.
- **Apps Zoo** - installed apps are usable by everyone but only administrators can edit them.

---

## 9. Export: take your app anywhere

Pick a target from the **Export** menu. Every export is a complete, self-contained project (ZIP) that runs **without LoLLMs**:

| Target | What you get |
|---|---|
| **FastAPI** (default) | `app.py` + `requirements.txt`; serves the app + SQLite backend |
| **Node.js** | `server.js` + `package.json` (Express + better-sqlite3) |
| **PHP** | `router.php` (single-file PHP server + SQLite) |
| **WordPress** | an installable plugin with a `[lollms_app]` shortcode |

Every export reimplements the same `window.appDB` contract, so the app's JavaScript keeps working unchanged.

- **Model powers** - the exported server proxies AI calls to a LoLLMs instance when you set `LOLLMS_URL` and `LOLLMS_TOKEN` (the token stays server-side). Vision, text, image and speech all work; RAG is hosted-only.
- **Accounts & multi-user** - if the app's `app.backend.json` has `"auth": "required"`, the FastAPI/Node/PHP servers ship a built-in account system (register/login/logout, hashed passwords, session cookie). Data scoping mirrors the studio: `scope: "user"` gives each account its own database file; `scope: "shared"` shares one database with `created_by`.
- **WordPress** uses the site's native WordPress users instead of its own account system.

---

## 10. Troubleshooting

- **Blank preview** - open the **Companion** and ask it to read the console; or click **Refresh**.
- **"Power disabled" error** - enable that power in the app's Design/Settings tab.
- **"Engine did not accept the parameters"** - the viewer's bound model may not support that power (e.g. a text-only model asked to see an image). Bind a vision-capable model for `vision`.
- **App works in the studio but not exported** - check that `LOLLMS_URL`/`LOLLMS_TOKEN` are set for model powers, and that `app.backend.json` declares `"auth": "required"` if the app uses accounts.

---

*Built with LoLLMs - describe it, and it builds it.*
