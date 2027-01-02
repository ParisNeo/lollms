
# backend/routers/apps_studio_design_system.py
"""
Design system for Apps Studio: themes, blueprints and the CSS/HTML that renders them.

Why this exists
---------------
Telling a model "make it responsive and beautiful" produces nothing usable. What
actually constrains a generated app is a *materialised* design system: real CSS
custom properties the app must reuse, a real responsive strategy, and a real
layout shell. So a template here is not advice - it is code written into the
project, which the model then extends instead of inventing from scratch.

Vocabulary
----------
**Theme** - a token set (surfaces, borders, text, accent, radii) with explicit
    light *and* dark values. Rendered to `styles/theme.css` as CSS custom
    properties, plus the shared primitives (buttons, cards, inputs, focus rings).
**Blueprint** - an application structure: what the app *is* (mobile app shell,
    dashboard, landing page, CRUD tool, chat, wizard, editor) and how it
    reflows. Rendered to `index.html` + `styles/layout.css`.
**Device strategy** - how the layout scales: `mobile-first` (base small, grow
    up), `desktop-first` (base large, shrink down), or `adaptive` (fluid
    `clamp()` typography plus container queries, sound at any width).

Everything is ASCII-only on purpose: these strings end up inside source files
served over HTTP and have historically been mangled by non-UTF8 editors.
"""

from typing import Any, Dict, List, Optional

from backend.routers.apps_studio_template_presets import (
    feature_catalog,
    get_feature,
    list_presets,
    normalize_feature_ids,
)

ENTRY_FILENAME = "index.html"
THEME_CSS_PATH = "styles/theme.css"
LAYOUT_CSS_PATH = "styles/layout.css"
SCRIPT_PATH = "app.js"

# --------------------------------------------------------------------------- #
# Themes
# --------------------------------------------------------------------------- #
# A row is: id, name, description, mood, default_mode, accent,
#           light(bg, surface, surface2, border, text, muted),
#           dark (bg, surface, surface2, border, text, muted)
_THEME_ROWS = [
    (
        "midnight", "Midnight",
        "Deep navy surfaces with an indigo accent. The safe default for focus-heavy tools.",
        "focused, technical, low-glare", "dark", "#6366f1",
        ("#f5f7fb", "#ffffff", "#eef1f8", "#d8dee9", "#101828", "#667085"),
        ("#0b1120", "#131d33", "#1b2740", "#26334d", "#e8edf7", "#93a1b8"),
    ),
    (
        "paper", "Paper",
        "Warm off-white stock with an amber accent. Reads like a well-set document.",
        "editorial, calm, human", "light", "#b45309",
        ("#faf8f5", "#ffffff", "#f4efe8", "#e3dbd0", "#1f1b16", "#6b6156"),
        ("#14110e", "#221d18", "#2b241d", "#3a3129", "#f2ece4", "#b3a795"),
    ),
    (
        "ocean", "Ocean",
        "Cool blue surfaces for data-dense dashboards and reporting.",
        "clear, analytical", "light", "#0284c7",
        ("#f4f8fb", "#ffffff", "#eaf2f8", "#d3e0ec", "#0b2130", "#5b7791"),
        ("#06131c", "#0d1f2b", "#122b39", "#1e4152", "#e3f1fa", "#8fb2c9"),
    ),
    (
        "forest", "Forest",
        "Grounded green palette for calm, considerate products.",
        "natural, reassuring", "light", "#15803d",
        ("#f4f8f4", "#ffffff", "#eaf2ea", "#d4e2d4", "#0f2415", "#5f7a64"),
        ("#0a1410", "#112019", "#16301f", "#22452c", "#e6f2e9", "#8fb39a"),
    ),
    (
        "sunset", "Sunset",
        "Warm coral accent on cream. Energetic without shouting.",
        "warm, inviting", "light", "#ea580c",
        ("#fff8f5", "#ffffff", "#fdf0e9", "#f4dccc", "#2b1408", "#8a6550"),
        ("#170b08", "#241310", "#33201a", "#4a2f24", "#fdeee6", "#c19d8a"),
    ),
    (
        "slate", "Slate",
        "Neutral greys with a graphite accent. Deliberately gets out of the way.",
        "neutral, precise", "dark", "#64748b",
        ("#f8fafc", "#ffffff", "#f1f5f9", "#dbe3ec", "#0f172a", "#64748b"),
        ("#0f1115", "#171a21", "#1f242d", "#2d3542", "#e8ecf2", "#94a3b8"),
    ),
    (
        "lavender", "Lavender",
        "Soft violet tint for friendly, consumer-facing experiences.",
        "friendly, soft", "light", "#7c3aed",
        ("#faf8ff", "#ffffff", "#f3efff", "#e0d8f7", "#1c1230", "#6b6280"),
        ("#120c1f", "#1c1430", "#251b3f", "#352a52", "#efe9fb", "#a79bc4"),
    ),
    (
        "mono", "Mono",
        "Pure black and white, square corners, zero ornament.",
        "brutalist, utilitarian", "light", "#111111",
        ("#ffffff", "#ffffff", "#f4f4f4", "#111111", "#111111", "#5c5c5c"),
        ("#000000", "#000000", "#121212", "#ffffff", "#ffffff", "#9a9a9a"),
    ),
]

# Radii are uniform except where the theme's character demands otherwise.
_THEME_RADIUS = {"mono": ("0px", "0px"), "paper": ("12px", "8px")}
_DEFAULT_RADIUS = ("14px", "9px")

FONT_STACK = (
    'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
)
MONO_STACK = 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace'


def _theme_dict(row) -> Dict[str, Any]:
    (theme_id, name, description, mood, default_mode, accent, light, dark) = row
    radius, radius_sm = _THEME_RADIUS.get(theme_id, _DEFAULT_RADIUS)
    return {
        "id": theme_id,
        "name": name,
        "description": description,
        "mood": mood,
        "default_mode": default_mode,
        "accent": accent,
        "radius": radius,
        "radius_sm": radius_sm,
        "light": {
            "bg": light[0], "surface": light[1], "surface_2": light[2],
            "border": light[3], "text": light[4], "muted": light[5],
        },
        "dark": {
            "bg": dark[0], "surface": dark[1], "surface_2": dark[2],
            "border": dark[3], "text": dark[4], "muted": dark[5],
        },
    }


THEMES: Dict[str, Dict[str, Any]] = {row[0]: _theme_dict(row) for row in _THEME_ROWS}


def get_theme(theme_id: Optional[str]) -> Dict[str, Any]:
    """Resolve a theme id, falling back to the default rather than raising."""
    return THEMES.get(str(theme_id or "").strip().lower()) or THEMES["midnight"]


# --------------------------------------------------------------------------- #
# Device strategies
# --------------------------------------------------------------------------- #
DEVICE_STRATEGIES: Dict[str, Dict[str, Any]] = {
    "mobile-first": {
        "id": "mobile-first",
        "name": "Mobile first",
        "description": (
            "Base styles target phones; min-width media queries add complexity. "
            "The correct default for anything that will be opened on a phone."
        ),
        "guidance": (
            "Write base CSS for a 360px-wide viewport and only ADD complexity with "
            "min-width queries (480px, 720px, 1024px). Never use max-width queries. "
            "Touch targets are at least 44x44px, primary actions sit within thumb reach "
            "(bottom third), and the layout must never require horizontal scrolling."
        ),
    },
    "desktop-first": {
        "id": "desktop-first",
        "name": "Desktop first",
        "description": (
            "Base styles target a wide screen; max-width queries progressively "
            "simplify. Fine for admin tools that are never used on a phone."
        ),
        "guidance": (
            "Write base CSS for a 1280px viewport, then simplify with max-width "
            "queries (1024px, 720px). Declare this choice explicitly; do not mix "
            "directions mid-stylesheet."
        ),
    },
    "adaptive": {
        "id": "adaptive",
        "name": "Adaptive",
        "description": (
            "Fluid typography and spacing via clamp(), plus container queries so "
            "components reflow by their own width rather than the viewport."
        ),
        "guidance": (
            "Use clamp() for every size token so type scales continuously between "
            "360px and 1440px, and prefer @container queries for components that "
            "appear in more than one column context. Reserve media queries for "
            "page-level structure only."
        ),
    },
}

DEFAULT_DEVICE = "mobile-first"


def get_device(device_id: Optional[str]) -> Dict[str, Any]:
    return DEVICE_STRATEGIES.get(str(device_id or "").strip().lower()) or DEVICE_STRATEGIES[DEFAULT_DEVICE]


# --------------------------------------------------------------------------- #
# Blueprints
# --------------------------------------------------------------------------- #
# `kind` distinguishes a standalone installed app (app) from a content-led site
# (web). It changes real defaults: apps get an app bar and navigation, web pages
# get a hero, sections and a footer.
_BLUEPRINT_ROWS = [
    {
        "id": "mobile-app",
        "name": "Mobile app",
        "kind": "app",
        "description": "Phone-first app shell: fixed app bar, scrolling screen, bottom tab bar above the safe area.",
        "regions": ["app-bar", "screen", "tab-bar"],
        "target": "Task-focused tools that people use one-handed while walking.",
    },
    {
        "id": "dashboard",
        "name": "Dashboard",
        "kind": "app",
        "description": "Sidebar navigation, top bar with actions, responsive card grid for metrics and charts.",
        "regions": ["sidebar", "top-bar", "content-grid"],
        "target": "Analytics, admin panels and anything that leads with numbers.",
    },
    {
        "id": "landing",
        "name": "Landing page",
        "kind": "web",
        "description": "Marketing structure: hero with a single call to action, feature sections, closing CTA and footer.",
        "regions": ["hero", "features", "cta", "footer"],
        "target": "Product pages, documentation entry points and announcement sites.",
    },
    {
        "id": "crud-list",
        "name": "Records list",
        "kind": "app",
        "description": "Toolbar with search and primary action, a record list or table, and a slide-over editor.",
        "regions": ["toolbar", "list", "editor-panel"],
        "target": "Inventory, contacts, tickets, notes - anything with create/read/update/delete.",
    },
    {
        "id": "chat",
        "name": "Conversation",
        "kind": "app",
        "description": "Message thread that grows upward with a composer pinned to the bottom.",
        "regions": ["thread", "composer"],
        "target": "Assistant interfaces, support inboxes and comment threads.",
    },
    {
        "id": "form-wizard",
        "name": "Form wizard",
        "kind": "app",
        "description": "Stepped form with a progress indicator, one logical group per step, and a review screen.",
        "regions": ["progress", "step", "actions"],
        "target": "Onboarding, checkout, surveys and any multi-step data entry.",
    },
    {
        "id": "canvas-split",
        "name": "Editor split",
        "kind": "app",
        "description": "Three-pane workspace: tool rail on the left, main canvas, inspector on the right.",
        "regions": ["rail", "canvas", "inspector"],
        "target": "Editors, builders, timeline tools and anything with a document plus properties.",
    },
    {
        "id": "game-3d",
        "name": "3D game",
        "kind": "app",
        "description": (
            "Full-viewport WebGL canvas with a heads-up overlay (score, title), a "
            "start/pause layer and a control hint. Built for pointer lock and game loops."
        ),
        "regions": ["stage", "hud", "overlay", "controls"],
        "target": "Three.js scenes, first-person walkthroughs, arcade loops and 3D product viewers.",
    },
    {
        "id": "animation",
        "name": "Animation / motion",
        "kind": "motion",
        "description": (
            "Full-viewport motion canvas with a transport bar (play/pause, timeline) "
            "and a parameter panel. Built for timelines, keyframes and continuous motion."
        ),
        "regions": ["stage", "transport", "controls"],
        "target": "Animation studios, motion reels, kinetic typography, particle systems and generative art.",
    },
]

