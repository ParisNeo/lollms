# backend/routers/extensions/__init__.py
import traceback
import re
import json
from typing import List, Optional, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from ascii_colors import ASCIIColors

from backend.db import get_db
from backend.db.models.service import MCP as DBMCP, App as DBApp
from backend.db.models.db_task import DBTask
from backend.db.models.user import User as DBUser
from backend.db.models.config import GlobalConfig
from backend.session import get_current_active_user, get_user_lollms_client, user_sessions, load_mcps, reload_lollms_client_mcp
from backend.models import (
    MCPCreate, MCPUpdate, MCPPublic, ToolInfo,
    AppCreate, AppUpdate, AppPublic,
    DiscussionToolsUpdate, DiscussionInfo, UserAuthDetails,
    TaskInfo
)
from backend.discussion import get_user_discussion
from backend.task_manager import task_manager, Task
from backend.utils import get_accessible_host
from ascii_colors import trace_exception

mcp_router = APIRouter(prefix="/api/mcps", tags=["Services"])
apps_router = APIRouter(prefix="/api/apps", tags=["Services"])
discussion_tools_router = APIRouter(prefix="/api/discussions", tags=["Services"])

# --- Caching Helpers for MCP Tools ---
def get_cached_tools(db: Session):
    config = db.query(GlobalConfig).filter(GlobalConfig.key == "cache_mcp_tools").first()
    if config:
        try:
            return json.loads(config.value).get("value")
        except: return None
    return None

def set_cached_tools(db: Session, tools: List[Any]):
    config = db.query(GlobalConfig).filter(GlobalConfig.key == "cache_mcp_tools").first()
    val = json.dumps({"value": tools, "type": "cache"})
    if config:
        config.value = val
    else:
        config = GlobalConfig(key="cache_mcp_tools", value=val, category="System Cache")
        db.add(config)
    db.commit()

def invalidate_tools_cache(db: Session):
    db.query(GlobalConfig).filter(GlobalConfig.key == "cache_mcp_tools").delete()
    db.commit()


def _generate_unique_client_id(db: Session, name: str) -> str:
    base_slug = re.sub(r'[^a-z0-9_]+', '', name.lower().replace(' ', '_'))
    client_id = base_slug
    counter = 1
    while True:
        exists_in_apps = db.query(DBApp).filter(DBApp.client_id == client_id).first()
        exists_in_mcps = db.query(DBMCP).filter(DBMCP.client_id == client_id).first()
        if not exists_in_apps and not exists_in_mcps:
            return client_id
        client_id = f"{base_slug}_{counter}"
        counter += 1

def _to_task_info(db_task: DBTask) -> TaskInfo:
    if not db_task: return None
    return TaskInfo(
        id=db_task.id, name=db_task.name, description=db_task.description,
        status=db_task.status, progress=db_task.progress,
        logs=[log for log in (db_task.logs or [])], result=db_task.result, error=db_task.error,
        created_at=db_task.created_at, started_at=db_task.started_at, completed_at=db_task.completed_at,
        file_name=db_task.file_name, total_files=db_task.total_files,
        owner_username=db_task.owner.username if db_task.owner else "System"
    )

def _reload_mcps_task(task: Task, username: str):
    task.log("Starting MCP client reload...")
    task.set_progress(20)
    try:
        reload_lollms_client_mcp(username)
        
        # Invalidate global cache too if needed, assuming admin might be triggering this
        with task.db_session_factory() as db:
            invalidate_tools_cache(db)

        task.log("Rebuilding client connections...")
        get_user_lollms_client(username)

        task.log("MCP client reloaded successfully.")
        task.set_progress(100)
        return {"message": "MCP client re-initialized."}
    except Exception as e:
        task.log(f"Error: {e}", level="ERROR")
        raise e

def _format_mcp_public(mcp: DBMCP) -> MCPPublic:
    return MCPPublic(
        id=mcp.id, name=mcp.name, client_id=mcp.client_id, url=mcp.url, icon=mcp.icon,
        active=mcp.active, type=mcp.type,
        authentication_type=mcp.authentication_type,
        authentication_key="********" if mcp.authentication_key else "",
        owner_username=mcp.owner.username if mcp.owner else "System",
        created_at=mcp.created_at, updated_at=mcp.updated_at,
        sso_redirect_uri=mcp.sso_redirect_uri,
        sso_user_infos_to_share=mcp.sso_user_infos_to_share or []
    )

