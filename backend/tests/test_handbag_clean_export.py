
"""Regression tests for clean personality-bundle export + builder helpers.

Guarantees:
* ``_is_exportable_handbag_entry`` excludes lollms_client / editor / VCS junk.
* ``_iter_exportable_handbag_files`` yields only the personality's real files.
* The builder module can create/read skills and write the SOUL on a handbag.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.routers.personalities import (  # noqa: E402
    _is_exportable_handbag_entry,
    _iter_exportable_handbag_files,
)
from backend import personality_builder  # noqa: E402


def _make_personality(root: Path) -> Path:
    bag = root / "my-persona"
    (bag / "skills" / "greeter").mkdir(parents=True)
    (bag / "tools" / "math").mkdir(parents=True)
    (bag / "rag").mkdir()
    (bag / "docs").mkdir()

    (bag / "handbag.yaml").write_text("name: My Persona\n", encoding="utf-8")
    (bag / "SOUL.md").write_text("# Soul\n", encoding="utf-8")
    (bag / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (bag / "skills" / "greeter" / "SKILL.md").write_text("# Greeter\n", encoding="utf-8")
    (bag / "tools" / "math" / "TOOLS.py").write_text("x = 1\n", encoding="utf-8")
    (bag / "rag" / "kb.db").write_bytes(b"data")
    (bag / "docs" / "readme.md").write_text("# Docs\n", encoding="utf-8")

    (bag / ".versions").mkdir()
    (bag / ".versions" / "v1").mkdir()
    (bag / ".versions" / "v1" / "SOUL.md").write_text("old", encoding="utf-8")
    (bag / "__pycache__").mkdir()
    (bag / "__pycache__" / "mod.pyc").write_bytes(b"\x00")
    (bag / ".git").mkdir()
    (bag / ".git" / "config").write_text("git", encoding="utf-8")
    (bag / ".DS_Store").write_bytes(b"\x00")
    (bag / "skills" / "greeter" / "__pycache__").mkdir()
    (bag / "skills" / "greeter" / "__pycache__" / "x.pyc").write_bytes(b"\x00")
    (bag / "nohup.out").write_text("log", encoding="utf-8")
    return bag


def test_clean_export_excludes_junk(tmp_path):
    bag = _make_personality(tmp_path)
    archived = {
        str(p.relative_to(bag)).replace("\\", "/")
        for p in _iter_exportable_handbag_files(bag)
    }
    assert "handbag.yaml" in archived
    assert "SOUL.md" in archived
    assert "icon.png" in archived
    assert "skills/greeter/SKILL.md" in archived
    assert "tools/math/TOOLS.py" in archived
    assert "rag/kb.db" in archived
    assert "docs/readme.md" in archived
    assert not any(".versions" in a for a in archived)
    assert not any("__pycache__" in a for a in archived)
    assert not any(".git" in a for a in archived)
    assert not any(".pyc" in a for a in archived)
    assert ".DS_Store" not in archived
    assert "nohup.out" not in archived


def test_is_exportable_rejects_junk_paths():
    assert _is_exportable_handbag_entry(Path(".versions/v1/SOUL.md")) is False
    assert _is_exportable_handbag_entry(Path("__pycache__/x.pyc")) is False
    assert _is_exportable_handbag_entry(Path(".git/config")) is False
    assert _is_exportable_handbag_entry(Path(".DS_Store")) is False
    assert _is_exportable_handbag_entry(Path("nohup.out")) is False
    assert _is_exportable_handbag_entry(Path("skills/greeter/SKILL.md")) is True
    assert _is_exportable_handbag_entry(Path("handbag.yaml")) is True


def test_builder_creates_and_reads_skill(tmp_path):
    bag = _make_personality(tmp_path)
    created = personality_builder.create_skill(bag, "summarize-docs", "# Summarize\n")
    assert created["kind"] == "skills"
    slug = created["name"]
    assert slug in personality_builder.list_bundles(bag, "skills")
    read_back = personality_builder.read_bundle_file(bag, "skills", slug, "SKILL.md")
    assert "Summarize" in read_back["content"]


def test_builder_writes_soul(tmp_path):
    bag = _make_personality(tmp_path)
    personality_builder.write_soul(bag, "# New Soul\nBe excellent.\n")
    assert personality_builder.read_soul(bag) == "# New Soul\nBe excellent.\n"


def test_builder_describe_lists_real_files_only(tmp_path):
    bag = _make_personality(tmp_path)
    summary = personality_builder.describe_personality(bag)
    assert summary["handbag_name"] == "my-persona"
    assert "skills/greeter/SKILL.md" in summary["files"]
    assert not any(".versions" in f for f in summary["files"])
    assert not any("__pycache__" in f for f in summary["files"])