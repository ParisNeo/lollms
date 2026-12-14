
"""Unit tests for the personality builder agent workspace helpers.

Covers ``backend/personality_builder_workspace.py``: builder-target metadata
normalization, target path resolution, workspace prompt construction and the
path-safe tool surface (read-only vs. write vs. toolset gating).

Pure filesystem tests with a ``tmp_path`` handbag; no network and no FastAPI.
"""

import sys
import types
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import personality_builder_workspace as ws  # noqa: E402
from backend import personalities  # noqa: E402


MANIFEST = """\
name: Test Persona
description: A persona used in tests.
author: Tester
category: testing
version: "1.0.0"
"""

SOUL = "# Test\nYou are test."

ALL_TOOL_NAMES = {
    "workspace_tree",
    "workspace_read",
    "workspace_list_bundles",
    "workspace_write",
    "workspace_delete_file",
    "workspace_write_soul",
    "workspace_update_manifest",
    "workspace_create_skill",
    "workspace_delete_bundle",
    "workspace_create_toolset",
}


@pytest.fixture
def handbag(tmp_path):
    hb = tmp_path / "handbag"
    hb.mkdir()

    (hb / "handbag.yaml").write_text(MANIFEST, encoding="utf-8")
    (hb / "SOUL.md").write_text(SOUL, encoding="utf-8")

    skill_dir = hb / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: demo\n---\n# Demo\n", encoding="utf-8")

    tools_dir = hb / "tools" / "demo"
    tools_dir.mkdir(parents=True)
    (tools_dir / "TOOLS.py").write_text("def demo():\n    return 1\n", encoding="utf-8")

    docs_dir = hb / "docs"
    docs_dir.mkdir()
    (docs_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")

    return hb


def _flat_paths(tree):
    """Flatten the workspace_tree output into a set of relative paths."""
    paths = set()
    for entry in tree:
        if isinstance(entry, str):
            paths.add(entry)
        elif isinstance(entry, dict):
            path = entry.get("path")
            if path:
                paths.add(path)
            for key in ("name", "rel", "relative"):
                value = entry.get(key)
                if value:
                    paths.add(value)
    return paths


# ---------------------------------------------------------------------------
# read_builder_target
# ---------------------------------------------------------------------------


class TestReadBuilderTarget:
    def test_read_builder_target_normalizes(self):
        payload = {
            "personality_builder_target": {
                "scope": "user",
                "handbag_name": "my-persona",
                "owner_id": "42",
            }
        }
        discussion = types.SimpleNamespace(metadata=payload)

        target = ws.read_builder_target(discussion)
        assert target == {"scope": "user", "handbag_name": "my-persona", "owner_id": 42}
        assert isinstance(target["owner_id"], int)

    def test_read_builder_target_missing_handbag_name(self):
        discussion = types.SimpleNamespace(
            metadata={"personality_builder_target": {"scope": "global"}}
        )
        assert ws.read_builder_target(discussion) is None

    def test_read_builder_target_non_dict_payload(self):
        discussion = types.SimpleNamespace(
            metadata={"personality_builder_target": "not-a-dict"}
        )
        assert ws.read_builder_target(discussion) is None

    def test_read_builder_target_bool_owner(self):
        discussion = types.SimpleNamespace(
            metadata={
                "personality_builder_target": {
                    "scope": "global",
                    "handbag_name": "p",
                    "owner_id": True,
                }
            }
        )
        target = ws.read_builder_target(discussion)
        assert target is not None
        assert target["owner_id"] is None

    def test_read_builder_target_string_owner_not_numeric(self):
        discussion = types.SimpleNamespace(
            metadata={
                "personality_builder_target": {
                    "scope": "global",
                    "handbag_name": "p",
                    "owner_id": "abc",
                }
            }
        )
        target = ws.read_builder_target(discussion)
        assert target is not None
        assert target["owner_id"] is None

    def test_read_builder_target_missing_metadata(self):
        assert ws.read_builder_target(types.SimpleNamespace()) is None
        assert ws.read_builder_target(types.SimpleNamespace(metadata=None)) is None
        assert ws.read_builder_target(object()) is None


# ---------------------------------------------------------------------------
# build_workspace_tools gating
# ---------------------------------------------------------------------------


class TestToolGating:
    def test_build_workspace_tools_read_only(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, user=None, db=None, allow_write=False, allow_toolsets=False
        )
        assert "workspace_tree" in tools
        assert "workspace_read" in tools
        assert "workspace_list_bundles" in tools
        assert "workspace_write" not in tools
        assert "workspace_create_toolset" not in tools

    def test_build_workspace_tools_write_and_toolsets(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, user=None, db=None, allow_write=True, allow_toolsets=True
        )
        assert set(tools.keys()) == ALL_TOOL_NAMES
        assert len(tools) == 10
        for name, entry in tools.items():
            assert isinstance(entry, dict)
            assert entry.get("name") == name
            assert isinstance(entry.get("description"), str) and entry["description"]
            assert isinstance(entry.get("parameters"), list)
            assert isinstance(entry.get("output"), list)
            assert callable(entry.get("callable"))


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------


class TestReadTools:
    def test_workspace_tree_lists_files(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=False, allow_toolsets=False
        )
        result = tools["workspace_tree"]["callable"]()
        assert result["success"] is True
        paths = _flat_paths(result["tree"])
        assert any(p.endswith("SOUL.md") for p in paths)
        assert any("skills/demo/SKILL.md" in p or p == "skills/demo/SKILL.md" for p in paths)
        assert any("docs/guide.md" in p or p == "docs/guide.md" for p in paths)

    def test_workspace_read_file(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=False, allow_toolsets=False
        )
        result = tools["workspace_read"]["callable"]("SOUL.md")
        assert result["success"] is True
        assert "You are test." in result["content"]

    def test_workspace_read_rejects_traversal(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=False, allow_toolsets=False
        )
        read = tools["workspace_read"]["callable"]

        rel = read("../outside.txt")
        assert not rel["success"]
        assert "escape" in rel["error"].lower() or "relative" in rel["error"].lower()

        absolute = read(str((handbag.parent / "outside.txt").resolve()))
        assert not absolute["success"]


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------


class TestWriteTools:
    def test_workspace_write_creates_file(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        result = tools["workspace_write"]["callable"]("docs/nested/new.md", "hello world")
        assert result["success"] is True
        target = handbag / "docs" / "nested" / "new.md"
        assert target.is_file()
        assert target.read_text(encoding="utf-8") == "hello world"

    def test_workspace_write_blocked_when_read_only(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=False, allow_toolsets=False
        )
        assert "workspace_write" not in tools

    def test_workspace_delete_file_protects_anatomy(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        delete = tools["workspace_delete_file"]["callable"]

        manifest = delete("handbag.yaml")
        assert not manifest["success"]
        assert "protected" in manifest["error"].lower()
        assert (handbag / "handbag.yaml").is_file()

        soul = delete("SOUL.md")
        assert not soul["success"]
        assert "protected" in soul["error"].lower()
        assert (handbag / "SOUL.md").is_file()

        guide = delete("docs/guide.md")
        assert guide["success"] is True
        assert not (handbag / "docs" / "guide.md").exists()

    def test_workspace_write_soul_updates_file(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        new_soul = "# New Soul\nYou are reborn."
        result = tools["workspace_write_soul"]["callable"](new_soul)
        assert result["success"] is True
        assert "You are reborn." in (handbag / "SOUL.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Bundle tools
# ---------------------------------------------------------------------------


class TestBundleTools:
    def test_workspace_create_skill_and_list(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        created = tools["workspace_create_skill"]["callable"]("new_one")
        assert created["success"] is True
        assert (handbag / "skills" / "new_one" / "SKILL.md").is_file()

        listed = tools["workspace_list_bundles"]["callable"]("skills")
        assert listed["success"] is True
        assert "new_one" in listed["bundles"]

    def test_workspace_create_toolset(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        result = tools["workspace_create_toolset"]["callable"]("my_tools")
        assert result["success"] is True
        assert (handbag / "tools" / "my_tools" / "TOOLS.py").is_file()

    def test_workspace_delete_bundle(self, handbag):
        tools = ws.build_workspace_tools(
            handbag, None, None, allow_write=True, allow_toolsets=True
        )
        result = tools["workspace_delete_bundle"]["callable"]("skills", "demo")
        assert result["success"] is True
        assert not (handbag / "skills" / "demo").exists()


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------


class TestPrompt:
    def test_build_workspace_prompt_contains_sections(self, handbag):
        target = {"scope": "global", "handbag_name": "handbag", "owner_id": None}
        prompt = ws.build_workspace_prompt(handbag, target)

        assert "# PERSONALITY WORKSPACE" in prompt
        assert "handbag" in prompt
        assert "## Folder tree" in prompt
        assert "## Current SOUL.md" in prompt
        lowered = prompt.lower()
        assert "never" in lowered
        assert "scope" in lowered
        assert "handbag name" in lowered


# ---------------------------------------------------------------------------
# Target resolution
# ---------------------------------------------------------------------------


class TestResolveTargetPath:
    def test_resolve_target_path_missing_raises(self, monkeypatch):
        monkeypatch.setattr(personalities, "resolve_handbag_path", lambda *a, **k: None)
        target = {"scope": "global", "handbag_name": "ghost", "owner_id": None}
        with pytest.raises(ValueError):
            ws.resolve_target_path(target, user=None, db=None)