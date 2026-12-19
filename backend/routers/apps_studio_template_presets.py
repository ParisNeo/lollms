
# backend/routers/apps_studio_template_presets.py
"""
Curated template presets and multi-select build features for Apps Studio.

Why this exists
---------------
Choosing an app's foundation used to mean resolving three ids by hand from three
flat lists. That is accurate but joyless: nothing shows what "Dashboard + Ocean +
Adaptive" actually feels like, and there is no way to say "also give me charts,
search and sign-in" - even though those are exactly the decisions that shape the
generated code.

This module adds two things on top of the design system:

**Presets** - named combinations of a blueprint, a theme and a device strategy.
    A preset is a *shortcut*, not a new mechanism: it expands into the same
    three ids the design system already renders, so nothing downstream changes.
**Features** - build capabilities the user can select many of at once (charts,
    search, a kanban board, sign-in...). Each one carries binding `guidance`
    text that lands in the design brief, so a selected feature is implemented
    rather than merely mentioned.

Design notes
------------
* This module imports nothing from the rest of the package on purpose. The id
    validation lives in `apps_studio_templates.normalize_design`, which imports
    both this module and the design system; importing the design system here
    would close a cycle.
* ASCII only, like the design system: these strings are served over HTTP.
"""

from typing import Any, Dict, Iterable, List, Optional

