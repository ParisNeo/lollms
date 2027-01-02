# backend/routers/ui.py
import random
import mimetypes
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.fun_fact import FunFact, FunFactCategory
from backend.db.models.news import NewsArticle
from backend.models.fun_fact import WelcomeInfo
from backend.settings import settings
from backend.config import APP_DATA_DIR
from backend.studios_catalog import get_enabled_studios

ui_router = APIRouter()

# High-quality fallback facts used if the database is unpopulated or inaccessible.
FALLBACK_FACTS = [
    {"content": "LoLLMs stands for Lord of Large Language Models.", "category": "General", "color": "#3B82F6"},
    {"content": "The platform allows you to use your own local AI models privately.", "category": "Privacy", "color": "#10B981"},
    {"content": "You can organize chats into nested groups for complex projects.", "category": "Features", "color": "#F59E0B"},
    {"content": "LoLLMs supports RAG, enabling AI to 'read' your local PDFs and documents.", "category": "Knowledge", "color": "#EF4444"},
    {"content": "The Personality Zoo contains hundreds of AI behaviors created by the community. And you can build your own personas or let lollms help you build them.", "category": "Community", "color": "#8B5CF6"},
    {"content": "ParisNeo created LoLLMs to provide a unified interface for all AI technologies.", "category": "History", "color": "#EC4899"}
]

@ui_router.get("/api/welcome-info", response_model=WelcomeInfo)
async def get_welcome_info(db: Session = Depends(get_db)):
    """
    Returns welcome text, logo, slogan, and a random fun fact for the welcome page.
    Prioritizes forced system announcements if enabled by an administrator.
    """
    
    enabled_studios = get_enabled_studios(db)

    # 1. Check for Forced System Message (Announcement)
    force_enabled = settings.get("force_welcome_message", False)
    if force_enabled:
        fact_content = settings.get("forced_welcome_message_content", "No content provided.")
        fact_category = settings.get("forced_welcome_message_title", "Announcement")
        fact_color = "#D97706" # Warning/Gold color for forced messages
        
        return WelcomeInfo(
            welcome_text=settings.get("welcome_text", "lollms"),
            welcome_slogan=settings.get("welcome_slogan", "One tool to rule them all"),
            welcome_logo_url=settings.get("welcome_logo_url"),
            fun_fact=fact_content,
            fun_fact_color=fact_color,
            fun_fact_category=fact_category,
            latex_builder_enabled=settings.get("latex_builder_enabled", False),
            export_to_txt_enabled=settings.get("export_to_txt_enabled", True),
            export_to_markdown_enabled=settings.get("export_to_markdown_enabled", True),
            export_to_html_enabled=settings.get("export_to_html_enabled", True),
            export_to_pdf_enabled=settings.get("export_to_pdf_enabled", False),
            export_to_docx_enabled=settings.get("export_to_docx_enabled", False),
            export_to_xlsx_enabled=settings.get("export_to_xlsx_enabled", False),
            export_to_pptx_enabled=settings.get("export_to_pptx_enabled", False),
            enabled_studios=enabled_studios,
        )

    # 2. Random Fun Fact Logic (Default)
    # Initialize with a random fallback
    fallback = random.choice(FALLBACK_FACTS)
    fact_content = fallback["content"]
    fact_color = fallback["color"]
    fact_category = fallback["category"]

    try:
        # Fetch from regular fun facts
        fun_fact_query = db.query(FunFact).join(FunFactCategory).filter(FunFactCategory.is_active == True)
        fun_fact_count = fun_fact_query.count()
        
        # Fetch from news-based fun facts
        news_fun_facts_query = db.query(NewsArticle.fun_fact).filter(NewsArticle.fun_fact != "")
        news_fun_facts_count = news_fun_facts_query.count()

        total_facts = fun_fact_count + news_fun_facts_count
        if total_facts > 0:
            rand_index = random.randint(0, total_facts - 1)
            
            if rand_index < fun_fact_count:
                # It's a regular fun fact
                random_fact = fun_fact_query.offset(rand_index).first()
                if random_fact:
                    fact_content = random_fact.content
                    fact_color = random_fact.category.color
                    fact_category = random_fact.category.name
            else:
                # It's a news-based fun fact
                news_index = rand_index - fun_fact_count
                random_news_fact = news_fun_facts_query.offset(news_index).first()
                if random_news_fact:
                    fact_content = random_news_fact[0]
                    fact_color = "#F59E0B"  # A default color for news facts
                    fact_category = "Current News"
    except Exception as e:
        print(f"Warning: Failed to fetch facts from DB, using fallback. {e}")

    return WelcomeInfo(
        welcome_text=settings.get("welcome_text", "lollms"),
        welcome_slogan=settings.get("welcome_slogan", "One tool to rule them all"),
        welcome_logo_url=settings.get("welcome_logo_url"),
        fun_fact=fact_content,
        fun_fact_color=fact_color,
        fun_fact_category=fact_category,
        latex_builder_enabled=settings.get("latex_builder_enabled", False),
        export_to_txt_enabled=settings.get("export_to_txt_enabled", True),
        export_to_markdown_enabled=settings.get("export_to_markdown_enabled", True),
        export_to_html_enabled=settings.get("export_to_html_enabled", True),
        export_to_pdf_enabled=settings.get("export_to_pdf_enabled", False),
        export_to_docx_enabled=settings.get("export_to_docx_enabled", False),
        export_to_xlsx_enabled=settings.get("export_to_xlsx_enabled", False),
        export_to_pptx_enabled=settings.get("export_to_pptx_enabled", False),
        enabled_studios=enabled_studios,
    )