# App *kinds* group blueprints and presets into the categories a user actually
# thinks in ("I want a game", "I want an animation", "I want a web page").
# Ordering here is the order the wizard shows the kind chips.
APP_KINDS = [
    {
        "id": "app",
        "name": "App",
        "description": "Interactive tools, dashboards, lists and editors.",
    },
    {
        "id": "web",
        "name": "Web page",
        "description": "Content-led sites: landing pages, docs and announcements.",
    },
    {
        "id": "game",
        "name": "Game / 3D",
        "description": "Real-time WebGL scenes, arcade loops and first-person worlds.",
    },
    {
        "id": "motion",
        "name": "Animation",
        "description": "Timelines, motion reels, kinetic type and generative animation.",
    },
]

_KIND_BY_BLUEPRINT: Dict[str, str] = {
    "game-3d": "game",
    "animation": "motion",
}

def kind_for_blueprint(blueprint_id: Optional[str]) -> str:
    """
    The app kind a blueprint belongs to.

    Most blueprints are `app`; game-3d and animation are their own kinds, while a
    web-kind blueprint stays `web`. Kept as a lookup so the preset catalog and
    the wizard can group by kind without re-deriving it.
    """
    row = get_blueprint(blueprint_id)
    mapped = _KIND_BY_BLUEPRINT.get(row["id"])
    if mapped:
        return mapped
    return "web" if row.get("kind") == "web" else "app"

def list_kinds() -> List[Dict[str, Any]]:
    """Every app kind the wizard offers, in display order."""
    return [dict(row) for row in APP_KINDS]

DEFAULT_BLUEPRINT = "mobile-app"


def get_blueprint(blueprint_id: Optional[str]) -> Dict[str, Any]:
    wanted = str(blueprint_id or "").strip().lower()
    for row in _BLUEPRINT_ROWS:
        if row["id"] == wanted:
            return row
    for row in _BLUEPRINT_ROWS:
        if row["id"] == DEFAULT_BLUEPRINT:
            return row
    return _BLUEPRINT_ROWS[0]


# --------------------------------------------------------------------------- #
# CSS rendering
# --------------------------------------------------------------------------- #
def _mode_block(selector: str, tokens: Dict[str, str], theme: Dict[str, Any]) -> str:
    return (
        f"{selector} {{\n"
        f"  --bg: {tokens['bg']};\n"
        f"  --surface: {tokens['surface']};\n"
        f"  --surface-2: {tokens['surface_2']};\n"
        f"  --border: {tokens['border']};\n"
        f"  --text: {tokens['text']};\n"
        f"  --muted: {tokens['muted']};\n"
        f"  --accent: {theme['accent']};\n"
        f"  --accent-contrast: #ffffff;\n"
        f"  --radius: {theme['radius']};\n"
        f"  --radius-sm: {theme['radius_sm']};\n"
        f"}}\n"
    )


def render_theme_css(theme_id: Optional[str], device_id: Optional[str] = None) -> str:
    """
    Render `styles/theme.css`: mode-aware tokens plus the shared primitives.

    The primitives are the point. A model that inherits `.card`, `.btn` and
    `.input` with real hover/focus/disabled states cannot silently ship bare
    `<button>` elements, which is what "unstyled" usually means in practice.
    """
    theme = get_theme(theme_id)
    device = get_device(device_id)
    soft_mix = "color-mix(in srgb, var(--accent) 14%, transparent)"
    ring_mix = "color-mix(in srgb, var(--accent) 34%, transparent)"

    parts: List[str] = [
        "/* styles/theme.css - generated by Apps Studio from a design template. */\n",
        f"/* Theme: {theme['name']} ({theme['mood']}). Device strategy: {device['name']}. */\n",
        "/* Reuse these tokens everywhere. Do not introduce new hex colours. */\n\n",
        _mode_block(":root", theme["light"], theme),
        "\n",
        _mode_block('[data-theme="dark"]', theme["dark"], theme),
        "\n",
        "@media (prefers-color-scheme: dark) {\n",
        _mode_block("  :root:not([data-theme=\"light\"])", theme["dark"], theme),
        "}\n\n",
        "* , *::before, *::after { box-sizing: border-box; }\n",
        "html { -webkit-text-size-adjust: 100%; }\n",
        "body {\n"
        "  margin: 0;\n"
        "  background: var(--bg);\n"
        "  color: var(--text);\n"
        f"  font-family: {FONT_STACK};\n",
        "  font-size: clamp(14px, 0.35vw + 13px, 16px);\n"
        "  line-height: 1.55;\n"
        "  -webkit-font-smoothing: antialiased;\n"
        "}\n\n",
        "h1, h2, h3, h4 {\n"
        "  margin: 0 0 .5em;\n"
        "  font-weight: 650;\n"
        "  letter-spacing: -0.015em;\n"
        "  line-height: 1.22;\n"
        "}\n"
        "h1 { font-size: clamp(24px, 2.2vw + 16px, 34px); }\n"
        "h2 { font-size: clamp(19px, 1.4vw + 14px, 25px); }\n"
        "h3 { font-size: clamp(16px, 0.8vw + 13px, 19px); }\n"
        "h4 { font-size: 14px; }\n"
        "p { margin: 0 0 1em; }\n"
        "small, .muted { color: var(--muted); }\n",
        f"code, pre, kbd {{ font-family: {MONO_STACK}; font-size: .92em; }}\n",
        "pre { margin: 0; overflow: auto; }\n\n",
        f"/* Focus is always visible and always themed. */\n",
        ":focus-visible {\n"
        f"  outline: 2px solid var(--accent);\n"
        "  outline-offset: 2px;\n"
        "  border-radius: var(--radius-sm);\n"
        "}\n\n",
        "/* ---- Surfaces ---- */\n",
        ".card {\n"
        "  background: var(--surface);\n"
        "  border: 1px solid var(--border);\n"
        "  border-radius: var(--radius);\n"
        "  padding: 18px 20px;\n"
        "  box-shadow: 0 1px 2px rgb(0 0 0 / 0.04), 0 8px 24px -18px rgb(0 0 0 / 0.5);\n"
        "}\n"
        ".card--flat { box-shadow: none; }\n"
        ".card__title { margin: 0 0 4px; font-size: 14px; font-weight: 650; }\n"
        ".card__hint { margin: 0; color: var(--muted); font-size: 12.5px; }\n\n",
        "/* ---- Buttons: every state is designed, none inherited from the UA ---- */\n",
        ".btn {\n"
        "  display: inline-flex;\n"
        "  align-items: center;\n"
        "  justify-content: center;\n"
        "  gap: 7px;\n"
        "  min-height: 40px;\n"
        "  padding: 0 16px;\n"
        "  border-radius: var(--radius-sm);\n"
        "  border: 1px solid var(--border);\n"
        "  background: var(--surface);\n"
        "  color: var(--text);\n"
        "  font: inherit;\n"
        "  font-size: 13.5px;\n"
        "  font-weight: 600;\n"
        "  cursor: pointer;\n"
        "  transition: background-color .16s ease, border-color .16s ease,\n"
        "              transform .12s ease, box-shadow .16s ease;\n"
        "}\n"
        ".btn:hover { background: var(--surface-2); }\n"
        ".btn:active { transform: translateY(1px); }\n"
        ".btn:disabled { opacity: .5; cursor: not-allowed; transform: none; }\n"
        ".btn--primary {\n"
        "  background: var(--accent);\n"
        "  border-color: var(--accent);\n"
        "  color: var(--accent-contrast);\n"
        f"  box-shadow: 0 1px 2px {ring_mix};\n"
        "}\n"
        ".btn--primary:hover {\n"
        "  background: color-mix(in srgb, var(--accent) 88%, #000);\n"
        "  border-color: color-mix(in srgb, var(--accent) 88%, #000);\n"
        "}\n"
        ".btn--ghost { background: transparent; border-color: transparent; }\n"
        ".btn--ghost:hover { background: var(--surface-2); border-color: var(--border); }\n"
        ".btn--danger {\n"
        "  background: #dc2626;\n"
        "  border-color: #dc2626;\n"
        "  color: #fff;\n"
        "}\n"
        ".btn--danger:hover { background: #b91c1c; border-color: #b91c1c; }\n"
        ".btn--sm { min-height: 32px; padding: 0 11px; font-size: 12.5px; }\n"
        ".btn--icon { min-height: 36px; width: 36px; padding: 0; }\n\n",
        "/* ---- Inputs ---- */\n",
        ".input, .select, .textarea {\n"
        "  width: 100%;\n"
        "  min-height: 40px;\n"
        "  padding: 9px 12px;\n"
        "  border-radius: var(--radius-sm);\n"
        "  border: 1px solid var(--border);\n"
        "  background: var(--surface);\n"
        "  color: var(--text);\n"
        "  font: inherit;\n"
        "  font-size: 13.5px;\n"
        "  transition: border-color .16s ease, box-shadow .16s ease;\n"
        "}\n"
        ".textarea { min-height: 96px; resize: vertical; }\n"
        ".input:hover, .select:hover, .textarea:hover { border-color: var(--muted); }\n"
        ".input:focus, .select:focus, .textarea:focus {\n"
        "  outline: none;\n"
        "  border-color: var(--accent);\n"
        f"  box-shadow: 0 0 0 3px {soft_mix};\n"
        "}\n"
        ".input::placeholder, .textarea::placeholder { color: var(--muted); opacity: 1; }\n"
        ".field { display: flex; flex-direction: column; gap: 6px; }\n"
        ".field__label { font-size: 12.5px; font-weight: 600; }\n"
        ".field__hint { font-size: 12px; color: var(--muted); }\n"
        ".field__error { font-size: 12px; color: #dc2626; }\n"
        ".input[aria-invalid=\"true\"] { border-color: #dc2626; }\n\n",
        "/* ---- Layout primitives ---- */\n",
        ".stack { display: flex; flex-direction: column; gap: 14px; }\n"
        ".row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }\n"
        ".row--between { justify-content: space-between; }\n"
        ".grid { display: grid; gap: 14px; }\n"
        ".grid--auto { grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr)); }\n"
        ".spacer { flex: 1 1 auto; }\n\n",
        "/* ---- States: empty, loading and error are designed, never blank ---- */\n",
        ".empty {\n"
        "  display: flex;\n"
        "  flex-direction: column;\n"
        "  align-items: center;\n"
        "  gap: 8px;\n"
        "  padding: 40px 20px;\n"
        "  text-align: center;\n"
        "  color: var(--muted);\n"
        "}\n"
        ".empty__title { font-weight: 650; color: var(--text); font-size: 14px; }\n"
        ".empty__hint { font-size: 13px; max-width: 42ch; margin: 0; }\n"
        ".skeleton {\n"
        "  border-radius: var(--radius-sm);\n"
        "  background: linear-gradient(90deg, var(--surface-2) 25%, var(--border) 50%, var(--surface-2) 75%);\n"
        "  background-size: 200% 100%;\n"
        "  animation: skeleton-sweep 1.25s ease-in-out infinite;\n"
        "}\n"
        "@keyframes skeleton-sweep {\n"
        "  from { background-position: 200% 0; }\n"
        "  to { background-position: -200% 0; }\n"
        "}\n\n",
        "/* ---- Badges ---- */\n",
        ".badge {\n"
        "  display: inline-flex;\n"
        "  align-items: center;\n"
        "  gap: 5px;\n"
        "  padding: 2px 9px;\n"
        "  border-radius: 999px;\n"
        f"  background: {soft_mix};\n"
        "  color: var(--accent);\n"
        "  font-size: 11.5px;\n"
        "  font-weight: 700;\n"
        "  letter-spacing: .01em;\n"
        "}\n\n",
        "/* ---- Tables ---- */\n",
        ".table { width: 100%; border-collapse: collapse; font-size: 13px; }\n"
        ".table th, .table td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }\n"
        ".table th {\n"
        "  position: sticky;\n"
        "  top: 0;\n"
        "  background: var(--surface-2);\n"
        "  font-size: 11.5px;\n"
        "  font-weight: 700;\n"
        "  text-transform: uppercase;\n"
        "  letter-spacing: .05em;\n"
        "  color: var(--muted);\n"
        "  z-index: 1;\n"
        "}\n"
        ".table tbody tr:hover { background: var(--surface-2); }\n"
        ".table td.num, .table th.num { text-align: right; font-variant-numeric: tabular-nums; }\n\n",
        "/* ---- Toast ---- */\n",
        ".toast-host {\n"
        "  position: fixed;\n"
        "  inset-inline: 0;\n"
        "  bottom: calc(16px + env(safe-area-inset-bottom, 0px));\n"
        "  display: flex;\n"
        "  flex-direction: column;\n"
        "  align-items: center;\n"
        "  gap: 8px;\n"
        "  pointer-events: none;\n"
        "  z-index: 2000;\n"
        "}\n"
        ".toast {\n"
        "  pointer-events: auto;\n"
        "  max-width: min(420px, calc(100vw - 32px));\n"
        "  padding: 10px 14px;\n"
        "  border-radius: var(--radius-sm);\n"
        "  border: 1px solid var(--border);\n"
        "  background: var(--surface);\n"
        "  color: var(--text);\n"
        "  font-size: 13px;\n"
        "  box-shadow: 0 12px 32px -14px rgb(0 0 0 / .5);\n"
        "  animation: toast-in .18s ease-out;\n"
        "}\n"
        ".toast--error { border-color: #dc2626; color: #dc2626; }\n"
        "@keyframes toast-in {\n"
        "  from { opacity: 0; transform: translateY(8px); }\n"
        "  to { opacity: 1; transform: translateY(0); }\n"
        "}\n\n",
        "/* ---- Modal (never use alert/confirm/prompt) ---- */\n",
        ".modal-backdrop {\n"
        "  position: fixed;\n"
        "  inset: 0;\n"
        "  display: flex;\n"
        "  align-items: center;\n"
        "  justify-content: center;\n"
        "  padding: 16px;\n"
        "  background: rgb(2 6 23 / .62);\n"
        "  backdrop-filter: blur(4px);\n"
        "  z-index: 2100;\n"
        "  animation: backdrop-in .15s ease-out;\n"
        "}\n"
        ".modal {\n"
        "  width: 100%;\n"
        "  max-width: min(440px, 100%);\n"
        "  background: var(--surface);\n"
        "  border: 1px solid var(--border);\n"
        "  border-radius: var(--radius);\n"
        "  padding: 22px 24px;\n"
        "  box-shadow: 0 24px 60px -18px rgb(0 0 0 / .65);\n"
        "  animation: modal-in .16s ease-out;\n"
        "}\n"
        ".modal__title { margin: 0 0 8px; font-size: 16px; font-weight: 650; }\n"
        ".modal__body { margin: 0 0 20px; color: var(--muted); font-size: 13.5px; line-height: 1.55; }\n"
        ".modal__actions { display: flex; justify-content: flex-end; gap: 9px; }\n"
        "@keyframes backdrop-in { from { opacity: 0; } to { opacity: 1; } }\n"
        "@keyframes modal-in {\n"
        "  from { opacity: 0; transform: translateY(6px) scale(.98); }\n"
        "  to { opacity: 1; transform: translateY(0) scale(1); }\n"
        "}\n\n",
        "@media (prefers-reduced-motion: reduce) {\n"
        "  *, *::before, *::after {\n"
        "    animation-duration: .001ms !important;\n"
        "    animation-iteration-count: 1 !important;\n"
        "    transition-duration: .001ms !important;\n"
        "  }\n"
        "}\n",
    ]
    return "".join(parts)


