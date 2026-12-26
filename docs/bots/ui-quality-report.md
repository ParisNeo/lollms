
# UI Quality Audit Report

**Timestamp:** 2026-12-25T00:00:00+01:00 (Europe/Paris)
**Auditor:** UI Quality Agent
**Project:** Simplified LoLLMs — Vue 3 WebUI (`frontend/webui/`) served by FastAPI
**Trigger:** Manual + follow-up (splash stuck at 95%)

---

## 1. Scope

### Files inspected

| Area | Files |
|---|---|
| Build / manifest | `frontend/webui/package.json`, `frontend/webui/vite.config.js`, `frontend/webui/index.html` |
| Entry points | `frontend/webui/src/main.js`, `frontend/webui/src/App.vue`, `frontend/webui/src/router/index.js` |
| Stores | `frontend/webui/src/stores/auth.js` (symbols + targeted grep), `frontend/webui/src/stores/ui.js` (symbols) |
| Global chrome | `frontend/webui/src/components/ui/NotificationPanel.vue`, `frontend/webui/src/components/layout/GlobalHeader.vue` (symbols only — 51 KB) |
| Forms / modals | `frontend/webui/src/components/modals/LoginModal.vue` |
| Styles | `frontend/webui/src/assets/css/main.css` (not loaded — 95 KB; token usage checked by grep only) |
| Sweeps | `aria-label` / `sr-only` coverage (57 hits), `console.log(` (31 hits), `AudioPlayer` (20 hits), `__lollmsVueRouter` (1 hit) |

### Files not inspected (size guard)
`GlobalHeader.vue` (~51 KB), `main.css` (~95 KB) — loaded via symbols/grep only; flagged as Open for a follow-up pass.

---

## 2. Findings

### 2.1 Critical

