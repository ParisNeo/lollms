
# backend/tests/test_notebook_export_traversal_security.py
"""
Security regression tests — CWE-22 (Path Traversal / arbitrary file read).

Vulnerability under audit (FIXED):
    backend/routers/notebooks/export.py :: _get_image_path

Slide image paths stored in notebook tab content are user-controlled. Before
the fix, the code took the raw tail after '/assets/' with no basename strip:

    filename = img_url.split('/assets/')[-1]     # e.g. "../../../../etc/passwd"
    local_path = assets_path / filename

so a crafted slide could make PDF/ZIP/MD/PPTX export read and embed an
arbitrary file from disk (config.toml secrets, another user's assets, ...).

The fix strips directory components (basename + secure_filename) and enforces
containment with Path.is_relative_to. These tests assert the SECURE behaviour.
"""

import sys
import zipfile
import io
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest
from unittest.mock import MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers.notebooks.export import _get_image_path, router as export_router
from backend.db import get_db
from backend.session import get_current_active_user

NOTEBOOK_ID = "33333333-3333-3333-3333-333333333333"


class TestGetImagePathTraversalUnit:
    """Direct unit tests of the hardened path resolver (no HTTP needed)."""

    def test_traversal_after_assets_segment_is_neutralized(self, tmp_path):
        assets = tmp_path / "user" / "notebook_assets"
        assets.mkdir(parents=True)
        # A real secret one level above the assets dir.
        secret = tmp_path / "user" / "secret.txt"
        secret.write_text("TOP-SECRET", encoding="utf-8")

        slide = {"images": [{"path": "/api/notebooks/x/assets/../../secret.txt"}]}
        resolved = _get_image_path(assets, slide)

        # The traversal must NOT resolve to the secret file.
        assert resolved is None
        assert resolved != str(secret.resolve())

    def test_windows_separator_traversal_neutralized(self, tmp_path):
        assets = tmp_path / "nb"
        assets.mkdir()
        (tmp_path / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
        slide = {"images": [{"path": "/api/notebooks/x/assets/..\\..\\secret.txt"}]}
        assert _get_image_path(assets, slide) is None

    def test_absolute_path_injection_neutralized(self, tmp_path):
        assets = tmp_path / "nb"
        assets.mkdir()
        slide = {"images": [{"path": "/assets//etc/passwd"}]}
        resolved = _get_image_path(assets, slide)
        assert resolved is None or "passwd" not in (resolved or "")

    def test_benign_asset_still_resolves(self, tmp_path):
        assets = tmp_path / "nb"
        assets.mkdir()
        good = assets / "slide_1.png"
        good.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        slide = {"images": [{"path": f"/api/notebooks/{NOTEBOOK_ID}/assets/slide_1.png"}]}
        assert _get_image_path(assets, slide) == str(good.resolve())

    def test_missing_or_empty_path_returns_none(self, tmp_path):
        assets = tmp_path / "nb"
        assets.mkdir()
        assert _get_image_path(assets, {"images": []}) is None
        assert _get_image_path(assets, {"images": [{"path": ""}]}) is None
        assert _get_image_path(assets, {"images": [{"path": "/assets/"}]}) is None


class MockUser:
    id = 7
    username = "alice"
    is_admin = False
    is_active = True


@pytest.fixture
def mock_db():
    """A notebook with a malicious slide image path that tries to escape."""
    nb = MagicMock()
    nb.id = NOTEBOOK_ID
    nb.owner_user_id = 7
    nb.title = "Evil"
    nb.type = "slides_making"
    nb.language = "en"
    nb.content = ""
    nb.artefacts = []
    nb.tabs = [{
        "id": "t1",
        "title": "Deck",
        "type": "slides",
        "content": '{"slides_data": [{"title": "s", "bullets": [], "images": '
                   '[{"path": "/api/notebooks/x/assets/../../../../etc/passwd"}], '
                   '"selected_image_index": 0}]}',
    }]
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = nb
    return db


@pytest.fixture
def app(mock_db):
    app = FastAPI()

    async def _u():
        return MockUser()

    app.dependency_overrides[get_current_active_user] = _u
    app.dependency_overrides[get_db] = lambda: mock_db
    app.include_router(export_router, prefix="/api/notebooks")
    return app


@pytest.fixture
def client(app):
    return TestClient(app, raise_server_exceptions=False)


class TestExportTraversalHttp:
    def test_zip_export_does_not_leak_traversal_target(self, client):
        """If export succeeds, the ZIP must not contain /etc/passwd bytes."""
        resp = client.get(f"/api/notebooks/{NOTEBOOK_ID}/export?format=zip")
        # An export disabled/erroring is acceptable; a leak is not.
        if resp.status_code == 200 and resp.content:
            try:
                zf = zipfile.ZipFile(io.BytesIO(resp.content))
                for name in zf.namelist():
                    data = zf.read(name)
                    assert b"root:x:0:0" not in data, (
                        f"Traversal leaked /etc/passwd into ZIP entry {name!r}"
                    )
            except zipfile.BadZipFile:
                pass

    def test_md_export_does_not_leak(self, client):
        resp = client.get(f"/api/notebooks/{NOTEBOOK_ID}/export?format=md")
        if resp.status_code == 200:
            assert b"root:x:0:0" not in resp.content
