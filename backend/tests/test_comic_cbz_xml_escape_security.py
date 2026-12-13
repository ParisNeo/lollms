
# backend/tests/test_comic_cbz_xml_escape_security.py
"""
Security regression test — CWE-91 (XML Injection) in the CBZ ComicInfo.xml.

backend/routers/comic_studio.py :: build_book (cbz branch) embeds the project
``title`` into ComicInfo.xml. The title is user-controlled (the project owner
sets it). Before the fix it was interpolated raw, so a title like
    </Title><Injected>1</Injected>
produced malformed / injected XML. (Low severity: the CBZ is the owner's own
download — no cross-user impact.) The fix escapes it via
xml.sax.saxutils.escape.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def test_cbz_branch_escapes_title():
    src = (ROOT_DIR / "backend" / "routers" / "comic_studio.py").read_text(encoding="utf-8")
    # The fix must import the escaper and use the escaped title in the XML.
    assert "from xml.sax.saxutils import escape as _xml_escape" in src
    assert "<Title>{safe_xml_title}</Title>" in src
    # The old raw interpolation must be gone.
    assert '<Title>{title}</Title>' not in src


def test_escape_neutralizes_injection():
    from xml.sax.saxutils import escape
    payload = "</Title><Injected>1</Injected>"
    escaped = escape(payload)
    assert "<Title>" not in escaped and "</Title>" not in escaped
    assert "&lt;/Title&gt;" in escaped