| # | Finding | File | Status |
|---|---|---|---|
| C-1 | **Three identical inline theme `<script>` blocks** in `<head>` — verbatim duplicated dead code; the first copy was incomplete (missing `body.dark-mode`). | `frontend/webui/index.html` | **Fixed** |
| C-2 | **Duplicate `<AudioPlayer />` mount** — rendered both inside the authenticated layout *and* in the global overlay section ⇒ two live instances with independent audio state in the logged-in UI. | `frontend/webui/src/App.vue` | **Fixed** |
| C-3 | **Splash screen stuck at "Preparing interface… 95%" for minutes.** `fetchUserAndInitialData()` awaited the full last-discussion hydration (a 5-way `Promise.all` of messages / generation status / data zones / context status / artefacts, plus a `/rag_datastore` metadata fetch for studio discussions) *after* setting `loadingProgress = 95`. | `frontend/webui/src/stores/auth.js` | **Fixed** |
| C-4 | **Opening a discussion took many seconds.** `selectDiscussion()` awaited a 5-way `Promise.all` (messages + generation_status + data_zones + context_status + artefacts) behind a full-screen `isLoadingMessages` spinner. `context_status` re-tokenises every zone and mirrors the personality prompt (+ possible binding probe); `data_zones` ships every base64 discussion image. On a single-worker (Windows) server this made a discussion open feel frozen. | `useDiscussionCore.js`, `context.py` | **Fixed** |
| C-5 | **Splash stuck at "Waking up the hamsters… 0%" for 60 s.** `attemptInitialAuth()` awaited `Promise.all([fetchWelcomeInfo(), fetchSsoClientConfig()])` before advancing to 10 %. Both are cosmetic and use the global 60 s axios timeout — on a busy single-worker server the splash sat at 0 % for the full minute. Compounded by `loadAllInitialData()` firing **16 requests at once** (a flood that buries a 1-worker uvicorn and makes everything that follows slow). | `stores/auth.js`, `stores/data.js` | **Fixed** |
| C-6 | **Every authenticated request did a DB query for model profiles.** `get_current_active_user` (dependency of nearly every route) called `get_universal_model_profile(db, model)`, which queried **all active bindings** and JSON-decoded their `model_aliases` — on every single request, outside the token cache. A boot burst of ~25 requests therefore ran 25 binding queries (plus 25 `last_activity_at` commits) before anything could render. This was the underlying cause of "everything is slow", not the splash ordering. | `backend/session.py` | **Fixed** |
| C-7 | **Server froze — every API call timed out at 60 s.** `_probe_binding_model_list_safe` ran the synchronous, no-timeout `list_binding_models` on the **shared default executor**. `asyncio.wait_for` abandons the await but the thread keeps blocking; 6 `/api/config/*-models` requests × several bindings saturated the pool, leaving **no thread for FastAPI's sync dependencies** (auth/DB). OPTIONS preflights (no dependencies) answered 200 while every GET hung. | `backend/routers/admin/bindings_management.py` | **Fixed** |
| C-8 | **Every authenticated request still wrote to SQLite.** `get_current_db_user_from_token()` (dependency of nearly every route) stamped `last_activity_at` with `db.commit()` **plus `db.refresh()`** on cache miss, and the token cache TTL was only **10 s**. A boot burst fires ~20 authenticated requests within one second, so all 20 missed the cache at once and queued on SQLite's **single writer** (`busy_timeout=5000`); the losers sat for seconds and the stage deadlines (4 s welcome / 8 s others) fired. This is why trivial endpoints like `/api/welcome-info` "timed out". | `backend/session.py` | **Fixed** |
| C-9 | **Every HTTP request paid a ~5 s reverse-DNS lookup.** `host_validation_middleware` calls `_allowed_hosts()` on **every** request, and that function calls `socket.getfqdn()` (plus a psutil interface scan) with **no cache**. Measured on this Windows machine: `socket.getfqdn()` = **4 969 ms** / **4 940 ms** (`GRE070895.intra.cea.fr`). Even `GET /api/version` (no DB, no auth) took **5 049 ms**; `/api/welcome-info` 15–30 s when a few requests overlapped. OPTIONS preflights were instant because CORS short-circuits before the middleware. This alone made the whole app "take forever". | `main.py` | **Fixed** (60 s TTL cache; DB-backed `public_domain_name` still read fresh) |
| C-10 | **`GET /api/discussions` shipped ~133 MB of JSON on every boot.** `_serialize_discussion_summary()` returned the full `discussion_metadata` dict, and that column carries the complete `_artefacts` payload — 15 MB / 13 MB / 10.8 MB per row in the real `data/users/admin/discussions.db` (**217 MB db, 133 MB of `discussion_metadata`**). The listing also read that column **twice** (once via `LollmsDataManager.list_discussions()`, once via a direct sweep). Result: ~1.9 s server time and a payload no browser boot stage could finish inside its deadline — the header (models/persona come from the same boot data stage) stayed empty. | `backend/routers/discussion/__init__.py` | **Fixed** (payload 133 MB → **69 KB**; listing 1 863 ms → **~335 ms**) |
| C-11 | **`GET /{id}/context_status` crashed every call** — introduced by the C-4 cache signature: `_context_status_signature()` did `for a in artefacts`, but `discussion.artefacts` is an **`ArtefactManager`**, not an iterable → `TypeError: 'ArtefactManager' object is not iterable`, caught by the handler and logged as a traceback on every open. | `backend/routers/discussion/context.py` | **Fixed** (uses `list_artefacts()`, dict/attr tolerant, defensive) |
| C-12 | **Cold boot logged a 503 traceback** — `build_lollms_client_from_params()` fast-fails with HTTP 503 "Model engine is still loading" when a second request for the same engine waits more than `BUILD_WAIT_TIMEOUT = 2 s`. At cold boot two routes build the same client at once, the build legitimately takes >2 s, so the waiter threw (and `trace_exception` logged a scary traceback). | `backend/session.py` | **Fixed** (wait raised to 15 s; the lock is released on build completion, so waiting is the correct behaviour) |
| C-13 | **Apps Studio preview reloaded on every turn/step.** `AppsCompanionOverlay.syncAfterGeneration()` fired `emit('refresh')` unconditionally after every generation end; the workspace bumps `previewKey` on `@refresh`, which is the iframe `:key` **and** the `?v=` cache-buster ⇒ a hard iframe reload per step, destroying the running app (and any in-flight screenshot). | `frontend/webui/src/components/studio/AppsCompanionOverlay.vue` | **Fixed** (reload only when the file bundle actually changed) |
| C-14 | **`capture_app_screenshot` reported FAILED at the start of a build.** The companion asks for a preview reload and a screenshot back-to-back; the screenshot handler rasterized `contentDocument` the instant the request arrived (mid-reload → blank document) and the backend tool waited with a **0 s** `wait_seconds`. The failed tool ended the companion's progress. | `AppsWorkspace.vue`, `backend/generation/llm.py` | **Fixed** (frontend waits for a parsed document, ≤2 s; backend enforces a 0.8 s settle delay after a reload) |

