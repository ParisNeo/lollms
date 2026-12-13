
# backend/tests/test_sso_and_media_headers_security.py
"""
Security regression tests covering two related output-encoding bugs:

  1. CWE-79 — Reflected XSS in backend/routers/sso_client.py::sso_callback
     The OIDC `email` claim was reflected raw into an HTML response. A
     malicious/misconfigured SSO provider returning
       email = "<script>alert(1)</script>"
     executed script in the LoLLMS origin. Fixed by html.escape().

  2. CWE-113 — HTTP response header injection via Content-Disposition.
     music_studio.get_track_audio and video_studio.stream_project_video put a
     user-controlled title straight into a header:
       Content-Disposition: inline; filename="<title>.wav"
     A title containing CR/LF (or breaking quotes) could inject headers.
     Fixed by secure_filename() sanitisation.

These tests assert the SECURE behaviour.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import importlib
import pytest


class TestSsoEmailIsEscaped:
    def test_sso_module_escapes_email_helper_present(self):
        """The module must import html escaping and use it for the email."""
        src = (ROOT_DIR / "backend" / "routers" / "sso_client.py").read_text(encoding="utf-8")
        assert "import html as html_escape" in src
        # The reflection site must wrap email in escaping.
        assert "html_escape.escape(str(email))" in src
        # And must never reflect a raw {email} into an HTMLResponse f-string.
        assert "<p>User with email {email} does not exist" not in src

    def test_escape_removes_script(self):
        import html as html_escape
        payload = "<script>alert(document.domain)</script>"
        escaped = html_escape.escape(payload)
        assert "<script>" not in escaped
        assert "&lt;script&gt;" in escaped


class TestMediaContentDispositionSanitized:
    """Header sinks must sanitize the user-controlled title via secure_filename."""

    @pytest.mark.parametrize(
        "module_path",
        [
            "backend.routers.music_studio",
            "backend.routers.video_studio",
        ],
    )
    def test_media_router_sanitizes_title_in_headers(self, module_path):
        rel = module_path.replace(".", "/") + ".py"
        src = (ROOT_DIR / rel).read_text(encoding="utf-8")
        # The fix introduces secure_filename() over the title before building
        # the Content-Disposition header.
        assert "safe_title = secure_filename(" in src, (
            f"{module_path} must sanitize the title before it reaches a header."
        )

    def test_secure_filename_strips_crlf(self):
        from werkzeug.utils import secure_filename
        evil = "track\r\nSet-Cookie: pwned=1"
        safe = secure_filename(evil)
        # secure_filename neutralizes the actual header-injection primitive:
        # CR and LF are removed, so no new header line can be injected.
        assert "\r" not in safe and "\n" not in safe
        # And the result contains no whitespace/quote-breaking chars in a header.
        assert safe == safe.strip()
        assert '"' not in safe
