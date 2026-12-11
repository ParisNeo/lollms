
# backend/routers/apps_studio_sharing.py
"""
App sharing for the Apps Studio.

An app's owner may grant friends read access to it. Grants live in the project
discussion's metadata (``app_project_shares``), so they travel with the project
and survive restarts without a new table.

Sharing is **read-only by design**: a friend can open and use the app (view its
files, run it, use its data under ``scope: "user"`` with their own private
database) but can never edit it. Editing stays gated by ``_can_edit`` — owner,
or administrator for zoo apps — so a grant can never escalate into write access.
"""
from typing import Any, Dict, List, Optional

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.db import get_db
from backend.db.base import FriendshipStatus
from backend.db.models.user import Friendship
from backend.models import UserAuthDetails
from backend.session import get_current_active_user

# Metadata key holding the grant list: [{"username": str, "can_use": bool}]
SHARES_KEY = "app_project_shares"


class SharePayload(BaseModel):
    usernames: List[str] = []


def friend_usernames(db: Session, username: str) -> set:
    """Usernames of ``username``'s accepted friends."""
    from backend.db.models.user import User as DBUser

    db_user = db.query(DBUser).filter(DBUser.username == username).first()
    if not db_user:
        return set()

    rows = (
        db.query(Friendship)
        .options(joinedload(Friendship.user1), joinedload(Friendship.user2))
        .filter(
            or_(Friendship.user1_id == db_user.id, Friendship.user2_id == db_user.id),
            Friendship.status == FriendshipStatus.ACCEPTED,
        )
        .all()
    )
    names = set()
    for row in rows:
        friend = row.user2 if row.user1_id == db_user.id else row.user1
        if friend is not None:
            names.add(friend.username)
    return names


def read_shares(discussion) -> List[str]:
    """Usernames an app is currently shared with."""
    metadata = discussion.metadata or {}
    raw = metadata.get(SHARES_KEY)
    if isinstance(raw, str):
        try:
            import json

            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    names: List[str] = []
    for entry in raw:
        if isinstance(entry, dict) and entry.get("username"):
            names.append(str(entry["username"]))
        elif isinstance(entry, str):
            names.append(entry)
    # Deduplicate while preserving order.
    return list(dict.fromkeys(names))


def write_shares(discussion, usernames: List[str]) -> List[str]:
    """Persist the grant list (deduplicated, order preserved)."""
    clean = list(dict.fromkeys(str(u).strip() for u in usernames if str(u).strip()))
    discussion.set_metadata_item(SHARES_KEY, [{"username": u, "can_use": True} for u in clean])
    return clean


def is_shared_with(discussion, username: str) -> bool:
    return username in read_shares(discussion)


def revoke_all_shares(discussion) -> None:
    """Drop every grant (used when the app changes owner or is archived)."""
    discussion.set_metadata_item(SHARES_KEY, [])


def build_app_sharing_router(router: APIRouter) -> None:
    """Register the share endpoints on the Apps Studio router."""

    @router.get("/apps/{project_id}/shares")
    async def get_app_shares(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ):
        """Who this app is shared with, plus the owner's friend list."""
        from backend.routers.apps_studio import (
            _load_project_editable,
            _owner_of,
            _read_settings,
        )

        discussion = _load_project_editable(project_id, current_user)
        owner = _owner_of(discussion)
        settings = _read_settings(discussion)
        shared = read_shares(discussion)
        friends = sorted(friend_usernames(db, current_user.username))

        return {
            "shared_with": shared,
            # `friends` powers the picker: every friend can be granted access.
            "friends": friends,
            # Anything not in `friends` is shown separately so an owner can see
            # stale grants (a former friend still holding access).
            "non_friends": [name for name in shared if name not in set(friends)],
            "can_share": settings["source"] != "zoo" and owner == current_user.username,
            "share_url": f"/api/apps-studio/serve/{owner}/{settings['slug']}/",
        }

    @router.put("/apps/{project_id}/shares")
    async def set_app_shares(
        project_id: str,
        payload: SharePayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ):
        """
        Replace the access list.

        Only the owner of a *user* app may share it: zoo apps are already usable
        by everyone, so sharing them would be meaningless (and would let a
        non-admin widen access to admin-installed content).
        """
        from backend.routers.apps_studio import (
            _load_project_editable,
            _owner_of,
            _read_settings,
        )

        discussion = _load_project_editable(project_id, current_user)
        _assert_can_manage_shares(discussion, current_user)

        allowed = friend_usernames(db, current_user.username)
        requested = [str(name).strip() for name in payload.usernames if str(name).strip()]
        if current_user.username in requested:
            raise HTTPException(status_code=400, detail="You already own this app.")

        outsiders = [name for name in requested if name not in allowed]
        if outsiders:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Only accepted friends can be granted access: "
                    + ", ".join(sorted(outsiders))
                ),
            )

        shared = write_shares(discussion, requested)
        discussion.commit()

        owner = _owner_of(discussion)
        settings = _read_settings(discussion)
        return {
            "shared_with": shared,
            "share_url": f"/api/apps-studio/serve/{owner}/{settings['slug']}/",
        }

    @router.delete("/apps/{project_id}/shares/{username}")
    async def revoke_app_share(
        project_id: str,
        username: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """Revoke one grant."""
        from backend.routers.apps_studio import (
            _load_project_editable,
            _owner_of,
            _read_settings,
        )

        discussion = _load_project_editable(project_id, current_user)
        _assert_can_manage_shares(discussion, current_user)

        remaining = [name for name in read_shares(discussion) if name != username]
        write_shares(discussion, remaining)
        discussion.commit()

        owner = _owner_of(discussion)
        settings = _read_settings(discussion)
        return {
            "shared_with": remaining,
            "share_url": f"/api/apps-studio/serve/{owner}/{settings['slug']}/",
        }


def _assert_can_manage_shares(discussion, current_user: UserAuthDetails) -> None:
    """Sharing is an owner-only action on user apps."""
    from backend.routers.apps_studio import _owner_of, _read_settings

    settings = _read_settings(discussion)
    if settings["source"] == "zoo":
        raise HTTPException(
            status_code=400,
            detail="Apps installed from the Apps Zoo are already available to everyone.",
        )
    if _owner_of(discussion) != current_user.username:
        raise HTTPException(status_code=403, detail="Only the app owner can change sharing.")