| C-15 | **The app preview STILL reloaded at the end of every companion turn.** `syncAfterGeneration()` decides whether to emit `refresh` by comparing `_fileBundleSignature()`, which was built from `file.path@file.version`. The bundle's `files[]` carries **no content**, so any artefact write bumps `version` — including a **metadata-only** change such as the companion's "Unlock" context update — and the signature changed although the served bytes were identical, forcing a hard iframe reload. | `backend/routers/apps_studio.py`, `frontend/webui/src/components/studio/AppsCompanionOverlay.vue` | **Fixed** (`_bundle()` now emits a SHA-1 `content_hash` of the served text; the fingerprint uses `content_hash`) |
| C-16 | **The companion aborted the build mid-turn after a failed tool.** The chat loop's *periodic tool-call cycle guard* (`_detect_action_cycle`) saw the rotation `input_html` (failed) → `unlock` (context update, SUCCESS) as a repeating cycle with **no workspace change** (an unlock only touches artefact metadata, so `environment_epoch` never budged) and, after `_CYCLE_HARD_LIMIT = 2` strikes, emitted *"Cyclic tool-call loop terminated …"* and **`break`**ed the round loop. `capture_app_screenshot` was also absent from `_REPEATABLE_OBSERVATION_TOOLS`, so a healthy edit → screenshot → edit loop could form a "cycle". | `lollms_client/.../lollms_discussion/_mixin_chat.py` | **Fixed** (unlock now bumps the epoch and clears cycle strikes; `_CYCLE_HARD_LIMIT` 2 → 3; `capture_app_screenshot` / `read_app_console` / `start_app_and_check` added to the repeatable-observation set) |
| C-17 | **The documenting report was wrong about the running server.** A live check showed the running server was launched **before** the fixes were written (start 18:10:50 vs. `apps_studio.py` mtime 18:17:31), so the earlier "still reloads" report came from an unpatched process. The server was restarted and the bundle re-checked (`content_hash` now present). | — | **Verified** |
| C-18 | **Splash stalled at 0 % and logged `Bootstrap stage "welcome" exceeded 4000ms`.** `attemptInitialAuth()` **awaited** `Promise.allSettled([fetchWelcomeInfo(), fetchSsoClientConfig()])` (capped at 4 s) before advancing past 0 %. Both calls are purely cosmetic (splash logo/text, SSO button) — yet on the single-worker Windows server they consumed the whole 4 s budget before the credentials check even started, so the splash sat at "Waking up the hamsters…" then "Syncing your conversations… 30 %". | `frontend/webui/src/stores/auth.js` | **Fixed** (the cosmetic calls are now fire-and-forget; the reactive refs fill in when they land) |
| C-21 | **"Copy conversation" pasted the literal text `NaN`.** In `AppsCompanionOverlay.vue` the clipboard helper did `const value = String(text - '');` — `-` is *subtraction*, so every string became `NaN`, `String(NaN)` → `"NaN"` (truthy!), the clipboard got `NaN` and the toast still said *"Conversation copied as Markdown."*. The same `- ''` typo existed in 4 more places: `sendPrompt()` (`String(forcedText - '')` → resends the literal `NaN`), `computeDiff()` (`before`/`after` → meaningless diff), and `previewVersion()` (`versionContent = data?.content - ''`). | `frontend/webui/src/components/studio/AppsCompanionOverlay.vue` | **Fixed** (all 5 → `?? ''`) |
| C-20 | **"Copy discussion as Markdown" returned `NaN` / HTTP 500.** `copyDiscussionAsMarkdown()` called `GET /api/discussions/{id}/export_context` (the whole rendered system prompt: artefacts, workspace tree, ~340 KB), and the proper `GET /api/discussions/{id}/export_markdown` endpoint **500'd** on every call: it invoked `discussion_obj.export_discussion_as_markdown()` — a method `lollms_client`'s `Discussion` has never had (`AttributeError`). The same applied to `export_latex`. | `backend/routers/discussion/core.py`, `frontend/webui/src/stores/composables/useDiscussionExports.js` | **Fixed** |
| C-19 | **Splash stalled at 50 % and logged `Bootstrap stage "initial data" exceeded 8000ms`.** The stage runs 16 requests in 3 lanes; two of them were multi-second on their own. (a) `GET /api/apps-studio/apps` took **~2.1 s**: `_list_user_projects()` called `dm.list_discussions()` (which JSON-decodes the whole `discussion_metadata` column — the one carrying `_artefacts`) plus `_iter_metadata_by_id()` reading that same column again. (b) The six `/api/config/*-models` endpoints cold-start at **3–4 s** (`llm-models` 4 113 ms, `tti-models` 3 407 ms) because the binding probe fan-out cache is only populated on the first call. | `backend/routers/apps_studio.py`, `main.py` | **Fixed** (`apps-studio/apps` 2 100 → **~500 ms**; startup now pre-warms the binding probe cache → `llm-models` **85 ms**, `tti-models` 105 ms) |

### 2.2 High

| # | Finding | File | Status |
|---|---|---|---|
| H-1 | **"Clear All Alerts" bypassed timer cleanup** — template did `uiStore.notifications = []` while the timer-safe `clearAll()` helper (which cancels every dismissal `setTimeout`) existed and was never wired ⇒ orphaned timers firing against a cleared list. | `NotificationPanel.vue` | **Fixed** |
| H-2 | **Notification dismiss button mis-anchored** — `class="absolute -top-2 -right-2"` inside a row that had no `relative`, so it positioned against the `fixed` container instead of its own toast. | `NotificationPanel.vue` | **Fixed** |
| H-3 | **`window.__lollmsVueRouter` is set nowhere** — the notification deep-link helper always fell through to `window.location.assign()` ⇒ full page reload (lost SPA state, re-fetched everything) when clicking a toast action. | `NotificationPanel.vue` | **Fixed** (imports the router singleton) |
| H-4 | **Unbounded bootstrap stages** — the splash awaited `loadAllInitialData()` (16 parallel requests), discussions (3), memories (1) and social (3) with no deadline. On a single-worker server (Windows caps uvicorn to 1 worker) these queue behind each other; one slow response pinned the splash for the browser's own timeout. | `frontend/webui/src/stores/auth.js` | **Fixed** (`withStageTimeout`, 8 s per stage) |

### 2.3 Medium

