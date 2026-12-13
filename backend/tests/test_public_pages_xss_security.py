
# backend/tests/test_public_pages_xss_security.py
"""
Security regression tests — CWE-79 (Stored/Reflected XSS on public pages).

Vulnerability under audit (FIXED):
    backend/routers/public.py
        _render_discussion_page / _render_article_page /
        _render_profile_page / _render_news_page

These pages are served to UNAUTHENTICATED visitors. They interpolated the
user-controlled `title`, `owner`/`author` (discussion title, username) RAW into
`<title>`, `<meta content="...">`, `<h1>` and `<p>`. A user could name a
discussion  '"><script>...</script>' (or pick such a username), share it, and
execute script in every visitor's browser.

(content_html — the message bodies — is already bleach-sanitized upstream via
sanitize_content() and intentionally stays raw.)

The fix HTML-escapes title/owner/author in the render helpers.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import importlib

from backend.routers import public as public_mod


XSS_TITLE = '"><script>alert(document.domain)</script>'
XSS_OWNER = "<img src=x onerror=alert(1)>"
BODY = "<div class='msg user'>hello</div>"  # already-sanitized trusted HTML


class TestPublicRenderHelpersEscape:
    RETURNS = (
        "_render_discussion_page",
        "_render_article_page",
        "_render_profile_page",
        "_render_news_page",
    )

    def test_no_script_injection_in_any_helper(self):
        for fn_name in self.RETURNS:
            fn = getattr(public_mod, fn_name, None)
            assert fn is not None, f"{fn_name} missing"
            out = fn(XSS_TITLE, BODY, XSS_OWNER)
            lowered = out.lower()
            assert "<script>" not in lowered, f"{fn_name} allowed <script> break-out"
            assert "onerror=alert(1)" not in lowered, f"{fn_name} allowed onerror handler"
            assert 'content=""><script' not in lowered, f"{fn_name} allowed meta break-out"

    def test_title_is_html_escaped_but_body_preserved(self):
        for fn_name in self.RETURNS:
            fn = getattr(public_mod, fn_name)
            out = fn(XSS_TITLE, BODY, XSS_OWNER)
            # Escaped forms present...
            assert "&lt;script&gt;" in out or "&quot;&gt;&lt;script&gt;" in out
            # ...and the (trusted) body HTML is still emitted verbatim.
            assert BODY in out, f"{fn_name} dropped trusted body HTML"

    def test_benign_title_round_trips(self):
        for fn_name in self.RETURNS:
            fn = getattr(public_mod, fn_name)
            out = fn("Weekly Update", BODY, "alice")
            assert "Weekly Update" in out
            assert "alice" in out
