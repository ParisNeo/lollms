
# scripts/init_flow_nodes.py
"""Seed the Flow Studio built-in node catalogue into the database.

The catalogue lives in ``backend/flow_node_catalog.py`` so both this script
and the application startup path share a single source of truth.
"""
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from backend.config import APP_DB_URL
from backend.db import init_database, session as db_session_module
from backend.flow_node_catalog import seed_builtin_nodes


def populate_nodes():
    print(f"Initializing database connection to {APP_DB_URL}...")
    init_database(APP_DB_URL)
    db = db_session_module.SessionLocal()
    try:
        inserted = seed_builtin_nodes(db)
        print(f"Flow node catalogue synced. Added {inserted} new definitions.")
    except Exception as e:
        print(f"Error seeding nodes: {e}")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    populate_nodes()