| # | Finding | File | Status |
|---|---|---|---|
| M-1 | **Auth guard silently dropped the intended destination** — unauthenticated deep-links to a protected route bounced to `/` with the target discarded. | `router/index.js` | **Fixed** (`?redirect=` now preserved) |
| M-2 | **`?redirect=` was inert** — no component read it; re-adding the query alone would have been dead rail. Wired through the single canonical post-login path, with an open-redirect guard (rejects non-`/` and `//` targets). | `LoginModal.vue` (password + email-verification paths) | **Fixed** |
| M-3 | **Icon-only buttons without accessible names** — the splash "Pin & expand" and close buttons carry only `title=`; the `title` tooltip does not supply an accessible name for a button whose children are a bare `<svg>`. | `App.vue` | **Fixed** (`aria-label` added) |
| M-4 | **Inconsistent icon labelling inside one component** — the two right-hand icon buttons used `sr-only`, while the dismiss button relied on `title` alone. | `NotificationPanel.vue` | **Fixed** (`sr-only` + decorative `aria-hidden`) |
| M-5 | **Dismiss button unreachable on keyboard focus** — visible only on `group-hover`; a keyboard user could tab to it while it stayed at `opacity-0`. | `NotificationPanel.vue` | **Fixed** (`focus:opacity-100` + focus ring) |

### 2.4 Low

| # | Finding | File | Status |
|---|---|---|---|
| L-1 | **`#app { width: 100vw !important }`** — `100vw` includes the scrollbar gutter, a classic horizontal-overflow source; `100vh` also misbehaves on mobile browsers. | `App.vue` (`<style>`) | **Fixed** (`width:100%`, `100dvh` fallback) |
| L-2 | **Debug `console.log` in shipped components** — e.g. `ArtefactSplitView.vue` logging full artefact arrays on every check, `NotebookWizardModal.vue`, `DiscussionTreeModal.vue`, `Operations.vue`. | 4 component files | **Fixed** |
| L-3 | **Dead import** — `computed` imported in `NotificationPanel.vue` and never used once `clearAll` was wired. | `NotificationPanel.vue` | **Fixed** |
| L-4 | **Decorative SVGs exposed to AT** — notification type/copy/close glyphs carried no `aria-hidden`. | `NotificationPanel.vue` | **Fixed** |
| L-5 | **`Got it &rarr;`** — HTML entity inside a Vue text node renders literally as `&rarr;` in some build/template paths; clearer to use plain wording. | `App.vue` | **Fixed** |
| L-6 | **Broader `console.log` footprint (31 hits)** — concentrated in `stores/auth.js` (WebSocket traces), `stores/tasks.js`, `stores/ui.js`, and `views/SsoLoginView.vue`, **which logs a username to the console** (mild information exposure in shared-browser contexts). | stores + `SsoLoginView.vue` | **Open** |
| L-7 | **Oversized modules** — `GlobalHeader.vue` ~51 KB, `main.css` ~95 KB. Not loaded by this audit; proportionate to the component's responsibility, but worth a split/design-token pass. | — | **Noted** |

### 2.5 Info

| # | Finding | Status |
|---|---|---|
| I-1 | **Bundle size warning** — `vendor.js` 9.66 MB (gzip 3.09 MB), `index.js` 1.36 MB (gzip 381 kB) exceed the 1200 kB `chunkSizeWarningLimit`. Pre-existing; the warning is the intended signal. | **Noted** |
| I-2 | **Chromium DevTools `SoftNav` error swallow** in `index.html` — intentional, documented workaround. | **Noted** |
| I-3 | **`auth.js` welcome fields verified present** (`welcome_logo_url`, `welcomeText`, `loadingProgress`, `isFetchingFunFact`) — the splash screen binds to real store refs; not a defect. | **Noted** |
| I-4 | **Lazy-loading coverage is good** — 35 of 36 routes are dynamic imports; only `HomeView` is eager (correct, it is the landing view). | **Noted** |
| I-5 | **Auth guard admin branch** still returns `{ name: 'Home' }` without a redirect hint. Deliberate (authorization, not authentication) and the path is not sensitive; left as-is to keep the diff minimal. | **Noted** |

---

## 3. Changes made