@ui_router.get("/api/fun-fact", include_in_schema=True)
async def get_fun_fact(db: Session = Depends(get_db)):
    """Returns a random fun fact about LoLLMs from an active category."""
    try:
        active_facts = db.query(FunFact).join(FunFactCategory).filter(FunFactCategory.is_active == True).all()
        if active_facts:
            fact = random.choice(active_facts)
            return {"fun_fact": fact.content, "category": fact.category.name, "color": fact.category.color}
    except:
        pass
    
    fallback = random.choice(FALLBACK_FACTS)
    return {"fun_fact": fallback["content"], "category": fallback["category"], "color": fallback["color"]}

# Static file serving
STATIC_DIR = Path(__file__).parent.parent.parent / "frontend/dist"

#: Self-hosted CDN roots. The WebUI loads heavy runtime assets (Pyodide) from
#: `window.__LOLLMS_CDN__`, which defaults to the page origin, so the platform
#: server answers `/pyodide/*` and `/npm/*` itself. `cdn/server.mjs` exposes the
#: exact same layout for development and standalone deployments; both read the
#: WebUI's `node_modules`, so the platform ships one pinned version.
WEBUI_NODE_MODULES_DIR = Path(__file__).parent.parent.parent / "frontend" / "webui" / "node_modules"
VENDORED_PYODIDE_DIR = Path(__file__).parent.parent.parent / "cdn" / "pyodide"

#: Assets the platform will serve through `/npm/<package>/…` (allow-list).
CDN_NPM_PACKAGES = {"pyodide", "three"}

#: Extension → media type for CDN responses. Anything else is not served.
CDN_MEDIA_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".wasm": "application/wasm",
    ".whl": "application/octet-stream",
    ".zip": "application/zip",
    ".map": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def _resolve_cdn_asset(scope: str, relative: str) -> Path | None:
    """Map a self-hosted CDN request (`/pyodide/*` or `/npm/*`) to a file.

    Returns ``None`` when the request is outside the allow-list or would escape
    its root (path traversal / NUL bytes); callers turn that into a 404.
    """
    segments = [seg for seg in str(relative or "").split("/") if seg]
    if not segments or any(seg in (".", "..") or "\\" in seg or "\0" in seg for seg in segments):
        return None

    if scope == "pyodide":
        root = VENDORED_PYODIDE_DIR if VENDORED_PYODIDE_DIR.is_dir() else WEBUI_NODE_MODULES_DIR / "pyodide"
    elif scope == "npm":
        if segments[0] not in CDN_NPM_PACKAGES:
            return None
        root = WEBUI_NODE_MODULES_DIR / segments[0]
        segments = segments[1:]
        if not segments:
            return None
    else:
        return None

    root = root.resolve()
    candidate = (root / Path(*segments)).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    if candidate.suffix.lower() not in CDN_MEDIA_TYPES:
        return None
    return candidate


