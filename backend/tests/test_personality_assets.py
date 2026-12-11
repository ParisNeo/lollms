
"""Unit tests for the folder-tree asset manager used by the Personality Studio.

Covers ``backend/personality_assets.py``: bundle creation, tree building,
file CRUD, traverse-safety and deletion for both skills (``SKILL.md``) and
toolsets (``TOOLS.py``). Pure filesystem tests with a ``tmp_path`` handbag.
"""

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import personality_assets as pa  # noqa: E402


@pytest.fixture
def handbag(tmp_path):
    hb = tmp_path / "handbag"
    hb.mkdir()
    return hb


def _all_paths(tree):
    for node in tree:
        yield node["path"]
        if node["type"] == "dir":
            yield from _all_paths(node["children"])


class TestCreate:
    def test_create_skill_folder_has_skill_md(self, handbag):
        result = pa.create_bundle(handbag, "skills", "My Skill!", "---\nname: x\n---\n")
        assert result["kind"] == "folder"
        assert result["entry"] == "SKILL.md"
        folder = handbag / "skills" / result["name"]
        assert (folder / "SKILL.md").is_file()
        assert "SKILL.md" in result["files"]

    def test_create_toolset_folder_has_tools_py(self, handbag):
        result = pa.create_bundle(handbag, "tools", "weather", "def t(): pass")
        folder = handbag / "tools" / result["name"]
        assert (folder / "TOOLS.py").is_file()
        assert result["entry"] == "TOOLS.py"

    def test_create_is_idempotent_on_existing_folder(self, handbag):
        pa.create_bundle(handbag, "skills", "s1", "first")
        second = pa.create_bundle(handbag, "skills", "s1", "")
        assert (handbag / "skills" / second["name"] / "SKILL.md").read_text() == "first"

    def test_unknown_kind_rejected(self, handbag):
        with pytest.raises(pa.AssetError):
            pa.create_bundle(handbag, "widgets", "x", "")

    def test_legacy_flat_file_migrated_to_folder(self, handbag):
        (handbag / "skills").mkdir(parents=True)
        (handbag / "skills" / "old.md").write_text("# old body", encoding="utf-8")
        result = pa.create_bundle(handbag, "skills", "old", "")
        folder = handbag / "skills" / result["name"]
        assert folder.is_dir()
        assert (folder / "old.md").read_text() == "# old body"
        assert not (handbag / "skills" / "old.md").exists()


class TestTree:
    def test_tree_nests_subfolders(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "# body")
        pa.write_file(handbag, "skills", "s", "references/notes.md", "# n")
        pa.write_file(handbag, "skills", "s", "scripts/run.py", "print(1)")
        tree = pa.describe_bundle(handbag, "skills", "s")["tree"]
        paths = set(_all_paths(tree))
        assert {"references", "references/notes.md", "scripts", "scripts/run.py", "SKILL.md"} <= paths
        assert tree[0]["type"] == "dir"

    def test_tree_ignores_hidden_and_pycache(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "# body")
        (handbag / "skills" / "s" / "__pycache__").mkdir()
        (handbag / "skills" / "s" / "__pycache__" / "x.pyc").write_text("x")
        (handbag / "skills" / "s" / ".draft.md").write_text("x")
        paths = set(_all_paths(pa.describe_bundle(handbag, "skills", "s")["tree"]))
        assert "__pycache__" not in paths
        assert ".draft.md" not in paths