def render_layout_css(blueprint_id: Optional[str], device_id: Optional[str]) -> str:
    """Render `styles/layout.css`: the blueprint shell and its responsive rules."""
    blueprint = get_blueprint(blueprint_id)
    device = get_device(device_id)
    bid = blueprint["id"]

    header = (
        "/* styles/layout.css - generated by Apps Studio. */\n"
        f"/* Blueprint: {blueprint['name']}. Responsive strategy: {device['name']}. */\n"
        f"/* Strategy: {device['guidance']} */\n\n"
        "/* ---- Responsive rules for the chosen strategy ---- */\n"
    )

    if device["id"] == "mobile-first":
        responsive = (
            "/* Base = phone. Only add layout above these widths. */\n"
            "@media (min-width: 720px) { :root { --gutter: 22px; } }\n"
            "@media (min-width: 1080px) { :root { --gutter: 28px; } }\n"
            ":root { --gutter: 16px; }\n\n"
        )
    elif device["id"] == "desktop-first":
        responsive = (
            "/* Base = desktop. Simplify below these widths. */\n"
            ":root { --gutter: 28px; }\n"
            "@media (max-width: 1024px) { :root { --gutter: 20px; } }\n"
            "@media (max-width: 720px) { :root { --gutter: 14px; } }\n\n"
        )
    else:
        responsive = (
            "/* Fluid: every gutter scales, no hard jumps. */\n"
            ":root { --gutter: clamp(14px, 2vw, 30px); }\n"
            "@container (min-width: 520px) { .auto-split { flex-direction: row; } }\n\n"
        )

    shells: Dict[str, str] = {
        "mobile-app": (
            ".app-shell {\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  min-height: 100dvh;\n"
            "}\n"
            ".app-bar {\n"
            "  position: sticky;\n"
            "  top: 0;\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 10px;\n"
            "  padding: 12px var(--gutter);\n"
            "  padding-top: calc(12px + env(safe-area-inset-top, 0px));\n"
            "  background: color-mix(in srgb, var(--surface) 88%, transparent);\n"
            "  border-bottom: 1px solid var(--border);\n"
            "  backdrop-filter: blur(10px);\n"
            "  z-index: 20;\n"
            "}\n"
            ".app-bar__title { font-size: 15px; font-weight: 700; margin: 0; }\n"
            ".screen {\n"
            "  flex: 1 1 auto;\n"
            "  padding: var(--gutter);\n"
            "  padding-bottom: calc(var(--gutter) + 72px);\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  gap: 14px;\n"
            "}\n"
            ".tab-bar {\n"
            "  position: fixed;\n"
            "  inset-inline: 0;\n"
            "  bottom: 0;\n"
            "  display: flex;\n"
            "  border-top: 1px solid var(--border);\n"
            "  background: color-mix(in srgb, var(--surface) 92%, transparent);\n"
            "  backdrop-filter: blur(10px);\n"
            "  padding-bottom: env(safe-area-inset-bottom, 0px);\n"
            "  z-index: 30;\n"
            "}\n"
            ".tab-bar__item {\n"
            "  flex: 1 1 0;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  align-items: center;\n"
            "  gap: 3px;\n"
            "  min-height: 52px;\n"
            "  padding: 8px 4px;\n"
            "  border: 0;\n"
            "  background: none;\n"
            "  color: var(--muted);\n"
            "  font: inherit;\n"
            "  font-size: 11px;\n"
            "  font-weight: 600;\n"
            "  cursor: pointer;\n"
            "  transition: color .16s ease;\n"
            "}\n"
            ".tab-bar__item[aria-current=\"page\"] { color: var(--accent); }\n"
            ".tab-bar__item:hover { color: var(--text); }\n"
            "@media (min-width: 720px) {\n"
            "  .app-shell { max-width: 720px; margin: 0 auto; border-inline: 1px solid var(--border); }\n"
            "}\n"
        ),
        "dashboard": (
            ".dash {\n"
            "  display: grid;\n"
            "  grid-template-columns: 232px 1fr;\n"
            "  min-height: 100dvh;\n"
            "}\n"
            ".sidebar {\n"
            "  border-right: 1px solid var(--border);\n"
            "  background: var(--surface);\n"
            "  padding: 18px 14px;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  gap: 6px;\n"
            "}\n"
            ".sidebar__brand { font-weight: 750; font-size: 15px; padding: 0 8px 12px; }\n"
            ".sidebar__link {\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 9px;\n"
            "  padding: 9px 10px;\n"
            "  border-radius: var(--radius-sm);\n"
            "  color: var(--muted);\n"
            "  text-decoration: none;\n"
            "  font-size: 13.5px;\n"
            "  font-weight: 600;\n"
            "  transition: background-color .16s ease, color .16s ease;\n"
            "}\n"
            ".sidebar__link:hover { background: var(--surface-2); color: var(--text); }\n"
            ".sidebar__link[aria-current=\"page\"] { background: var(--surface-2); color: var(--text); }\n"
            ".dash__main { display: flex; flex-direction: column; min-width: 0; }\n"
            ".top-bar {\n"
            "  position: sticky;\n"
            "  top: 0;\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 12px;\n"
            "  padding: 14px var(--gutter);\n"
            "  border-bottom: 1px solid var(--border);\n"
            "  background: color-mix(in srgb, var(--bg) 88%, transparent);\n"
            "  backdrop-filter: blur(10px);\n"
            "  z-index: 10;\n"
            "}\n"
            ".content-grid {\n"
            "  padding: var(--gutter);\n"
            "  display: grid;\n"
            "  gap: 14px;\n"
            "  grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));\n"
            "}\n"
            ".metric__value { font-size: clamp(22px, 1.6vw + 16px, 30px); font-weight: 700; font-variant-numeric: tabular-nums; }\n"
            ".metric__label { font-size: 12px; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: .05em; }\n"
            "@media (max-width: 860px) {\n"
            "  .dash { grid-template-columns: 1fr; }\n"
            "  .sidebar { flex-direction: row; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--border); }\n"
            "  .sidebar__brand { display: none; }\n"
            "}\n"
        ),
        "landing": (
            ".hero {\n"
            "  padding: clamp(48px, 9vw, 110px) var(--gutter) clamp(36px, 6vw, 72px);\n"
            "  text-align: center;\n"
            "  background: radial-gradient(1100px 460px at 50% -12%, color-mix(in srgb, var(--accent) 16%, transparent), transparent 70%);\n"
            "}\n"
            ".hero__eyebrow { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .09em; color: var(--accent); }\n"
            ".hero__title { max-width: 20ch; margin: 14px auto 16px; }\n"
            ".hero__lede { max-width: 58ch; margin: 0 auto 28px; color: var(--muted); font-size: clamp(14px, .5vw + 13px, 17px); }\n"
            ".hero__actions { display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; }\n"
            ".section { padding: clamp(36px, 6vw, 68px) var(--gutter); }\n"
            ".section--alt { background: var(--surface); border-block: 1px solid var(--border); }\n"
            ".section__head { max-width: 60ch; margin: 0 auto clamp(24px, 3vw, 40px); text-align: center; }\n"
            ".feature-grid { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); max-width: 1100px; margin: 0 auto; }\n"
            ".feature__icon { width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center; background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent); margin-bottom: 10px; }\n"
            ".cta { padding: clamp(36px, 6vw, 64px) var(--gutter); text-align: center; }\n"
            ".cta__inner { max-width: 720px; margin: 0 auto; padding: clamp(24px, 4vw, 40px); border-radius: var(--radius); border: 1px solid var(--border); background: var(--surface); }\n"
            ".site-footer { padding: 26px var(--gutter); border-top: 1px solid var(--border); color: var(--muted); font-size: 12.5px; display: flex; gap: 12px; flex-wrap: wrap; justify-content: space-between; }\n"
        ),
        "crud-list": (
            ".crud { display: flex; flex-direction: column; min-height: 100dvh; }\n"
            ".toolbar {\n"
            "  position: sticky;\n"
            "  top: 0;\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 10px;\n"
            "  padding: 12px var(--gutter);\n"
            "  border-bottom: 1px solid var(--border);\n"
            "  background: color-mix(in srgb, var(--surface) 90%, transparent);\n"
            "  backdrop-filter: blur(10px);\n"
            "  z-index: 20;\n"
            "  flex-wrap: wrap;\n"
            "}\n"
            ".toolbar__search { flex: 1 1 220px; min-width: 0; }\n"
            ".list-region { flex: 1 1 auto; overflow: auto; }\n"
            ".record {\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 12px;\n"
            "  width: 100%;\n"
            "  padding: 13px var(--gutter);\n"
            "  border: 0;\n"
            "  border-bottom: 1px solid var(--border);\n"
            "  background: none;\n"
            "  color: inherit;\n"
            "  font: inherit;\n"
            "  text-align: left;\n"
            "  cursor: pointer;\n"
            "  transition: background-color .14s ease;\n"
            "}\n"
            ".record:hover { background: var(--surface-2); }\n"
            ".record__main { min-width: 0; flex: 1 1 auto; }\n"
            ".record__title { font-weight: 620; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n"
            ".record__meta { color: var(--muted); font-size: 12px; }\n"
            ".editor-panel {\n"
            "  position: fixed;\n"
            "  inset-block: 0;\n"
            "  inset-inline-end: 0;\n"
            "  width: min(440px, 100%);\n"
            "  background: var(--surface);\n"
            "  border-left: 1px solid var(--border);\n"
            "  box-shadow: -24px 0 60px -30px rgb(0 0 0 / .5);\n"
            "  z-index: 40;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  transform: translateX(105%);\n"
            "  transition: transform .2s ease;\n"
            "}\n"
            ".editor-panel[data-open=\"true\"] { transform: translateX(0); }\n"
            ".editor-panel__head { display: flex; align-items: center; gap: 8px; padding: 14px 16px; border-bottom: 1px solid var(--border); }\n"
            ".editor-panel__body { flex: 1 1 auto; overflow: auto; padding: 16px; display: flex; flex-direction: column; gap: 14px; }\n"
            ".editor-panel__foot { padding: 12px 16px; border-top: 1px solid var(--border); display: flex; gap: 9px; justify-content: flex-end; }\n"
        ),
        "chat": (
            ".chat { display: flex; flex-direction: column; height: 100dvh; }\n"
            ".thread {\n"
            "  flex: 1 1 auto;\n"
            "  overflow-y: auto;\n"
            "  padding: var(--gutter);\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  gap: 10px;\n"
            "  scroll-behavior: smooth;\n"
            "}\n"
            ".msg { display: flex; }\n"
            ".msg--user { justify-content: flex-end; }\n"
            ".msg__bubble {\n"
            "  max-width: min(78ch, 88%);\n"
            "  padding: 10px 14px;\n"
            "  border-radius: var(--radius);\n"
            "  background: var(--surface);\n"
            "  border: 1px solid var(--border);\n"
            "  font-size: 13.5px;\n"
            "  line-height: 1.6;\n"
            "  overflow-wrap: anywhere;\n"
            "}\n"
            ".msg--user .msg__bubble { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }\n"
            ".msg__time { display: block; margin-top: 4px; font-size: 11px; opacity: .65; }\n"
            ".composer {\n"
            "  position: sticky;\n"
            "  bottom: 0;\n"
            "  display: flex;\n"
            "  align-items: flex-end;\n"
            "  gap: 9px;\n"
            "  padding: 12px var(--gutter);\n"
            "  padding-bottom: calc(12px + env(safe-area-inset-bottom, 0px));\n"
            "  border-top: 1px solid var(--border);\n"
            "  background: color-mix(in srgb, var(--surface) 92%, transparent);\n"
            "  backdrop-filter: blur(10px);\n"
            "}\n"
            ".composer .textarea { min-height: 42px; max-height: 34dvh; }\n"
        ),
        "form-wizard": (
            ".wizard { max-width: 640px; margin: 0 auto; padding: var(--gutter); display: flex; flex-direction: column; gap: 20px; min-height: 100dvh; }\n"
            ".progress { display: flex; gap: 6px; }\n"
            ".progress__step { height: 4px; flex: 1 1 0; border-radius: 999px; background: var(--border); transition: background-color .2s ease; }\n"
            ".progress__step[data-state=\"done\"], .progress__step[data-state=\"current\"] { background: var(--accent); }\n"
            ".wizard__step { display: flex; flex-direction: column; gap: 14px; flex: 1 1 auto; }\n"
            ".wizard__step[hidden] { display: none; }\n"
            ".wizard__lede { color: var(--muted); font-size: 13px; margin: 0; }\n"
            ".wizard__actions { display: flex; gap: 9px; justify-content: space-between; padding-top: 8px; }\n"
            ".review { display: flex; flex-direction: column; gap: 8px; }\n"
            ".review__row { display: flex; justify-content: space-between; gap: 16px; padding: 9px 0; border-bottom: 1px solid var(--border); font-size: 13px; }\n"
            ".review__key { color: var(--muted); }\n"
        ),
        "canvas-split": (
            ".split { display: grid; grid-template-columns: 60px 1fr minmax(240px, 300px); height: 100dvh; }\n"
            ".rail { border-right: 1px solid var(--border); background: var(--surface); display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 10px 0; }\n"
            ".rail__btn { width: 40px; height: 40px; border-radius: var(--radius-sm); border: 0; background: none; color: var(--muted); display: grid; place-items: center; cursor: pointer; transition: background-color .15s ease, color .15s ease; }\n"
            ".rail__btn:hover { background: var(--surface-2); color: var(--text); }\n"
            ".rail__btn[aria-pressed=\"true\"] { background: var(--surface-2); color: var(--accent); }\n"
            ".canvas { overflow: auto; padding: var(--gutter); background: var(--bg); }\n"
            ".inspector { border-left: 1px solid var(--border); background: var(--surface); overflow: auto; padding: 16px; display: flex; flex-direction: column; gap: 14px; }\n"
            ".inspector__group { display: flex; flex-direction: column; gap: 8px; }\n"
            ".inspector__legend { font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }\n"
            "@media (max-width: 900px) {\n"
            "  .split { grid-template-columns: 1fr; grid-template-rows: auto 1fr; }\n"
            "  .rail { flex-direction: row; border-right: 0; border-bottom: 1px solid var(--border); overflow-x: auto; }\n"
            "  .inspector { display: none; }\n"
            "}\n"
        ),
        "game-3d": (
            "/* Full-viewport WebGL stage. The canvas owns the window; the HUD and\n"
            "   overlays float above it and must never steal pointer events unless\n"
            "   they are genuinely interactive. */\n"
            ".stage {\n"
            "  position: fixed;\n"
            "  inset: 0;\n"
            "  overflow: hidden;\n"
            "  background: #05070d;\n"
            "  touch-action: none;\n"
            "}\n"
            ".stage > canvas {\n"
            "  display: block;\n"
            "  width: 100%;\n"
            "  height: 100%;\n"
            "}\n"
            ".hud {\n"
            "  position: fixed;\n"
            "  inset: 0;\n"
            "  pointer-events: none;\n"
            "  padding: max(14px, env(safe-area-inset-top, 0px)) 18px 18px;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  justify-content: space-between;\n"
            "  z-index: 10;\n"
            "}\n"
            ".hud__row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }\n"
            ".hud__stat {\n"
            "  padding: 6px 12px;\n"
            "  border-radius: var(--radius-sm);\n"
            "  background: color-mix(in srgb, var(--surface) 72%, transparent);\n"
            "  border: 1px solid var(--border);\n"
            "  backdrop-filter: blur(10px);\n"
            "  font-size: 12px;\n"
            "  font-weight: 700;\n"
            "  font-variant-numeric: tabular-nums;\n"
            "  color: var(--text);\n"
            "}\n"
            ".hud__stat b { color: var(--accent); font-size: 15px; }\n"
            ".hud__hint {\n"
            "  align-self: center;\n"
            "  font-size: 11.5px;\n"
            "  color: var(--muted);\n"
            "  text-align: center;\n"
            "}\n"
            "/* Start / pause layer. Interactive, so it re-enables pointer events. */\n"
            ".overlay {\n"
            "  position: fixed;\n"
            "  inset: 0;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  align-items: center;\n"
            "  justify-content: center;\n"
            "  gap: 14px;\n"
            "  text-align: center;\n"
            "  background: rgb(3 6 14 / 0.72);\n"
            "  backdrop-filter: blur(6px);\n"
            "  z-index: 20;\n"
            "  pointer-events: auto;\n"
            "}\n"
            ".overlay[hidden] { display: none; }\n"
            ".overlay__title { margin: 0; font-size: clamp(24px, 4vw, 40px); }\n"
            ".overlay__lede { margin: 0; max-width: 46ch; color: var(--muted); font-size: 13.5px; }\n"
            ".controls {\n"
            "  display: flex;\n"
            "  flex-wrap: wrap;\n"
            "  gap: 8px;\n"
            "  justify-content: center;\n"
            "  color: var(--muted);\n"
            "  font-size: 12px;\n"
            "}\n"
            ".controls kbd {\n"
            "  padding: 2px 7px;\n"
            "  border-radius: 5px;\n"
            "  border: 1px solid var(--border);\n"
            "  background: var(--surface);\n"
            "  color: var(--text);\n"
            "  font-size: 11px;\n"
            "}\n"
            "/* The loading state is designed: a blank black screen reads as a crash. */\n"
            ".stage__loading {\n"
            "  position: fixed;\n"
            "  inset: 0;\n"
            "  display: grid;\n"
            "  place-items: center;\n"
            "  color: var(--muted);\n"
            "  font-size: 13px;\n"
            "  z-index: 30;\n"
            "}\n"
            "@media (prefers-reduced-motion: reduce) {\n"
            "  .overlay { backdrop-filter: none; }\n"
            "}\n"
        ),
        "animation": (
            "/* Full-viewport motion stage with a transport bar and a controls panel. */\n"
            ".motion {\n"
            "  position: fixed;\n"
            "  inset: 0;\n"
            "  display: flex;\n"
            "  flex-direction: column;\n"
            "  background: var(--bg);\n"
            "}\n"
            ".motion__stage {\n"
            "  flex: 1 1 auto;\n"
            "  min-height: 0;\n"
            "  position: relative;\n"
            "  overflow: hidden;\n"
            "  display: grid;\n"
            "  place-items: center;\n"
            "  background: radial-gradient(120% 90% at 50% 10%, color-mix(in srgb, var(--accent) 16%, var(--bg)), var(--bg) 70%);\n"
            "}\n"
            ".motion__stage > canvas { display: block; width: 100%; height: 100%; }\n"
            ".transport {\n"
            "  display: flex;\n"
            "  align-items: center;\n"
            "  gap: 10px;\n"
            "  padding: 10px var(--gutter);\n"
            "  border-top: 1px solid var(--border);\n"
            "  background: color-mix(in srgb, var(--surface) 92%, transparent);\n"
            "  backdrop-filter: blur(10px);\n"
            "}\n"
            ".transport__time { font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--muted); }\n"
            ".transport__scrub { flex: 1 1 auto; accent-color: var(--accent); }\n"
            ".controls {\n"
            "  display: flex;\n"
            "  flex-wrap: wrap;\n"
            "  gap: 12px;\n"
            "  padding: 10px var(--gutter);\n"
            "  border-top: 1px solid var(--border);\n"
            "  background: var(--surface);\n"
            "}\n"
            ".controls .field { flex: 1 1 140px; }\n"
            ".stage__loading {\n"
            "  position: absolute;\n"
            "  inset: 0;\n"
            "  display: grid;\n"
            "  place-items: center;\n"
            "  color: var(--muted);\n"
            "  font-size: 13px;\n"
            "}\n"
            "@media (max-width: 720px) {\n"
            "  .controls { flex-direction: column; }\n"
            "}\n"
            "@media (prefers-reduced-motion: reduce) {\n"
            "  /* A motion app must still be usable: let the user start it manually. */\n"
            "  .transport__scrub { outline: 2px solid var(--accent); }\n"
            "}\n"
        ),
    }

    return header + responsive + shells.get(bid, "") + "\n"