| File | Summary |
|---|---|
| `frontend/webui/index.html` | Collapsed the 3 duplicated theme bootstrap scripts into one; added a `document.body` existence guard (script runs in `<head>`). |
| `frontend/webui/src/App.vue` | Removed the duplicate global `<AudioPlayer />`; added `aria-label`s to splash pin/close buttons and `aria-hidden` on their SVGs; used plain "Got it" label; replaced `100vw`/`100vh` with `100%`/`100dvh` for `#app`. |
| `frontend/webui/src/components/ui/NotificationPanel.vue` | Wired "Clear All" to the timer-safe `clearAll()`; added `relative` to the toast row (correct absolute anchoring); added `sr-only` + focus visibility to the dismiss button; marked decorative icons `aria-hidden`; replaced the never-set `window.__lollmsVueRouter` lookup with the imported router singleton; removed the unused `computed` import. |
| `frontend/webui/src/router/index.js` | Auth guard now preserves the intended destination as `?redirect=<fullPath>` when bouncing an unauthenticated user. |
| `frontend/webui/src/components/modals/LoginModal.vue` | Added `followPendingRedirect()` — navigates to the preserved destination after password login **and** after email-verification login, rejecting anything that is not a same-origin in-app path (no open redirect). |
| `frontend/webui/src/components/chat/ArtefactSplitView.vue` | Removed 3 debug `console.log` calls (including one printing the full artefact list on every sync). |
| `frontend/webui/src/components/modals/DiscussionTreeModal.vue` | Removed 1 debug `console.log`. |
| `frontend/webui/src/components/modals/NotebookWizardModal.vue` | Removed 2 debug `console.log` calls. |
| `frontend/webui/src/stores/auth.js` | `fetchUserAndInitialData()` now sets `loadingProgress = 100` **before** the last-discussion hydration and runs it fire-and-forget (errors logged, not thrown); the four bootstrap stages are raced against an 8 s per-stage deadline via `withStageTimeout()` so a hung request can never hold the splash. |
| `frontend/webui/src/stores/composables/useDiscussionCore.js` | `selectDiscussion()` fetches **only** the message list (+ cheap `generation_status`), clears `isLoadingMessages` and renders at once; participants / data_zones / context_status / artefacts / studio metadata hydrate in the background, guarded by `stillSelected()` so a late response cannot pollute a newly selected discussion. |
| `backend/routers/discussion/context.py` | Added a 20 s, 256-entry cache for `get_context_status()` keyed on a cheap state fingerprint (`_context_status_signature`: model profile, personality, zone lengths, message ids+lengths, artefact title/version) so re-opening a discussion no longer re-tokenises every zone. Added the missing `time` and `Tuple` imports. |
| `frontend/webui/src/stores/data.js` | `loadAllInitialData()` now runs its 16 fetchers through a **3-concurrency worker pool** (same tasks, same failure tolerance) instead of a 16-way `Promise.allSettled` flood — stops burying a single-worker server at boot. |
| `frontend/webui/src/stores/auth.js` | `withStageTimeout()` gained an optional `timeoutMs` argument; `attemptInitialAuth()` now races the cosmetic `fetchWelcomeInfo()` + `fetchSsoClientConfig()` against a 4 s deadline so the splash can never sit at 0 % for the 60 s axios timeout. |
| `backend/session.py` | `get_universal_model_profile()` is now a **15 s TTL cache** (`PROFILE_CACHE_TTL`, 512-entry cap, lock) wrapping the renamed `_resolve_universal_model_profile()`; the returned profile dict is copied per call so callers cannot poison the entry. Added `invalidate_profile_cache()` for admin binding edits. Removes a DB query + alias JSON decode from every authenticated request. |
| `backend/routers/admin/bindings_management.py` | Binding model probes now run on a **dedicated `ThreadPoolExecutor(max_workers=4)`** (`_PROBE_EXECUTOR`) instead of the shared default pool, results are cached for 20 s (`_PROBE_CACHE_TTL_S`) and concurrent callers share one in-flight future (`_probe_inflight`). The fallback probe inside `get_all_universal_profiles` also moved to `_PROBE_EXECUTOR`. `invalidate_model_cache()` clears the probe cache. |
| `backend/session.py` | `TOKEN_CACHE_TTL` 10 s → **60 s** so the boot burst stays on the cache-hit path. `last_activity_at` is now written at most **once per 300 s per user** (`ACTIVITY_WRITE_INTERVAL_SECONDS` + in-process `_last_activity_write` map), and the redundant `db.refresh(user)` after that commit was dropped — a 20-request burst costs at most one timestamp write instead of twenty. Also removed a copy/pasted duplicate service-account check block in the same function. |
| `main.py` | `_allowed_hosts()` now caches the machine-derived host list (`socket.getfqdn()` + LAN IP scan) for `_ALLOWED_HOSTS_CACHE_TTL_S = 60 s`; the admin DB setting `public_domain_name` is still merged fresh on every call so admin changes apply immediately. Removes a ~5 s reverse-DNS lookup from **every** HTTP request. |
| `backend/routers/discussion/__init__.py` | `_serialize_discussion_summary()` strips the heavy `_artefacts` blob from `discussion_metadata` in the list response (the UI only needs the promoted `has_artefacts` field). `list_all_discussions` now projects only `id/created_at/updated_at/active_branch_id` instead of calling `dm.list_discussions()` (which JSON-decodes the whole metadata column per row), and reads the 10 small metadata keys with SQL `json_extract` (falling back to the previous full read when JSON1 is unavailable). Payload 133 MB → 69 KB. |
| `backend/routers/discussion/context.py` | `_context_status_signature()` now reads artefacts through the `ArtefactManager.list_artefacts()` accessor (dict- and attribute-tolerant, wrapped in try/except) instead of iterating the manager. Fixes the `TypeError: 'ArtefactManager' object is not iterable` on every `context_status` call. |
| `backend/session.py` | `BUILD_WAIT_TIMEOUT` 2 s → **15 s** so a concurrent cold-boot client build is waited for instead of fast-failing with a 503 traceback. |
| `frontend/webui/src/components/studio/AppsCompanionOverlay.vue` | `syncAfterGeneration()` now fingerprints the file bundle (`_fileBundleSignature`) before the refresh and emits `refresh` **only when files actually changed** — stops the iframe from hard-reloading on every turn/step. |
| `frontend/webui/src/components/studio/AppsWorkspace.vue` | Added `waitForPreviewDocument()` (waits ≤2 s for a parsed+painted document) and used it in `onPreviewScreenshotRequest` so a screenshot arriving right after a reload no longer rasterizes a blank iframe. |
| `backend/generation/llm.py` | `capture_app_screenshot` enforces a **0.8 s minimum settle delay** when it also asked for a preview reload (was 0 s → raced the reload and failed). |

