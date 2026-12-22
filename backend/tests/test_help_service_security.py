
"""Regression tests for the help documentation service and API.

The help portal is publicly reachable (it is linked from the sign-in screen),
so these tests pin the access rules as much as the parsing behaviour:

- anonymous visitors read the public catalog but never the admin docs,
- an invalid bearer token degrades to anonymous instead of returning 401,
- legacy endpoints (``/topic`` markdown for the Apps Studio drawer, ``/index``,
  ``/keywords``) keep their contracts,
- slugs are hyphenated and legacy ``level_*.md`` bookmarks resolve,
- hidden docs stay out of the catalog and search.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import help_service
from backend.routers.help import HELP_DOCS_DIR, help_router

DOCS_DIR: Path = HELP_DOCS_DIR


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(help_router)
    return TestClient(app)


# ---------------------------------------------------------------------------
# Service: parsing and catalog
# ---------------------------------------------------------------------------

def test_every_document_declares_front_matter():
    files = sorted(DOCS_DIR.glob("*.md"))
    assert files, "the help documentation directory is empty"
    for path in files:
        raw = path.read_text(encoding="utf-8-sig")
        meta, _ = help_service._parse_front_matter(raw)
        assert meta, f"{path.name} has no front matter"
        assert meta.get("title"), f"{path.name} has no title"
        assert meta.get("group") in {g["id"] for g in help_service.HELP_GROUPS}, (
            f"{path.name} declares an unknown group: {meta.get('group')}"
        )


def test_catalog_groups_are_ordered_and_hide_admin_for_public():
    public = help_service.build_catalog(DOCS_DIR, include_admin=False)
    group_ids = [g["id"] for g in public["groups"]]
    assert "administration" not in group_ids

    admin = help_service.build_catalog(DOCS_DIR, include_admin=True)
    assert "administration" in [g["id"] for g in admin["groups"]]

    orders = [help_service._GROUPS_BY_ID[gid]["order"] for gid in [g["id"] for g in admin["groups"]]]
    assert orders == sorted(orders)


def test_hidden_document_is_excluded_from_catalog_and_search():
    catalog = help_service.build_catalog(DOCS_DIR, include_admin=True)
    slugs = [topic["slug"] for group in catalog["groups"] for topic in group["topics"]]
    assert "help-index" not in slugs

    results = help_service.search_help(DOCS_DIR, "help index", include_admin=True)
    assert all(hit["slug"] != "help-index" for hit in results["hits"])


def test_slugs_are_hyphenated_and_legacy_filenames_resolve():
    assert help_service.resolve_slug(DOCS_DIR, "apps_studio_guide.md") == "apps-studio-guide"
    assert help_service.resolve_slug(DOCS_DIR, "apps-studio-guide") == "apps-studio-guide"
    assert help_service.resolve_slug(DOCS_DIR, "level_0_beginner.md") == "quick-start"
    assert help_service.resolve_slug(DOCS_DIR, "does-not-exist") is None


def test_internal_help_links_resolve():
    link_pattern = re.compile(r"/help\?topic=([A-Za-z0-9_\-]+)")
    missing = []
    for path in DOCS_DIR.glob("*.md"):
        for match in link_pattern.finditer(path.read_text(encoding="utf-8")):
            if help_service.resolve_slug(DOCS_DIR, match.group(1)) is None:
                missing.append((path.name, match.group(1)))
    assert missing == [], f"unresolved internal help links: {missing}"


def test_document_toc_anchors_match_headings():
    document = help_service.build_document(DOCS_DIR, "apps-studio-guide", include_admin=False)
    assert document is not None
    assert len(document["toc"]) >= 5
    for entry in document["toc"]:
        assert entry["level"] in (2, 3)
        assert entry["anchor"] == help_service.slugify(entry["text"])
        assert " " not in entry["anchor"]


def test_search_ranks_title_matches_and_returns_snippets():
    result = help_service.search_help(DOCS_DIR, "datastore", include_admin=False)
    assert result["total"] > 0
    assert result["hits"][0]["slug"] in {"data-stores-rag", "apps-studio-guide", "apis-and-keys"}
    for hit in result["hits"][:5]:
        assert hit["snippet"]
        assert "datastore" in hit["snippet"].lower()

    # Multi-term search requires every term to be present in a topic.
    multi = help_service.search_help(DOCS_DIR, "datastore chunk", include_admin=False)
    assert multi["total"] > 0
    assert all(hit["slug"] == "data-stores-rag" for hit in multi["hits"])


# ---------------------------------------------------------------------------
# Router: public access, admin gating, legacy contracts
# ---------------------------------------------------------------------------

def test_catalog_is_public(client: TestClient):
    response = client.get("/api/help/catalog")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] > 0
    assert "administration" not in [group["id"] for group in payload["groups"]]


def test_public_document_is_served_and_admin_document_is_gated(client: TestClient):
    public_doc = client.get("/api/help/doc/quick-start")
    assert public_doc.status_code == 200
    assert public_doc.json()["title"] == "Quick start"

    admin_doc = client.get("/api/help/doc/admin-specific-help")
    assert admin_doc.status_code == 403


def test_invalid_token_degrades_to_anonymous(client: TestClient):
    response = client.get(
        "/api/help/doc/quick-start",
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert response.status_code == 200


def test_unknown_document_returns_404(client: TestClient):
    assert client.get("/api/help/doc/nope").status_code == 404


def test_search_endpoint_returns_structured_hits(client: TestClient):
    response = client.get("/api/help/search", params={"q": "api key"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] > 0
    first = payload["hits"][0]
    assert {"slug", "title", "anchor", "snippet"} <= set(first)


def test_legacy_topic_endpoint_still_serves_markdown(client: TestClient):
    # The Apps Studio guide drawer calls this exact contract.
    response = client.get("/api/help/topic", params={"topic_filename": "apps_studio_guide.md"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.text.lstrip().startswith("# Apps Studio")
    # Front matter must not leak into the rendered markdown.
    assert not response.text.lstrip().startswith("---")


def test_legacy_index_and_keywords_endpoints(client: TestClient):
    index = client.get("/api/help/index")
    assert index.status_code == 200
    assert "Quick start" in index.text

    keywords = client.get("/api/help/keywords")
    assert keywords.status_code == 200
    assert any(item["keyword"] == "{{date}}" for item in keywords.json())


def test_legacy_admin_topic_is_gated(client: TestClient):
    response = client.get("/api/help/topic", params={"topic_filename": "admin_specific_help.md"})
    assert response.status_code == 403
