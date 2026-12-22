
# backend/routers/help.py
"""Help & documentation API.

Exposes the markdown documentation as a structured catalog (grouped topics),
per-topic documents with a table of contents, and ranked full-text search.
Legacy endpoints (``/index``, ``/topic``, ``/keywords``) are preserved so
in-app consumers such as the Apps Studio guide drawer keep working.

The Help page is reachable without signing in. Public endpoints therefore use
an *optional* identity: an anonymous visitor sees the user-facing docs, a
signed-in administrator additionally sees the administration group.
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError

from backend import help_service
from backend.config import PROJECT_ROOT
from backend.db import get_db
from backend.models import UserAuthDetails
from backend.session import get_current_db_user_from_token

# Help content is public: the scheme must not raise when no bearer token is
# supplied, otherwise an anonymous visitor gets a 401 before our handler runs.
_optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

help_router = APIRouter(prefix="/api/help", tags=["Help & Documentation"])

# Robust path resolution
HELP_DOCS_DIR = (PROJECT_ROOT / "docs" / "markdown" / "help").resolve()
HELP_INDEX_FILE = HELP_DOCS_DIR / "help_index.md"

# Last-resort content written only when the documentation directory is missing
# entirely (e.g. a stripped deployment). The real docs live in the repository.
_FALLBACK_QUICK_START = """---
title: Quick start
summary: Get from zero to your first conversation in a minute.
group: getting-started
order: 1
audience: beginner
---
# Quick start

Welcome to **LoLLMs** - a self-hosted, multi-modal AI platform.

1. Open a new chat from the sidebar (**+**).
2. Type your message and press **Enter**.
3. Switch the AI's behaviour by picking a **personality** in the header.
4. Open **Settings** to choose a model binding, theme and UI level.