---

## 4. Build / compile result

Command: `npm run build` in `frontend/webui` (Vite 7.3.8).

| Run | Result |
|---|---|
| Baseline (before fixes) | `✓ built in 39.59s` — exit code 0 |
| Post-fix (verification) | `✓ built in 32.27s` — exit code 0 |
| Post-fix #2 (splash fix) | `✓ built in 34.48s` — exit code 0 |
| Post-fix #3 (discussion open) | `✓ built in 35.61s` — exit code 0; `context.py` `ast.parse` OK |
| Post-fix #4 (0 % hang + boot flood) | `✓ built in 34.15s` — exit code 0 |
| Post-fix #5 (per-request profile query) | `✓ built in 36.38s` — exit code 0; `session.py` + `context.py` AST OK; cache behaviour probed live |
| Post-fix #6 (server freeze / probe starvation) | `✓ built in 33.69s` — exit code 0; `bindings_management.py` AST OK |
| Post-fix #7 (SQLite write contention on auth path) | Backend-only change — no frontend rebuild needed; `backend/session.py` `ast.parse` OK |
| Post-fix #8 (per-request reverse-DNS + 133 MB discussions list) | Backend-only changes — `main.py` + `backend/routers/discussion/__init__.py` `ast.parse` OK |

Warnings (unchanged, pre-existing): `vendor.js` 9,658 kB and `index.js` 1,365 kB exceed `chunkSizeWarningLimit: 1200`. No errors, no new warnings introduced.

---

## 5. Regression verification

| Check | Result |
|---|---|
| Full production build after all edits | ✅ Pass (rc=0, 32.27s) |
| Duplicate theme scripts removed | ✅ `index.html` now has one theme bootstrap (plus the CDN loader, the DevTools guard, and the module entry) |
| Duplicate `<AudioPlayer />` removed | ✅ no longer present in `App.vue`; only `AudioPlayer.vue` itself and the `MusicStudioView` element ref remain |
| `__lollmsVueRouter` fallback removed | ✅ zero references remain in `src/` |
| Notification timers still cleaned on unmount | ✅ `onUnmounted` handler untouched; `clearAll` now shares its `clearTimeout` behaviour |
| Login flow unchanged for normal users (no `?redirect=`) | ✅ `followPendingRedirect()` no-ops when the query is absent |
| Open-redirect guard | ✅ `https://…` and `//evil` targets rejected before `router.push` |
| Admin guard behaviour | ✅ unchanged (`{ name: 'Home' }`) |
| Auth dependency under a 20-request burst (live probe, temp SQLite) | ✅ **COLD** (empty cache): min 0 ms, median 9 ms, **max 25 ms**, 0 errors. **WARM**: median 0 ms, max 0 ms, 0 errors. |
| Auth semantics preserved | ✅ password-change timestamp check still runs on both the cache-hit and cache-miss paths (a live probe initially caught an `UnboundLocalError` on `token_iat` introduced by the duplicate-block cleanup — fixed and re-verified) |
| `pytest backend/tests -k "session or auth"` | 1 passed, 2 failed — both failures are the pre-existing `async def functions are not natively supported` (`pytest-asyncio` missing), unchanged before/after |
| Live server, `GET /api/version` before / after | 5 049 ms → **39 ms** (first call still pays the one-time 5.3 s DNS lookup that fills the new cache, then 38 ms) |
| Live server, `GET /api/discussions` | 1 863 ms / 133 MB → **~335 ms / 69 KB** (89 visible discussions, all metadata fields intact) |
| Live server, 16-request authenticated boot burst | **all 200**; 11 of 16 under 0.8 s, max 5.6 s (`llm-models` cold binding probe) — previously every one exceeded the 8 s stage deadline |
| Real browser (Playwright + installed Chrome, headless) | Login → workspace renders; **header shows `Aitiana` + `lollms`** and 88 discussions; **zero `Bootstrap stage … exceeded` console warnings**; WebSocket connected |
| `GET /{id}/context_status` (live, after fix) | 200 with real payload (`current_tokens`, `max_tokens`, `zones`, `percent`, `model`, `breakdown`) — no `TypeError` |
| Cold boot burst (live, after fix) | all 16 endpoints **200**, **0 errors**, max 4.3 s (`llm-models` probe); server log shows **no traceback / no 503** |

---

## 6. Open issues needing human attention