# --------------------------------------------------------------------------- #
# HTML rendering
# --------------------------------------------------------------------------- #
_SHELL_BODIES: Dict[str, str] = {
    "mobile-app": (
        '<div class="app-shell">\n'
        '  <header class="app-bar">\n'
        '    <h1 class="app-bar__title">{app_name}</h1>\n'
        '    <span class="spacer"></span>\n'
        '    <button class="btn btn--icon btn--ghost" id="theme-toggle" aria-label="Toggle dark mode">A</button>\n'
        '  </header>\n'
        '\n'
        '  <main class="screen" id="screen">\n'
        '    <section class="card">\n'
        '      <h3 class="card__title">Start here</h3>\n'
        '      <p class="card__hint">Replace this card with the first real task of the app.</p>\n'
        '    </section>\n'
        '  </main>\n'
        '\n'
        '  <nav class="tab-bar" aria-label="Primary">\n'
        '    <button class="tab-bar__item" aria-current="page">Home</button>\n'
        '    <button class="tab-bar__item">Search</button>\n'
        '    <button class="tab-bar__item">Settings</button>\n'
        '  </nav>\n'
        '</div>\n'
    ),
    "dashboard": (
        '<div class="dash">\n'
        '  <aside class="sidebar">\n'
        '    <div class="sidebar__brand">{app_name}</div>\n'
        '    <a class="sidebar__link" href="#" aria-current="page">Overview</a>\n'
        '    <a class="sidebar__link" href="#">Reports</a>\n'
        '    <a class="sidebar__link" href="#">Settings</a>\n'
        '  </aside>\n'
        '  <div class="dash__main">\n'
        '    <header class="top-bar">\n'
        '      <h1 style="font-size:15px;margin:0;">Overview</h1>\n'
        '      <span class="spacer"></span>\n'
        '      <button class="btn btn--sm" id="theme-toggle">Theme</button>\n'
        '      <button class="btn btn--sm btn--primary">New</button>\n'
        '    </header>\n'
        '    <main class="content-grid" id="content">\n'
        '      <article class="card">\n'
        '        <div class="metric__label">Total</div>\n'
        '        <div class="metric__value">0</div>\n'
        '      </article>\n'
        '      <article class="card">\n'
        '        <div class="metric__label">Active</div>\n'
        '        <div class="metric__value">0</div>\n'
        '      </article>\n'
        '      <article class="card">\n'
        '        <div class="metric__label">Trend</div>\n'
        '        <div class="metric__value">-</div>\n'
        '      </article>\n'
        '    </main>\n'
        '  </div>\n'
        '</div>\n'
    ),
    "landing": (
        '<header class="hero">\n'
        '  <div class="hero__eyebrow">{app_name}</div>\n'
        '  <h1 class="hero__title">A clear promise, stated in one line</h1>\n'
        '  <p class="hero__lede">Explain the outcome the visitor gets, not the features you built. One sentence, no jargon.</p>\n'
        '  <div class="hero__actions">\n'
        '    <button class="btn btn--primary">Get started</button>\n'
        '    <button class="btn">Learn more</button>\n'
        '  </div>\n'
        '</header>\n'
        '\n'
        '<section class="section section--alt" id="features">\n'
        '  <div class="section__head"><h2>Three reasons it is worth it</h2></div>\n'
        '  <div class="feature-grid">\n'
        '    <article class="card"><div class="feature__icon">1</div><h3 class="card__title">First benefit</h3><p class="card__hint">One sentence of evidence.</p></article>\n'
        '    <article class="card"><div class="feature__icon">2</div><h3 class="card__title">Second benefit</h3><p class="card__hint">One sentence of evidence.</p></article>\n'
        '    <article class="card"><div class="feature__icon">3</div><h3 class="card__title">Third benefit</h3><p class="card__hint">One sentence of evidence.</p></article>\n'
        '  </div>\n'
        '</section>\n'
        '\n'
        '<section class="cta">\n'
        '  <div class="cta__inner">\n'
        '    <h2>Ready when you are</h2>\n'
        '    <button class="btn btn--primary">Get started</button>\n'
        '  </div>\n'
        '</section>\n'
        '\n'
        '<footer class="site-footer"><span>{app_name}</span><span>Built with Apps Studio</span></footer>\n'
    ),
    "crud-list": (
        '<div class="crud">\n'
        '  <header class="toolbar">\n'
        '    <input class="input toolbar__search" id="search" type="search" placeholder="Search records" aria-label="Search records">\n'
        '    <button class="btn btn--primary" id="create-record">New record</button>\n'
        '  </header>\n'
        '  <main class="list-region" id="list">\n'
        '    <div class="empty">\n'
        '      <div class="empty__title">No records yet</div>\n'
        '      <p class="empty__hint">Create the first record to see it listed here.</p>\n'
        '      <button class="btn btn--primary btn--sm" id="empty-create">New record</button>\n'
        '    </div>\n'
        '  </main>\n'
        '  <aside class="editor-panel" id="editor" data-open="false" aria-label="Record editor">\n'
        '    <header class="editor-panel__head">\n'
        '      <strong id="editor-title">Record</strong>\n'
        '      <span class="spacer"></span>\n'
        '      <button class="btn btn--icon btn--ghost" id="editor-close" aria-label="Close editor">x</button>\n'
        '    </header>\n'
        '    <div class="editor-panel__body">\n'
        '      <div class="field"><label class="field__label" for="record-title">Title</label><input class="input" id="record-title"></div>\n'
        '    </div>\n'
        '    <footer class="editor-panel__foot">\n'
        '      <button class="btn" id="editor-cancel">Cancel</button>\n'
        '      <button class="btn btn--primary" id="editor-save">Save</button>\n'
        '    </footer>\n'
        '  </aside>\n'
        '</div>\n'
    ),
    "chat": (
        '<div class="chat">\n'
        '  <main class="thread" id="thread" aria-live="polite">\n'
        '    <div class="empty">\n'
        '      <div class="empty__title">No messages yet</div>\n'
        '      <p class="empty__hint">Start the conversation below.</p>\n'
        '    </div>\n'
        '  </main>\n'
        '  <form class="composer" id="composer">\n'
        '    <textarea class="textarea" id="composer-input" rows="1" placeholder="Write a message" aria-label="Message"></textarea>\n'
        '    <button class="btn btn--primary" type="submit">Send</button>\n'
        '  </form>\n'
        '</div>\n'
    ),
    "form-wizard": (
        '<form class="wizard" id="wizard" novalidate>\n'
        '  <div class="progress" id="progress" aria-hidden="true">\n'
        '    <div class="progress__step" data-state="current"></div>\n'
        '    <div class="progress__step"></div>\n'
        '    <div class="progress__step"></div>\n'
        '  </div>\n'
        '\n'
        '  <section class="wizard__step" data-step="0">\n'
        '    <h2>Step one</h2>\n'
        '    <p class="wizard__lede">Ask only what this step needs.</p>\n'
        '    <div class="field">\n'
        '      <label class="field__label" for="wiz-name">Name</label>\n'
        '      <input class="input" id="wiz-name" name="name" required>\n'
        '      <span class="field__error" data-error-for="name" hidden>Please enter a name.</span>\n'
        '    </div>\n'
        '  </section>\n'
        '\n'
        '  <section class="wizard__step" data-step="1" hidden>\n'
        '    <h2>Step two</h2>\n'
        '    <p class="wizard__lede">Continue the same logical group.</p>\n'
        '    <div class="field">\n'
        '      <label class="field__label" for="wiz-email">Email</label>\n'
        '      <input class="input" id="wiz-email" name="email" type="email">\n'
        '    </div>\n'
        '  </section>\n'
        '\n'
        '  <section class="wizard__step" data-step="2" hidden>\n'
        '    <h2>Review</h2>\n'
        '    <div class="review" id="review"></div>\n'
        '  </section>\n'
        '\n'
        '  <div class="wizard__actions">\n'
        '    <button class="btn" type="button" id="wiz-back" disabled>Back</button>\n'
        '    <button class="btn btn--primary" type="button" id="wiz-next">Next</button>\n'
        '  </div>\n'
        '</form>\n'
    ),
    "canvas-split": (
        '<div class="split">\n'
        '  <nav class="rail" aria-label="Tools">\n'
        '    <button class="rail__btn" aria-pressed="true" aria-label="Select">V</button>\n'
        '    <button class="rail__btn" aria-pressed="false" aria-label="Add">+</button>\n'
        '    <button class="rail__btn" aria-pressed="false" aria-label="Settings">S</button>\n'
        '  </nav>\n'
        '  <main class="canvas" id="canvas">\n'
        '    <div class="empty">\n'
        '      <div class="empty__title">Nothing on the canvas</div>\n'
        '      <p class="empty__hint">Add the first element to begin.</p>\n'
        '    </div>\n'
        '  </main>\n'
        '  <aside class="inspector">\n'
        '    <div class="inspector__group">\n'
        '      <div class="inspector__legend">Properties</div>\n'
        '      <div class="field"><label class="field__label" for="prop-title">Title</label><input class="input" id="prop-title"></div>\n'
        '    </div>\n'
        '  </aside>\n'
        '</div>\n'
    ),
    "game-3d": (
        '<div class="stage" id="stage">\n'
        '  <!-- The renderer replaces this with its own <canvas>; the fallback text\n'
        '       is what a visitor sees if WebGL is unavailable. -->\n'
        '  <div class="stage__loading" id="loading">Preparing the scene...</div>\n'
        '</div>\n'
        '\n'
        '<div class="hud" id="hud">\n'
        '  <div class="hud__row">\n'
        '    <div class="hud__stat">{app_name}</div>\n'
        '    <div class="hud__stat">Score <b id="score">0</b></div>\n'
        '  </div>\n'
        '  <p class="hud__hint" id="hint">Click the scene to play</p>\n'
        '</div>\n'
        '\n'
        '<div class="overlay" id="overlay">\n'
        '  <h1 class="overlay__title">{app_name}</h1>\n'
        '  <p class="overlay__lede">A 3D scene rendered with WebGL. Everything you see\n'
        '     is generated at runtime: no pre-baked images, no build step.</p>\n'
        '  <div class="controls">\n'
        '    <span><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> move</span>\n'
        '    <span><kbd>Mouse</kbd> look</span>\n'
        '    <span><kbd>Shift</kbd> sprint</span>\n'
        '  </div>\n'
        '  <button class="btn btn--primary" type="button" id="start">Start</button>\n'
        '</div>\n'
    ),
    "animation": (
        '<div class="motion">\n'
        '  <div class="motion__stage" id="stage">\n'
        '    <div class="stage__loading" id="loading">Preparing the animation...</div>\n'
        '  </div>\n'
        '\n'
        '  <div class="transport" id="transport">\n'
        '    <button class="btn btn--primary btn--sm" type="button" id="play" aria-pressed="false">Play</button>\n'
        '    <input class="transport__scrub" type="range" id="scrub" min="0" max="100" value="0" aria-label="Scrub timeline">\n'
        '    <span class="transport__time" id="time">0.0s</span>\n'
        '  </div>\n'
        '\n'
        '  <div class="controls" id="controls">\n'
        '    <label class="field">Speed\n'
        '      <input class="input" type="range" id="speed" min="0.25" max="3" step="0.25" value="1">\n'
        '    </label>\n'
        '    <label class="field">Density\n'
        '      <input class="input" type="range" id="density" min="1" max="10" step="1" value="5">\n'
        '    </label>\n'
        '  </div>\n'
        '</div>\n'
    ),
}

