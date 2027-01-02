
"""Source code of the toolsets shipped inside studio-companion handbags.

Each studio companion is a REAL Lollms personality: a handbag folder with a
``handbag.yaml``, a ``SOUL.md``, skills and — most importantly — toolsets under
``tools/<slug>/TOOLS.py``. ``lollms_client`` mounts those toolsets for every
turn of that personality, so ``backend/generation/llm.py`` never has to know
anything about apps (or music, or voices): it just chats with the personality
the studio handed it.

The strings below are the literal contents of those ``TOOLS.py`` files. They
follow the LCP toolset contract used by ``lollms_client``'s default toolsets:

* plain module source (no decorator import — LCP discovers ``tool_*`` functions),
* optional metadata constants (``TOOL_LIBRARY_NAME`` / ``_DESC`` / ``_ICON``),
* ``tool_<name>(...)`` functions returning a dict,
* an optional ``tool_context`` parameter, through which the chat loop injects
  the live ``ToolContext`` (discussion, personality, workspace, client).

Runtime context thus comes from the running conversation itself:

* ``tool_context.discussion`` — the app project (its ``id`` is the project id),
* ``tool_context.personality`` — the companion persona (``user_id`` is the
  verified acting user, set by ``load_personality_from_handbag``),
* ``tool_context.workspace_path`` — the personality workspace.
"""

from __future__ import annotations

from typing import Dict

# --------------------------------------------------------------------------- #
# Shared context helper injected into each TOOLS.py
# --------------------------------------------------------------------------- #
_CONTEXT_HELPER = '''\
def _ctx(tool_context):
    """Resolve the acting app project + viewer from the LCP ToolContext.

    Returns ``(discussion, owner, project_id, viewer, current_user)``.

    ``viewer`` is the key the console ring buffer and the screenshot store are
    written under (the serving browser reports with the acting user's cookie),
    so the companion must read with the very same name. It is taken from the
    personality's verified ``user_id`` and falls back to the project owner.
    """
    discussion = getattr(tool_context, "discussion", None)
    if discussion is None:
        raise RuntimeError(
            "This tool needs a running discussion; it can only be called from "
            "an app project chat."
        )

    from backend.routers.apps_studio import _owner_of

    owner = _owner_of(discussion)
    project_id = str(getattr(discussion, "id", "") or "")
    if not project_id:
        raise RuntimeError("The app project has no id.")

    personality = getattr(tool_context, "personality", None)
    viewer = str(getattr(personality, "user_id", "") or "").strip()
    if not viewer:
        viewer = str(owner or "").strip()

    current_user = None
    if viewer:
        try:
            from backend.db.session import SessionLocal
            from backend.db.models.user import User as DBUser

            db = SessionLocal()
            try:
                current_user = db.query(DBUser).filter(
                    DBUser.username == viewer
                ).first()
            finally:
                db.close()
        except Exception:
            current_user = None

    return discussion, owner, project_id, viewer, current_user


def _run_async(coro_factory):
    """Run an async coroutine factory from synchronous LCP tool code.

    The agentic tool executor calls callables synchronously, so a tool MUST
    return a real dict — never a coroutine. A tool that needs an awaited
    service runs it in a dedicated thread with its own event loop (which works
    even when a loop is already running in the calling thread).
    """
    import asyncio
    import concurrent.futures

    def _runner():
        return asyncio.run(coro_factory())

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_runner).result()
'''

# --------------------------------------------------------------------------- #
# Apps Studio companion — console + screenshot + assets
# --------------------------------------------------------------------------- #
APPS_DEBUG_TOOLSET_SLUG = "app_debug_tools"