The full documentation could not be found on this server. If you run the
source checkout, the guides live under `docs/markdown/help/`.
"""


def ensure_help_files() -> None:
    """Bootstraps the help directory only when it is completely missing."""
    if HELP_DOCS_DIR.exists():
        return
    HELP_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (HELP_DOCS_DIR / "quick-start.md").write_text(_FALLBACK_QUICK_START, encoding="utf-8")
    print("INFO [Help]: Documentation directory was missing; wrote a minimal quick-start guide.")


ensure_help_files()


def _get_markdown_content(file_path: os.PathLike | str) -> str:
    path = os.fspath(file_path)
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return handle.read()
    except OSError as e:
        print(f"ERROR [Help]: Failed to read {path}: {e}")
        return ""


async def get_optional_user(
    token: Optional[str] = Depends(_optional_oauth2_scheme),
) -> Optional[UserAuthDetails]:
    """Resolve the caller when a valid token is supplied; ``None`` otherwise.

    Help content is public, so an invalid or expired token must degrade to
    anonymous access rather than turn the page into a 401 error. The database
    session is only opened when a token is actually present, keeping anonymous
    documentation requests free of database work (important on the docs page,
    which is reachable before sign-in and even during maintenance mode).
    """
    if not token:
        return None

    db_generator = None
    try:
        from backend.account_types import is_interactive
        db_generator = get_db()
        db = next(db_generator)
        db_user = get_current_db_user_from_token(token=token, db=db)
        if not db_user or not db_user.is_active or not is_interactive(getattr(db_user, "account_type", "human")):
            return None
        return UserAuthDetails.model_validate(db_user)
    except (HTTPException, JWTError, ValueError):
        return None
    except Exception as exc:  # pragma: no cover - defensive, never break public help
        print(f"WARN [Help]: optional auth resolution failed: {exc}")
        return None
    finally:
        if db_generator is not None:
            try:
                db_generator.close()
            except Exception:
                pass


def _is_admin(user: Optional[UserAuthDetails]) -> bool:
    return bool(user and getattr(user, "is_admin", False))


@help_router.get("/keywords", response_model=List[Dict[str, str]])
async def get_data_zone_keywords():
    """Placeholders understood inside a discussion / personality data zone."""
    return [
        {"keyword": "{{date}}", "description": "Current date (YYYY-MM-DD)."},
        {"keyword": "{{time}}", "description": "Current time (HH:MM:SS)."},
        {"keyword": "{{user_name}}", "description": "Your username."},
    ]


@help_router.get("/catalog")
async def get_help_catalog(user: Optional[UserAuthDetails] = Depends(get_optional_user)):
    """Grouped documentation catalog: groups -> topics (title, summary, audience)."""
    return help_service.build_catalog(HELP_DOCS_DIR, include_admin=_is_admin(user))


@help_router.get("/doc/{slug}")
async def get_help_document(
    slug: str,
    user: Optional[UserAuthDetails] = Depends(get_optional_user),
):
    """A single help document with its markdown body, TOC and prev/next links."""
    include_admin = _is_admin(user)
    try:
        document = help_service.build_document(HELP_DOCS_DIR, slug, include_admin=include_admin)
    except PermissionError:
        raise HTTPException(status_code=403, detail="This documentation is restricted to administrators.")
    if document is None:
        raise HTTPException(status_code=404, detail=f"Documentation topic '{slug}' was not found.")
    return document


@help_router.get("/search")
async def search_help_documents(
    q: str = Query(..., min_length=2, max_length=200, description="Search terms"),
    user: Optional[UserAuthDetails] = Depends(get_optional_user),
):
    """Ranked search across the help documentation with anchored snippets."""
    return help_service.search_help(HELP_DOCS_DIR, q, include_admin=_is_admin(user))


# --------------------------------------------------------------------------
# Legacy endpoints (kept for in-app consumers and old bookmarks)
# --------------------------------------------------------------------------

@help_router.get("/index", response_class=PlainTextResponse)
async def get_help_index():
    """Legacy flat index of every topic, rendered as markdown."""
    catalog = help_service.build_catalog(HELP_DOCS_DIR, include_admin=True)
    lines = ["# LoLLMs Help Center", ""]
    for group in catalog["groups"]:
        lines.append(f"### {group['title']}")
        for topic in group["topics"]:
            description = f" - {topic['summary']}" if topic["summary"] else ""
            lines.append(f"*   [**{topic['title']}**]({topic['slug']}.md){description}")
        lines.append("")
    return PlainTextResponse("\n".join(lines), media_type="text/markdown")


@help_router.get("/topic", response_class=PlainTextResponse)
async def get_help_topic_content(
    topic_filename: str = Query(..., description="Filename or slug of the help topic"),
    user: Optional[UserAuthDetails] = Depends(get_optional_user),
):
    """Legacy markdown endpoint used by the Apps Studio guide drawer."""
    resolved_slug = help_service.resolve_slug(HELP_DOCS_DIR, os.path.basename(topic_filename))
    if not resolved_slug:
        print(f"ERROR [Help]: Topic not found: {topic_filename}")
        raise HTTPException(status_code=404, detail=f"File '{topic_filename}' not found.")

    include_admin = _is_admin(user)
    try:
        document = help_service.build_document(HELP_DOCS_DIR, resolved_slug, include_admin=include_admin)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Unauthorized.")
    if document is None:
        raise HTTPException(status_code=404, detail=f"File '{topic_filename}' not found.")

    return PlainTextResponse(document["markdown"], media_type="text/markdown")


@help_router.get("/legacy/search", response_class=PlainTextResponse)
async def search_help_topics_markdown(
    query: str = Query(..., min_length=2),
    user: Optional[UserAuthDetails] = Depends(get_optional_user),
):
    """Markdown search results, kept for older clients."""
    result = help_service.search_help(HELP_DOCS_DIR, query, include_admin=_is_admin(user))
    if not result["hits"]:
        return PlainTextResponse("No results found.", media_type="text/markdown")

    lines = [f"# Search Results: {query}", ""]
    for hit in result["hits"]:
        lines.append(f"## {hit['title']} - {hit['section']}")
        lines.append(hit["snippet"])
        lines.append("")
    return PlainTextResponse("\n".join(lines), media_type="text/markdown")