_APP_SCRIPT = """// app.js - generated by Apps Studio.
// Styled dialog + toast helpers. NEVER use alert(), confirm() or prompt().
(function () {
  "use strict";

  // ---- Toasts -------------------------------------------------------------
  var toastHost = null;
  function host() {
    if (!toastHost || !toastHost.isConnected) {
      toastHost = document.createElement("div");
      toastHost.className = "toast-host";
      document.body.appendChild(toastHost);
    }
    return toastHost;
  }
  function toast(message, kind) {
    var node = document.createElement("div");
    node.className = "toast" + (kind === "error" ? " toast--error" : "");
    node.setAttribute("role", kind === "error" ? "alert" : "status");
    node.textContent = String(message == null ? "" : message);
    host().appendChild(node);
    setTimeout(function () {
      node.style.opacity = "0";
      node.style.transition = "opacity .18s ease";
      setTimeout(function () { node.remove(); }, 200);
    }, 3200);
  }

  // ---- Styled confirm / prompt -------------------------------------------
  // Both return a Promise so callers can `await uiConfirm(...)` exactly where
  // they used to call confirm().
  function openDialog(options) {
    return new Promise(function (resolve) {
      var backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop";
      var modal = document.createElement("div");
      modal.className = "modal";
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");

      var title = document.createElement("h2");
      title.className = "modal__title";
      title.textContent = options.title || "Are you sure?";

      var body = document.createElement("div");
      body.className = "modal__body";
      body.textContent = options.message || "";

      var actions = document.createElement("div");
      actions.className = "modal__actions";

      var cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "btn";
      cancel.textContent = options.cancelText || "Cancel";

      var confirm = document.createElement("button");
      confirm.type = "button";
      confirm.className = "btn " + (options.danger ? "btn--danger" : "btn--primary");
      confirm.textContent = options.confirmText || "Confirm";

      var field = null;
      if (options.input) {
        field = document.createElement("input");
        field.className = "input";
        field.style.marginTop = "14px";
        field.value = options.inputValue || "";
        field.placeholder = options.placeholder || "";
        field.setAttribute("aria-label", options.title || "Input");
      }

      actions.appendChild(cancel);
      actions.appendChild(confirm);
      modal.appendChild(title);
      modal.appendChild(body);
      if (field) modal.appendChild(field);
      modal.appendChild(actions);
      backdrop.appendChild(modal);
      document.body.appendChild(backdrop);
      backdrop.style.opacity = "0";
      requestAnimationFrame(function () { backdrop.style.opacity = ""; });

      var previousFocus = document.activeElement;
      (field || confirm).focus();

      function close(value) {
        document.removeEventListener("keydown", onKey);
        backdrop.remove();
        if (previousFocus && previousFocus.focus) previousFocus.focus();
        resolve(value);
      }
      function onKey(event) {
        if (event.key === "Escape") { event.preventDefault(); close(options.input ? null : false); }
        if (event.key === "Enter" && field === document.activeElement) {
          event.preventDefault();
          close(field.value);
        }
      }
      cancel.addEventListener("click", function () { close(options.input ? null : false); });
      confirm.addEventListener("click", function () {
        close(options.input ? field.value : true);
      });
      backdrop.addEventListener("click", function (event) {
        if (event.target === backdrop) close(options.input ? null : false);
      });
      document.addEventListener("keydown", onKey);
    });
  }

  function uiConfirm(message, options) {
    options = options || {};
    return openDialog({
      title: options.title || "Confirm",
      message: message,
      confirmText: options.confirmText,
      cancelText: options.cancelText,
      danger: options.danger
    });
  }

  function uiPrompt(message, options) {
    options = options || {};
    return openDialog({
      title: options.title || "Enter a value",
      message: message,
      confirmText: options.confirmText,
      cancelText: options.cancelText,
      input: true,
      inputValue: options.value,
      placeholder: options.placeholder
    });
  }

  // ---- Theme toggle -------------------------------------------------------
  // The template ships light AND dark tokens; never hardcode one mode.
  function initThemeToggle() {
    var root = document.documentElement;
    var stored = null;
    try { stored = localStorage.getItem("app-theme"); } catch (e) { stored = null; }
    if (stored === "light" || stored === "dark") root.setAttribute("data-theme", stored);

    var button = document.getElementById("theme-toggle");
    if (!button) return;
    button.addEventListener("click", function () {
      var dark = root.getAttribute("data-theme") === "dark";
      if (!root.getAttribute("data-theme")) {
        dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
      }
      var next = dark ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("app-theme", next); } catch (e) {}
    });
  }

  document.addEventListener("DOMContentLoaded", initThemeToggle);

  // Public surface for the rest of the app.
  window.appUI = { toast: toast, uiConfirm: uiConfirm, uiPrompt: uiPrompt };
})();
"""


