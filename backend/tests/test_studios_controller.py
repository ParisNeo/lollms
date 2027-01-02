
"""Tests for the global Studios Controller (catalog + enable flags)."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.models.config import GlobalConfig


@pytest.fixture()
def db_session(tmp_path):
    """Isolated SQLite session containing only the global_configs table."""
    # Register every mapper so string-based relationships resolve when
    # ``GlobalConfig`` is queried: ``User`` points at ``Personality`` by name,
    # and that module is intentionally not re-exported by ``backend.db.models``.
    import backend.db.models  # noqa: F401
    import backend.db.models.personality  # noqa: F401

    engine = create_engine(f"sqlite:///{tmp_path / 'studios.db'}")
    GlobalConfig.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_catalog_defaults_everything_enabled(db_session):
    from backend.studios_catalog import STUDIO_IDS, get_enabled_studios

    assert get_enabled_studios(db_session) == STUDIO_IDS
    assert "chat" in STUDIO_IDS and "apps" in STUDIO_IDS


def test_save_and_read_enable_map(db_session):
    from backend.studios_catalog import get_enabled_studios, get_studio_settings, save_enabled_map

    save_enabled_map(db_session, {"images": False, "music": False})
    enabled = get_enabled_studios(db_session)

    assert "images" not in enabled
    assert "music" not in enabled
    assert "chat" in enabled

    payload = get_studio_settings(db_session)
    images = next(s for s in payload["studios"] if s["id"] == "images")
    chat = next(s for s in payload["studios"] if s["id"] == "chat")
    assert images["enabled"] is False
    assert chat["enabled"] is True


def test_unknown_studio_ids_are_ignored(db_session):
    from backend.studios_catalog import get_enabled_studios, save_enabled_map

    save_enabled_map(db_session, {"not_a_studio": False, "video": False})
    enabled = get_enabled_studios(db_session)

    assert "video" not in enabled
    assert "not_a_studio" not in enabled


def test_toggle_is_idempotent_and_persistent(db_session):
    from backend.studios_catalog import get_enabled_studios, save_enabled_map

    save_enabled_map(db_session, {"apps": False})
    save_enabled_map(db_session, {"apps": False})
    assert "apps" not in get_enabled_studios(db_session)

    save_enabled_map(db_session, {"apps": True})
    assert "apps" in get_enabled_studios(db_session)