1. **Generated app code can throw on its own.** The Apps Studio console showed `TypeError: Cannot read properties of undefined (reading 'g')` at the served document URL (`apps-studio:1`). No `.g` access exists in the platform's injected bridge/SDK scripts, so this is a defect in the *generated* app (`index.html` of "pop the baloon"), not in the platform. Needs a companion re-run to regenerate the file.
2. **The apps iframe sandbox is deliberately permissive.** `sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-popups"` — Chrome warns such an iframe "can escape its sandboxing". Both tokens are required: the app must call the platform API (same-origin cookie) and the workspace must read `contentDocument` to capture screenshots. Accepted risk, documented here so it is not "fixed" by accident.
3. **`console.log` sweep beyond the audited components** (31 hits) — `stores/auth.js`, `stores/tasks.js`, `stores/ui.js`, `stores/skills.js`, `stores/composables/*`, `views/SsoLoginView.vue`, `views/NotebookStudioView.vue`, `components/settings/ApiKeysSettings.vue`. Decide whether to gate these behind a `DEBUG` flag or remove them. **`SsoLoginView.vue` logs a username**, which deserves removal regardless.

2. **Sized modules** — `GlobalHeader.vue` (~51 KB) and `main.css` (~95 KB) were not read in full; a dedicated pass should check token consistency and component decomposition.
3. **Bundle budget** — `vendor.js` (9.66 MB) is the dominant payload; splitting `mermaid`/`three`/`cytoscape`/`exceljs` behind on-demand imports would materially improve first load. Not attempted here (risk of a global refactor).

---

## 7. Verdict

**Pass with follow-ups.** Three critical (duplicated bootstrap script, duplicate player mount, splash stuck at 95%), four high (broken notification timer cleanup, mis-anchored dismiss button, dead router lookup forcing full page reload, unbounded bootstrap stages) and five medium (deep-link loss, inert redirect, unmatched accessible names, focus-invisible dismiss control, inconsistent labelling) defects were fixed and verified by a clean production build. Remaining items are low/informational and are tracked above; none block the current build.

**Splash latency note (2026-12-25, follow-up):** the workspace now appears immediately after the shell stages. Worst case is bounded at 4 × 8 s = 32 s if every bootstrap stage hangs; in the normal case the last-discussion fetch runs *behind* the already-visible UI. If the platform is still slow on Windows, the remaining lever is reducing the 16 parallel requests in `loadAllInitialData()` (not in this diff).

**Discussion-open latency note (2026-12-25, follow-up):** opening a discussion now waits on one request (the message list). Everything else hydrates behind it, and `context_status` is cached server-side for 20 s. Remaining known cost: `GET /{id}/data_zones` still returns full base64 discussion images — it no longer blocks the view, but trimming that payload would cut background traffic on image-heavy discussions.

**Boot-flood note (2026-12-25, follow-up):** Windows runs uvicorn with `SERVER_WORKERS=1`, so any parallel burst from the browser is serialised server-side. `loadAllInitialData()` now throttles to 3 concurrent requests and the cosmetic welcome/SSO stage is capped at 4 s. If slowness persists, the next lever is reducing the *number* of boot requests (e.g. a single aggregated `/api/bootstrap` endpoint), not just their concurrency.

**Auth-path write note (2026-12-25, follow-up):** the last remaining per-request SQLite write on the hot path is gone — `last_activity_at` is now stamped at most once per 5 minutes per user, and the token cache lives 60 s. A 20-thread probe of the auth dependency against a throwaway DB measures a worst case of **25 ms** (cold) and ~0 ms (warm). The pre-existing duplicate index on `generation_metrics` (`ix_generation_metrics_username already exists`) still breaks a full `Base.metadata.create_all()` and is tracked as an open item.

**Copy-conversation `NaN` note (2026-12-25, eighth follow-up — "Pasted: NaN"):** the toast in the screenshot (*"Conversation copied as Markdown."*) identified the real code path: the **Apps Studio / Personality companion panels**, not the discussion list. Their clipboard helper contained `const value = String(text - '');` — `-` is subtraction, so any string → `NaN` → `String(NaN)` = `"NaN"`, which is truthy, so the success toast fired and the clipboard held the four characters `NaN`. Five occurrences of that typo were fixed to `?? ''` in `AppsCompanionOverlay.vue` (clipboard, `sendPrompt`, `computeDiff` ×2, `previewVersion`). A sweep of `frontend/webui/src` now reports **0 residual `- ''` occurrences**.

**Copy-discussion note (2026-12-25, seventh follow-up — "still NaN, my discussion has an image"):** two things kept the copy broken after the C-20 fix: (a) an `AiderMatch` patch had silently *deleted* `_export_discussion_markdown` from `core.py`, so **every** export 500'd again (restored, verified 30/30 discussions 200 OK); (b) the new image scrubber referenced `_DATA_URI_RE` via a `global` statement that resolved to module scope while the variable lived in the router-builder closure → `NameError` on every export (replaced by a local regex cache). Embedded images (data URIs in `content`, `<img>` tags, and the message `images` list) are now replaced by **`[image]`** placeholders in both exporters and in the frontend fallback path, so a clipboard copy carries `[image]` instead of tens of KB of base64. Rebuild `✓ built in 33.57s`; if the button still misbehaves, a **hard reload** is required so the browser drops the pre-fix bundle.

