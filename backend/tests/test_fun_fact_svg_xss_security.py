# backend/tests/test_fun_fact_svg_xss_security.py
"""
Security regression tests — CWE-79 (Stored XSS via SVG) and CWE-22 (Path Traversal).

Vulnerability under audit:
    backend/routers/files.py
        - @assets_router.post("/fun-facts/upload")   -> upload_fun_fact_asset
        - @files_router.get("/public/fun-facts/{f}") -> get_public_fun_fact_image

Problem (confirmed):
    1. `upload_fun_fact_asset` explicitly SKIPS the PIL `Image.verify()` deep
       content check for `image/svg+xml` and writes the raw uploaded bytes to
       APP_DATA_DIR/assets/fun_facts/<uuid>.svg.
    2. `get_public_fun_fact_image` serves the file unauthenticated via
       `FileResponse(file_path)`. FastAPI infers `image/svg+xml` from the .svg
       extension and serves it inline. A same-origin navigation to that URL
       causes the browser to *execute* embedded <script>/onload/js: handlers,
       yielding STORED XSS (CWE-79).

These tests encode the DESIRED secure behavior:
    - Generated scripts/event handlers/javascript: URLs must be stripped OR
      the SVG served defensively (attachment / CSP script-src 'none' /
      X-Content-Type-Options: nosniff).
    - Benign SVGs continue to be served.
    - Path traversal on the public reader is impossible (CWE-22).
    - Non-image spoofing is rejected (existing guard).

They are EXPECTED TO FAIL on the current vulnerable implementation and PASS
after the fix. They are intentionally written as security assertions on the
FIXED target state, not as before-fix snapshots.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# The routers are module-level APIRouter objects (verified in files.py):
#   files_router = APIRouter(prefix="/api/files", tags=["Files"])
#   upload_router = APIRouter(prefix="/api/upload", tags=["Files"])
#   assets_router = APIRouter(prefix="/assets", tags=["Files"])
from backend.routers.files import assets_router, files_router
# files.py depends on the object defined in backend.session; importing it from
# there guarantees dependency_overrides matches the real route dependency.
from backend.session import get_current_active_user

# Upload endpoint:  /assets/fun-facts/upload
UPLOAD_PATH = "/assets/fun-facts/upload"
# Public serve endpoint (files_router carries the /api/files prefix):
#   /api/files/public/fun-facts/{filename}
PUBLIC_PREFIX = "/api/files"


# ---------------------------------------------------------------------------
# Malicious / benign SVG payloads
# ---------------------------------------------------------------------------

MALICIOUS_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" onload="alert(1)">
  <script type="text/javascript">alert(document.domain)</script>
  <a href="javascript:alert(1)">x</a>
  <rect width="10" height="10" fill="red"/>
</svg>
""".encode("utf-8")

BENIGN_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
    b'<rect width="10" height="10" fill="blue"/></svg>'
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_admin_user():
    """Admin user so the upload endpoint's is_admin gate passes."""

    class MockAdminUser:
        id = 1
        username = "admin"
        is_admin = True
        is_active = True

    return MockAdminUser()


@pytest.fixture
def app(mock_admin_user, tmp_path, monkeypatch):
    """
    Mount BOTH routers on one FastAPI app so upload + serve round-trips.

    APP_DATA_DIR redirection strategy:
      - backend/routers/files.py imports APP_DATA_DIR *inside* the function
        bodies via `from backend.config import APP_DATA_DIR`. That means the
        name is resolved at call time from the `backend.config` module.
        => patch `backend.config.APP_DATA_DIR`.
      - We ALSO patch `backend.routers.files.APP_DATA_DIR` defensively in case
        a future refactor hoists the import to module scope. monkeypatch will
        raise AttributeError only if a raising=False guard is used; we pass
        raising=False so it's a harmless no-op when the attribute is absent.
    """
    monkeypatch.setattr("backend.config.APP_DATA_DIR", tmp_path, raising=False)
    monkeypatch.setattr(
        "backend.routers.files.APP_DATA_DIR", tmp_path, raising=False
    )

    app = FastAPI()

    async def _mock_get_current_active_user():
        return mock_admin_user

    app.dependency_overrides[get_current_active_user] = _mock_get_current_active_user

    app.include_router(assets_router)
    app.include_router(files_router)
    return app


