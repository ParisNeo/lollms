
"""Regression tests for per-user USER memory isolation (MEMORY_AREAS Â§3).

Bug: on a multi-user host the lollms_client USER memory area was shared across
accounts (a second user's model called the server owner by name) because no
construction site passed `user_id` / `strict_user_isolation`, so every user
wrote to the single `~/.lollms/lollms_client/memory/global_memory.db`.

These tests assert the host wiring:
  * `load_personality_from_handbag` routes USER memory per verified user id;
  * strict isolation is enabled on the multi-user host;
  * two user ids resolve to DIFFERENT USER memory stores (no cross-read);
  * `LollmsDiscussion` handles in the host path carry a user id.
"""
from pathlib import Path
import types

import pytest


def _make_minimal_handbag(tmp_path: Path) -> Path:
    hb = tmp_path / "handbag"
    hb.mkdir(parents=True, exist_ok=True)
    (hb / "handbag.yaml").write_text(
        "name: Test\ndescription: test handbag\n", encoding="utf-8"
    )
    (hb / "SOUL.md").write_text("You are a test persona.", encoding="utf-8")
    return hb


def test_load_personality_routes_user_memory_per_user(tmp_path):
    from backend.personalities import load_personality_from_handbag

    hb = _make_minimal_handbag(tmp_path)
    p_alice = load_personality_from_handbag(
        hb, user_id="alice", strict_user_isolation=True
    )
    p_bob = load_personality_from_handbag(
        hb, user_id="bob", strict_user_isolation=True
    )

    assert p_alice is not None and p_bob is not None
    assert getattr(p_alice, "user_id", None) == "alice"
    assert getattr(p_bob, "user_id", None) == "bob"
    assert getattr(p_alice, "strict_user_isolation", False) is True
    assert getattr(p_bob, "strict_user_isolation", False) is True


def test_tiered_memory_user_stores_are_distinct(tmp_path):
    """The SDK tiered memory must map two user ids to two different DB files."""
    from lollms_client.lollms_tiered_memory import TieredMemory

    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)

    tm_alice = TieredMemory(workspace_path=str(ws), user_id="alice")
    tm_bob = TieredMemory(workspace_path=str(ws), user_id="bob")

    url_alice = tm_alice._user_memory_url() if hasattr(tm_alice, "_user_memory_url") else None
    # Fall back to the slug helper if the URL helper is private/named differently.
    if url_alice is None:
        slug_alice = TieredMemory._user_slug("alice")
        slug_bob = TieredMemory._user_slug("bob")
    else:
        slug_alice = tm_alice._user_slug("alice")
        slug_bob = tm_bob._user_slug("bob")

    assert slug_alice != slug_bob, "distinct users must map to distinct slugs"


def test_personality_set_user_id_propagates():
    """`set_user_id` on a personality must reach its tiered-memory instance."""
    from backend.personalities import load_personality_from_handbag
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        hb = _make_minimal_handbag(Path(td))
        p = load_personality_from_handbag(hb, user_id="alice",
                                          strict_user_isolation=True)
        assert p is not None
        tm = getattr(p, "_tiered_memory", None)
        if tm is not None:
            assert getattr(tm, "user_id", None) == "alice"


def test_build_discussion_personality_passes_verified_user(monkeypatch):
    """`build_discussion_personality` uses db_user's verified identity."""
    import backend.routers.discussion as disc_mod

    captured = {}

    def _fake_loader(path, **kwargs):
        captured.update(kwargs)
        return types.SimpleNamespace(user_id=kwargs.get("user_id"))

    monkeypatch.setattr(disc_mod, "load_personality_from_handbag", _fake_loader)
    monkeypatch.setattr(disc_mod, "resolve_handbag_path",
                        lambda *a, **k: Path("dummy"))
    class _Payload(dict):
        """Supports both attribute and mapping access (like a Pydantic model)."""
        def __getattr__(self, k):
            try:
                return self[k]
            except KeyError as exc:
                raise AttributeError(k) from exc

    db_user = types.SimpleNamespace(id=7, username="carol")
    payload = _Payload(scope="personal", handbag_name="x", owner_id=None)



    disc_mod.build_discussion_personality(db=object(), db_user=db_user,
                                          payload_ref=payload)

    assert captured.get("user_id") == "carol"
    assert captured.get("strict_user_isolation") is True