APPS_DEBUG_TOOLSET_BODY = '''\
"""Console, screenshot and asset tools for the Apps Studio companion.

These are the tools that close the loop between "the assistant wrote the app"
and "the assistant can SEE the app": read the browser console the served
document reports, capture the rendered preview, list/inspect the binary assets
and generate textures for the art the app needs.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

TOOL_LIBRARY_NAME = "App Debug Tools"
TOOL_LIBRARY_DESC = (
    "Read the running app preview's browser console, capture a screenshot of it "
    "and inspect or generate the app's binary assets."
)
TOOL_LIBRARY_ICON = "\\U0001F41B"


''' + _CONTEXT_HELPER + '''


def tool_read_app_console(
    level: str = "error",
    limit: int = 40,
    clear: bool = False,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Read the browser console of the RUNNING app preview.

    Returns JavaScript errors, uncaught exceptions, unhandled promise
    rejections, failed network requests and console.error/console.warn output
    captured from the served iframe. Call this FIRST whenever the user says the
    app is broken, blank, stuck or misbehaving, instead of guessing the cause
    from the source code.

    Args:
        level: Minimum severity to return: 'error' (default) or 'warn'.
        limit: Maximum number of entries to return (default 40).
        clear: Clear the buffer after reading, so the next verification starts clean.
    """
    try:
        from backend.routers.apps_studio_console import describe_for_agent

        _discussion, _owner, project_id, viewer, _user = _ctx(tool_context)
        return describe_for_agent(
            project_id, viewer, level=level or "error", limit=limit or 40, clear=bool(clear)
        )
    except Exception as ex:
        return {"success": False, "error": f"Could not read the app console: {ex}"}


def tool_wait_app_console(
    wait_seconds: float = 2.0,
    level: str = "error",
    limit: int = 40,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Wait a few seconds for the app to settle, then read the console.

    Reads WITHOUT reloading. Use it when the app is already running and you
    only need to give it time to reach a later failure (async load, animation,
    a delayed network request).

    Args:
        wait_seconds: Seconds to wait before reading (default 2, max 15).
        level: Minimum severity to return: 'error' (default) or 'warn'.
        limit: Maximum number of entries to return (default 40).
    """
    try:
        from backend.routers.apps_studio_console import describe_for_agent
        import time

        _discussion, _owner, project_id, viewer, _user = _ctx(tool_context)
        try:
            delay = float(wait_seconds)
        except (TypeError, ValueError):
            delay = 2.0
        delay = max(0.0, min(delay, 15.0))
        if delay:
            time.sleep(delay)
        return describe_for_agent(
            project_id, viewer, level=level or "error", limit=limit or 40
        )
    except Exception as ex:
        return {"success": False, "error": f"Could not wait/read the app console: {ex}"}


def tool_start_app_and_check(
    wait_seconds: float = 2.0,
    level: str = "error",
    limit: int = 40,
    reload_preview: bool = True,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """(Re)load the running app preview, wait, then read its console.

    Clears the caller's console buffer first, asks the browser to reload the
    preview iframe over the user's WebSocket, waits ``wait_seconds`` for the
    app to boot and report, then returns the captured console. Use this after
    writing code OR whenever a fix needs to be verified.

    Args:
        wait_seconds: Seconds to wait for the app to boot and report (default 2, max 15).
        level: Minimum severity to return: 'error' (default) or 'warn'.
        limit: Maximum number of entries to return (default 40).
        reload_preview: Ask the browser to reload the preview before waiting.
    """
    try:
        from backend.routers.apps_studio import _read_settings
        from backend.routers.apps_studio_console import (
            clear_console_entries,
            describe_for_agent,
        )
        from backend.ws_manager import manager
        import time

        discussion, owner, project_id, viewer, _user = _ctx(tool_context)
        settings = _read_settings(discussion)
        slug = settings.get("slug", "")

        try:
            clear_console_entries(project_id, viewer)
        except Exception:
            pass

        reloaded = False
        if reload_preview:
            try:
                personality = getattr(tool_context, "personality", None)
                user_id = getattr(personality, "user_id", None)
                if user_id is not None:
                    manager.send_personal_message_sync(
                        {
                            "type": "apps_preview_reload",
                            "data": {
                                "discussion_id": project_id,
                                "owner": owner,
                                "slug": slug,
                                "entry": settings.get("entry", "index.html"),
                            },
                        },
                        user_id,
                    )
                    reloaded = True
            except Exception:
                reloaded = False

        try:
            delay = float(wait_seconds)
        except (TypeError, ValueError):
            delay = 2.0
        delay = max(0.0, min(delay, 15.0))
        if reloaded and delay:
            time.sleep(delay)

        return describe_for_agent(
            project_id, viewer, level=level or "error", limit=limit or 40
        )
    except Exception as ex:
        return {"success": False, "error": f"Could not start/check the app: {ex}"}


def tool_capture_app_screenshot(
    wait_seconds: float = 0.0,
    reload_preview: bool = False,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Capture a screenshot of the running app preview and return it.

    Use it together with read_app_console to diagnose visual or layout
    problems the console cannot show. The returned image is attached to the
    next model round when the model supports vision.

    Args:
        wait_seconds: Seconds to wait for the preview to settle before capturing (default 0, max 15).
        reload_preview: Ask the browser to reload the preview before capturing.
    """
    try:
        from backend.routers.apps_studio import _read_settings
        from backend.routers.apps_studio_screenshot import (
            describe_screenshot_for_agent,
            request_viewer_screenshot,
        )
        from backend.ws_manager import manager
        import time

        discussion, owner, project_id, viewer, _user = _ctx(tool_context)
        settings = _read_settings(discussion)
        slug = settings.get("slug") or "app"

        # A reload and a capture go together: the workspace rasterizes the
        # iframe as soon as the request arrives, so the reload must be
        # dispatched FIRST and given time to paint, or the capture catches a
        # blank document.
        if reload_preview:
            try:
                manager.send_personal_message_sync(
                    {
                        "type": "apps_preview_reload",
                        "data": {
                            "discussion_id": project_id,
                            "owner": owner,
                            "slug": slug,
                            "entry": settings.get("entry", "index.html"),
                        },
                    },
                    viewer,
                )
            except Exception:
                pass

        try:
            delay = float(wait_seconds)
        except (TypeError, ValueError):
            delay = 0.0
        delay = max(0.0, min(delay, 15.0))
        if reload_preview and delay == 0.0:
            # Even with no explicit wait, give a reloaded page a moment to
            # parse and paint before asking for the screenshot.
            delay = 1.5
        if delay:
            time.sleep(delay)

        # `request_viewer_screenshot` is keyword-only and BLOCKS until the
        # browser answers (or the wait times out), so its verdict is the
        # capture verdict.
        outcome = request_viewer_screenshot(
            user_id=viewer,
            discussion_id=project_id,
            owner=owner,
            slug=slug,
        )
        if not outcome.get("captured"):
            return {
                "success": False,
                "captured": False,
                "error": outcome.get("error")
                or "The preview did not answer the screenshot request. Make sure the app preview is open and visible, then retry.",
            }
        return describe_screenshot_for_agent(project_id, viewer)
    except Exception as ex:
        return {"success": False, "error": f"Could not capture a screenshot: {ex}"}


def tool_list_app_assets(path: str = "", tool_context: Optional[Any] = None) -> Dict[str, Any]:
    """List every binary asset of this app (textures, glTF/GLB models, audio, fonts).

    Reports the facts that matter for rendering: image dimensions,
    power-of-two verdict, glTF mesh/material/texture/animation counts, and
    whether each asset is actually referenced by the app's code. Call this
    whenever you need to know what art exists, before loading a file, or after
    generating/uploading something. Missing and unreferenced assets are
    reported explicitly.

    Args:
        path: Optional relative asset path to inspect on its own.
    """
    try:
        from backend.routers.apps_studio import _materialize_files, _read_settings
        from backend.routers.apps_studio_3d_assets import (
            describe_for_agent as describe_assets,
        )

        discussion, owner, project_id, _viewer, _user = _ctx(tool_context)
        root = _materialize_files(owner, discussion, project_id)
        settings = _read_settings(discussion)
        return describe_assets(discussion, root, settings, only_path=path or None)
    except Exception as ex:
        return {"success": False, "error": f"Could not inspect the assets: {ex}"}


def tool_inspect_asset(path: str, tool_context: Optional[Any] = None) -> Dict[str, Any]:
    """Inspect ONE asset in depth.

    For images: width, height, aspect, power-of-two and squareness
    (non-power-of-two textures break repeat wrapping and lose mipmaps). For
    .glb/.gltf/.obj: node, mesh, primitive, material, texture and animation
    counts, animation names, whether it is skinned or has morph targets, and
    which images it references externally. Use it to confirm a model has the
    animation you want to play before you write code that plays it.

    Args:
        path: Relative path of the asset to inspect, e.g. 'models/hero.glb'.
    """
    if not str(path or "").strip():
        return {"success": False, "error": "A path is required."}
    return tool_list_app_assets(path=path, tool_context=tool_context)


def tool_generate_app_texture(
    prompt: str,
    path: str,
    kind: str = "tileable",
    width: int = 512,
    height: int = 512,
    overwrite: bool = True,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Generate a texture with the image binding and write it into the app.

    The prompt is wrapped in material constraints (seamless, flat lighting, no
    text, no frame) so the result actually tiles, and the size snaps to a real
    GPU-friendly side (256/512/1024).

    Args:
        prompt: Description of the texture to generate.
        path: App-relative destination, e.g. 'assets/grass.png'.
        kind: tileable / sprite / skybox / ui / concept.
        width: Requested width (snapped to a power of two).
        height: Requested height (snapped to a power of two).
        overwrite: Overwrite an existing file at `path`.
    """
    try:
        from backend.routers.apps_studio_3d_assets import generate_texture_for_app

        discussion, owner, project_id, _viewer, current_user = _ctx(tool_context)
        if current_user is None:
            return {
                "success": False,
                "error": "Cannot resolve the acting user for image generation.",
            }
        return _run_async(
            lambda: generate_texture_for_app(
                discussion,
                owner,
                project_id,
                current_user,
                prompt=prompt,
                target_path=path,
                kind=kind,
                width=width,
                height=height,
                overwrite=bool(overwrite),
            )
        )
    except Exception as ex:
        return {"success": False, "error": f"Texture generation failed: {ex}"}


def tool_generate_app_icon(
    prompt: str, tool_context: Optional[Any] = None
) -> Dict[str, Any]:
    """Generate the app's icon with the image binding and store it.

    Args:
        prompt: Description of the icon to generate.
    """
    try:
        from backend.routers.apps_studio_icon import generate_app_icon_for_app

        discussion, owner, project_id, _viewer, current_user = _ctx(tool_context)
        if current_user is None:
            return {"success": False, "error": "Cannot resolve the acting user."}
        return _run_async(
            lambda: generate_app_icon_for_app(
                discussion, owner, project_id, current_user, prompt
            )
        )
    except Exception as ex:
        return {"success": False, "error": f"Icon generation failed: {ex}"}


def tool_set_app_icon_svg(
    svg_text: str, tool_context: Optional[Any] = None
) -> Dict[str, Any]:
    """Store a hand-written SVG as the app's icon.

    Args:
        svg_text: The complete SVG document.
    """
    try:
        from backend.routers.apps_studio_icon import set_app_icon_svg as _set_svg

        discussion, owner, project_id, _viewer, _user = _ctx(tool_context)
        return _set_svg(discussion, owner, project_id, svg_text)
    except Exception as ex:
        return {"success": False, "error": f"Could not set the SVG icon: {ex}"}
def _interact(
    action: str,
    selector: str = "",
    text: str = "",
    value: str = "",
    key: str = "",
    script: str = "",
    timeout_ms: int = 3000,
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Shared plumbing for every interaction tool (one WS round-trip each)."""
    try:
        from backend.routers.apps_studio import _read_settings
        from backend.routers.apps_studio_interact import request_viewer_interaction

        discussion, owner, project_id, viewer, _user = _ctx(tool_context)
        settings = _read_settings(discussion)
        slug = settings.get("slug") or "app"
        outcome = request_viewer_interaction(
            user_id=viewer,
            discussion_id=project_id,
            owner=owner,
            slug=slug,
            action=action,
            selector=selector or "",
            text=text or "",
            value=value or "",
            key=key or "",
            script=script or "",
            timeout_ms=timeout_ms or 3000,
        )
        if not outcome.get("ok"):
            return {
                "success": False,
                "error": outcome.get("error") or "The interaction failed.",
                "result": outcome.get("result") or {},
            }
        return {"success": True, "result": outcome.get("result") or {}}
    except Exception as ex:
        return {"success": False, "error": f"Could not interact with the app: {ex}"}


def tool_inspect_app_dom(tool_context: Optional[Any] = None) -> Dict[str, Any]:
    """List the app's interactive elements (buttons, inputs, selects, links).

    Returns each element's selector, tag, id, name, type and visible text, so
    you can pick a stable selector and drive the app like a user would. Call
    this FIRST when you want to functionally test a flow.

    Args:
        (no arguments — it snapshots the CURRENT live preview document)
    """
    return _interact("snapshot", tool_context=tool_context)


def tool_click_app(selector: str, tool_context: Optional[Any] = None) -> Dict[str, Any]:
    """Click an element in the running app preview (real pointer + click events).

    Use it to press buttons, toggle checkboxes, follow links or start a game —
    then read the console and take a screenshot to see what happened.

    Args:
        selector: CSS selector of the element to click, e.g. '#start' or 'button.primary'.
    """
    if not str(selector or "").strip():
        return {"success": False, "error": "A CSS selector is required."}
    return _interact("click", selector=selector, tool_context=tool_context)


def tool_type_in_app(
    selector: str, text: str = "", tool_context: Optional[Any] = None
) -> Dict[str, Any]:
    """Type text into an input, textarea or contenteditable element.

    Sets the value through the native setter and fires ``input`` + ``change``
    so framework-controlled inputs (Vue/React) notice the change.

    Args:
        selector: CSS selector of the field, e.g. 'input[name="email"]'.
        text: The text to type.
    """
    if not str(selector or "").strip():
        return {"success": False, "error": "A CSS selector is required."}
    return _interact("type", selector=selector, text=text, tool_context=tool_context)


def tool_select_app_option(
    selector: str, value: str, tool_context: Optional[Any] = None
) -> Dict[str, Any]:
    """Choose an option in a <select> element.

    Args:
        selector: CSS selector of the <select>.
        value: The option value to select.
    """
    if not str(selector or "").strip():
        return {"success": False, "error": "A CSS selector is required."}
    return _interact("select", selector=selector, value=value, tool_context=tool_context)


def tool_press_app_key(
    key: str = "Enter",
    selector: str = "",
    tool_context: Optional[Any] = None,
) -> Dict[str, Any]:
    """Send a key press (keydown/keypress/keyup) to an element or the document.

    Useful for submitting forms, Enter-to-search, Escape to close a modal, or
    keyboard-driven games.

    Args:
        key: The key to press, e.g. 'Enter', 'Escape', 'ArrowLeft', ' '.
        selector: Optional CSS selector to target; omit to target the document body.
    """
    return _interact("key", key=key, selector=selector, tool_context=tool_context)


def tool_wait_for_app_element(
    selector: str, timeout_ms: int = 3000, tool_context: Optional[Any] = None
) -> Dict[str, Any]:
    """Wait until an element appears in the preview (e.g. after a click).

    Args:
        selector: CSS selector to wait for.
        timeout_ms: Maximum wait in milliseconds (default 3000, max 10000).
    """
    if not str(selector or "").strip():
        return {"success": False, "error": "A CSS selector is required."}
    return _interact(
        "wait_for", selector=selector, timeout_ms=timeout_ms, tool_context=tool_context
    )


def tool_run_app_script(script: str, tool_context: Optional[Any] = None) -> Dict[str, Any]:
    """Evaluate a JavaScript expression inside the running app preview.

    The expression runs in the app's OWN sandboxed document (same origin as the
    preview, never the host page) and its value is returned as a string, so you
    can read app state (``window.score``), call exposed functions, or assert an
    outcome after an interaction.

    Args:
        script: A JavaScript expression, e.g. "window.score" or "document.title".
    """
    if not str(script or "").strip():
        return {"success": False, "error": "A script is required."}
    return _interact("eval", script=script, tool_context=tool_context)
'''

# --------------------------------------------------------------------------- #
# Registry consumed by backend.studio_personality
# --------------------------------------------------------------------------- #
# profile id -> {toolset slug -> TOOLS.py source}. A studio companion handbag
# seeds exactly these toolsets.
TOOLSET_SOURCES: Dict[str, Dict[str, str]] = {
    "apps": {APPS_DEBUG_TOOLSET_SLUG: APPS_DEBUG_TOOLSET_BODY},
}