def render_index_html(
    blueprint_id: Optional[str],
    theme_id: Optional[str],
    app_name: str,
    preset_id: Optional[str] = None,
    feature_ids: Any = None,
) -> str:
    """
    Render `index.html`: the blueprint shell wired to the generated CSS.

    `preset_id` and `feature_ids` are recorded as `<meta>` tags rather than as
    markup, because they describe an *intent* rather than a screen. Keeping them
    in the document means the companion can re-read the promise ("this app
    promised charts and search") long after the wizard is gone.
    """
    blueprint = get_blueprint(blueprint_id)
    theme = get_theme(theme_id)
    body = _SHELL_BODIES.get(blueprint["id"], _SHELL_BODIES["mobile-app"])
    body = body.replace("{app_name}", app_name)
    theme_attr = ' data-theme="dark"' if theme["default_mode"] == "dark" else ""

    # Both values are validated catalog ids (lowercase alnum + dashes), so they
    # are safe inside an attribute without further escaping.
    selection_meta = ""
    clean_preset = str(preset_id or "").strip().lower()
    if clean_preset:
        selection_meta += f'  <meta name="app-preset" content="{clean_preset}">\n'
    selected_features = normalize_feature_ids(feature_ids)
    if selected_features:
        selection_meta += (
            '  <meta name="app-features" content="'
            + ",".join(selected_features)
            + '">\n'
        )

    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\"" + theme_attr + ">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">\n"
        "  <meta name=\"color-scheme\" content=\"light dark\">\n"
        + selection_meta +
        "  <title>" + app_name + "</title>\n"
        f"  <link rel=\"stylesheet\" href=\"{THEME_CSS_PATH}\">\n"
        f"  <link rel=\"stylesheet\" href=\"{LAYOUT_CSS_PATH}\">\n"
        "</head>\n"
        "<body>\n"
        + body +
        f"  <script src=\"{SCRIPT_PATH}\" defer></script>\n"
        "</body>\n"
        "</html>\n"
    )