# --------------------------------------------------------------------------- #
# Build features (multi-select)
# --------------------------------------------------------------------------- #
# `guidance` is the instruction injected into the prompt. It is written as a
# concrete requirement, never as a suggestion, because a vague feature line is
# ignored by the model while a checkable requirement is not.
FEATURES: Dict[str, Dict[str, Any]] = {
    "auth": {
        "id": "auth",
        "name": "Sign-in / sign-up",
        "category": "access",
        "description": "A real gate in front of the app, with a persisted session.",
        "guidance": (
            "Add a real sign-in screen gated in front of the app: an email and "
            "password form with inline validation, a sign-up view, a session kept in "
            "localStorage, a sign-out control in the header, and a guard that shows the "
            "gate whenever no session exists. Seeded demo data must not render before "
            "sign-in."
        ),
    },
    "onboarding": {
        "id": "onboarding",
        "name": "First-run tour",
        "category": "access",
        "description": "A short dismissible intro shown only once.",
        "guidance": (
            "Add a three-step first-run tour (value, data, ready) shown only when no "
            "`onboarded` preference is stored. It must be dismissible from every step "
            "and must never appear again once completed."
        ),
    },
    "charts": {
        "id": "charts",
        "name": "Charts",
        "category": "data",
        "description": "Hand-built SVG charts fed by the app's own data.",
        "guidance": (
            "Render charts with inline SVG built from the app's real data: at least one "
            "sparkline per metric and one bar or line chart with axes, gridlines and a "
            "hover tooltip. No chart library. Charts must resize with their container "
            "and remain readable in both light and dark mode."
        ),
    },
    "search": {
        "id": "search",
        "name": "Search & filters",
        "category": "data",
        "description": "Live filtering over the main collection.",
        "guidance": (
            "Add a search input plus at least two filters that narrow the main "
            "collection live. Persist the query and filters in the URL hash so a "
            "filtered view can be reloaded, and always render the designed empty state "
            "when nothing matches."
        ),
    },
    "export": {
        "id": "export",
        "name": "CSV / JSON export",
        "category": "data",
        "description": "Download the current (filtered) collection.",
        "guidance": (
            "Add export actions that serialize the current collection with the active "
            "filters applied, to both CSV and JSON, downloaded via a Blob. The filename "
            "includes the date. Exporting an empty set is disabled and explains why."
        ),
    },
    "seed": {
        "id": "seed",
        "name": "Demo data",
        "category": "data",
        "description": "Believable sample records so no screen is empty.",
        "guidance": (
            "Seed believable demo content: eight to fifteen records with distinct, "
            "realistic values so every screen has something to show on first run. "
            "Seeded records must be distinguishable from user-created ones."
        ),
    },
    "offline": {
        "id": "offline",
        "name": "Offline buffer",
        "category": "data",
        "description": "Keeps working with no network, then recovers.",
        "guidance": (
            "Mirror the last successful state in localStorage, render from that mirror "
            "when a request fails, and show a persistent offline banner with a retry "
            "action that clears itself once the backend answers again."
        ),
    },
    "settings": {
        "id": "settings",
        "name": "Settings screen",
        "category": "workflow",
        "description": "Grouped preferences that persist immediately.",
        "guidance": (
            "Add a settings screen reachable from the main navigation with grouped "
            "preferences (appearance, data, account). Every change persists immediately "
            "and is confirmed with the existing toast primitive."
        ),
    },
    "kanban": {
        "id": "kanban",
        "name": "Kanban board",
        "category": "workflow",
        "description": "Drag-and-drop columns that survive a reload.",
        "guidance": (
            "Build a drag-and-drop board with columns, cards and per-column counts. "
            "Reordering persists and also works from the keyboard (move card left or "
            "right), because a pointer-only board is unusable with assistive tech."
        ),
    },
    "calendar": {
        "id": "calendar",
        "name": "Calendar",
        "category": "workflow",
        "description": "Month grid with events inside their day.",
        "guidance": (
            "Build a month grid with previous/next navigation, a highlighted today cell "
            "and events rendered inside their day. Selecting a day opens the existing "
            "modal primitive to create an event, and today is preserved on reload."
        ),
    },
    "media": {
        "id": "media",
        "name": "Media attachments",
        "category": "workflow",
        "description": "Images and audio attached to records.",
        "guidance": (
            "Support attaching images and audio to records: a drag-and-drop zone, a "
            "thumbnail grid and an inline player or preview. Validate type and size "
            "before accepting a file and never drop an attachment on re-render."
        ),
    },
    "notifications": {
        "id": "notifications",
        "name": "Notifications",
        "category": "workflow",
        "description": "Unread badges and a notification list.",
        "guidance": (
            "Add a notifications list with unread badges and a bell affordance in the "
            "header. Marking an item read updates the badge immediately, and new items "
            "surface through the existing toast primitive."
        ),
    },
    "multi-language": {
        "id": "multi-language",
        "name": "Multi-language",
        "category": "polish",
        "description": "One string table, a language switch, no hardcoded copy.",
        "guidance": (
            "Keep every user-facing string in one `MSG` table keyed by locale with `en` "
            "complete, and add a language switch in the header. No user-facing string "
            "may be hardcoded inside render functions."
        ),
    },
    "dark-toggle": {
        "id": "dark-toggle",
        "name": "Light / dark switch",
        "category": "polish",
        "description": "Explicit control over the theme the template ships.",
        "guidance": (
            "Add an explicit theme switch in the header that flips `data-theme` on "
            "`<html>`, persists the choice and follows the OS preference on first load. "
            "Both modes are already defined in `styles/theme.css`; use them."
        ),
    },
    "textures": {
        "id": "textures",
        "name": "Generated textures",
        "category": "art",
        "description": "Real TTI-generated art applied to surfaces and sprites.",
        "guidance": (
            "This app must ship generated textures, not flat colours. Call "
            "`generate_app_texture` for each material you need (floor/ground, walls, props, "
            "sprites, sky) with an appropriate `kind`, then apply them: `map` on a "
            "`MeshStandardMaterial` for surfaces, a `SpriteMaterial` for billboards, and an "
            "equirectangular `scene.background` for a `skybox`. Set `colorSpace` to sRGB for "
            "colour maps, use `RepeatWrapping` with a sensible `repeat` for ground planes, "
            "and set `anisotropy` to the renderer's max for floors viewed at a grazing angle."
        ),
    },
    "assets": {
        "id": "assets",
        "name": "3D models",
        "category": "art",
        "description": "Load real glTF/GLB models with shadows and animation.",
        "guidance": (
            "Load at least one real GLB model with `GLTFLoader`. After loading, centre and "
            "scale it from its computed `Box3` bounds instead of guessing units, enable "
            "`castShadow`/`receiveShadow` and configure the directional light's shadow camera "
            "to the scene bounds. If the model has animations, play them by name from "
            "`gltf.animations` with an `AnimationMixer` advanced by the same clamped delta as "
            "the render loop; if it has none, say so instead of faking motion."
        ),
    },
    "score": {
        "id": "score",
        "name": "Score loop",
        "category": "workflow",
        "description": "A win/lose loop with restart and best score.",
        "guidance": (
            "Implement a complete game loop: a score shown in the HUD (`#score`), a lose or "
            "win condition, a restart that fully resets scene state (never leaks meshes, "
            "textures or listeners between rounds), and a persisted best score in "
            "`localStorage`. Pause the animation loop while the start overlay is visible."
        ),
    },
    "timeline": {
        "id": "timeline",
        "name": "Timeline scrubber",
        "category": "art",
        "description": "A play/pause control and a scrub bar driving one timeline.",
        "guidance": (
            "Drive every animated property from ONE normalised timeline (`t` in 0..1). Wire the "
            "`#play` button to toggle playback and the `#scrub` slider to both reflect and set "
            "`t`; scrubbing while paused must redraw the current frame. Show elapsed time in `#time`."
        ),
    },
    "particles": {
        "id": "particles",
        "name": "Particle system",
        "category": "art",
        "description": "A live particle field with adjustable density.",
        "guidance": (
            "Render a real particle field (at least 150 particles) on the canvas with per-particle "
            "position, velocity and lifetime, advanced by the clamped frame delta. Wire the "
            "`#density` control to change particle count live without leaking stale particles, "
            "and recycle dead particles so the field never empties out over time."
        ),
    },
    "easing": {
        "id": "easing",
        "name": "Easing & keyframes",
        "category": "art",
        "description": "Multiple named easing curves with keyframed motion.",
        "guidance": (
            "Animate along keyframes at different times using real easing functions (ease-in-out, "
            "ease-out-back, spring). Provide at least three keyframed elements and expose a "
            "speed control that scales the timeline delta rather than re-timing every keyframe."
        ),
    },
}

