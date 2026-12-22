
# backend/routers/extensions/app_utils.py
"""
Installation, synchronisation and lifecycle helpers for platform extensions.

Two very different kinds of extension coexist here:

* **Apps** are plain HTML/CSS/JS bundles that live in the **Apps Studio**. They
  are served by the platform's single HTTP server on a per-app sub-path
  (``/api/apps-studio/serve/<owner>/<slug>/``) and therefore own **no process
  and no port**. Their files live in the artefact store of the project's
  discussion, which gives them versioning and history for free.
* **MCPs** are real servers. They are spawned as subprocesses on a dedicated
  port and must be started and stopped explicitly.

Everything in this module that looks like "app lifecycle" is therefore a
bookkeeping operation (status flag, file materialisation, zoo re-sync) rather
than process supervision.
"""
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil
import yaml
from ascii_colors import ASCIIColors, trace_exception
from filelock import FileLock, Timeout
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.config import (
    APP_DATA_DIR,
    APPS_ROOT_PATH,
    APPS_ZOO_ROOT_PATH,
    MCPS_ROOT_PATH,
    MCPS_ZOO_ROOT_PATH,
)
from backend.db import get_db
from backend.db.models.api_key import OpenAIAPIKey
from backend.db.models.db_task import DBTask
from backend.db.models.service import App as DBApp
from backend.db.models.user import User as DBUser
from backend.models import AppPublic, TaskInfo
from backend.security import generate_api_key, hash_api_key
from backend.session import reload_lollms_client_mcp, user_sessions
from backend.settings import settings
from backend.task_manager import Task, task_manager
from backend.utils import find_next_available_port, get_accessible_host
from backend.zoo_cache import force_build_full_cache, get_all_items, refresh_repo_cache

open_log_files: Dict[str, Any] = {}

SYNC_LOCK_PATH = APP_DATA_DIR / "sync_installations.lock"
SYNC_LOCK_TIMEOUT = 300

MCP_PORT_START = 9601

# Files never imported from an app folder into its project (runtime artefacts).
_APP_IMPORT_EXCLUDES = {
    "app.log", "log.log", "config.yaml", ".env", ".env.example",
    "description.yaml", "requirements.txt",
}
_APP_IMPORT_SKIP_DIRS = {"venv", "__pycache__", ".git", "node_modules", ".pytest_cache"}

_ITEM_TYPE_KEY = "item_type"