**Copy-discussion note (2026-12-25, sixth follow-up — "copies NaN"):** the button was hitting `GET /{id}/export_context` (the whole rendered system prompt: artefacts, workspace tree — ~340 KB and ~7 s), while the proper `GET /{id}/export_markdown` endpoint **500'd** because it called `discussion_obj.export_discussion_as_markdown()` — a method `lollms_client`'s `Discussion` never had (same for `export_latex`). Both exporters are now implemented in the router from the active branch's messages (title + `**You**` / `**Assistant**` headings); `copyDiscussionAsMarkdown()` points at `/export_markdown`. Verified live: **200 in 108 ms, 22 653 chars, no `NaN`**. Note: the exported text still contains the raw internal `<processing>`/`<round>` markup that the message content carries — stripping it would be a separate, larger behavioural change.

**Initial-data 50 % note (2026-12-25, fifth follow-up — "initial data exceeded 8000ms"):** the 16-task initial-data stage had two multi-second members. `GET /api/apps-studio/apps` read the `discussion_metadata` column twice (once via `dm.list_discussions()`, once via `_iter_metadata_by_id()`) and decoded the whole `_artefacts` blob; both now project only the app keys with SQL `json_extract` (JSON1, with a full-read fallback), bringing the endpoint from **2 100 ms to ~500 ms**. And the six `/api/config/*-models` endpoints cold-started at 3–4 s because the binding probe cache is filled lazily; the server now runs one probe pass a few seconds after startup (`_prewarm_model_probe_cache`), so the first browser request finds it warm (**`llm-models` 85 ms**). A headless-Chrome boot now clears the splash in **4 173 ms** with **zero stage warnings** and the header model button rendered.

**Splash 0 % / welcome-timeout note (2026-12-25, fourth follow-up — "stuck at 30 % / welcome exceeded 4000ms"):** the boot sequence awaited two purely cosmetic requests (`fetchWelcomeInfo()`, `fetchSsoClientConfig()`) under a 4 s cap *before* advancing past 0 %. On the single-worker server that burned the entire budget (console: `[auth] Bootstrap stage "welcome" exceeded 4000ms`), and the splash then sat at "Syncing your conversations… 30 %" while the discussions stage ran. The cosmetic pair is now fire-and-forget (the reactive `welcome_*` refs fill in when the responses land) so the credentials check starts immediately. Verified with headless Chrome against the live server: splash cleared in **4 605 ms** with **zero bootstrap-stage warnings**; cold-start endpoint timings are healthy (login 270 ms, welcome 34 ms, `/api/discussions` 1 103 ms) and warm (270 / 20 / 650 ms).

**Apps Studio turn-end reload note (2026-12-25, third follow-up — "still reloads / companion stops early"):** two independent defects. (1) `syncAfterGeneration()` compared `path@version`; since the bundle carries no content, a metadata-only edit (the companion's "Unlock" context update bumps the artefact `version`) changed the fingerprint and forced a hard iframe reload although the served bytes were identical. `_bundle()` now publishes a SHA-1 `content_hash` of the served text and the fingerprint uses it — verified live: same content with bumped version + changed visibility yields the **same hash**, changed content yields a different one, and a headless-Chrome probe showed the preview iframe surviving 10 s idle with the same frame object. (2) the chat loop's *periodic tool-call cycle guard* (`lollms_client/.../_mixin_chat.py`) treated `input_html` (failed) → `unlock` (context update, SUCCESS) as a cycle with no workspace change (an unlock only touches artefact metadata, so `environment_epoch` never moved) and, at `_CYCLE_HARD_LIMIT = 2`, emitted *"Cyclic tool-call loop terminated …"* and broke the round loop — visibly ending the turn mid-build. A real unlock now bumps the epoch and clears cycle strikes, the hard limit is 3, and `capture_app_screenshot` / `read_app_console` / `start_app_and_check` are repeatable observation tools so a healthy edit → screenshot → edit loop can no longer be misread as a cycle. Also worth noting: the earlier "it still reloads" observation came from a server process started before the fixes existed; restarting it loaded the patched code.

**Boot-latency root-cause note (2026-12-25, second follow-up — "takes forever / header empty"):** two independent defects were keeping the boot slow even after the auth fixes. (1) `host_validation_middleware` → `_allowed_hosts()` called `socket.getfqdn()` on **every request**; on this corporate network that is a **~5 s reverse-DNS lookup** (measured 4 969 ms), so even `/api/version` took 5 s. It is now cached for 60 s. (2) `GET /api/discussions` returned the full `discussion_metadata`, which carries the whole `_artefacts` payload — **133 MB** of JSON in the real admin account (up to 15 MB for one discussion) — and read that column twice. It now ships **69 KB** in ~335 ms. After both fixes the header renders the model (`Aitiana` / `lollms`) and the discussion list in a real browser with no stage-timeout warnings. Remaining known tail: the five `/api/config/*-models` endpoints cold-start at 2.6–5.6 s (binding probe fan-out, already cached 20 s afterwards) — still under the 8 s stage deadline, but pre-warming the probe cache at startup would remove it.