FEATURE_ORDER = tuple(FEATURES.keys())

# The order the UI groups features in. Unknown categories sort last.
# `art` leads because a game's first question is what it looks like; the rest
# follow the order in which a data app usually grows.
CATEGORY_ORDER = ("art", "data", "workflow", "access", "polish")


def get_feature(feature_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve one feature id, or None when it is not part of the catalog."""
    return FEATURES.get(str(feature_id or "").strip().lower())


def normalize_feature_ids(raw: Any) -> List[str]:
    """
    Coerce any input shape into a de-duplicated list of known feature ids.

    The wizard sends a comma-separated form field, the JSON API sends an array,
    and stored metadata may hold either shape from an earlier version. All three
    land here, so an unknown or malformed id can never reach the brief.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        candidates: Iterable[Any] = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        candidates = raw
    else:
        return []

    resolved: List[str] = []
    for entry in candidates:
        feature_id = str(entry or "").strip().lower()
        if feature_id in FEATURES and feature_id not in resolved:
            resolved.append(feature_id)
    return resolved


def feature_catalog() -> List[Dict[str, Any]]:
    """The features the UI may offer, grouped-ready and already ordered."""
    ranked = sorted(
        FEATURES.values(),
        key=lambda row: (
            CATEGORY_ORDER.index(row["category"])
            if row["category"] in CATEGORY_ORDER
            else len(CATEGORY_ORDER),
            FEATURE_ORDER.index(row["id"]),
        ),
    )
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "description": row["description"],
        }
        for row in ranked
    ]