# --------------------------------------------------------------------------- #
# Serialisation
# --------------------------------------------------------------------------- #
def _app_studio_metadata(app_metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Studio linkage stored on the DB row (discussion id / owner / slug / entry)."""
    return {
        "studio_discussion_id": app_metadata.get("studio_discussion_id"),
        "studio_owner": app_metadata.get("studio_owner"),
        "studio_slug": app_metadata.get("studio_slug"),
        "studio_entry": app_metadata.get("studio_entry"),
    }


def app_public_url(app_metadata: Dict[str, Any]) -> Optional[str]:
    """Sub-path URL of an app served by the Apps Studio, or None if unlinked."""
    owner = app_metadata.get("studio_owner")
    slug = app_metadata.get("studio_slug")
    if not owner or not slug:
        return None
    return f"/api/apps-studio/serve/{owner}/{slug}/"


def serialize_app_to_public(app: DBApp, db: Session) -> dict:
    """Serialise a DB row into the API view model used by every admin screen."""
    accessible_host = get_accessible_host()
    app_metadata = app.app_metadata if isinstance(app.app_metadata, dict) else {}
    item_type = app_metadata.get(_ITEM_TYPE_KEY, "app")

    public_model = AppPublic.model_validate(app, from_attributes=True)
    public_model.owner_username = app.owner.username if app.owner else "System"
    public_model.item_type = item_type
    public_model.studio_project_id = app_metadata.get("studio_discussion_id")

    if item_type == "app":
        # Apps have no process and no port. They are reachable whenever they
        # have a studio serve linkage: either an app installed from the Zoo
        # (``is_installed == True``) or a *published* studio app, which is
        # served live from its own sub-path and therefore deliberately keeps
        # ``is_installed == False`` (that flag means "installed from the Zoo").
        # Without the studio-linkage branch a published app would report no URL
        # and a "stopped" status, so the user menu would silently drop it.
        studio_url = app_public_url(app_metadata)
        is_reachable = bool(app.is_installed or studio_url)
        public_model.port = None
        public_model.url = studio_url if is_reachable else None
        public_model.status = "running" if is_reachable else "stopped"
    elif app.is_installed and app.status == "running" and app.port:
        public_model.url = f"http://{accessible_host}:{app.port}/mcp"

    try:
        item_path = get_installed_app_path(db, app.id)
        public_model.has_config_schema = (item_path / "config.schema.json").exists()
        public_model.has_dot_env_config = (
            (item_path / ".env").exists() or (item_path / ".env.example").exists()
        )
    except Exception:
        public_model.has_config_schema = False
        public_model.has_dot_env_config = False

    return public_model.model_dump(mode="json")


def to_task_info(db_task: DBTask) -> TaskInfo:
    if not db_task:
        return None
    return TaskInfo(
        id=db_task.id, name=db_task.name, description=db_task.description,
        status=db_task.status, progress=db_task.progress,
        logs=[log for log in (db_task.logs or [])], result=db_task.result, error=db_task.error,
        created_at=db_task.created_at, started_at=db_task.started_at,
        updated_at=db_task.updated_at, completed_at=db_task.completed_at,
        file_name=db_task.file_name, total_files=db_task.total_files,
        owner_username=db_task.owner.username if db_task.owner else "System",
    )


def get_all_zoo_metadata() -> Dict[str, Any]:
    all_items_dict = {}
    for item in get_all_items("app") + get_all_items("mcp"):
        all_items_dict[item["name"]] = item
    return all_items_dict


# --------------------------------------------------------------------------- #
# Path / identity helpers
# --------------------------------------------------------------------------- #
def get_installed_app_path(db: Session, app_id: str) -> Path:
    app = db.query(DBApp).filter(DBApp.id == app_id, DBApp.is_installed == True).first()
    if not app or not app.folder_name:
        raise FileNotFoundError("Installed app not found or is corrupted.")

    if (app.app_metadata or {}).get(_ITEM_TYPE_KEY) == "mcp":
        return MCPS_ROOT_PATH / app.folder_name
    if (MCPS_ROOT_PATH / app.folder_name).exists():
        return MCPS_ROOT_PATH / app.folder_name
    return APPS_ROOT_PATH / app.folder_name


def generate_unique_client_id(db: Session, model_class, name: str) -> str:
    base_slug = re.sub(r"[^a-z0-9_]+", "", name.lower().replace(" ", "_"))
    client_id = base_slug
    counter = 1
    while db.query(model_class).filter(model_class.client_id == client_id).first():
        client_id = f"{base_slug}_{counter}"
        counter += 1
    return client_id


def _next_mcp_port(db: Session, reserved: set | None = None) -> int:
    """Lowest free port not already claimed by an MCP row nor by this batch."""
    reserved = reserved or set()
    used = {
        row[0]
        for row in db.query(DBApp.port).filter(DBApp.port.isnot(None)).all()
        if row[0]
    }
    candidate = MCP_PORT_START
    while candidate in used or candidate in reserved:
        candidate += 1
    try:
        return find_next_available_port(candidate)
    except Exception:
        return candidate


def _default_admin_username(db: Session) -> Optional[str]:
    admin = db.query(DBUser).filter(DBUser.is_admin.is_(True)).order_by(DBUser.id).first()
    return admin.username if admin else None


def _read_description(item_path: Path) -> Dict[str, Any]:
    desc_path = item_path / "description.yaml"
    if not desc_path.exists():
        return {}
    try:
        with open(desc_path, "r", encoding="utf-8") as handle:
            return yaml.safe_load(handle) or {}
    except Exception as exc:
        trace_exception(exc)
        return {}


def _icon_base64(item_path: Path) -> Optional[str]:
    icon_path = next(
        (p for p in [item_path / "assets" / "logo.png", item_path / "icon.png"] if p.exists()),
        None,
    )
    if not icon_path:
        return None
    try:
        return f"data:image/png;base64,{base64.b64encode(icon_path.read_bytes()).decode()}"
    except OSError:
        return None


# --------------------------------------------------------------------------- #
# Apps Studio linkage
# --------------------------------------------------------------------------- #
def _import_app_into_studio(
    task: Task,
    username: str,
    item_name: str,
    source_dir: Path,
    description: str,
    version: Optional[str],
    repository: Optional[str],
    folder_name: str,
    entry: str = "index.html",
    existing_project_id: Optional[str] = None,
    icon: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create (or refresh) the Apps Studio project backing an installed app.

    Returns the studio linkage dict that is persisted on the DB row's metadata.
    """
    from backend.routers.apps_studio import (
        _bump_files_rev,
        _materialize_files,
        _write_settings,
        create_app_project,
        sync_project_from_directory,
    )

    if not icon:
        icon = _icon_base64(Path(source_dir))

    if existing_project_id:
        project_id = existing_project_id
        task.log(f"Refreshing studio project {project_id} from '{source_dir}'.")
    else:
        created = create_app_project(
            username=username,
            title=item_name,
            entry=entry,
            description=description,
            source="zoo",
            zoo_repository=repository,
            zoo_folder=folder_name,
            version=version,
            icon=icon,
        )
        project_id = created["id"]
        task.log(f"Created studio project {project_id} for '{item_name}'.")

    overrides: Dict[str, Any] = {}
    if icon:
        overrides["icon"] = icon

    imported = sync_project_from_directory(
        username=username,
        project_id=project_id,
        source_dir=source_dir,
        author=username,
        settings_overrides=overrides or None,
    )
    task.log(f"Imported {imported} file(s) into the app project.")

    from backend.routers.apps_studio import _load_project, _read_settings

    discussion = _load_project(username, project_id)
    project_settings = _read_settings(discussion)
    # ``sync_project_from_directory`` rewrites settings from the source tree, so
    # the icon must be stamped afterwards — otherwise a refresh would blank a
    # project's icon every time the upstream app is re-synced.
    if icon and project_settings.get("icon") != icon:
        project_settings["icon"] = icon
        _bump_files_rev(project_settings)
        _write_settings(discussion, project_settings)
        discussion.commit()
        _materialize_files(username, discussion, project_id, force=True)
    return {
        "studio_discussion_id": project_id,
        "studio_owner": username,
        "studio_slug": project_settings["slug"],
        "studio_entry": project_settings["entry"] or entry,
    }


def _iter_app_source_files(source_dir: Path) -> List[Path]:
    files: List[Path] = []
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            relative = path.relative_to(source_dir)
        except ValueError:
            continue
        if any(part in _APP_IMPORT_SKIP_DIRS for part in relative.parts):
            continue
        if relative.as_posix() in _APP_IMPORT_EXCLUDES:
            continue
        files.append(path)
    return files


def _copy_app_static_files(source_dir: Path, destination: Path, task: Optional[Task] = None) -> int:
    """Mirror the app's files onto disk (kept for config/env inspection APIs)."""
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for path in _iter_app_source_files(source_dir):
        relative = path.relative_to(source_dir)
        target = destination / relative
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            copied += 1
        except OSError as exc:
            if task:
                task.log(f"Skipped '{relative}': {exc}", "WARNING")
    return copied


def _detect_entry(source_dir: Path, item_info: Dict[str, Any]) -> str:
    configured = item_info.get("entry") or item_info.get("main")
    if isinstance(configured, str) and (source_dir / configured).is_file():
        return configured
    for candidate in ("index.html", "dist/index.html", "static/index.html", "public/index.html"):
        if (source_dir / candidate).is_file():
            return candidate
    return "index.html"


# --------------------------------------------------------------------------- #
# Filesystem <-> DB synchronisation
# --------------------------------------------------------------------------- #
def synchronize_filesystem_and_db(db: Session) -> Dict[str, int]:
    """
    Reconcile installed folders with their database rows.

    * ghost installations (folder without a row) are repaired into a row, and
      app ghosts additionally get an Apps Studio project,
    * orphaned rows (row without a folder) are deleted,
    * ``item_type`` is corrected from the folder's real location.
    """
    ASCIIColors.info("Attempting to acquire synchronization lock.")
    lock = FileLock(str(SYNC_LOCK_PATH), timeout=SYNC_LOCK_TIMEOUT)

    try:
        with lock:
            ASCIIColors.info("Synchronization lock acquired.")
            fixed_ghosts = 0
            removed_orphans = 0
            corrected_types = 0
            reserved_ports: set = set()

            APPS_ROOT_PATH.mkdir(exist_ok=True, parents=True)
            MCPS_ROOT_PATH.mkdir(exist_ok=True, parents=True)

            installed_folders = {
                "app": {f.name for f in APPS_ROOT_PATH.iterdir() if f.is_dir()},
                "mcp": {f.name for f in MCPS_ROOT_PATH.iterdir() if f.is_dir()},
            }
            db_folder_names = {
                row[0]
                for row in db.query(DBApp.folder_name)
                .filter(DBApp.is_installed == True, DBApp.folder_name.isnot(None))
                .all()
            }

            admin_username = _default_admin_username(db)

            for item_type, folders in installed_folders.items():
                ghost_folders = folders - db_folder_names
                if not ghost_folders:
                    ASCIIColors.green(f"No ghost installations found for type: {item_type.upper()}")
                    continue

                ASCIIColors.yellow(
                    f"Found {len(ghost_folders)} ghost installation(s) for {item_type.upper()}."
                )
                root_path = APPS_ROOT_PATH if item_type == "app" else MCPS_ROOT_PATH

                for folder_name in ghost_folders:
                    item_path = root_path / folder_name
                    item_info = _read_description(item_path)
                    if not item_info:
                        ASCIIColors.yellow(
                            f"  - SKIPPING '{folder_name}': no description.yaml, cannot repair."
                        )
                        continue

                    item_name = item_info.get("name", folder_name)
                    duplicate = (
                        db.query(DBApp)
                        .filter(
                            func.lower(DBApp.name) == func.lower(item_name),
                            DBApp.is_installed == True,
                        )
                        .first()
                    )
                    if duplicate:
                        ASCIIColors.yellow(
                            f"  - SKIPPING '{folder_name}': '{item_name}' is already installed."
                        )
                        continue

                    try:
                        ASCIIColors.cyan(
                            f"  - REPAIRING '{folder_name}' as {item_type.upper()}."
                        )
                        metadata = dict(item_info)
                        metadata[_ITEM_TYPE_KEY] = item_type
                        metadata["folder_name"] = folder_name

                        port = None
                        if item_type == "mcp":
                            port = _next_mcp_port(db, reserved_ports)
                            reserved_ports.add(port)

                        app_row = DBApp(
                            name=item_name,
                            client_id=generate_unique_client_id(db, DBApp, item_name),
                            folder_name=folder_name,
                            icon=_icon_base64(item_path),
                            is_installed=True,
                            status="stopped" if item_type == "mcp" else "running",
                            port=port,
                            autostart=False,
                            version=str(item_info.get("version", "N/A")),
                            author=item_info.get("author"),
                            description=item_info.get("description"),
                            category=item_info.get("category"),
                            tags=item_info.get("tags"),
                            app_metadata=metadata,
                        )
                        db.add(app_row)
                        db.flush()

                        if item_type == "app" and admin_username:
                            linkage = _import_app_into_studio(
                                task=_NullTask(),
                                username=admin_username,
                                item_name=item_name,
                                source_dir=item_path,
                                description=item_info.get("description") or "",
                                version=str(item_info.get("version", "N/A")),
                                repository=None,
                                folder_name=folder_name,
                                entry=_detect_entry(item_path, item_info),
                            )
                            metadata.update(linkage)
                            app_row.app_metadata = dict(metadata)
                        fixed_ghosts += 1
                    except Exception as exc:
                        ASCIIColors.error(f"  - FAILED to repair '{folder_name}': {exc}")
                        traceback.print_exc()

            # --- Orphaned rows ---
            orphaned: List[DBApp] = []
            for item in db.query(DBApp).filter(DBApp.is_installed == True).all():
                if not item.folder_name:
                    orphaned.append(item)
                    continue
                if isinstance(item.app_metadata, str):
                    try:
                        item.app_metadata = json.loads(item.app_metadata)
                    except Exception:
                        item.app_metadata = {}
                item_type = (item.app_metadata or {}).get(_ITEM_TYPE_KEY, "app")
                root_path = APPS_ROOT_PATH if item_type == "app" else MCPS_ROOT_PATH
                if not (root_path / item.folder_name).exists():
                    orphaned.append(item)

            if orphaned:
                ASCIIColors.yellow(f"Removing {len(orphaned)} orphaned record(s).")
            for item in orphaned:
                ASCIIColors.cyan(f"  - REMOVING orphan record: '{item.name}'")
                db.delete(item)
                removed_orphans += 1

            # --- item_type correction ---
            for item in (
                db.query(DBApp)
                .filter(DBApp.is_installed == True, DBApp.folder_name.isnot(None))
                .all()
            ):
                expected = None
                if (APPS_ROOT_PATH / item.folder_name).exists():
                    expected = "app"
                elif (MCPS_ROOT_PATH / item.folder_name).exists():
                    expected = "mcp"
                if not expected:
                    continue
                metadata = item.app_metadata or {}
                if metadata.get(_ITEM_TYPE_KEY) != expected:
                    ASCIIColors.yellow(
                        f"  - CORRECTING type for '{item.name}': -> '{expected}'."
                    )
                    metadata[_ITEM_TYPE_KEY] = expected
                    item.app_metadata = metadata
                    corrected_types += 1

            db.commit()
            ASCIIColors.info("Synchronization complete. Releasing lock.")
            return {
                "fixed_ghost_installations": fixed_ghosts,
                "removed_orphaned_records": removed_orphans,
                "corrected_item_types": corrected_types,
            }
    except Timeout:
        ASCIIColors.warning(
            f"Could not acquire the sync lock within {SYNC_LOCK_TIMEOUT}s. Skipping."
        )
        return {
            "message": "Synchronization skipped: another process is running it.",
            "fixed_ghost_installations": 0,
            "removed_orphaned_records": 0,
            "corrected_item_types": 0,
        }
    except Exception as exc:
        ASCIIColors.error(f"Error during synchronization: {exc}")
        traceback.print_exc()
        db.rollback()
        raise


class _NullTask:
    """Minimal Task stand-in so shared helpers can run outside the task manager."""

    def log(self, *args, **kwargs):
        return None

    def set_progress(self, *args, **kwargs):
        return None

    def set_description(self, *args, **kwargs):
        return None


def sync_installs_task(task: Task) -> Dict[str, Any]:
    task.log("Starting synchronization of installed items with the database.")
    task.set_progress(5)
    with task.db_session_factory() as db:
        results = synchronize_filesystem_and_db(db)
    task.set_progress(100)
    task.log("Synchronization complete.")
    return {"message": "Sync complete.", **results}


# --------------------------------------------------------------------------- #
# Broken installation repair
# --------------------------------------------------------------------------- #
def _purge_broken_task(task: Task, item_type: str, folder_name: str) -> Dict[str, str]:
    task.log(f"Starting purge of broken installation: {folder_name} ({item_type})")
    root_path = APPS_ROOT_PATH if item_type == "app" else MCPS_ROOT_PATH
    folder_path = root_path / folder_name

    if not folder_path.exists():
        task.log(f"Folder '{folder_path}' does not exist. Nothing to purge.", "WARNING")
        task.set_progress(100)
        return {"message": "Folder already gone."}

    try:
        shutil.rmtree(folder_path)
        task.log(f"Deleted folder: {folder_path}", "INFO")
    except Exception as exc:
        task.log(f"Failed to delete '{folder_path}': {exc}", "ERROR")
        raise

    with task.db_session_factory() as db:
        try:
            record = (
                db.query(DBApp)
                .filter(DBApp.folder_name == folder_name, DBApp.is_installed == True)
                .first()
            )
            if record:
                db.delete(record)
                db.commit()
                task.log(f"Removed the orphaned database record for '{folder_name}'.", "INFO")
        except Exception as exc:
            task.log(f"Could not remove the DB record for '{folder_name}': {exc}", "WARNING")
            db.rollback()

    task.set_progress(100)
    return {"message": f"Purge of '{folder_name}' complete."}


def _fix_broken_task(task: Task, item_type: str, folder_name: str) -> Dict[str, str]:
    task.log(f"Attempting to fix broken installation: {folder_name} ({item_type})")
    root_path = APPS_ROOT_PATH if item_type == "app" else MCPS_ROOT_PATH
    item_path = root_path / folder_name

    item_info = _read_description(item_path)
    if not item_info:
        raise FileNotFoundError(f"Cannot fix '{folder_name}': description.yaml is missing.")

    with task.db_session_factory() as db:
        try:
            item_name = item_info.get("name", folder_name)
            record = (
                db.query(DBApp)
                .filter(
                    func.lower(DBApp.name) == func.lower(item_name),
                    DBApp.is_installed == True,
                )
                .first()
            )
            if not record:
                record = DBApp()
                db.add(record)
            else:
                task.log(f"Updating the existing record for '{item_name}'.", "INFO")

            metadata = dict(item_info)
            metadata[_ITEM_TYPE_KEY] = item_type
            metadata["folder_name"] = folder_name

            if item_type == "mcp" and not record.port:
                record.port = _next_mcp_port(db)
                task.log(f"Assigned port {record.port} to '{item_name}'.", "INFO")

            if not record.client_id:
                record.client_id = generate_unique_client_id(db, DBApp, item_name)

            record.name = item_name
            record.folder_name = folder_name
            record.icon = _icon_base64(item_path)
            record.is_installed = True
            record.status = "stopped" if item_type == "mcp" else "running"
            record.autostart = False
            record.version = str(item_info.get("version", "N/A"))
            record.author = item_info.get("author")
            record.description = item_info.get("description")
            record.category = item_info.get("category")
            record.tags = item_info.get("tags")

            if item_type == "app":
                owner = _default_admin_username(db)
                if not owner:
                    raise ValueError("No administrator account exists to own the app project.")
                db.flush()
                linkage = _import_app_into_studio(
                    task=task,
                    username=owner,
                    item_name=item_name,
                    source_dir=item_path,
                    description=item_info.get("description") or "",
                    version=str(item_info.get("version", "N/A")),
                    repository=metadata.get("repository"),
                    folder_name=folder_name,
                    entry=_detect_entry(item_path, item_info),
                    existing_project_id=metadata.get("studio_discussion_id"),
                )
                metadata.update(linkage)

            record.app_metadata = metadata
            db.commit()
            task.set_progress(100)
            task.log(f"Fixed installation for '{item_name}'.")
            return {"message": "Fix successful."}
        except Exception as exc:
            db.rollback()
            task.log(f"Failed to fix '{folder_name}': {exc}", "ERROR")
            raise


# --------------------------------------------------------------------------- #
# Startup cleanup / autostart
# --------------------------------------------------------------------------- #
def _backfill_legacy_apps_into_studio(db_session: Session) -> None:
    """
    Convert apps installed under the retired per-port model into Apps Studio
    projects.

    Historic rows are installed and flagged ``item_type == 'app'`` but carry no
    ``studio_discussion_id``: they were served by their own subprocess on a
    dedicated port. Their files already sit in the installation folder, so we
    import them into a fresh studio project and record the linkage. Failures are
    logged and skipped — one broken legacy app must not block boot.
    """
    legacy = (
        db_session.query(DBApp)
        .filter(DBApp.is_installed == True)
        .all()
    )

    for app in legacy:
        metadata = app.app_metadata if isinstance(app.app_metadata, dict) else {}
        if metadata.get(_ITEM_TYPE_KEY, "app") != "app":
            continue
        if metadata.get("studio_discussion_id") and metadata.get("studio_owner"):
            continue

        owner = metadata.get("studio_owner") or _default_admin_username(db_session)
        if not owner:
            print(f"WARNING: Cannot convert app '{app.name}': no owner available.")
            continue

        try:
            source_dir = get_installed_app_path(db_session, app.id)
        except Exception as exc:
            print(f"WARNING: Cannot convert app '{app.name}': {exc}")
            continue
        if not source_dir.is_dir():
            print(f"WARNING: Cannot convert app '{app.name}': source folder missing.")
            continue

        description = _read_description(source_dir) or {}
        task = _NullTask()
        try:
            linkage = _import_app_into_studio(
                task=task,
                username=owner,
                item_name=app.name,
                source_dir=source_dir,
                description=app.description or description.get("description") or "",
                version=str(app.version or description.get("version") or "N/A"),
                repository=metadata.get("repository"),
                folder_name=app.folder_name or app.name,
                entry=_detect_entry(source_dir, description),
            )
        except Exception as exc:
            print(f"WARNING: Failed to convert app '{app.name}' to the Apps Studio: {exc}")
            continue

        app.app_metadata = {**metadata, **linkage, _ITEM_TYPE_KEY: "app"}
        app.url = app_public_url(app.app_metadata)
        app.port = None
        app.pid = None
        app.status = "running"
        db_session.commit()
        print(f"INFO: Converted app '{app.name}' into an Apps Studio project.")


def cleanup_and_autostart_apps() -> None:
    """Reset runtime state on boot and restart MCPs flagged for autostart."""
    lock = FileLock(str(APP_DATA_DIR / "startup.lock"), timeout=10)
    db_session = None
    try:
        with lock:
            db_session = next(get_db())
            installed = db_session.query(DBApp).filter(DBApp.is_installed == True).all()

            ports_in_db: Dict[int, List[str]] = {}
            for item in installed:
                if item.port is not None:
                    ports_in_db.setdefault(item.port, []).append(item.id)
            conflicting = {
                app_id
                for app_ids in ports_in_db.values()
                if len(app_ids) > 1
                for app_id in app_ids[1:]
            }

            reassigned: set = set()
            for item in installed:
                item_type = (item.app_metadata or {}).get(_ITEM_TYPE_KEY, "app")

                if item_type == "mcp" and item.pid:
                    _terminate_pid(item.pid, item.name)
                item.pid = None

                if item_type == "app":
                    # Apps are always available once installed: no process, no port.
                    item.port = None
                    item.status = "running"
                    continue

                if item.id in conflicting or item.port is None:
                    new_port = _next_mcp_port(db_session, reassigned)
                    if item.port != new_port:
                        print(f"INFO: Reassigned port for '{item.name}' to {new_port}.")
                        item.port = new_port
                    reassigned.add(new_port)
                else:
                    reassigned.add(item.port)

            db_session.commit()

            _backfill_legacy_apps_into_studio(db_session)

            for item in (
                db_session.query(DBApp)
                .filter(
                    DBApp.is_installed == True,
                    DBApp.autostart == True,
                )
                .all()
            ):
                if (item.app_metadata or {}).get(_ITEM_TYPE_KEY, "app") != "mcp":
                    continue
                task_manager.submit_task(
                    name=f"Start app: {item.name} ({item.id})",
                    target=start_app_task,
                    args=(item.id,),
                    description=f"Automatically starting '{item.name}' on server boot.",
                    owner_username=None,
                )
    except Timeout:
        print("INFO: Could not acquire the startup lock. Skipping autostart.")
    except Exception as exc:
        print(f"CRITICAL: Failed during app startup management: {exc}")
        traceback.print_exc()
        if db_session:
            db_session.rollback()
    finally:
        if db_session:
            db_session.close()


def _terminate_pid(pid: int, label: str) -> None:
    try:
        process = psutil.Process(pid)
        if process.status() != psutil.STATUS_ZOMBIE:
            process.terminate()
            process.wait(timeout=5)
            print(f"INFO: Terminated lingering process {pid} for '{label}'.")
    except psutil.NoSuchProcess:
        pass
    except Exception as exc:
        print(f"WARNING: Could not terminate process {pid} for '{label}': {exc}")


# --------------------------------------------------------------------------- #
# Start / stop / restart
# --------------------------------------------------------------------------- #
def start_app_task(task: Task, app_id: str) -> Dict[str, Any]:
    """
    Bring an installed item online.

    * **Apps** are already served by the platform, so starting one only
      re-materialises its files and flags it available.
    * **MCPs** are spawned as a subprocess on their dedicated port.
    """
    db_session = next(get_db())
    app = None
    process = None
    log_file_handle = None
    try:
        app = db_session.query(DBApp).filter(DBApp.id == app_id).first()
        if not app:
            raise ValueError("Installed app metadata not found.")
        app_path = get_installed_app_path(db_session, app_id)
        item_type = (app.app_metadata or {}).get(_ITEM_TYPE_KEY, "app")

        if item_type == "app":
            _refresh_app_runtime_state(task, db_session, app, app_path)
            task.set_progress(100)
            task.log(f"App '{app.name}' is available in the Apps Studio.")
            return {
                "success": True,
                "message": f"App '{app.name}' is served by the Apps Studio.",
                "item_type": item_type,
                "updated_app": serialize_app_to_public(app, db_session),
            }

        if app.pid:
            _terminate_pid(app.pid, app.name)
            app.pid = None

        target_port = app.port if (app.port and app.port >= 1024) else MCP_PORT_START
        try:
            free_port = find_next_available_port(target_port)
            if free_port != app.port:
                task.log(
                    f"Port {app.port or 'None'} was unavailable; using {free_port}.",
                    "WARNING",
                )
                app.port = free_port
                db_session.commit()
        except Exception as port_err:
            task.log(f"Warning during port validation: {port_err}", "WARNING")

        log_file_path = app_path / "app.log"
        log_file_handle = open(log_file_path, "w", encoding="utf-8", buffering=1)

        venv_path = app_path / "venv"
        python_executable = (
            venv_path / ("Scripts" if sys.platform == "win32" else "bin")
            / ("python.exe" if sys.platform == "win32" else "python")
        )
        if not python_executable.exists():
            python_executable = venv_path / (
                "Scripts" if sys.platform == "win32" else "bin"
            ) / "python"

        main_server_host = settings.get("host", "0.0.0.0")
        host_to_bind = "0.0.0.0" if main_server_host in ["0.0.0.0", "::"] else "127.0.0.1"

        process_env = os.environ.copy()
        process_env["PYTHONUNBUFFERED"] = "1"
        process_env["PYTHONIOENCODING"] = "utf-8"
        process_env["PYTHONPATH"] = str(app_path) + os.pathsep + process_env.get("PYTHONPATH", "")

        env_file_path = app_path / ".env"
        if env_file_path.exists():
            _load_env_file(env_file_path, process_env, task)

        command_template = (app.app_metadata or {}).get("run_command")
        if command_template:
            command = [
                str(arg)
                .replace("{python_executable}", str(python_executable))
                .replace("{port}", str(app.port))
                .replace("{host}", host_to_bind)
                for arg in command_template
            ]
        else:
            server_script = "server.py" if (app_path / "server.py").exists() else "main.py"
            command = [str(python_executable), server_script, "--host", host_to_bind, "--port", str(app.port)]

        task.log(f"Executing start command: {' '.join(command)}")
        process = subprocess.Popen(
            command,
            cwd=str(app_path),
            stdout=log_file_handle,
            stderr=subprocess.STDOUT,
            env=process_env,
        )

        open_log_files[app.id] = log_file_handle
        task.process = process
        time.sleep(4)

        if process.poll() is not None:
            log_file_handle.flush()
            error_details = ""
            try:
                error_details = log_file_path.read_text(encoding="utf-8", errors="ignore").strip()
            except Exception:
                pass
            raise Exception(
                f"Application failed to start (exit code {process.poll()}).\n"
                f"{error_details or 'No output captured.'}"
            )

        app.pid = process.pid
        app.status = "running"
        app.url = f"http://{get_accessible_host()}:{app.port}/mcp"
        app.active = True
        db_session.commit()
        db_session.refresh(app, ["owner"])

        task.log(f"MCP '{app.name}' started. Reloading MCPs for active users.")
        active_users = list(user_sessions.keys())
        total_users = len(active_users)
        for index, username in enumerate(active_users):
            try:
                reload_lollms_client_mcp(username)
            except Exception as exc:
                task.log(f"Failed to reload MCPs for {username}: {exc}", "ERROR")
            if total_users:
                task.set_progress(90 + int(10 * (index + 1) / total_users))

        task.set_progress(100)
        return {
            "success": True,
            "message": f"MCP '{app.name}' started successfully.",
            "item_type": item_type,
            "updated_app": serialize_app_to_public(app, db_session),
        }
    except Exception as exc:
        task.log(f"Failed to start app: {exc}", level="CRITICAL")
        if app:
            app.status = "error"
            db_session.commit()
        if process and process.poll() is None:
            process.terminate()
        raise
    finally:
        if log_file_handle:
            log_file_handle.close()
        if app and app.id in open_log_files:
            del open_log_files[app.id]
        db_session.close()


def _load_env_file(env_file_path: Path, process_env: Dict[str, str], task: Task) -> None:
    try:
        for line in env_file_path.read_text(encoding="utf-8").splitlines():
            clean_line = line.strip()
            if clean_line and not clean_line.startswith("#") and "=" in clean_line:
                key, value = clean_line.split("=", 1)
                process_env[key.strip()] = value.strip().strip('"').strip("'")
    except Exception as exc:
        task.log(f"Warning: could not parse .env file: {exc}", "WARNING")


def _refresh_app_runtime_state(task: Task, db_session: Session, app: DBApp, app_path: Path) -> None:
    """Keep an app's served files in sync with its studio project."""
    metadata = app.app_metadata or {}
    project_id = metadata.get("studio_discussion_id")
    owner = metadata.get("studio_owner")

    if project_id and owner:
        try:
            from backend.routers.apps_studio import _load_project, _materialize_files

            discussion = _load_project(owner, project_id)
            _materialize_files(owner, discussion, project_id, force=True)
        except Exception as exc:
            task.log(f"Could not refresh the studio project files: {exc}", "WARNING")
    else:
        task.log("This app is not linked to an Apps Studio project.", "WARNING")

    app.status = "running"
    app.port = None
    app.pid = None
    if project_id and owner:
        app.url = app_public_url(metadata)
    db_session.commit()
    db_session.refresh(app, ["owner"])


def stop_app_task(task: Task, app_id: str) -> Dict[str, Any]:
    db_session = next(get_db())
    app = None
    try:
        app = db_session.query(DBApp).filter(DBApp.id == app_id, DBApp.is_installed == True).first()
        if not app:
            raise ValueError("Installed app not found.")

        item_type = (app.app_metadata or {}).get(_ITEM_TYPE_KEY, "app")
        if item_type == "app":
            raise ValueError(
                "Apps are served by the platform and cannot be stopped. "
                "Uninstall it to remove it from the Apps Studio."
            )

        if not app.pid:
            app.status = "stopped"
            db_session.commit()
            db_session.refresh(app, ["owner"])
            return {
                "success": True,
                "message": "App was already stopped.",
                "updated_app": serialize_app_to_public(app, db_session),
            }

        try:
            process = psutil.Process(app.pid)
            process.terminate()
            process.wait(timeout=5)
        except psutil.TimeoutExpired:
            process.kill()
        except psutil.NoSuchProcess:
            pass

        app.pid = None
        app.status = "stopped"
        db_session.commit()
        db_session.refresh(app, ["owner"])

        if app.id in open_log_files:
            open_log_files[app.id].close()
            del open_log_files[app.id]

        task.set_progress(100)
        return {
            "success": True,
            "message": f"MCP '{app.name}' stopped successfully.",
            "updated_app": serialize_app_to_public(app, db_session),
        }
    except Exception as exc:
        if app:
            app.status = "error"
            db_session.commit()
        raise
    finally:
        db_session.close()


def restart_app_task(task: Task, app_id: str) -> Dict[str, Any]:
    task.log("Starting app restart sequence...")
    task.set_progress(10)

    with task.db_session_factory() as db:
        app = db.query(DBApp).filter(DBApp.id == app_id).first()
        if not app:
            raise ValueError(f"App with ID {app_id} not found.")
        task.set_description(f"Restarting app: {app.name}")
        item_type = (app.app_metadata or {}).get(_ITEM_TYPE_KEY, "app")

    if item_type == "app":
        # Nothing to restart: re-materialise the served files instead.
        return start_app_task(task, app_id)

    stop_app_task(task, app_id)
    task.set_progress(50)
    task.log("Waiting 3 seconds before starting...")
    time.sleep(3)
    result = start_app_task(task, app_id)
    task.set_progress(100)
    task.log("App restart completed.")
    return result


# --------------------------------------------------------------------------- #
# Zoo repository pull
# --------------------------------------------------------------------------- #
def pull_repo_task(task: Task, repo_id: int, repo_model, root_path: Path, item_type: str) -> Dict[str, str]:
    db_session = next(get_db())
    repo = db_session.query(repo_model).filter(repo_model.id == repo_id).first()
    if not repo:
        raise ValueError("Repository not found.")

    try:
        if repo.type == "local":
            task.log(f"'{repo.name}' is a local folder. Rescanning for items...", "INFO")
            repo.last_pulled_at = datetime.datetime.now(datetime.timezone.utc)
            db_session.commit()
            refresh_repo_cache(repo.name, item_type)
            task.set_progress(100)
            return {"message": "Local folder rescanned successfully."}

        repo_path = root_path / repo.name
        command = ["git", "clone", repo.url, str(repo_path)] if not repo_path.exists() else ["git", "pull"]
        cwd = str(root_path) if not repo_path.exists() else str(repo_path)

        try:
            process = subprocess.Popen(
                command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8",
            )
            task.process = process
            for line in iter(process.stdout.readline, ""):
                if task.cancellation_event.is_set():
                    process.terminate()
                    break
                task.log(line.strip(), "GIT_STDOUT")
            process.wait()
            if process.returncode != 0:
                err_text = process.stderr.read().strip()
                if item_type == "skill":
                    task.log(f"Git sync notice: {err_text}. Seeding local skills.", "WARNING")
                    from backend.zoo_cache import ensure_skills_zoo_seeded

                    ensure_skills_zoo_seeded(repo_path)
                else:
                    raise Exception(f"Git operation failed. Stderr: {err_text}")
        except Exception as git_err:
            if item_type == "skill":
                task.log(f"Remote git sync skipped ({git_err}). Using local library.", "INFO")
                from backend.zoo_cache import ensure_skills_zoo_seeded

                ensure_skills_zoo_seeded(repo_path)
            else:
                raise

        repo.last_pulled_at = datetime.datetime.now(datetime.timezone.utc)
        db_session.commit()

        refresh_repo_cache(repo.name, item_type)
        force_build_full_cache()
        task.set_progress(100)
        return {"message": "Repository pulled successfully."}
    except Exception:
        repo.last_pulled_at = None
        db_session.commit()
        raise
    finally:
        db_session.close()


# --------------------------------------------------------------------------- #
# Installation
# --------------------------------------------------------------------------- #
def _generate_lollms_key_for_app(task: Task, item_name: str) -> Optional[str]:
    """Generate and store a dedicated API key for the @lollms bot, for an MCP."""
    task.log(f"Generating a new LOLLMS_KEY for '{item_name}'...")
    full_key, key_prefix = generate_api_key()

    with task.db_session_factory() as db_for_key:
        bot_user = db_for_key.query(DBUser).filter(DBUser.username == "lollms").first()
        if not bot_user:
            task.log("The @lollms system user was not found; cannot create an API key.", "ERROR")
            return None

        key_alias = f"App: {item_name}"
        if db_for_key.query(OpenAIAPIKey).filter_by(user_id=bot_user.id, alias=key_alias).first():
            task.log(f"An API key '{key_alias}' already exists; a duplicate may conflict.", "WARNING")

        db_for_key.add(
            OpenAIAPIKey(
                user_id=bot_user.id,
                alias=key_alias,
                key_prefix=key_prefix,
                key_hash=hash_api_key(full_key),
            )
        )
        db_for_key.commit()
        task.log(f"Created API key '{key_alias}' for the @lollms bot.", "INFO")

    return full_key


def _ensure_mcp_env(task: Task, dest_path: Path, item_name: str) -> None:
    """Create .env from .env.example and mint LOLLMS_KEY when required."""
    env_example_path = dest_path / ".env.example"
    env_path = dest_path / ".env"
    if not env_example_path.exists():
        return
    if not env_path.exists():
        shutil.copy(env_example_path, env_path)
        task.log(f"Created .env from .env.example for '{item_name}'.")

    try:
        lines = env_path.read_text("utf-8").splitlines()
    except OSError:
        return

    for line in lines:
        if line.strip().startswith("LOLLMS_KEY"):
            _, _, value = line.partition("=")
            if value.strip() and value.strip() not in ('""', "''"):
                return

    new_key = _generate_lollms_key_for_app(task, item_name)
    if not new_key:
        return

    updated: List[str] = []
    replaced = False
    for line in lines:
        if line.strip().startswith("LOLLMS_KEY"):
            updated.append(f'LOLLMS_KEY="{new_key}"')
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(f'\nLOLLMS_KEY="{new_key}"')
    env_path.write_text("\n".join(updated), encoding="utf-8")
    task.log("Generated and stored LOLLMS_KEY in the MCP's .env file.")


def _resolve_source_item_path(db_session: Session, repository: str, folder_name: str,
                              source_root_path: Path, repo_model) -> Path:
    if repo_model:
        repo = db_session.query(repo_model).filter_by(name=repository).first()
        if repo and repo.type == "local":
            return Path(repo.url) / folder_name
    return source_root_path / repository / folder_name


def install_item_task(
    task: Task,
    repository: str,
    folder_name: str,
    port: Optional[int],
    autostart: bool,
    source_root_path: Path,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Install one zoo item.

    Apps are imported into the Apps Studio (no venv, no port, no process);
    MCPs keep the subprocess + virtualenv installation flow.
    """
    from backend.db.models.service import AppZooRepository, MCPZooRepository

    with task.db_session_factory() as db_session:
        try:
            repo_model = None
            if source_root_path == APPS_ZOO_ROOT_PATH:
                repo_model = AppZooRepository
            elif source_root_path == MCPS_ZOO_ROOT_PATH:
                repo_model = MCPZooRepository

            source_item_path = _resolve_source_item_path(
                db_session, repository, folder_name, source_root_path, repo_model
            )
            if not source_item_path.exists():
                raise FileNotFoundError(f"Source directory not found at {source_item_path}")

            item_info = _read_description(source_item_path)
            if not item_info:
                raise FileNotFoundError("Metadata file (description.yaml) not found.")

            item_name = item_info.get("name", folder_name)
            is_mcp = source_root_path == MCPS_ZOO_ROOT_PATH
            dest_path = (MCPS_ROOT_PATH if is_mcp else APPS_ROOT_PATH) / folder_name

            if is_mcp:
                owner = username or _default_admin_username(db_session)
            else:
                owner = username or _default_admin_username(db_session)
            if not owner:
                raise ValueError("No user available to own the installed item.")

            metadata = dict(item_info)
            metadata[_ITEM_TYPE_KEY] = "mcp" if is_mcp else "app"
            metadata["repository"] = repository
            metadata["folder_name"] = folder_name

            # Re-installing an already installed zoo item must not create a
            # duplicate DB row (the ``(owner_user_id, name)`` constraint would
            # reject it) nor a second Apps Studio project. Find any existing
            # row linked to the same zoo source and refresh it in place.
            owner_row = (
                db_session.query(DBUser).filter(DBUser.username == owner).first()
                if owner else None
            )
            owner_user_id = owner_row.id if owner_row else None
            existing_app = None
            for candidate in db_session.query(DBApp).filter(DBApp.is_installed == True).all():
                cand_meta = candidate.app_metadata if isinstance(candidate.app_metadata, dict) else {}
                if (cand_meta.get("repository") == repository
                        and cand_meta.get("folder_name") == folder_name):
                    existing_app = candidate
                    break

            if is_mcp:
                task.log(f"Copying MCP files to '{dest_path}'.")
                shutil.copytree(source_item_path, dest_path, dirs_exist_ok=True)
                task.set_progress(20)
                _ensure_mcp_env(task, dest_path, item_name)
                task.set_progress(40)

                venv_path = dest_path / "venv"
                subprocess.run(
                    [sys.executable, "-m", "venv", str(venv_path)],
                    check=True, capture_output=True,
                )
                pip_executable = venv_path / ("Scripts" if sys.platform == "win32" else "bin") / "pip"
                requirements_path = dest_path / "requirements.txt"
                if requirements_path.exists():
                    subprocess.run(
                        [str(pip_executable), "install", "-r", str(requirements_path)],
                        check=True, capture_output=True,
                    )
                task.set_progress(80)
            else:
                task.log(f"Importing app '{item_name}' into the Apps Studio.")
                # Keep a plain copy on disk so the config/.env inspection APIs work.
                _copy_app_static_files(source_item_path, dest_path, task)
                task.set_progress(30)

                entry = _detect_entry(source_item_path, item_info)
                linkage = _import_app_into_studio(
                    task=task,
                    username=owner,
                    item_name=item_name,
                    source_dir=source_item_path,
                    description=item_info.get("description") or "",
                    version=str(item_info.get("version", "N/A")),
                    repository=repository,
                    folder_name=folder_name,
                    entry=entry,
                    existing_project_id=(
                        (existing_app.app_metadata or {}).get("studio_discussion_id")
                        if existing_app else None
                    ),
                )
                metadata.update(linkage)
                task.set_progress(80)

            if existing_app is not None:
                # Refresh the existing row in place (idempotent re-install).
                task.log(f"Updating the existing installation of '{item_name}'.")
                existing_app.name = item_name
                existing_app.folder_name = folder_name
                existing_app.icon = _icon_base64(dest_path) or _icon_base64(source_item_path) or existing_app.icon
                existing_app.is_installed = True
                existing_app.status = "stopped" if is_mcp else "running"
                existing_app.port = (port or existing_app.port or _next_mcp_port(db_session)) if is_mcp else None
                existing_app.autostart = bool(autostart) and is_mcp
                existing_app.version = str(item_info.get("version", "N/A"))
                existing_app.author = item_info.get("author")
                existing_app.description = item_info.get("description")
                existing_app.category = item_info.get("category")
                existing_app.tags = item_info.get("tags")
                existing_app.app_metadata = metadata
                existing_app.url = app_public_url(metadata) if not is_mcp else existing_app.url
                if owner_user_id and not existing_app.owner_user_id:
                    existing_app.owner_user_id = owner_user_id
                db_session.commit()
                db_session.refresh(existing_app)

                if is_mcp and autostart:
                    start_app_task(task, existing_app.id)

                task.log("Refreshing the Zoo cache after installation...")
                force_build_full_cache()
                task.set_progress(100)
                return {
                    "success": True,
                    "message": "Installation refreshed.",
                    "app_id": existing_app.id,
                    "item_type": metadata[_ITEM_TYPE_KEY],
                    "url": app_public_url(metadata) if not is_mcp else None,
                }

            new_app = DBApp(
                name=item_name,
                client_id=generate_unique_client_id(db_session, DBApp, item_name),
                folder_name=folder_name,
                icon=_icon_base64(dest_path) or _icon_base64(source_item_path),
                is_installed=True,
                status="stopped" if is_mcp else "running",
                port=None if not is_mcp else (port or _next_mcp_port(db_session)),
                autostart=bool(autostart) and is_mcp,
                version=str(item_info.get("version", "N/A")),
                author=item_info.get("author"),
                description=item_info.get("description"),
                category=item_info.get("category"),
                tags=item_info.get("tags"),
                app_metadata=metadata,
                url=app_public_url(metadata) if not is_mcp else None,
                owner_user_id=owner_user_id,
            )
            db_session.add(new_app)
            db_session.commit()
            db_session.refresh(new_app)

            if is_mcp and autostart:
                start_app_task(task, new_app.id)

            task.log("Refreshing the Zoo cache after installation...")
            force_build_full_cache()
            task.set_progress(100)
            return {
                "success": True,
                "message": "Installation successful.",
                "app_id": new_app.id,
                "item_type": metadata[_ITEM_TYPE_KEY],
                "url": app_public_url(metadata) if not is_mcp else None,
            }
        except Exception as exc:
            if isinstance(exc, subprocess.CalledProcessError):
                task.log(f"STDERR: {exc.stderr}", "ERROR")
            raise


# --------------------------------------------------------------------------- #
# Update
# --------------------------------------------------------------------------- #
def update_item_task(task: Task, app_id: str) -> Dict[str, Any]:
    """Re-sync an installed item from its zoo source (administrators only)."""
    db = next(get_db())
    app = db.query(DBApp).filter(DBApp.id == app_id).first()
    if not app:
        raise ValueError("App to update not found in database.")

    try:
        task.log("Starting update process...")
        metadata = app.app_metadata or {}
        item_type = metadata.get(_ITEM_TYPE_KEY, "app")
        repository = metadata.get("repository")
        folder_name = metadata.get("folder_name")

        if not repository or not folder_name:
            raise ValueError("Item metadata is missing repository/folder information.")

        source_root = APPS_ZOO_ROOT_PATH if item_type == "app" else MCPS_ZOO_ROOT_PATH
        source_path = source_root / repository / folder_name
        if not source_path.is_dir():
            raise FileNotFoundError(f"Source directory not found in zoo: {source_path}")

        installed_path = get_installed_app_path(db, app.id)
        task.set_progress(20)

        if item_type == "app":
            updated = _update_app_from_zoo(task, db, app, metadata, source_path, installed_path)
        else:
            updated = _update_mcp_from_zoo(task, db, app, source_path, installed_path)

        force_build_full_cache()
        task.set_progress(100)
        task.log("Update completed successfully.")
        db.refresh(app, ["owner"])
        return {
            "success": True,
            "message": "Update successful.",
            "item_type": item_type,
            "updated_app": serialize_app_to_public(app, db),
            **updated,
        }
    except Exception:
        db.rollback()
        traceback.print_exc()
        raise
    finally:
        db.close()


def _update_app_from_zoo(task: Task, db: Session, app: DBApp,
                         metadata: Dict[str, Any], source_path: Path,
                         installed_path: Path) -> Dict[str, Any]:
    """Refresh an app's studio project from its zoo folder."""
    owner = metadata.get("studio_owner") or _default_admin_username(db)
    if not owner:
        raise ValueError("No user available to own the app project.")

    item_info = _read_description(source_path)
    task.log(f"Re-importing app files from {source_path}.")
    _copy_app_static_files(source_path, installed_path, task)

    linkage = _import_app_into_studio(
        task=task,
        username=owner,
        item_name=item_info.get("name", app.name),
        source_dir=source_path,
        description=item_info.get("description") or app.description or "",
        version=str(item_info.get("version", app.version or "N/A")),
        repository=metadata.get("repository"),
        folder_name=metadata.get("folder_name"),
        entry=_detect_entry(source_path, item_info),
        existing_project_id=metadata.get("studio_discussion_id"),
    )

    merged = {**metadata, **item_info, **linkage}
    merged[_ITEM_TYPE_KEY] = "app"
    app.app_metadata = merged
    app.version = str(item_info.get("version", app.version))
    app.name = item_info.get("name", app.name)
    app.description = item_info.get("description", app.description)
    app.icon = _icon_base64(installed_path) or app.icon
    app.status = "running"
    app.port = None
    app.pid = None
    app.url = app_public_url(merged)
    db.commit()
    return {"url": app.url}


def _update_mcp_from_zoo(task: Task, db: Session, app: DBApp,
                         source_path: Path, installed_path: Path) -> Dict[str, Any]:
    """Replace an MCP's files, preserving its configuration and logs."""
    if app.status == "running":
        task.log("MCP is running, stopping it first...")
        stop_app_task(task, app.id)
        for _ in range(30):
            db.refresh(app)
            if app.status == "stopped":
                break
            time.sleep(1)
        else:
            raise Exception("Failed to stop the running MCP before update (timeout).")

    task.set_progress(10)
    env_path = installed_path / ".env"
    old_env_data = env_path.read_text(encoding="utf-8") if env_path.exists() else None
    config_path = installed_path / "config.yaml"
    config_data = config_path.read_text() if config_path.exists() else None
    log_path = installed_path / "app.log"
    log_data = log_path.read_text() if log_path.exists() else None

    task.log(f"Updating files from {source_path} to {installed_path}")
    task.set_progress(25)
    shutil.rmtree(installed_path)
    shutil.copytree(source_path, installed_path)

    if config_data:
        (installed_path / "config.yaml").write_text(config_data)
        task.log("Restored config.yaml.")
    if log_data:
        (installed_path / "app.log").write_text(log_data)
        task.log("Restored previous logs.")

    if old_env_data:
        _merge_env_file(task, app, installed_path, old_env_data)

    task.set_progress(50)
    task.log("Re-installing dependencies...")
    venv_path = installed_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv_path)], check=True, capture_output=True)
    pip_executable = venv_path / ("Scripts" if sys.platform == "win32" else "bin") / "pip"
    requirements_path = installed_path / "requirements.txt"
    if requirements_path.exists():
        subprocess.run(
            [str(pip_executable), "install", "-r", str(requirements_path)],
            check=True, capture_output=True,
        )

    item_info = _read_description(installed_path)
    merged = {**(app.app_metadata or {}), **item_info}
    merged[_ITEM_TYPE_KEY] = "mcp"
    app.version = str(item_info.get("version", app.version))
    app.app_metadata = merged
    db.commit()

    if app.autostart:
        task.log("Autostart is enabled, restarting the MCP...")
        return start_app_task(task, app.id)
    return {}


def _merge_env_file(task: Task, app: DBApp, installed_path: Path, old_env_data: str) -> None:
    """Merge the previous .env into the new .env.example (new keys adopted)."""
    new_env_example_path = installed_path / ".env.example"
    new_env_path = installed_path / ".env"
    if not new_env_example_path.exists():
        task.log("No new .env.example; restoring the previous .env.")
        new_env_path.write_text(old_env_data)
        return

    task.log("Merging the previous .env with the new .env.example...")
    old_vars = {
        line.split("=", 1)[0].strip(): "=".join(line.split("=", 1)[1:])
        for line in old_env_data.splitlines()
        if "=" in line and not line.strip().startswith("#")
    }
    with open(new_env_example_path, "r", encoding="utf-8") as example, \
            open(new_env_path, "w", encoding="utf-8") as final:
        for line in example:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                final.write(line)
                continue
            key = stripped.split("=", 1)[0].strip()
            if key in old_vars:
                final.write(f"{key}={old_vars[key]}\n")
            elif key == "LOLLMS_KEY":
                final.write(f'LOLLMS_KEY="{_generate_lollms_key_for_app(task, app.name) or ""}"\n')
            else:
                final.write(line)