@mcp_router.get("", response_model=List[MCPPublic])
def list_mcps(
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    all_mcps = []
    accessible_host = get_accessible_host()

    mcp_query = db.query(DBMCP).options(joinedload(DBMCP.owner))
    if not current_user.is_admin:
        mcp_query = mcp_query.filter(or_(DBMCP.owner_user_id == current_user.id, DBMCP.type == 'system'))
    
    for mcp in mcp_query.all():
        all_mcps.append(_format_mcp_public(mcp))

    app_query = db.query(DBApp).options(joinedload(DBApp.owner)).filter(DBApp.app_metadata['item_type'].as_string() == 'mcp')
    if not current_user.is_admin:
        app_query = app_query.filter(or_(DBApp.owner_user_id == current_user.id, DBApp.type == 'system'))

    for app in app_query.all():
        try:
            url = app.url
            if app.is_installed and app.status == 'running' and app.port:
                url = f"http://{accessible_host}:{app.port}/mcp"
            
            all_mcps.append(MCPPublic(
                id=app.id, name=app.name, client_id=app.client_id, url=url, icon=app.icon,
                active=app.active, type=app.type,
                authentication_type=app.authentication_type,
                authentication_key="********" if app.authentication_key else "",
                owner_username=app.owner.username if app.owner else "System",
                created_at=app.created_at, updated_at=app.updated_at,
                sso_redirect_uri=app.sso_redirect_uri,
                sso_user_infos_to_share=app.sso_user_infos_to_share or [],
                item_type='mcp'
            ))
        except Exception: continue
    return sorted(all_mcps, key=lambda m: m.name)

@mcp_router.post("", response_model=MCPPublic, status_code=201)
def create_mcp(
    mcp_data: MCPCreate,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    if mcp_data.type == 'system' and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can create system-level MCPs.")
    
    owner_id = current_user.id if mcp_data.type == 'user' else None

    if mcp_data.client_id:
        if db.query(DBMCP).filter(DBMCP.client_id == mcp_data.client_id).first() or \
           db.query(DBApp).filter(DBApp.client_id == mcp_data.client_id).first():
            raise HTTPException(status_code=409, detail=f"Client ID '{mcp_data.client_id}' is already in use.")
        client_id_to_set = mcp_data.client_id
    else:
        client_id_to_set = _generate_unique_client_id(db, mcp_data.name)

    mcp_dict = mcp_data.model_dump(exclude={"client_id"})
    new_mcp = DBMCP(**mcp_dict, client_id=client_id_to_set, owner_user_id=owner_id)
    db.add(new_mcp)
    try:
        db.commit()
        db.refresh(new_mcp, ["owner"])
        # Invalidate Cache
        invalidate_tools_cache(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An MCP with this name already exists.")
    
    try:
        reload_lollms_client_mcp(current_user.username)
        task_manager.submit_task(name=f"Refresh MCPs after Add", target=_reload_mcps_task, args=(current_user.username,), owner_username=current_user.username)
    except: pass

    return _format_mcp_public(new_mcp)

@mcp_router.put("/{mcp_id}", response_model=MCPPublic)
def update_mcp(
    mcp_id: str,
    mcp_update: MCPUpdate,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    mcp_db = db.query(DBMCP).filter(DBMCP.id == mcp_id).first()
    if not mcp_db:
        raise HTTPException(status_code=404, detail="MCP not found.")

    is_owner = mcp_db.owner_user_id == current_user.id
    if not is_owner and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to edit this MCP.")

    update_data = mcp_update.model_dump(exclude_unset=True)

    for key, value in update_data.items():
        setattr(mcp_db, key, value)
    
    try:
        db.commit()
        db.refresh(mcp_db, ["owner"])
        # Invalidate Cache
        invalidate_tools_cache(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An MCP with the new name already exists.")

    try:
        reload_lollms_client_mcp(current_user.username)
        task_manager.submit_task(name=f"Refresh MCPs after Update", target=_reload_mcps_task, args=(current_user.username,), owner_username=current_user.username)
    except: pass

    return _format_mcp_public(mcp_db)

@mcp_router.delete("/{mcp_id}", status_code=204)
def delete_mcp(
    mcp_id: str,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    mcp_db = db.query(DBMCP).filter(DBMCP.id == mcp_id).first()
    if not mcp_db:
        raise HTTPException(status_code=404, detail="MCP not found.")

    is_owner = mcp_db.owner_user_id == current_user.id
    if not is_owner and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to delete this MCP.")

    db.delete(mcp_db)
    db.commit()
    # Invalidate Cache
    invalidate_tools_cache(db)
    
    try:
        reload_lollms_client_mcp(current_user.username)
        task_manager.submit_task(name=f"Refresh MCPs after Delete", target=_reload_mcps_task, args=(current_user.username,), owner_username=current_user.username)
    except: pass

    return None

# --- APPS LOGIC (Consolidated) ---

def _format_app_public(app: DBApp) -> AppPublic:
    """Format an app row for the personal-extensions API.

    Delegates URL/port resolution to ``serialize_app_to_public`` in
    ``app_utils`` — the single place that knows apps have no port and are
    served from their Apps Studio sub-path while MCPs keep a port URL.
    """
    from backend.routers.extensions.app_utils import serialize_app_to_public

    payload = serialize_app_to_public(app, None)
    return AppPublic(**payload)

@apps_router.get("", response_model=List[AppPublic])
def list_apps(db: Session = Depends(get_db), current_user: UserAuthDetails = Depends(get_current_active_user)):
    # The ``apps`` table physically stores both apps and MCPs; the discriminator
    # is ``app_metadata['item_type']`` ("app" vs "mcp"), with an absent key
    # meaning "app" (see ``app_utils.serialize_app_to_public``). Published
    # studio apps write studio_* metadata WITHOUT an ``item_type`` key, so
    # requiring ``item_type == 'app'`` silently hid every published app from the
    # menu. Exclude only rows explicitly flagged as MCPs instead.
    query = db.query(DBApp).options(joinedload(DBApp.owner)).filter(
        or_(
            DBApp.app_metadata.is_(None),
            DBApp.app_metadata['item_type'].as_string().is_(None),
            DBApp.app_metadata['item_type'].as_string() != 'mcp',
        )
    )
    if not current_user.is_admin:
        query = query.filter(or_(DBApp.owner_user_id == current_user.id, DBApp.type == 'system'))
        
    apps_db = query.all()
    return [_format_app_public(app) for app in apps_db]

@apps_router.post("", response_model=AppPublic, status_code=201)
def create_app(app_data: AppCreate, db: Session = Depends(get_db), current_user: UserAuthDetails = Depends(get_current_active_user)):
    if app_data.type == 'system' and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can create system-level apps.")
    
    owner_id = current_user.id if app_data.type == 'user' else None
    
    if app_data.client_id:
        if db.query(DBMCP).filter(DBMCP.client_id == app_data.client_id).first() or \
           db.query(DBApp).filter(DBApp.client_id == app_data.client_id).first():
            raise HTTPException(status_code=409, detail=f"Client ID '{app_data.client_id}' is already in use.")
        client_id_to_set = app_data.client_id
    else:
        client_id_to_set = _generate_unique_client_id(db, app_data.name)

    new_app = DBApp(**app_data.model_dump(exclude={"client_id"}), client_id=client_id_to_set, owner_user_id=owner_id)
    db.add(new_app)
    try:
        db.commit()
        db.refresh(new_app, ["owner"])
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An app with this name already exists.")
    return _format_app_public(new_app)

@apps_router.put("/{app_id}", response_model=AppPublic)
def update_app(app_id: str, app_update: AppUpdate, db: Session = Depends(get_db), current_user: UserAuthDetails = Depends(get_current_active_user)):
    app_db = db.query(DBApp).filter(DBApp.id == app_id).first()
    if not app_db:
        raise HTTPException(status_code=404, detail="App not found.")
    
    is_owner = app_db.owner_user_id == current_user.id
    if not is_owner and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to edit this app.")

    update_data = app_update.model_dump(exclude_unset=True)
    item_type = (app_db.app_metadata or {}).get('item_type', 'app')

    # Apps are served by the platform (no process, no port); only MCPs own a port.
    if item_type == 'app':
        update_data.pop('port', None)

    if app_db.is_installed:
        if 'active' in update_data:
            raise HTTPException(status_code=400, detail="Cannot change 'active' status of an installed app directly. Use the start/stop controls in Apps Management.")
        if item_type == 'mcp' and app_update.port and app_update.port != app_db.port:
            if db.query(DBApp).filter(DBApp.port == app_update.port, DBApp.id != app_id).first():
                raise HTTPException(status_code=409, detail=f"Port {app_update.port} is already in use by another app.")

    for key, value in update_data.items():
        setattr(app_db, key, value)
    
    try:
        db.commit()
        db.refresh(app_db, ["owner"])
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An app with the new name already exists.")
    return _format_app_public(app_db)

@apps_router.delete("/{app_id}", status_code=204)
def delete_app(app_id: str, db: Session = Depends(get_db), current_user: UserAuthDetails = Depends(get_current_active_user)):
    app_db = db.query(DBApp).filter(DBApp.id == app_id).first()
    if not app_db:
        raise HTTPException(status_code=404, detail="App not found.")

    is_owner = app_db.owner_user_id == current_user.id
    if not is_owner and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to delete this app.")
        
    if app_db.is_installed:
        raise HTTPException(status_code=400, detail="Installed apps cannot be deleted from this menu. Please use the Apps Management panel to uninstall.")


    db.delete(app_db)
    db.commit()
    return None

# --- TOOLS AND DISCUSSION LOGIC ---

@mcp_router.post("/reload", response_model=TaskInfo, status_code=202)
def reload_user_lollms_client(
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Triggers a background task to reload MCPs for the current user."""
    db_task = task_manager.submit_task(
        name=f"Reload MCPs for {current_user.username}",
        target=_reload_mcps_task,
        args=(current_user.username,),
        description="Refreshes the connection to all MCP servers and re-discovers available tools."
    )
    return db_task

@mcp_router.get("/tools", response_model=List[ToolInfo])
def list_all_available_tools(
    force_refresh: bool = Query(False),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    username = current_user.username
    
    # 1. Try Global DB Cache (if not forced)
    # Check if user has personal MCPs first. If so, their tools list is unique and can't use global cache directly
    # unless we merge. For simplicity, we only use global cache if no personal MCPs.
    
    # Check for personal MCPs
    user_db = db.query(DBUser).filter(DBUser.username == username).first()
    has_personal_mcps = len(user_db.personal_mcps) > 0 if user_db else False

    if not force_refresh and not has_personal_mcps:
        cached_tools = get_cached_tools(db)
        if cached_tools:
            return [ToolInfo(**t) for t in cached_tools]

    # 2. Try In-Memory Session Cache (if not forced)
    if username not in user_sessions: user_sessions[username] = {}
    if not force_refresh and user_sessions[username].get('tools_cache'):
        return user_sessions[username]['tools_cache']

    # 3. Live Fetch
    print(f"INFO: Building tools cache for user: {username}")
    try:
        lc = get_user_lollms_client(username)
        if not lc.tools:
            user_sessions[username]['tools_cache'] = []
            return []
        
        tools = lc.tools.discover_tools(force_refresh=True)
        all_tools = [ToolInfo(name=item["name"], description=item.get('description', '')) for item in tools]
        sorted_tools = sorted(all_tools, key=lambda x: x.name)
        
        # Save to session
        user_sessions[username]['tools_cache'] = sorted_tools
        
        # Save to DB cache if this is a "system-only" view
        if not has_personal_mcps:
            set_cached_tools(db, [t.model_dump() for t in sorted_tools])
            
        return sorted_tools
    except Exception as e:
        print(f"Error discovering tools for user {username}: {e}")
        traceback.print_exc()
        return []

@discussion_tools_router.get("/{discussion_id}/tools", response_model=List[ToolInfo])
def get_discussion_tools(
    discussion_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    discussion_obj = get_user_discussion(current_user.username, discussion_id)
    if not discussion_obj:
        raise HTTPException(status_code=404, detail="Discussion not found.")

    all_available_tools = list_all_available_tools(False, current_user, db)
    
    metadata = discussion_obj.metadata or {}
    active_tool_names = set(metadata.get('active_tools', []))

    for tool in all_available_tools:
        tool.is_active = tool.name in active_tool_names
            
    return all_available_tools

@discussion_tools_router.put("/{discussion_id}/tools", response_model=DiscussionInfo)
async def update_discussion_tools(
    discussion_id: str,
    update_request: DiscussionToolsUpdate,
    db: Session = Depends(get_db),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    from backend.db.models.user import UserStarredDiscussion
    user_model_full = current_user.lollms_model_name
    binding_alias = None
    if user_model_full and '/' in user_model_full:
        binding_alias, _ = user_model_full.split('/', 1)
    lc = get_user_lollms_client(current_user.username, binding_alias)    
    discussion_obj = get_user_discussion(current_user.username, discussion_id, lollms_client=lc)
    if not discussion_obj:
        raise HTTPException(status_code=404, detail="Discussion not found.")

    discussion_obj.set_metadata_item('active_tools', update_request.tools)
    try:
        discussion_obj.touch()
        discussion_obj.commit()
    except Exception:
        pass
    is_starred = db.query(UserStarredDiscussion).filter_by(user_id=current_user.id, discussion_id=discussion_id).first() is not None

    return DiscussionInfo(
        id=discussion_obj.id,
        title=discussion_obj.metadata.get('title', 'Untitled'),
        is_starred=is_starred,
        rag_datastore_ids=discussion_obj.metadata.get('rag_datastore_ids'),
        active_tools=discussion_obj.metadata.get('active_tools'),
        active_branch_id=discussion_obj.active_branch_id,
        created_at=discussion_obj.created_at,
        updated_at=discussion_obj.updated_at,
        last_activity_at=discussion_obj.updated_at,
        discussion_metadata=discussion_obj.metadata or {}
    )