# --------------------------------------------------------------------------- #
# Template presets
# --------------------------------------------------------------------------- #
# A preset is a shortcut over the three design axes plus a starting feature set.
# Every theme, blueprint and device id below must exist in the design system;
# `normalize_design` falls back safely if one is ever renamed.
TEMPLATE_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "ops-dashboard",
        "name": "Ops Dashboard",
        "tagline": "Metrics, trends and alerts on one screen",
        "description": "A sidebar-and-cards dashboard for numbers that change hourly.",
        "kind": "app",
        "blueprint": "dashboard",
        "theme": "ocean",
        "device": "adaptive",
        "features": ["charts", "search", "seed", "dark-toggle"],
    },
    {
        "id": "expense-tracker",
        "name": "Expense Tracker",
        "tagline": "Log a cost in three taps",
        "description": "A phone-first record list with totals, filters and export.",
        "kind": "app",
        "blueprint": "crud-list",
        "theme": "forest",
        "device": "mobile-first",
        "features": ["auth", "charts", "export", "seed"],
    },
    {
        "id": "support-inbox",
        "name": "Support Inbox",
        "tagline": "A thread per conversation",
        "description": "A message thread with a pinned composer and attachment support.",
        "kind": "app",
        "blueprint": "chat",
        "theme": "midnight",
        "device": "adaptive",
        "features": ["search", "notifications", "media", "seed"],
    },
    {
        "id": "onboarding-flow",
        "name": "Onboarding Flow",
        "tagline": "Stepped sign-up that finishes",
        "description": "A wizard with progress, validation per step and a review screen.",
        "kind": "app",
        "blueprint": "form-wizard",
        "theme": "lavender",
        "device": "mobile-first",
        "features": ["auth", "onboarding", "multi-language"],
    },
    {
        "id": "product-launch",
        "name": "Product Launch",
        "tagline": "Hero, features, one call to action",
        "description": "A content-led page with generous rhythm and a closing CTA.",
        "kind": "web",
        "blueprint": "landing",
        "theme": "paper",
        "device": "adaptive",
        "features": ["multi-language", "dark-toggle"],
    },
    {
        "id": "sales-pipeline",
        "name": "Sales Pipeline",
        "tagline": "Deals dragged between stages",
        "description": "A record workspace reframed as a board with search and filters.",
        "kind": "app",
        "blueprint": "crud-list",
        "theme": "slate",
        "device": "desktop-first",
        "features": ["kanban", "search", "auth", "seed"],
    },
    {
        "id": "field-notes",
        "name": "Field Notes",
        "tagline": "Capture offline, sync later",
        "description": "A pocket app with photos, voice notes and an offline buffer.",
        "kind": "app",
        "blueprint": "mobile-app",
        "theme": "sunset",
        "device": "mobile-first",
        "features": ["offline", "media", "search"],
    },
    {
        "id": "studio-editor",
        "name": "Studio Editor",
        "tagline": "Canvas plus inspector",
        "description": "A three-pane editor: tool rail, canvas and a properties panel.",
        "kind": "app",
        "blueprint": "canvas-split",
        "theme": "mono",
        "device": "desktop-first",
        "features": ["media", "export", "dark-toggle"],
    },
    {
        "id": "booking-calendar",
        "name": "Booking Calendar",
        "tagline": "A month you can click",
        "description": "A dashboard whose centrepiece is a month grid with events.",
        "kind": "app",
        "blueprint": "dashboard",
        "theme": "lavender",
        "device": "adaptive",
        "features": ["calendar", "notifications", "auth"],
    },
    {
        "id": "recipe-box",
        "name": "Recipe Box",
        "tagline": "Photos, steps, favourites",
        "description": "A mobile app for browsing a personal collection with images.",
        "kind": "app",
        "blueprint": "mobile-app",
        "theme": "paper",
        "device": "mobile-first",
        "features": ["search", "media", "seed", "dark-toggle"],
    },
    {
        "id": "docs-site",
        "name": "Docs Site",
        "tagline": "Readable, searchable, bilingual",
        "description": "A quiet documentation shell with search and a language switch.",
        "kind": "web",
        "blueprint": "landing",
        "theme": "slate",
        "device": "adaptive",
        "features": ["search", "multi-language"],
    },
    {
        "id": "standup-log",
        "name": "Standup Log",
        "tagline": "One thread, every morning",
        "description": "A conversation shell for a daily written standup.",
        "kind": "app",
        "blueprint": "chat",
        "theme": "forest",
        "device": "adaptive",
        "features": ["search", "seed", "dark-toggle"],
    },
    {
        "id": "inventory-desk",
        "name": "Inventory Desk",
        "tagline": "Stock levels that add up",
        "description": "A dense record desk with export and at-a-glance trend charts.",
        "kind": "app",
        "blueprint": "crud-list",
        "theme": "ocean",
        "device": "desktop-first",
        "features": ["search", "export", "charts", "seed"],
    },
    {
        "id": "habit-tracker",
        "name": "Habit Tracker",
        "tagline": "Small wins, visibly chained",
        "description": "A pocket tracker with a streak calendar and progress charts.",
        "kind": "app",
        "blueprint": "mobile-app",
        "theme": "forest",
        "device": "mobile-first",
        "features": ["calendar", "charts", "offline"],
    },
    {
        "id": "3d-explorer",
        "name": "3D Explorer",
        "tagline": "Walk a generated world",
        "description": "A first-person WebGL scene with pointer-lock look and WASD movement.",
        "kind": "game",
        "blueprint": "game-3d",
        "theme": "midnight",
        "device": "adaptive",
        "features": ["textures", "assets", "dark-toggle"],
    },
    {
        "id": "arcade-3d",
        "name": "Arcade 3D",
        "tagline": "Score, restart, repeat",
        "description": "A 3D arcade loop with a HUD, pointer controls and a start overlay.",
        "kind": "game",
        "blueprint": "game-3d",
        "theme": "sunset",
        "device": "adaptive",
        "features": ["textures", "assets", "score"],
    },
    {
        "id": "motion-reel",
        "name": "Motion Reel",
        "tagline": "Keyframed scenes on one timeline",
        "description": "A full-screen animation with a transport bar, easing and keyframed motion.",
        "kind": "motion",
        "blueprint": "animation",
        "theme": "midnight",
        "device": "adaptive",
        "features": ["timeline", "easing", "dark-toggle"],
    },
    {
        "id": "particle-studio",
        "name": "Particle Studio",
        "tagline": "Live particles, adjustable density",
        "description": "A generative particle field with a play control and a density slider.",
        "kind": "motion",
        "blueprint": "animation",
        "theme": "ocean",
        "device": "adaptive",
        "features": ["timeline", "particles", "dark-toggle"],
    },
]

