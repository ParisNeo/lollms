
"""
Studio catalog & global enable/disable flags.

A *studio* is a top-level workspace surface of the platform (Chat, Image,
Voices, Apps …). Operators may deactivate a studio globally from the admin
"Studios Controller"; a deactivated studio disappears from the Studio Dock,
the studio tab bar and the account "Studios" menu for every user.

Storage: a single ``GlobalConfig`` row keyed ``studios_enabled`` holding a
``{studio_id: bool}`` mapping. A studio that has no explicit entry is
**enabled** — that keeps existing installations (which have no row at all)
fully functional instead of silently hiding every studio after an upgrade.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.db.models.config import GlobalConfig

#: GlobalConfig key holding the ``{studio_id: bool}`` enable map.
STUDIOS_ENABLED_CONFIG_KEY = "studios_enabled"
STUDIOS_ENABLED_CATEGORY = "Studios"

#: Ordered catalog of every deactivatable studio.
#: ``id`` is the flag key and the identifier shared with the frontend.
#: ``icon`` is a semantic hint the WebUI maps to one of its icon components.
STUDIO_CATALOG: List[Dict[str, str]] = [
    {"id": "chat", "name": "Discussion Studio", "description": "Chat and generation with the AI", "category": "Core", "icon": "chat"},
    {"id": "feed", "name": "Social Feed", "description": "Posts, friends and direct messages", "category": "Core", "icon": "home"},
    {"id": "news", "name": "News Studio", "description": "Curated articles and RSS feeds", "category": "Content", "icon": "news"},
    {"id": "notes", "name": "Notes Studio", "description": "Research notes and documentation", "category": "Content", "icon": "notes"},
    {"id": "skills", "name": "Skills Studio", "description": "AI capabilities and tool skills", "category": "Content", "icon": "skills"},
    {"id": "artefacts", "name": "Artefacts Studio", "description": "Live apps, SVG and code artefacts", "category": "Content", "icon": "artefacts"},
    {"id": "notebooks", "name": "Notebook Studio", "description": "Books, slides and research reports", "category": "Content", "icon": "notebooks"},
    {"id": "data", "name": "Data Studio", "description": "RAG datastores and knowledge bases", "category": "Content", "icon": "data"},
    {"id": "flows", "name": "Flow Studio", "description": "Visual workflows and agent logic", "category": "Builders", "icon": "flows"},
    {"id": "apps", "name": "Apps Studio", "description": "Build, preview and publish apps", "category": "Builders", "icon": "apps"},
    {"id": "personalities", "name": "Personality Studio", "description": "AI persona and character design", "category": "Builders", "icon": "personalities"},
    {"id": "images", "name": "Image Studio", "description": "Image generation and albums", "category": "Creative", "icon": "images"},
    {"id": "music", "name": "Music Studio", "description": "Music composition and generation", "category": "Creative", "icon": "music"},
    {"id": "video", "name": "Video Studio", "description": "Video and motion generation", "category": "Creative", "icon": "video"},
    {"id": "voices", "name": "Voices Studio", "description": "Text-to-speech, cloning and transcription", "category": "Creative", "icon": "voices"},
    {"id": "characters", "name": "Character Studio", "description": "Consistent character design", "category": "Creative", "icon": "characters"},
    {"id": "comics", "name": "Comic Book Studio", "description": "Storyboards and comic pages", "category": "Creative", "icon": "comics"},
]

STUDIO_IDS: List[str] = [entry["id"] for entry in STUDIO_CATALOG]
_STUDIO_ID_SET = frozenset(STUDIO_IDS)


def _load_enabled_map(db: Session) -> Dict[str, bool]:
    """Read the persisted enable map (empty dict when unset or malformed)."""
    row = (
        db.query(GlobalConfig)
        .filter(GlobalConfig.key == STUDIOS_ENABLED_CONFIG_KEY)
        .first()
    )
    if not row or row.value is None:
        return {}

    raw: Any = row.value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {}
    if isinstance(raw, dict) and "value" in raw and "type" in raw:
        raw = raw["value"]
    if not isinstance(raw, dict):
        return {}

    enabled: Dict[str, bool] = {}
    for key, value in raw.items():
        if key in _STUDIO_ID_SET:
            enabled[key] = bool(value)
    return enabled


def save_enabled_map(db: Session, updates: Dict[str, Any]) -> Dict[str, bool]:
    """Merge ``updates`` into the persisted map and return the merged result."""
    import json as _json

    enabled = _load_enabled_map(db)
    for key, value in updates.items():
        if key in _STUDIO_ID_SET:
            enabled[key] = bool(value)

    payload = _json.dumps({"type": "json", "value": enabled})
    row = (
        db.query(GlobalConfig)
        .filter(GlobalConfig.key == STUDIOS_ENABLED_CONFIG_KEY)
        .first()
    )
    if row:
        row.value = payload
        row.description = "Global enable/disable map for platform studios."
        row.category = STUDIOS_ENABLED_CATEGORY
    else:
        row = GlobalConfig(
            key=STUDIOS_ENABLED_CONFIG_KEY,
            value=payload,
            description="Global enable/disable map for platform studios.",
            category=STUDIOS_ENABLED_CATEGORY,
        )
        db.add(row)
    db.commit()
    return enabled


def get_enabled_studios(db: Optional[Session] = None, enabled_map: Optional[Dict[str, bool]] = None) -> List[str]:
    """Return the list of currently enabled studio ids (default: everything on)."""
    mapping = enabled_map if enabled_map is not None else (_load_enabled_map(db) if db is not None else {})
    return [sid for sid in STUDIO_IDS if mapping.get(sid, True)]


def get_studio_settings(db: Session) -> Dict[str, Any]:
    """Full payload for the admin UI: catalog entries annotated with their flag."""
    mapping = _load_enabled_map(db)
    studios = [
        {**entry, "enabled": mapping.get(entry["id"], True)}
        for entry in STUDIO_CATALOG
    ]
    return {"studios": studios, "enabled_ids": get_enabled_studios(enabled_map=mapping)}