def build_template_files(
    blueprint_id: Optional[str],
    theme_id: Optional[str],
    device_id: Optional[str],
    app_name: str,
    preset_id: Optional[str] = None,
    feature_ids: Any = None,
) -> Dict[str, str]:
    """
    Every file a template apply writes, ready for `_write_text_file`.

    `preset_id` and `feature_ids` only affect `index.html` metadata: the CSS and
    the shipped script stay identical so the design system stays a closed set of
    tokens. The features themselves are implemented by the companion from the
    brief, never pre-generated here.
    """
    return {
        ENTRY_FILENAME: render_index_html(
            blueprint_id,
            theme_id,
            app_name,
            preset_id=preset_id,
            feature_ids=feature_ids,
        ),
        THEME_CSS_PATH: render_theme_css(theme_id, device_id),
        LAYOUT_CSS_PATH: render_layout_css(blueprint_id, device_id),
        SCRIPT_PATH: _APP_SCRIPT,
    }



# --------------------------------------------------------------------------- #
# Catalog + model-facing brief
# --------------------------------------------------------------------------- #
def build_catalog() -> Dict[str, Any]:
    """The template catalog the UI offers (metadata only, no file bodies)."""
    return {
        "themes": [
            {
                "id": theme["id"],
                "name": theme["name"],
                "description": theme["description"],
                "mood": theme["mood"],
                "default_mode": theme["default_mode"],
                "accent": theme["accent"],
                # The creation gallery draws a real miniature of each preset, so
                # it needs the actual token values rather than a lone swatch.
                "light": dict(theme["light"]),
                "dark": dict(theme["dark"]),
            }
            for theme in THEMES.values()
        ],
        "blueprints": [
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "description": row["description"],
                "regions": row["regions"],
                "target": row["target"],
            }
            for row in _BLUEPRINT_ROWS
        ],
        "devices": list(DEVICE_STRATEGIES.values()),
        # Named combinations of the three axes: the gallery's first choice.
        "presets": list_presets(),
        # Build capabilities the user may select many of, not just one of.
        "features": feature_catalog(),
        # App kinds (app / web / game / motion) the gallery groups by.
        "kinds": list_kinds(),
        "defaults": {
            "theme": "midnight",
            "blueprint": DEFAULT_BLUEPRINT,
            "device": DEFAULT_DEVICE,
        },
    }



def build_design_brief(
    blueprint_id: Optional[str],
    theme_id: Optional[str],
    device_id: Optional[str],
    has_template_files: bool = True,
    feature_ids: Any = None,
) -> str:
    """
    The prompt fragment that makes the template binding on every turn.

    Without this the generated files would just be a starting point the model is
    free to ignore. With it, the theme is a contract: reuse the tokens, keep the
    structure, honour the device strategy.

    `feature_ids` carries the build features selected at creation time. They are
    appended as checkable requirements, because a feature the model only reads
    as a wish is a feature that never ships.
    """
    blueprint = get_blueprint(blueprint_id)
    theme = get_theme(theme_id)
    device = get_device(device_id)

    lines = [
        "## APPS STUDIO - ACTIVE DESIGN TEMPLATE (BINDING)",
        f"- Blueprint: **{blueprint['name']}** ({blueprint['kind']}). {blueprint['description']}",
        f"- Blueprint regions: {', '.join(blueprint['regions'])}.",
        f"- Theme: **{theme['name']}** - {theme['mood']}. Accent {theme['accent']}.",
        f"- Responsive strategy: **{device['name']}**. {device['guidance']}",
        "",
        "### Rules that follow from this template",
        "1. KEEP the existing structure and regions. Extend them; do not replace the shell",
        "   with a different layout unless the user explicitly asks for a redesign.",
        "2. REUSE the CSS custom properties in `styles/theme.css` (--bg, --surface,",
        "   --surface-2, --border, --text, --muted, --accent, --radius). Adding new hex",
        "   colours instead of using the tokens is a defect.",
        "3. KEEP both light and dark working. The template ships tokens for both and a",
        "   theme toggle in `app.js`; never hardcode a single mode.",
        "4. REUSE the primitives (.btn, .btn--primary, .card, .input, .field, .badge,",
        "   .table, .empty, .skeleton, .toast). Do not restyle raw elements.",
        "5. USE `window.appUI.uiConfirm()` / `uiPrompt()` / `toast()` from `app.js` for",
        "   every dialog and message. `alert`, `confirm` and `prompt` remain forbidden.",
        f"6. Honour `{device['id']}`: {'only ADD complexity with min-width queries.' if device['id'] == 'mobile-first' else ('simplify with max-width queries.' if device['id'] == 'desktop-first' else 'use clamp() and container queries, no hard breakpoint jumps.')}",
    ]
    kind = kind_for_blueprint(blueprint["id"])
    if kind == "web":
        lines.append(
            "7. This is a WEB page: it is content-led, keeps generous vertical rhythm, and"
            " must read comfortably at long line lengths (max ~68ch)."
        )
    elif kind == "game":
        lines.append(
            "7. This is a GAME / 3D scene, not a web page: it owns the full viewport with a"
            " real-time render loop, a HUD overlay and a designed start/pause layer."
        )
    elif kind == "motion":
        lines.append(
            "7. This is an ANIMATION / MOTION app: it owns the full viewport with a single"
            " timeline-driven render loop, a transport bar and an opt-in play control."
        )
    else:
        lines.append(
            "7. This is an APP, not a web page: it owns the full viewport, has persistent"
            " navigation, and every interactive element needs a designed state."
        )
    if has_template_files:
        lines.append(
            "8. `index.html`, `styles/theme.css`, `styles/layout.css` and `app.js` already"
            " exist. Read them before editing so your change fits the system."
        )
    if blueprint["id"] == "game-3d":
        lines.extend(_game_3d_rules())
    if blueprint["id"] == "animation":
        lines.extend(_animation_rules())

    lines.append(
        "9. APP ICON: give the app a real icon (shown in the Apps Studio list, the "
        "sidebar and the published menu). Prefer `tool_generate_app_icon` (text-to-image) "
        "when available — it returns the rendered image so you can look at it and "
        "regenerate a clearer one — otherwise author an SVG and call `	ool_set_app_icon_svg`. "
        "The icon is a square, single-subject mark (no text), readable at 32px."
    )

    selected = normalize_feature_ids(feature_ids)
    if selected:
        lines.append("")
        lines.append("### Requested build features (ALL of these must work)")
        for feature_id in selected:
            feature = get_feature(feature_id)
            if feature:
                lines.append(f"- **{feature['name']}**: {feature['guidance']}")
        lines.append(
            "A requested feature that only appears as a disabled button or a TODO "
            "comment is not implemented. Wire it end to end."
        )
    return "\n".join(lines)