class NoCacheStaticFiles(StaticFiles):
    """StaticFiles that forces revalidation on every request.

    ``frontend/webui/vite.config.js`` emits STABLE, non-hashed chunk names
    (``assets/[name].js``) so a redeploy overwrites the same filenames instead
    of piling up ``*-<hash>.js`` files. The trade-off is that a cached chunk
    can outlive the ``index.html`` that references it: without an explicit
    ``Cache-Control`` the browser applies *heuristic* freshness (roughly 10% of
    the file's age, i.e. days), so a freshly served ``UserTable.js`` gets
    evaluated against a stale ``vendor.js`` that no longer exports the helpers
    it imports. The symptom is a hard crash at component setup, e.g.
    ``TypeError: me is not a function``.

    ``no-cache`` means "store, but always revalidate": Starlette already emits
    ``ETag``/``Last-Modified``, so unchanged assets still cost only a 304.
    """

    async def get_response(self, path, scope):
        # Hook ``get_response`` rather than ``file_response``: the latter is a
        # SYNC method returning a Response in modern Starlette, so overriding it
        # as ``async def`` makes ``__call__`` receive a coroutine and die with
        # "'coroutine' object is not callable". ``get_response`` is async in
        # every Starlette release, making this override version-proof.
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response
def add_ui_routes(app):
    # 1. Mount Static Assets
    # Using StaticFiles is significantly faster and handles large files/concurrency better
    # than serving via a Python function. It also handles 404s correctly for missing assets.
    
    # Mount /ui_assets (Vite's default output directory in this project).
    # NoCacheStaticFiles is mandatory here: chunk names are not content-hashed,
    # so a stale cached chunk would be mixed with a fresh index.html.
    ui_assets_path = STATIC_DIR / "ui_assets"
    if ui_assets_path.exists():
        app.mount("/ui_assets", NoCacheStaticFiles(directory=str(ui_assets_path)), name="ui_assets")

    # Mount /assets (Legacy support or secondary assets)
    assets_path = STATIC_DIR / "assets"
    if assets_path.exists():
        app.mount("/assets", NoCacheStaticFiles(directory=str(assets_path)), name="assets")

    # 1b. Self-hosted CDN (Pyodide + allow-listed npm assets) at the page origin.
    @app.api_route("/pyodide/{relative:path}", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/npm/{relative:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_self_hosted_cdn(relative: str, request: Request):
        scope = "pyodide" if request.url.path.startswith("/pyodide/") else "npm"
        asset = _resolve_cdn_asset(scope, relative)
        if asset is None:
            # `no-store` matters: a cached 404 here survives a redeploy that
            # finally ships the asset, leaving the WebUI stuck on
            # "Pyodide script not loaded from the local CDN."
            raise HTTPException(
                status_code=404,
                detail="CDN asset not found.",
                headers={"Cache-Control": "no-store"},
            )
        response = FileResponse(
            str(asset),
            media_type=CDN_MEDIA_TYPES.get(asset.suffix.lower(), "application/octet-stream"),
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )
        return response

    # Fail loud at boot when the Python runtime asset is missing. A deployment
    # that upgraded the backend but never ran `npm i` in frontend/webui would
    # otherwise only show up as a cryptic 404 → MIME refusal in the browser.
    _pyodide_entry = _resolve_cdn_asset("pyodide", "pyodide.js")
    if _pyodide_entry is not None:
        print(f"[cdn] /pyodide/pyodide.js -> {_pyodide_entry}")
    else:
        print(
            "[cdn] WARNING: /pyodide/pyodide.js does not resolve — the Python "
            "runtime will fail to load. Run `npm i` in frontend/webui (or "
            "vendor a build under cdn/pyodide/)."
        )

    # 2. Dynamic User Assets
    @app.get("/user_assets/logo", include_in_schema=False)
    async def get_custom_logo():
        logo_path = Path(APP_DATA_DIR) / "assets" / "logo.png"
        if logo_path.is_file():
            return FileResponse(str(logo_path))
        raise HTTPException(status_code=404, detail="Custom logo not found.")

    # 3. SPA Catch-All
    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_vue_app(full_path: str):
        # Resolve path against dist and prevent path traversal
        resolved_static = STATIC_DIR.resolve()
        path = (STATIC_DIR / full_path).resolve()

        if not path.is_relative_to(resolved_static):
            raise HTTPException(status_code=404, detail="Asset not found")

        # If it's a physical file in dist root (e.g. favicon.ico, robots.txt), serve it
        if path.exists() and path.is_file():
            media_type, _ = mimetypes.guess_type(path)
            return FileResponse(path, media_type=media_type)

        # Security: Do NOT serve index.html for missing assets (js, css, png, etc.)
        # This prevents "Unexpected token <" errors in console when a JS file is missing
        file_extensions = ('.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.wasm', '.json', '.woff', '.woff2', '.ttf', '.map')
        if any(full_path.lower().endswith(ext) for ext in file_extensions):
            raise HTTPException(status_code=404, detail="Asset not found")
        
        # Fallback to index.html for Vue Router paths (e.g. /settings, /chat)
        index_path = STATIC_DIR / "index.html"
        if index_path.exists():
            # IMPORTANT: Disable caching for index.html.
            # This forces the browser to re-fetch index.html, which contains the 
            # hashed references to the latest JS/CSS chunks (e.g., assets/index.a1b2c3d4.js).
            # If index.html is cached, the browser might try to fetch OLD chunks that no longer exist.
            response = FileResponse(index_path)
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
            return response
            
        raise HTTPException(status_code=404, detail="UI not found. Please build the frontend.")
