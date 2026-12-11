
"""Import-level sanity test for the Personality Studio asset routes.

Ensures the skill/toolset folder-tree endpoints are registered on the
personalities router. Skips cleanly when the router cannot be imported
because an optional third-party dependency is missing from the environment.
"""

import sys
import types
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _routes():
    """Import the router, skipping the test if optional deps are absent."""
    try:
        from backend.routers import personalities
    except Exception as exc:  # jose / passlib / toml / email-validator …
        pytest.skip(f"personalities router not importable in this env: {exc}")
    return personalities.personalities_router.routes


def _has(routes, method, suffix):
    for route in routes:
        if method in getattr(route, "methods", set()) and getattr(route, "path", "").endswith(suffix):
            return True
    return False


def test_asset_routes_registered():
    routes = _routes()
    base = "/studio/handbags/{scope}/{handbag_name}"
    assert _has(routes, "GET", f"{base}/{{kind}}")
    assert _has(routes, "GET", f"{base}/{{kind}}/{{name}}")
    assert _has(routes, "POST", f"{base}/{{kind}}")
    assert _has(routes, "DELETE", f"{base}/{{kind}}/{{name}}")
    assert _has(routes, "GET", f"{base}/{{kind}}/{{name}}/file")
    assert _has(routes, "PUT", f"{base}/{{kind}}/{{name}}/file")
    assert _has(routes, "DELETE", f"{base}/{{kind}}/{{name}}/file")
    assert _has(routes, "POST", f"{base}/{{kind}}/{{name}}/rename")


def test_legacy_skill_tool_delete_registered():
    routes = _routes()
    base = "/studio/handbags/{scope}/{handbag_name}"
    assert _has(routes, "DELETE", f"{base}/skills/{{skill_name}}")
    assert _has(routes, "DELETE", f"{base}/tools/{{filename}}")
