"""Unit and DB-behaviour tests for ``backend/routers/apps_studio_publish.py``.

Scope: publishing is a *registry* operation. It creates or refreshes a single
``DBApp`` row that points back at the studio project (via
``app_metadata["studio_discussion_id"]``) so the project shows up in the user's
app menu. **No files are copied** -- the app keeps being served from its own
project sub-path, so these tests deliberately avoid HTTP/TestClient and exercise
the pure helpers plus the SQLAlchemy row lifecycle against an in-memory SQLite
session mirroring the real ``uq_user_app_name`` constraint.
"""

import pytest

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base
from backend.db.models.service import App as DBApp

try:
    from backend.routers import apps_studio_publish as publish
except ImportError as exc:  # pragma: no cover - loud failure if module moved
    raise ImportError(
        "backend.routers.apps_studio_publish is missing or not importable; "
        "these tests cannot run without the publish module."
    ) from exc


PUBLISHED_KEY = "studio_published"
PUBLIC_KEY = "studio_public"
PROJECT_KEY = "studio_discussion_id"


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture()
def session():
    """Fresh in-memory SQLite session with the real schema and constraints."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _make_row(
    row_id,
    name="My App",
    owner_user_id=1,
    app_metadata=None,
    url="/serve/app",
    type_="user",
):
    """Build an unsaved ``DBApp`` row shaped like the publish endpoint does."""
    return DBApp(
        id=row_id,
        name=name,
        owner_user_id=owner_user_id,
        app_metadata=app_metadata,
        url=url,
        type=type_,
        is_installed=False,
        active=True,
        status="running",
    )


# --------------------------------------------------------------------------- #
# 1. _project_id_of
# --------------------------------------------------------------------------- #
class TestProjectIdOf:
    def test_returns_studio_id_from_metadata(self):
        row = _make_row("r1", app_metadata={PROJECT_KEY: "proj-abc"})
        assert publish._project_id_of(row) == "proj-abc"

    def test_none_when_metadata_is_none(self):
        row = _make_row("r1", app_metadata=None)
        assert publish._project_id_of(row) is None

    def test_none_when_metadata_is_not_a_dict(self):
        row = _make_row("r1")
        row.app_metadata = ["not", "a", "dict"]
        assert publish._project_id_of(row) is None

    def test_none_when_key_missing(self):
        row = _make_row("r1", app_metadata={"unrelated": "x"})
        assert publish._project_id_of(row) is None

    def test_none_when_key_is_falsy(self):
        row = _make_row("r1", app_metadata={PROJECT_KEY: None})
        assert publish._project_id_of(row) is None

    def test_coerces_value_to_str(self):
        row = _make_row("r1", app_metadata={PROJECT_KEY: 12345})
        assert publish._project_id_of(row) == "12345"


# --------------------------------------------------------------------------- #
# 2. _find_row_for_project
# --------------------------------------------------------------------------- #
class TestFindRowForProject:
    def test_returns_matching_row(self, session):
        session.add(_make_row("r-match", name="Match", app_metadata={PROJECT_KEY: "proj-1"}))
        session.add(_make_row("r-other", name="Other", app_metadata={PROJECT_KEY: "proj-2"}))
        session.commit()

        found = publish._find_row_for_project(session, "proj-1")
        assert found is not None
        assert found.id == "r-match"

    def test_returns_none_when_no_match(self, session):
        session.add(_make_row("r1", app_metadata={PROJECT_KEY: "proj-1"}))
        session.commit()

        assert publish._find_row_for_project(session, "proj-missing") is None

    def test_ignores_rows_pointing_at_other_projects(self, session):
        session.add(_make_row("r1", name="App A", app_metadata={PROJECT_KEY: "proj-a"}))
        session.add(_make_row("r2", name="App B", app_metadata={PROJECT_KEY: "proj-b"}))
        session.commit()

        found = publish._find_row_for_project(session, "proj-b")
        assert found is not None
        assert found.id == "r2"

    def test_ignores_rows_without_metadata(self, session):
        session.add(_make_row("r1", app_metadata=None))
        session.commit()

        assert publish._find_row_for_project(session, "proj-a") is None

    def test_empty_table(self, session):
        assert publish._find_row_for_project(session, "anything") is None


# --------------------------------------------------------------------------- #
# 3./4. _serialize
# --------------------------------------------------------------------------- #
class TestSerialize:
    def test_none_row_returns_exact_unpublished_dict(self):
        result = publish._serialize(None, "proj-1")
        assert result == {
            "published": False,
            "public": False,
            "db_app_id": None,
            "name": None,
            "url": None,
        }

    def test_row_reflects_flags_and_fields(self, session):
        row = _make_row(
            "r1",
            name="My App",
            url="/serve/app",
            app_metadata={PUBLISHED_KEY: True, PUBLIC_KEY: True},
        )
        session.add(row)
        session.commit()
        session.refresh(row)

        result = publish._serialize(row, "proj-1")
        assert result == {
            "published": True,
            "public": True,
            "db_app_id": "r1",
            "name": "My App",
            "url": "/serve/app",
        }

    def test_row_with_published_false(self, session):
        row = _make_row(
            "r1",
            app_metadata={PUBLISHED_KEY: False, PUBLIC_KEY: False},
        )
        session.add(row)
        session.commit()
        session.refresh(row)

        result = publish._serialize(row, "proj-1")
        assert result["published"] is False
        assert result["public"] is False
        assert result["db_app_id"] == "r1"

    def test_row_with_non_dict_metadata_is_safe(self, session):
        row = _make_row("r1")
        row.app_metadata = ["weird"]
        session.add(row)
        session.commit()
        session.refresh(row)

        result = publish._serialize(row, "proj-1")
        assert result["published"] is False
        assert result["public"] is False
        assert result["db_app_id"] == "r1"


# --------------------------------------------------------------------------- #
# 5. _unique_app_name
# --------------------------------------------------------------------------- #
class TestUniqueAppName:
    def test_returns_desired_when_free(self, session):
        assert publish._unique_app_name(session, 1, "Fresh", None) == "Fresh"

    def test_suffixes_when_taken_by_same_owner(self, session):
        session.add(_make_row("r1", name="My App", owner_user_id=1))
        session.commit()

        assert publish._unique_app_name(session, 1, "My App", "r-new") == "My App (2)"

    def test_suffixes_incrementally(self, session):
        session.add(_make_row("r1", name="My App", owner_user_id=1))
        session.add(_make_row("r2", name="My App (2)", owner_user_id=1))
        session.commit()

        assert (
            publish._unique_app_name(session, 1, "My App", "r-new") == "My App (3)"
        )

    def test_ignores_names_owned_by_other_owners(self, session):
        session.add(_make_row("r1", name="My App", owner_user_id=2))
        session.commit()

        # Owner 1 does not own "My App", so it is free.
        assert publish._unique_app_name(session, 1, "My App", "r-new") == "My App"

    def test_excludes_current_row_id(self, session):
        session.add(_make_row("r-self", name="My App", owner_user_id=1))
        session.commit()

        # Re-publishing the same row must not rename it.
        assert (
            publish._unique_app_name(session, 1, "My App", "r-self") == "My App"
        )

    def test_blank_name_falls_back_to_app(self, session):
        assert publish._unique_app_name(session, 1, "   ", None) == "App"

    def test_none_name_falls_back_to_app(self, session):
        assert publish._unique_app_name(session, 1, None, None) == "App"

    def test_strips_whitespace(self, session):
        assert publish._unique_app_name(session, 1, "  Spaced  ", None) == "Spaced"


# --------------------------------------------------------------------------- #
# 6. Publish flow (DB behaviour mirroring the endpoint)
# --------------------------------------------------------------------------- #
class TestPublishFlow:
    def test_private_then_public_reuses_row(self, session):
        project_id = "proj-42"

        # --- First publish: private (what the endpoint does for public=False) ---
        row = publish._find_row_for_project(session, project_id)
        assert row is None

        row = _make_row(
            "row-1",
            name="My App",
            owner_user_id=1,
            url="/api/apps-studio/serve/alice/my-app/",
            app_metadata={
                PUBLISHED_KEY: True,
                PUBLIC_KEY: False,
                PROJECT_KEY: project_id,
                "studio_owner": "alice",
                "studio_slug": "my-app",
            },
        )
        session.add(row)
        session.commit()
        session.refresh(row)

        assert row.type == "user"
        assert row.is_installed is False
        assert row.app_metadata[PUBLIC_KEY] is False
        first_id = row.id

        # --- Re-publish same project as public ---
        found = publish._find_row_for_project(session, project_id)
        assert found is not None
        assert found.id == first_id

        metadata = dict(found.app_metadata)
        metadata.update({PUBLIC_KEY: True, PUBLISHED_KEY: True})
        found.app_metadata = metadata
        found.type = "system"
        found.is_installed = False
        session.commit()
        session.refresh(found)

        # SAME row id reused.
        assert found.id == first_id
        assert found.type == "system"
        assert found.is_installed is False
        assert found.app_metadata[PUBLIC_KEY] is True
        assert found.app_metadata[PROJECT_KEY] == project_id

        # Only one row exists for the project.
        rows = session.query(DBApp).all()
        assert len(rows) == 1

    def test_private_publish_never_sets_is_installed(self, session):
        row = _make_row(
            "row-1",
            owner_user_id=1,
            app_metadata={
                PUBLISHED_KEY: True,
                PUBLIC_KEY: False,
                PROJECT_KEY: "proj-x",
            },
        )
        session.add(row)
        session.commit()
        session.refresh(row)

        assert row.is_installed is False
        assert row.type == "user"


# --------------------------------------------------------------------------- #
# 7. The DB constraint that makes _unique_app_name necessary
# --------------------------------------------------------------------------- #
class TestUniqueConstraint:
    def test_duplicate_name_same_owner_raises_integrity_error(self, session):
        session.add(_make_row("r1", name="My App", owner_user_id=1))
        session.commit()

        session.add(_make_row("r2", name="My App", owner_user_id=1))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    def test_same_name_different_owners_is_allowed(self, session):
        session.add(_make_row("r1", name="My App", owner_user_id=1))
        session.add(_make_row("r2", name="My App", owner_user_id=2))
        session.commit()

        rows = session.query(DBApp).all()
        assert len(rows) == 2

    def test_helper_avoids_the_constraint(self, session):
        """The suffix produced by the helper is what lets the insert succeed."""
        session.add(_make_row("r1", name="My App", owner_user_id=1))
        session.commit()

        unique_name = publish._unique_app_name(session, 1, "My App", "r-new")
        assert unique_name != "My App"

        session.add(_make_row("r-new", name=unique_name, owner_user_id=1))
        session.commit()

        assert session.query(DBApp).count() == 2