def _game_3d_rules() -> List[str]:
    """
    The binding rules for a 3D/game app.

    A game fails differently from a form: a missing texture, a scene graph that
    never renders, a loop that is never started. These rules encode the failure
    modes that are invisible in source review but obvious on screen, and they
    name the two tools that make assets verifiable instead of assumed.
    """
    return [
        "",
        "### 3D / GAME RULES (this blueprint is a real-time scene)",
        "9. RENDERER: use Three.js from the PLATFORM'S SELF-HOSTED CDN, not a public"
        "   one (`/api/apps-studio/serve/{owner}/{slug}/__cdn__/three/three.module.js`"
        "   or, when the app is previewed outside the platform, the same relative"
        "   `__cdn__/three/...` path). Load it as an ES module and import `GLTFLoader`"
        "   from the same path prefix (`__cdn__/three/examples/jsm/loaders/GLTFLoader.js`)."
        "   NEVER reference esm.sh, unpkg or jsdelivr: the platform is self-hosted and"
        "   may be offline. Never mix versions: a loader from 0.150 against core 0.160"
        "   fails to parse.",
        "10. SIZING: the renderer must own the whole `.stage`. Size it from"
        "   `window.innerWidth/innerHeight`, set `renderer.setPixelRatio(Math.min(devicePixelRatio, 2))`"
        "   (uncapped pixel ratio is the usual cause of a game running at 12 fps on a laptop),"
        "   and update camera aspect + `renderer.setSize` on `resize`. Never hardcode width/height.",
        "11. LOOP: one `requestAnimationFrame` loop only, driven by a `THREE.Clock` delta"
        "   (clamped to <= 0.1s so a background tab cannot teleport the player through walls)."
        "   Pause the loop when the page is hidden and when the start overlay is visible.",
        "12. ASSETS: textures are real files under the app (`textures/`, `models/`). Reference"
        "   them relatively (`textures/ground.png`). Load them with `THREE.TextureLoader` and"
        "   set `texture.colorSpace = THREE.SRGBColorSpace` for colour maps (a wrong colour"
        "   space is why generated art looks washed out). Set `wrapS/wrapT` to"
        "   `THREE.RepeatWrapping` with `repeat.set(n, n)` for tiling ground.",
        "13. GENERATING TEXTURES: call `tool_generate_app_texture` to create a texture and write it"
        "   straight into the app, then reference the returned `path`. Choose `kind`: `tileable`"
        "   for ground/walls, `sprite` for billboards, `skybox` for an equirectangular panorama,"
        "   `ui` for panel surfaces. Sizes are snapped to 256/512/1024 because GPU sampling"
        "   wants power-of-two. Do NOT generate a texture you never reference.",
        "14. INSPECTING ASSETS: call `tool_list_app_assets` after generating or uploading to verify"
        "   what actually landed (a silent 0-byte write is a real failure mode), and check"
        "   `tool_inspect_asset` for dimensions, power-of-two and glTF mesh/animation counts."
        "   Never assume a model has animations - read them, then play them by name.",
        "15. GLTF MODELS: `await new GLTFLoader().loadAsync('models/thing.glb')` -> use"
        "   `gltf.scene`. Enable `castShadow`/`receiveShadow` deliberately and configure the"
        "   shadow camera bounds, or shadows silently do nothing. Scale/centre the model from"
        "   its computed bounding box rather than guessing units.",
        "16. CONTROLS: pointer lock for mouse look (`canvas.requestPointerLock()`), `KeyW/A/S/D`"
        "   via `event.code` (never `event.key`: it breaks on AZERTY and with Shift held)."
        "   Release movement keys on `blur` so the player does not drift after alt-tab.",
        "17. FAILURE STATES: if WebGL is unavailable or a texture/model 404s, show a designed"
        "   message in the overlay. Never leave a black canvas with no explanation, and never"
        "   call `alert`.",
        "18. THEME: the scene is dark by nature; still drive the UI chrome (HUD, overlay,"
        "   buttons) from the design tokens so the app reads as part of the platform.",
    ]


def _animation_rules() -> List[str]:
    """
    Binding rules for an animation / motion app.

    An animation fails differently from a form: it stutters, it ignores reduced
    motion, it never loops, or it renders once and freezes. These rules encode
    the failure modes that look fine in source review but are obvious on screen.
    """
    return [
        "",
        "### ANIMATION / MOTION RULES (this blueprint is a real-time motion stage)",
        "9. LOOP: one `requestAnimationFrame` loop only, advanced by a `performance.now()`"
        "   delta in seconds, clamped to <= 0.1s so a background tab cannot jump the"
        "   timeline. Pause it when the stage is not playing and when the page is hidden.",
        "10. TIMELINE: drive every animated property from a single normalised `t` (0..1)"
        "    progressed by the loop. The transport scrub slider reflects and sets `t`;"
        "    scrubbing while paused must redraw the frame. Never use CSS transitions as"
        "    the timeline source of truth.",
        "11. SIZING: the canvas fills `.motion__stage`. Size from `clientWidth/clientHeight`,"
        "    set `renderer.setPixelRatio(Math.min(devicePixelRatio, 2))` for WebGL, and"
        "    redraw on resize. Never hardcode width/height.",
        "12. REDUCED MOTION: honour `prefers-reduced-motion: reduce` by NOT auto-playing;"
        "    leave the Play control working so motion is opt-in, never forced.",
        "13. FAILURE STATES: if the canvas/WebGL context is unavailable, show a designed"
        "    message in `.stage__loading` instead of a blank stage. Never call `alert`.",
        "14. THEME: derive stage colours from the design tokens (--bg, --accent, --surface)"
        "    so the animation reads as part of the platform in both light and dark modes.",
    ]


def build_capability_brief(capabilities: Dict[str, Any]) -> str:
    """Turn the companion's capability toggles into concrete instructions."""
    capabilities = capabilities or {}

    blocks: List[str] = []
    # The screenshot tool is registered for every app project and the running
    # preview is always visible beside the companion, so the model must always
    # know it can SEE the UI — not only when the console toggle is on. Tying it
    # to `console` left default apps with a model that "did not have the tool".
    blocks.append(
        "- SCREENSHOT: call `tool_capture_app_screenshot` to SEE the running UI (the image"
        " is returned to you for vision models). It works whenever the app preview is"
        " open beside the companion; pass `reload_preview=true` to capture the latest"
        " code. Use it for layout, styling, blank-screen, overlap or wrong-render"
        " problems the console cannot show, then fix what you see."
    )
    if capabilities.get("backend"):
        blocks.append(
            "- BACKEND: this app has a real SQLite backend. Declare tables in"
            " `app.backend.json` and use `window.appDB.table(...)` / `appDB.query(...)`."
            " Never fake persistence in memory or localStorage."
        )
        blocks.append(
            "- USERS & MULTI-USER: `app.backend.json` `scope` is `\"user\"` (default:"
            " each viewer gets their own private rows) or `\"shared\"` (one dataset;"
            " rows carry `created_by`). If the app needs accounts / a login of its own"
            " that must also work when exported, add `\"auth\": \"required\"` to"
            " `app.backend.json` — the hosted studio already identifies every viewer via"
            " `appDB.me()`, and standalone exports then ship a built-in account system"
            " (register/login/logout). In the studio, never ask for a password: use"
            " `appDB.me().username` as the identity; the visible auth UI is provided by"
            " the platform in the studio and by the generated login in the export."
        )
    if capabilities.get("multi_file"):
        blocks.append(
            "- MULTI-FILE: split code into logical files (index.html, styles/*.css,"
            " js/*.js) instead of one giant file. Keep each file under ~400 lines."
        )
    if capabilities.get("a11y"):
        blocks.append(
            "- ACCESSIBILITY: semantic landmarks, real <button>/<label> elements,"
            " aria-label on icon-only controls, visible focus, 4.5:1 body contrast,"
            " and full keyboard operation."
        )
    if capabilities.get("self_verify"):
        blocks.append(
            "- SELF-VERIFY: before finishing, re-read your output and check for unstyled"
            " elements, missing states, native dialogs and broken relative paths. Fix them,"
            " then report what you changed."
        )
    if capabilities.get("console"):
        blocks.append(
            "- CONSOLE + RUN: after editing code, call `tool_start_app_and_check` to reload the"
            " preview, wait a few seconds, and read the browser console (errors, exceptions,"
            " failed requests). To let a slow async step settle without reloading, use"
            " `tool_wait_app_console`. When the user reports a bug, call `tool_read_app_console`"
            " first instead of guessing from the source."
        )
        blocks.append(
            "- SCREENSHOT + CONSOLE: combine `tool_capture_app_screenshot` (WHAT is wrong,"
            " visually) with `tool_read_app_console` (WHY, runtime errors) when diagnosing a"
            " broken render."
        )
        blocks.append(
            "- FUNCTIONAL TESTING (drive the app like a user): you can press the app's own"
            " buttons and type into its fields, then observe the result. Workflow:"
            " 1) `tool_inspect_app_dom` to list the interactive elements and their"
            " selectors; 2) `tool_click_app` / `tool_type_in_app` / `tool_select_app_option`"
            " / `tool_press_app_key` to act; 3) `tool_wait_for_app_element` for anything"
            " async; 4) `tool_capture_app_screenshot` + `tool_read_app_console` to see what"
            " happened; 5) `tool_run_app_script` to read app state (e.g. `window.score`)."
            " Do this for the PRIMARY flow of any app with controls (start a game, submit a"
            " form, open a menu, add a todo) BEFORE you claim it works — a button wired to"
            " nothing, a form that never validates, or an event listener that throws are"
            " invisible in the source and only show up when actually clicked."
        )
        blocks.append(
            "- Selectors: prefer stable ones — `#id`, `[data-testid=...]`, `[aria-label=...]`"
            " or `tag.class`. When you write new UI, give key controls an `id` or"
            " `data-testid` so you (and future tests) can target them reliably."
        )
    if capabilities.get("images"):
        blocks.append(
            "- IMAGES: this app needs real images, not placeholders. Use"
            " `tool_generate_app_texture` (kind: concept / ui / sprite / tileable) or the"
            " image-generation tool to create them, then display them with normal <img>"
            " tags or CSS backgrounds. Never hotlink an external image URL that could"
            " break, and never leave a grey box where a picture belongs."
        )
    if capabilities.get("assets"):
        blocks.append(
            "- ASSETS: this app ships real art. Use `tool_generate_app_texture` to create"
            " textures (kind: tileable / sprite / skybox / ui / concept) and"
            " `tool_list_app_assets` + `tool_inspect_asset` to verify what exists and what"
            " shape it has. Never reference an asset you have not confirmed exists, and"
            " never ship a placeholder gradient when a texture can be generated."
        )
    if capabilities.get("multiplayer"):
        blocks.append(
            "- MULTIPLAYER: this app can be played by many signed-in LoLLMs users at once"
            " through a platform WebSocket -- no extra login needed. Connect with"
            " `new WebSocket((location.protocol==='https:'?'wss:':'ws:') + '//' + location.host +"
            " '/api/apps-studio/rt/{owner}/{slug}/ws?room=<room>')` (the serve cookie"
            " authenticates it automatically). The server sends a `welcome` frame naming"
            " you and the current members, then relays games frames to the room; every"
            " relayed frame carries `from` set by the server -- never trust or set identity"
            " client-side. Send `{type:'message', data:{...}}` (or `state`, `signal`) frames;"
            " the room id is chosen by the app (e.g. a lobby / match code). Keep persistent"
            " scores in `window.appDB`, not in the ephemeral room."
        )
    if not blocks:
        return ""
    return "## COMPANION CAPABILITIES (ENABLED)\n" + "\n".join(blocks)
