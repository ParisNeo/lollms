
# backend/disk_quota.py
"""
Per-user disk-space quota resolution, usage accounting, and enforcement.

Every user's productions (artefacts, discussions, workspaces, projects, images,
voices, notebooks, datastores, flow artefacts, DM/social uploads …) live under
one folder on disk: ``APP_DATA_DIR/users/<safe_username>`` (see
``backend.session.get_user_data_root``). This module measures that folder and
enforces an optional maximum size.

Resolution precedence (mirrors ``backend/token_quota.py``):
    1. Per-user override columns on ``User`` (when not NULL).
    2. Global defaults from ``settings`` (``disk_quota_*``).

``limit_bytes == 0`` means unlimited. ``disk_quota_exempt`` removes the user from
enforcement entirely, and admins are always exempt so a misconfigured limit can
never lock the sole administrator out of the platform.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from backend.settings import settings
from backend.session import get_user_data_root

# Human-friendly labels for the per-sub-folder usage breakdown.
CATEGORY_LABELS = {
    "discussions": "Discussions",
    "discussion_assets": "Workspaces & artefacts",
    "projects": "Projects",
    "images": "Images",
    "voices": "Voices",
    "safestores": "Datastores",
    "notebook_assets": "Notebooks",
    "flow_artefacts": "Flow artefacts",
    "dm_assets": "Direct messages",
    "social_assets": "Social uploads",
    "temp_uploads": "Temporary uploads",
}


@dataclass(frozen=True)
class DiskQuotaStatus:
    """Resolved, UI-facing snapshot of a user's disk quota and current usage."""
    enforced: bool
    exempt: bool
    limit_bytes: int  # 0 = unlimited
    used_bytes: int
    categories: Dict[str, int] = field(default_factory=dict)

    @property
    def remaining_bytes(self) -> Optional[int]:
        if self.limit_bytes <= 0:
            return None
        return max(0, self.limit_bytes - self.used_bytes)

    @property
    def exhausted(self) -> bool:
        return self.limit_bytes > 0 and self.used_bytes >= self.limit_bytes

    @property
    def percent_used(self) -> float:
        if self.limit_bytes <= 0:
            return 0.0
        return min(100.0, (self.used_bytes / self.limit_bytes) * 100.0)


def _coerce_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "enabled")
    return default


def _resolve_limit(override_value: Optional[int], setting_key: str) -> int:
    if override_value is not None:
        try:
            return max(0, int(override_value))
        except (TypeError, ValueError):
            pass
    try:
        return max(0, int(settings.get(setting_key, 0) or 0))
    except (TypeError, ValueError):
        return 0


def resolve_effective_disk_quota(user) -> tuple[bool, bool, int]:
    """Resolve ``(enforced, exempt, limit_bytes)`` for a user object."""
    is_admin = bool(getattr(user, "is_admin", False))
    exempt = bool(getattr(user, "disk_quota_exempt", False)) or is_admin

    enabled_override = getattr(user, "disk_quota_enabled", None)
    if enabled_override is not None:
        enabled = _coerce_bool(enabled_override, default=False)
    else:
        enabled = _coerce_bool(settings.get("disk_quota_enabled", False), default=False)

    limit_bytes = _resolve_limit(
        getattr(user, "disk_quota_limit_bytes", None), "disk_quota_limit_bytes"
    )
    return (enabled and not exempt and limit_bytes > 0, exempt, limit_bytes)


def _dir_size(path: Path) -> int:
    """Recursively sum file sizes under ``path``; tolerate races/missing files."""
    total = 0
    if not path.exists():
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except (OSError, FileNotFoundError):
                # A file can vanish mid-walk (concurrent delete); skip it rather
                # than aborting the whole accounting pass.
                continue
    return total


def compute_disk_usage(username: str) -> tuple[int, Dict[str, int]]:
    """Return ``(total_bytes, {category: bytes})`` for a user's data folder."""
    root = get_user_data_root(username)
    if not root.exists():
        return 0, {}

    categories: Dict[str, int] = {}
    counted = 0
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        size = _dir_size(entry)
        if size > 0:
            categories[entry.name] = size
        counted += size

    # Loose files sitting directly under the user root (rare, but possible).
    loose = 0
    for entry in root.iterdir():
        if entry.is_file():
            try:
                loose += entry.stat().st_size
            except OSError:
                continue
    total = counted + loose
    return total, categories


def get_disk_quota_status(user) -> DiskQuotaStatus:
    """Build a full :class:`DiskQuotaStatus` snapshot for the user."""
    enforced, exempt, limit_bytes = resolve_effective_disk_quota(user)
    used_bytes, categories = compute_disk_usage(getattr(user, "username", ""))
    return DiskQuotaStatus(
        enforced=enforced,
        exempt=exempt,
        limit_bytes=limit_bytes,
        used_bytes=used_bytes,
        categories=categories,
    )


def build_exhausted_message(status: DiskQuotaStatus) -> str:
    return (
        "Your storage quota is exhausted "
        f"({status.used_bytes:,} / {status.limit_bytes:,} bytes used). "
        "Delete some files or ask an administrator to raise your limit."
    )


class DiskQuotaExceeded(Exception):
    """Raised when an operation would push a user past their disk quota."""

    def __init__(self, status: DiskQuotaStatus):
        self.status = status
        self.message = build_exhausted_message(status)
        super().__init__(self.message)


def ensure_user_disk_quota(user, additional_bytes: int = 0) -> DiskQuotaStatus:
    """Raise :class:`DiskQuotaExceeded` if storing ``additional_bytes`` exceeds quota.

    Returns the resolved :class:`DiskQuotaStatus` when the write is allowed so
    callers can log/report it without recomputing.
    """
    status = get_disk_quota_status(user)
    if not status.enforced:
        return status
    projected = status.used_bytes + max(0, int(additional_bytes))
    if projected > status.limit_bytes:
        raise DiskQuotaExceeded(status)
    return status


def format_bytes(num: int) -> str:
    """Human-readable byte formatting (binary units)."""
    value = float(num or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} TB"