PRESETS_BY_ID: Dict[str, Dict[str, Any]] = {row["id"]: row for row in TEMPLATE_PRESETS}


def get_preset(preset_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve a preset id to a copy with its feature list normalised."""
    row = PRESETS_BY_ID.get(str(preset_id or "").strip().lower())
    if not row:
        return None
    resolved = dict(row)
    resolved["features"] = normalize_feature_ids(row.get("features"))
    return resolved


def list_presets() -> List[Dict[str, Any]]:
    """Every preset, ready for the wizard gallery."""
    resolved: List[Dict[str, Any]] = []
    for row in TEMPLATE_PRESETS:
        preset = get_preset(row["id"])
        if preset:
            resolved.append(preset)
    return resolved


def list_presets_by_kind(kind_id: Optional[str]) -> List[Dict[str, Any]]:
    """Presets filtered to one app kind, in catalog order."""
    wanted = str(kind_id or "").strip().lower()
    if not wanted:
        return list_presets()
    return [preset for preset in list_presets() if preset.get("kind") == wanted]


def preset_seed(preset_id: Optional[str]) -> Dict[str, Any]:
    """
    The design seed a preset expands into, or an empty dict when unknown.

    Returning an empty dict keeps the caller honest: an unknown preset must not
    silently become the default theme, it must fall through to the normal
    defaults decided by `normalize_design`.
    """
    preset = get_preset(preset_id)
    if not preset:
        return {}
    return {
        "preset": preset["id"],
        "blueprint": preset["blueprint"],
        "theme": preset["theme"],
        "device": preset["device"],
        "features": list(preset["features"]),
    }