class TestFileCrud:
    def test_write_and_read(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        pa.write_file(handbag, "skills", "s", "references/a.md", "hello")
        assert pa.read_file(handbag, "skills", "s", "references/a.md")["content"] == "hello"

    def test_create_refuses_overwrite(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        pa.create_file(handbag, "skills", "s", "notes.md", "a")
        with pytest.raises(pa.AssetError):
            pa.create_file(handbag, "skills", "s", "notes.md", "b")

    def test_delete_file(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        pa.write_file(handbag, "skills", "s", "scripts/x.py", "x")
        pa.delete_file(handbag, "skills", "s", "scripts/x.py")
        assert not (handbag / "skills" / "s" / "scripts" / "x.py").exists()

    def test_cannot_delete_entry_point(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        with pytest.raises(pa.AssetError):
            pa.delete_file(handbag, "skills", "s", "SKILL.md")

    def test_unsupported_extension_rejected(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        with pytest.raises(pa.AssetError):
            pa.write_file(handbag, "skills", "s", "image.png", "binary")


class TestPathSafety:
    @pytest.mark.parametrize("bad", [
        "../evil.md", "scripts/../../evil.md", "/abs.md", ".hidden.md", "a/../../b.md",
    ])
    def test_traversal_rejected(self, handbag, bad):
        pa.create_bundle(handbag, "skills", "s", "")
        with pytest.raises(pa.AssetError):
            pa.write_file(handbag, "skills", "s", bad, "x")

    def test_no_escape_happens(self, handbag, tmp_path):
        pa.create_bundle(handbag, "skills", "s", "")
        with pytest.raises(pa.AssetError):
            pa.write_file(handbag, "skills", "s", "../../escaped.md", "x")
        assert not (tmp_path / "escaped.md").exists()


class TestListing:
    def test_list_includes_folders_and_legacy_files(self, handbag):
        pa.create_bundle(handbag, "skills", "folder", "")
        (handbag / "skills" / "legacy.md").write_text("# legacy")
        names = pa.list_bundles(handbag, "skills")
        assert "folder" in names
        assert "legacy.md" in names

    def test_describe_legacy_file(self, handbag):
        (handbag / "skills").mkdir(parents=True)
        (handbag / "skills" / "legacy.md").write_text("# legacy")
        info = pa.describe_bundle(handbag, "skills", "legacy.md")
        assert info["kind"] == "file"
        assert info["files"] == ["legacy.md"]

    def test_delete_bundle_folder(self, handbag):
        pa.create_bundle(handbag, "skills", "s", "")
        pa.delete_bundle(handbag, "skills", "s")
        assert pa.list_bundles(handbag, "skills") == []

    def test_delete_bundle_legacy_file(self, handbag):
        (handbag / "skills").mkdir(parents=True)
        (handbag / "skills" / "legacy.md").write_text("# x")
        pa.delete_bundle(handbag, "skills", "legacy.md")
        assert not (handbag / "skills" / "legacy.md").exists()

    def test_missing_bundle_raises(self, handbag):
        with pytest.raises(pa.AssetError):
            pa.describe_bundle(handbag, "skills", "ghost")


class TestRename:
    def test_rename_moves_whole_folder_preserving_files(self, handbag):
        pa.create_bundle(handbag, "skills", "algebra", "# Algebra\n")
        ref_dir = handbag / "skills" / "algebra" / "references"
        ref_dir.mkdir(parents=True)
        (ref_dir / "notes.md").write_text("notes", encoding="utf-8")

        result = pa.rename_bundle(handbag, "skills", "algebra", "math")

        assert result["name"] == "math"
        assert result["entry"] == "SKILL.md"
        assert not (handbag / "skills" / "algebra").exists()
        assert (handbag / "skills" / "math" / "SKILL.md").exists()
        assert (handbag / "skills" / "math" / "references" / "notes.md").exists()

    def test_rename_conflict_raises(self, handbag):
        pa.create_bundle(handbag, "skills", "one", "")
        pa.create_bundle(handbag, "skills", "two", "")
        with pytest.raises(pa.AssetError):
            pa.rename_bundle(handbag, "skills", "one", "two")

    def test_rename_missing_raises(self, handbag):
        with pytest.raises(pa.AssetError):
            pa.rename_bundle(handbag, "skills", "ghost", "new")

    def test_rename_legacy_file_keeps_suffix(self, handbag):
        (handbag / "skills").mkdir(parents=True)
        (handbag / "skills" / "old.md").write_text("# x", encoding="utf-8")
        result = pa.rename_bundle(handbag, "skills", "old.md", "renamed")
        assert (handbag / "skills" / "renamed.md").exists()
        assert not (handbag / "skills" / "old.md").exists()
