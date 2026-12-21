# backend/routers/apps_studio_publish.py
"""
Publishing for the Apps Studio.

Publishing turns a studio *project* into a platform *app* by creating or
refreshing a ``DBApp`` registry row. That row is what the sidebar reads (see
``backend/routers/services_management.py::list_apps``), so a published app shows
up in its owner's "Running Apps" menu -- and, when an administrator publishes it
publicly, for every user of the platform.

Crucially, **no files are copied**. The registry row only carries a *pointer*
to the project (``studio_discussion_id`` / ``studio_owner`` / ``studio_slug`` in
``app_metadata``), while the app keeps being served from its own project
sub-path, ``/api/apps-studio/serve/<owner>/<slug>/``. Publishing therefore can
never serve a stale snapshot: the served bundle is always materialised from the
project's live artefacts.

Two visibility levels coexist:

* ``public = False`` -- the row is a normal user app (``type == "user"``) visible
  to its owner only.
* ``public = True``  -- the row is ``type == "system"`` so it is shared with
  everyone, which is an administrator-only action.

The zoo flag ``is_installed`` is deliberately never set here: it means "installed
from the Apps Zoo", and the studio listing (``apps_studio.list_apps``) keys on it.
Reachability of a published app is expressed solely through
``app_metadata["studio_public"]``.
"""
from typing import Any, Dict, Optional

import uuid

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.service import App as DBApp
from backend.models import UserAuthDetails
from backend.session import get_current_active_user

# Metadata flags stored on the registry row (and therefore on the app).
PUBLISHED_KEY = "studio_published"
PUBLIC_KEY = "studio_public"


class PublishPayload(BaseModel):
    public: bool = False


# --------------------------------------------------------------------------- #
# Registry-row helpers (no FastAPI dependencies, unit-testable)
# --------------------------------------------------------------------------- #
def _project_id_of(row: Any) -> Optional[str]:
    """The studio project a registry row points at, if any."""
    metadata = getattr(row, "app_metadata", None) or {}
    if not isinstance(metadata, dict):
        return None
    value = metadata.get("studio_discussion_id")
    return str(value) if value else None


def _find_row_for_project(db: Session, project_id: str) -> Optional[DBApp]:
    """
    The registry row bound to ``project_id``, or ``None``.

    At most one row per project exists by design: publishing always refreshes
    the row it created earlier (a project has one app identity), so a scan is a
    correct -- and index-free -- lookup that also works on older databases where
    no dedicated column was introduced.
    """
    for row in db.query(DBApp).all():
        if _project_id_of(row) == project_id:
            return row
    return None


def _unique_app_name(
    db: Session,
    owner_id: Optional[int],
    desired: str,
    current_row_id: Optional[str],
) -> str:
    """
    Make ``desired`` unique among the owner's apps.

    The registry enforces ``uq_user_app_name`` on ``(owner_user_id, name)``, so a
    publish that reuses a title already taken by another app is suffixed
    " (2)", " (3)", ... ``current_row_id`` is excluded so re-publishing an app
    under its own name is a no-op instead of renaming it.
    """
    base = (desired or "").strip() or "App"
    taken = set()
    try:
        rows = db.query(DBApp).filter(DBApp.owner_user_id == owner_id).all()
    except Exception as exc:
        trace_exception(exc)
        rows = []
    for row in rows:
        if current_row_id is not None and row.id == current_row_id:
            continue
        if row.name:
            taken.add(row.name)

    if base not in taken:
        return base

    counter = 2
    candidate = f"{base} ({counter})"
    while candidate in taken:
        counter += 1
        candidate = f"{base} ({counter})"
    return candidate