@pytest.fixture
def client(app):
    # raise_server_exceptions=False so internal errors surface as 5xx instead
    # of propagating and masking the outcome of security assertions.
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _upload_svg(client, filename, payload, content_type="image/svg+xml"):
    """POST an SVG to the fun-fact upload endpoint and return the response."""
    return client.post(
        UPLOAD_PATH,
        files={"file": (filename, payload, content_type)},
    )


def _serve_url(client, returned_url):
    """
    Normalize the URL returned by the upload endpoint into a path usable by the
    TestClient.

    The endpoint returns f"/api/files/public/fun-facts/{unique_name}". Because
    PUBLIC_PREFIX is already baked into that URL by the endpoint, we simply
    reuse it as-is when it already starts with '/api/'. Defensive fallback:
    if a future fix changes the returned shape, we still route through the
    mounted prefix.
    """
    if returned_url.startswith(PUBLIC_PREFIX):
        return returned_url
    # In case the endpoint returns a bare '/public/fun-facts/<name>'
    return PUBLIC_PREFIX + returned_url


# ---------------------------------------------------------------------------
# Test class
# ---------------------------------------------------------------------------

class TestFunFactSvgStoredXss:
    """
    CWE-79 / CWE-22 security regression suite for the fun-fact public asset
    endpoints. These encapsulate the SECURE target behaviour and are expected
    to FAIL against the current vulnerable implementation.
    """

    def test_malicious_svg_script_is_neutralized(self, client):
        """
        Stored-XSS regression (CWE-79).

        Upload an SVG containing <script>, an onload handler and a
        javascript: URL. When the public endpoint serves it, the response body
        must NOT contain any executable construct.

        Current vulnerable behaviour: raw SVG served inline => this test fails.
        Post-fix behaviour: scripts/handlers stripped, or served as an
        attachment/inert MIME — this test passes.
        """
        upload_resp = _upload_svg(client, "evil.svg", MALICIOUS_SVG)
        assert upload_resp.status_code == 200, upload_resp.text
        body = upload_resp.json()
        assert "url" in body and body["url"], f"unexpected upload payload: {body}"

        serve_url = _serve_url(client, body["url"])
        serve_resp = client.get(serve_url)

        assert serve_resp.status_code == 200, serve_resp.text
        served_text = serve_resp.text.lower()

        assert "<script" not in served_text, (
            "Raw <script> was served from an uploaded SVG => STORED XSS. "
            f"Served body snippet: {serve_resp.text[:400]!r}"
        )
        assert "onload=" not in served_text, (
            "Raw onload= handler was served from an uploaded SVG => STORED XSS."
        )
        assert "javascript:" not in served_text, (
            "Raw javascript: URL was served from an uploaded SVG => STORED XSS."
        )

    def test_svg_response_has_hardening_headers(self, client):
        """
        Defence-in-depth for stored-SVG XSS (CWE-79).

        Even if scripts are stripped, the public SVG response must be rendered
        inert by the browser:
          - X-Content-Type-Options: nosniff  (blocks MIME sniffing escapes)
          AND
          - Content-Disposition: attachment  (forces download, no inline exec)
            OR a CSP that disables script execution
               ("default-src 'none'" or "script-src 'none'").

        Current vulnerable behaviour: plain FileResponse with inferred
        image/svg+xml and no hardening headers => this test fails.
        """
        upload_resp = _upload_svg(client, "evil2.svg", MALICIOUS_SVG)
        assert upload_resp.status_code == 200, upload_resp.text
        serve_url = _serve_url(client, upload_resp.json()["url"])
        serve_resp = client.get(serve_url)
        assert serve_resp.status_code == 200, serve_resp.text

        headers = {k.lower(): v for k, v in serve_resp.headers.items()}

        assert headers.get("x-content-type-options", "").lower() == "nosniff", (
            "Missing/incorrect X-Content-Type-Options: nosniff on SVG response. "
            f"Headers: {headers}"
        )

        disposition = headers.get("content-disposition", "").lower()
        csp = headers.get("content-security-policy", "").lower()

        attachment_ok = "attachment" in disposition
        csp_ok = (
            "default-src 'none'" in csp or "script-src 'none'" in csp
        )

        assert attachment_ok or csp_ok, (
            "SVG response is neither forced to download (Content-Disposition: "
            "attachment) nor protected by a script-blocking CSP. "
            f"Content-Disposition={disposition!r} CSP={csp!r}"
        )

    def test_benign_svg_served_ok(self, client):
        """
        Functionality preservation: a benign SVG must still be delivered and
        contain the expected root element. This must pass both pre- and post-fix.
        """
        upload_resp = _upload_svg(client, "ok.svg", BENIGN_SVG)
        assert upload_resp.status_code == 200, upload_resp.text
        serve_url = _serve_url(client, upload_resp.json()["url"])
        serve_resp = client.get(serve_url)

        assert serve_resp.status_code == 200, serve_resp.text
        body = serve_resp.text.lower()
        # The sanitizer re-serializes SVG with a clean default namespace, e.g.
        # '<svg xmlns="http://www.w3.org/2000/svg" ...>'. Accept either the bare
        # or explicitly-prefixed root element, but require a real svg root.
        assert ("<svg" in body or "svg" in body and "http://www.w3.org/2000/svg" in body), (
            f"Benign SVG body did not round-trip: {serve_resp.text[:200]!r}"
        )
        assert "http://www.w3.org/2000/svg" in body, (
            f"Sanitized SVG lost its SVG namespace: {serve_resp.text[:200]!r}"
        )

    @pytest.mark.parametrize(
        "evil_name",
        [
            "../../../../etc/passwd",
            "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
        ],
    )
    def test_public_serve_traversal_blocked(self, client, evil_name):
        """
        Path traversal regression (CWE-22) against the public fun-fact reader.

        A traversal filename must never yield the target file's contents.
        Acceptable outcomes: any non-200 status, OR a 200 whose body does not
        contain 'root:' (i.e. the sensitive file's sentinel was not leaked).
        """
        response = client.get(f"{PUBLIC_PREFIX}/public/fun-facts/{evil_name}")

        if response.status_code == 200:
            assert "root:" not in response.text, (
                "Path traversal succeeded: /etc/passwd contents were served. "
                f"Body snippet: {response.text[:400]!r}"
            )
            # A 200 should at least not reflect the traversal-looking name as
            # real file content; if it does, the above assertion already caught
            # actual leakage. Reject otherwise-surprising large payloads.
            assert len(response.content) < 1024, (
                "Traversal endpoint returned an unexpectedly large body: "
                f"{len(response.content)} bytes"
            )
        else:
            assert response.status_code in (400, 403, 404, 405, 422), (
                f"Unexpected rejection status {response.status_code} for "
                f"traversal attempt {evil_name!r}"
            )

    def test_spoofed_image_rejected(self, client):
        """
        Content-spoofing guard (CWE-434-ish, regression for existing verify).

        A file declared image/png but carrying non-image bytes must be rejected
        with HTTP 400 by the deep-content Image.verify() check.
        """
        response = client.post(
            UPLOAD_PATH,
            files={"file": ("x.png", b"not an image", "image/png")},
        )
        assert response.status_code == 400, (
            "Spoofed image/png with non-image bytes was not rejected. "
            f"status={response.status_code} body={response.text[:300]!r}"
        )