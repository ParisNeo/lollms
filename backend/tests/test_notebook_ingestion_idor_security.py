
# backend/tests/test_notebook_ingestion_idor_security.py
"""
Security regression tests — CWE-639 (Authorization Bypass / IDOR).

Vulnerability under audit (FIXED):
    backend/routers/notebooks/assets.py
        - POST /api/notebooks/{notebook_id}/scrape
        - POST /api/notebooks/{notebook_id}/import_sources

    Before the fix, these two endpoints submitted the background ingestion
    task WITHOUT verifying that {notebook_id} belonged to the caller, and
    `_ingest_notebook_sources_task` / `_convert_file_with_docling_task` loaded
    the notebook by id alone. Any authenticated user could therefore write
    attacker-controlled scraped content into ANOTHER user's notebook (IDOR
    write / data-tampering).

    The fix adds an ownership check (owner_user_id == caller id) in the
    endpoints AND defense-in-depth owner resolution inside the task itself.

These tests assert the SECURE behaviour: a caller who does not own the target
notebook receives 404 and the ingestion task is never submitted.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest
from unittest.mock import MagicMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers.notebooks.assets import router as assets_router
from backend.db import get_db
from backend.session import get_current_active_user

VICTIM_NOTEBOOK_ID = "22222222-2222-2222-2222-222222222222"


class MockUser:
    id = 1
    username = "mallory"
    is_admin = False
    is_active = True


@pytest.fixture
def mock_db():
    """
    DB whose ownership query returns None (notebook is NOT owned by caller).
    Both `.filter(...).first()` shapes used by the endpoints resolve to None.
    """
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    return db


@pytest.fixture
def app(mock_db):
    app = FastAPI()

    async def _mock_user():
        return MockUser()

    app.dependency_overrides[get_current_active_user] = _mock_user
    app.dependency_overrides[get_db] = lambda: mock_db
    app.include_router(assets_router, prefix="/api/notebooks")
    return app


@pytest.fixture
def client(app):
    return TestClient(app, raise_server_exceptions=False)


class TestNotebookIngestionIdor:
    """A non-owner must never be able to trigger ingestion for a notebook."""

    def test_scrape_foreign_notebook_is_rejected(self, client):
        with patch(
            "backend.task_manager.task_manager.submit_task"
        ) as submit_spy:
            resp = client.post(
                f"/api/notebooks/{VICTIM_NOTEBOOK_ID}/scrape",
                json={"url": "https://example.com"},
            )
        assert resp.status_code == 404, resp.text
        submit_spy.assert_not_called()

    def test_import_sources_foreign_notebook_is_rejected(self, client):
        with patch(
            "backend.task_manager.task_manager.submit_task"
        ) as submit_spy:
            resp = client.post(
                f"/api/notebooks/{VICTIM_NOTEBOOK_ID}/import_sources",
                json={"urls": ["https://example.com"], "initialPrompt": "hi"},
            )
        assert resp.status_code == 404, resp.text
        submit_spy.assert_not_called()

    def test_scrape_missing_url_is_rejected(self, client, mock_db):
        # Simulate ownership passing so we reach the payload validation branch.
        mock_db.query.return_value.filter.return_value.first.return_value = ("nb-id",)
        with patch(
            "backend.task_manager.task_manager.submit_task"
        ) as submit_spy:
            resp = client.post(
                f"/api/notebooks/{VICTIM_NOTEBOOK_ID}/scrape",
                json={},
            )
        assert resp.status_code == 400, resp.text
        submit_spy.assert_not_called()