def _serialize(row: Optional[DBApp], project_id: str) -> Dict[str, Any]:
    """Public view of a project's publish state."""
    if row is None:
        return {
            "published": False,
            "public": False,
            "db_app_id": None,
            "name": None,
            "url": None,
        }

    metadata = row.app_metadata or {}
    if not isinstance(metadata, dict):
        metadata = {}

    return {
        "published": bool(metadata.get(PUBLISHED_KEY)),
        "public": bool(metadata.get(PUBLIC_KEY)),
        "db_app_id": row.id,
        "name": row.name,
        "url": row.url,
    }


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
def build_app_publish_router(router: APIRouter) -> None:
    """Register the publish endpoints on the Apps Studio router."""

    @router.get("/apps/{project_id}/publish")
    async def get_publish_status(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """Whether this project is published, and who may publish it."""
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _owner_of,
        )

        discussion = _load_project_for_any_user(project_id, current_user)
        owner = _owner_of(discussion)
        is_admin = bool(getattr(current_user, "is_admin", False))
        can_publish = owner == current_user.username or is_admin
        row = _find_row_for_project(db, project_id)

        return {
            **_serialize(row, project_id),
            "can_publish": can_publish,
            "is_admin": is_admin,
        }

    @router.post("/apps/{project_id}/publish")
    async def publish_app(
        project_id: str,
        payload: PublishPayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """
        Publish (or refresh) the registry row of a project.

        Files are not copied: the row points at the project and the app keeps
        being served from its own sub-path.
        """
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _materialize_files,
            _owner_of,
            _read_settings,
            app_serve_url,
        )
        from backend.routers.apps_studio_icon import app_icon_data_uri

        discussion = _load_project_for_any_user(project_id, current_user)
        owner = _owner_of(discussion)
        is_admin = bool(getattr(current_user, "is_admin", False))

        if owner != current_user.username and not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Only the app owner can publish this app.",
            )
        if payload.public and not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Only an administrator can publish an app for every user.",
            )

        settings = _read_settings(discussion)
        desired_name = (settings["title"] or settings["slug"] or "App").strip() or "App"

        row = _find_row_for_project(db, project_id)
        if row is None:
            # Generate the primary key explicitly: ``_unique_app_name`` needs the
            # row id before the object is flushed.
            row = DBApp(id=str(uuid.uuid4()))
            db.add(row)

        try:
            row.owner_user_id = current_user.id
            row.name = _unique_app_name(db, current_user.id, desired_name, row.id)
            row.description = settings["description"] or None
            row.url = app_serve_url(owner, settings["slug"])
            # Publish the app's icon so the "Running Apps" menu shows it. The icon
            # is read from its file (icon.png / icon.svg) into a data URI, falling
            # back to an explicit settings["icon"] carried from a zoo install.
            try:
                _root = _materialize_files(owner, discussion, project_id)
            except Exception:
                _root = None
            row.icon = app_icon_data_uri(_root, settings)
            row.version = settings["version"] or "1.0.0"
            # Never True: this flag means "installed from the Apps Zoo".
            row.is_installed = False
            row.active = True
            row.status = "running"
            row.type = "system" if payload.public else "user"

            metadata = row.app_metadata if isinstance(row.app_metadata, dict) else {}
            metadata = dict(metadata)
            metadata.update(
                {
                    PUBLISHED_KEY: True,
                    PUBLIC_KEY: bool(payload.public),
                    "studio_discussion_id": project_id,
                    "studio_owner": owner,
                    "studio_slug": settings["slug"],
                    "studio_entry": settings["entry"],
                    "studio_title": settings["title"],
                }
            )
            row.app_metadata = metadata

            db.commit()
            db.refresh(row)
        except HTTPException:
            db.rollback()
            raise
        except Exception as exc:
            trace_exception(exc)
            db.rollback()
            raise HTTPException(status_code=500, detail=f"Publishing failed: {exc}")

        return _serialize(row, project_id)

    @router.delete("/apps/{project_id}/publish")
    async def unpublish_app(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """Remove a project's registry row, taking it out of the menus."""
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _owner_of,
        )

        discussion = _load_project_for_any_user(project_id, current_user)
        owner = _owner_of(discussion)
        is_admin = bool(getattr(current_user, "is_admin", False))

        if owner != current_user.username and not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Only the app owner can unpublish this app.",
            )

        row = _find_row_for_project(db, project_id)
        if row is not None:
            try:
                db.delete(row)
                db.commit()
            except Exception as exc:
                trace_exception(exc)
                db.rollback()
                raise HTTPException(
                    status_code=500,
                    detail=f"Could not unpublish this app: {exc}",
                )

        return _serialize(None, project_id)