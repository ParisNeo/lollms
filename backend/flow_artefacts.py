
"""Flow Studio artefact store.

A flow's outputs are stored inside a **Lollms discussion "project space"** so
every artefact produced by a run is a first-class discussion artefact:
it shows up in the Artefacts studio, the discussion data zone, and can be
viewed / downloaded / shared like any other discussion artefact.

Mapping
-------
* Each flow owns one discussion, with the deterministic id ``flow_<flow_id>``
  (created on demand via ``get_user_discussion(create_if_missing=True)``).
* Node outputs become discussion artefacts written with
  ``discussion.add_artefact(title, content, images=..., author=...)``.
* Binary payloads (image/audio/video) are ALSO mirrored on the current user's
  disk space under ``users/<username>/flow_artefacts/<flow_id>/<run_id>/`` and
  recorded in a per-run ``manifest.json`` so they can be re-downloaded with the
  correct filename/mime without depending on the discussion blob format.

All filesystem access is sandboxed under the user's data root: every path is
validated to stay inside it (no traversal from a crafted id).
"""

from __future__ import annotations

import base64
import json
import logging
import mimetypes
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.session import get_user_flow_artefacts_path

logger = logging.getLogger(__name__)


FLOW_DISCUSSION_PREFIX = "flow_"

# Mime -> extension fallback table (data URLs frequently omit a sane one).
_MIME_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/svg+xml": "svg",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/ogg": "ogg",
    "audio/flac": "flac",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "application/json": "json",
    "application/pdf": "pdf",
    "text/markdown": "md",
    "text/plain": "txt",
    "text/html": "html",
    "text/csv": "csv",
}

# How an output slot maps onto an artefact kind.
_KIND_BY_OUTPUT = {
    "image": "image",
    "audio": "audio",
    "video": "video",
    "text": "text",
    "json": "json",
    "list": "json",
    "any": "json",
}

# Discussion artefact_type per flow-artefact kind.
_DISCUSSION_TYPE_BY_KIND = {
    "image": "document",
    "audio": "document",
    "video": "document",
    "json": "document",
    "text": "document",
    "markdown": "document",
    "code": "code",
    "note": "note",
    "binary": "document",
}

_SAFE_CHARS = re.compile(r"[^A-Za-z0-9_\-]+")
_MAX_TEXT_BYTES = 25 * 1024 * 1024  # 25 MB cap for a single text artefact


def _safe_token(value: Any, fallback: str, max_len: int = 64) -> str:
    """Turn arbitrary text into a filesystem-safe token (never empty)."""
    token = _SAFE_CHARS.sub("_", str(value or "")).strip("_")
    return (token[:max_len] or fallback)


def _mime_to_ext(mime: str, default: str = "bin") -> str:
    mime = (mime or "").split(";", 1)[0].strip().lower()
    if mime in _MIME_EXTENSIONS:
        return _MIME_EXTENSIONS[mime]
    guessed = mimetypes.guess_extension(mime) if mime else None
    return (guessed or f".{default}").lstrip(".")


def _parse_data_url(value: str) -> Tuple[str, bytes]:
    """Return ``(mime, raw_bytes)`` for a data URL, or ``("", b"")``."""
    if not isinstance(value, str) or not value.startswith("data:"):
        return "", b""
    try:
        header, _, payload = value.partition(",")
        mime = header[5:].split(";", 1)[0].strip().lower()
        if ";base64" in header:
            raw = base64.b64decode(payload, validate=False)
        else:
            from urllib.parse import unquote_to_bytes

            raw = unquote_to_bytes(payload)
        return mime, raw
    except Exception:
        logger.debug("FlowArtefactStore: malformed data URL")
        return "", b""


def infer_mime_for_kind(kind: str, default: str = "") -> str:
    if default:
        return default
    return {
        "text": "text/plain",
        "markdown": "text/markdown",
        "json": "application/json",
        "image": "image/png",
        "audio": "audio/mpeg",
        "video": "video/mp4",
    }.get(kind, "application/octet-stream")


def flow_discussion_id(flow_id: str) -> str:
    """Deterministic discussion id backing a flow's project space."""
    return f"{FLOW_DISCUSSION_PREFIX}{flow_id}"


@dataclass
class FlowArtefact:
    """Metadata for one artefact stored on the user's disk."""

    id: str
    flow_id: str
    run_id: str
    node_id: str
    node_label: str
    name: str
    kind: str
    mime: str
    ext: str
    filename: str
    relative_path: str
    size: int
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = "node_output"
    discussion_id: str = ""
    discussion_artefact_title: str = ""

    def to_public(self) -> Dict[str, Any]:
        """JSON-serialisable shape returned by the API (no absolute paths)."""
        return {
            "id": self.id,
            "flow_id": self.flow_id,
            "run_id": self.run_id,
            "discussion_id": self.discussion_id or flow_discussion_id(self.flow_id),
            "discussion_artefact_title": self.discussion_artefact_title,
            "node_id": self.node_id,
            "node_label": self.node_label,
            "name": self.name,
            "kind": self.kind,
            "mime": self.mime,
            "ext": self.ext,
            "filename": self.filename,
            "relative_path": self.relative_path,
            "size": self.size,
            "created_at": self.created_at,
            "source": self.source,
            "download_url": f"/api/flows/artefacts/{self.id}",
        }


class FlowArtefactStore:
    """Read/write flow artefacts inside a user's sandboxed disk space.

    Artefacts are additionally written to the flow's Lollms discussion so they
    are visible in the Artefacts studio and the discussion data zone.
    """

    def __init__(self, username: str):
        self.username = username
        self.root: Path = get_user_flow_artefacts_path(username).resolve()

    # --- Discussion project space ------------------------------------------
    def get_flow_discussion(self, flow_id: str):
        """Fetch (creating on demand) the Lollms discussion backing a flow."""
        if not flow_id:
            return None
        try:
            from backend.discussion_manager import get_user_discussion

            return get_user_discussion(
                self.username, flow_discussion_id(flow_id), create_if_missing=True
            )
        except Exception:
            logger.debug(
                "FlowArtefactStore: could not resolve discussion for flow %s",
                flow_id,
                exc_info=True,
            )
            return None

    def _sync_to_discussion(
        self,
        *,
        flow_id: str,
        title: str,
        content: str,
        kind: str,
        images_b64: Optional[List[str]] = None,
    ) -> Tuple[str, str]:
        """Write an artefact into the flow's discussion. Returns (disc_id, title).

        Never raises: a discussion failure must not lose the on-disk artefact.
        """
        disc_id = flow_discussion_id(flow_id)
        try:
            discussion = self.get_flow_discussion(flow_id)
            if discussion is None:
                return disc_id, ""
            artefact_type = _DISCUSSION_TYPE_BY_KIND.get(kind, "document")
            discussion.add_artefact(
                title,
                content,
                images=images_b64 or [],
                author=self.username,
                active=False,
                artefact_type=artefact_type,
            )
            try:
                from lollms_client.lollms_discussion import ArtefactVisibility

                discussion.artefacts.set_visibility(title, ArtefactVisibility.FULL)
            except Exception:
                logger.debug("FlowArtefactStore: could not set artefact visibility", exc_info=True)
            discussion.commit()
            return disc_id, title
        except Exception:
            logger.warning(
                "FlowArtefactStore: failed to mirror artefact '%s' into discussion %s",
                title,
                disc_id,
                exc_info=True,
            )
            return disc_id, ""

    # --- Path safety --------------------------------------------------------
    def _safe_join(self, *parts: str) -> Path:
        """Join under ``self.root`` and refuse anything escaping it."""
        candidate = self.root.joinpath(*[p for p in parts if p]).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("Artefact path escapes the user's disk space.")
        return candidate

    def _run_dir(self, flow_id: str, run_id: str, create: bool = False) -> Path:
        directory = self._safe_join(
            _safe_token(flow_id, "flow"), _safe_token(run_id, "run")
        )
        if create:
            directory.mkdir(parents=True, exist_ok=True)
        return directory

    # --- Manifest -----------------------------------------------------------
    def _manifest_path(self, flow_id: str, run_id: str) -> Path:
        return self._run_dir(flow_id, run_id) / "manifest.json"

    def _write_manifest(self, flow_id: str, run_id: str, artefacts: List[Dict[str, Any]]) -> None:
        path = self._manifest_path(flow_id, run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"flow_id": flow_id, "run_id": run_id, "artefacts": artefacts}, fh, indent=2)
        os.replace(tmp, path)

    def _read_manifest(self, flow_id: str, run_id: str) -> Dict[str, Any]:
        path = self._manifest_path(flow_id, run_id)
        if not path.is_file():
            return {"flow_id": flow_id, "run_id": run_id, "artefacts": []}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("artefacts"), list):
                return data
        except (OSError, ValueError):
            logger.warning("FlowArtefactStore: unreadable manifest %s", path)
        return {"flow_id": flow_id, "run_id": run_id, "artefacts": []}

    # --- Writing ------------------------------------------------------------
    def save_bytes(
        self,
        *,
        flow_id: str,
        run_id: str,
        node_id: str,
        node_label: str,
        name: str,
        raw: bytes,
        kind: str = "binary",
        mime: str = "",
        source: str = "node_output",
        mirror_to_discussion: bool = True,
    ) -> Dict[str, Any]:
        """Persist raw bytes as an artefact, mirroring it into the discussion."""
        if raw is None:
            raw = b""
        if not isinstance(raw, (bytes, bytearray)):
            raw = str(raw).encode("utf-8")
        raw = bytes(raw)

        mime = infer_mime_for_kind(kind, mime)
        ext = _mime_to_ext(mime, "bin")
        artefact_id = uuid.uuid4().hex
        safe_name = _safe_token(name, "artefact", max_len=80)
        filename = f"{artefact_id[:12]}__{safe_name}.{ext}"

        run_dir = self._run_dir(flow_id, run_id, create=True)
        target = self._safe_join(
            _safe_token(flow_id, "flow"), _safe_token(run_id, "run"), filename
        )
        with open(target, "wb") as fh:
            fh.write(raw)

        # Mirror binary payloads into the discussion artefact space.
        disc_id, disc_title = flow_discussion_id(flow_id), ""
        if mirror_to_discussion:
            if kind == "image":
                disc_id, disc_title = self._sync_to_discussion(
                    flow_id=flow_id,
                    title=f"{safe_name}.{ext}",
                    content="",
                    kind=kind,
                    images_b64=[base64.b64encode(raw).decode("ascii")],
                )
            elif kind in ("text", "json", "markdown", "code", "note"):
                disc_id, disc_title = self._sync_to_discussion(
                    flow_id=flow_id,
                    title=f"{safe_name}.{ext}",
                    content=raw.decode("utf-8", errors="replace"),
                    kind=kind,
                )

        artefact = FlowArtefact(
            id=artefact_id,
            flow_id=flow_id,
            run_id=run_id,
            node_id=str(node_id or ""),
            node_label=str(node_label or ""),
            name=safe_name,
            kind=kind,
            mime=mime,
            ext=ext,
            filename=filename,
            relative_path=f"{_safe_token(flow_id, 'flow')}/{_safe_token(run_id, 'run')}/{filename}",
            size=len(raw),
            source=source,
            discussion_id=disc_id,
            discussion_artefact_title=disc_title,
        ).to_public()

        manifest = self._read_manifest(flow_id, run_id)
        manifest["artefacts"].append(artefact)
        self._write_manifest(flow_id, run_id, manifest["artefacts"])
        return artefact

    def save_text(
        self,
        *,
        flow_id: str,
        run_id: str,
        node_id: str,
        node_label: str,
        name: str,
        text: str,
        kind: str = "text",
        mime: str = "",
        source: str = "node_output",
    ) -> Dict[str, Any]:
        payload = ("" if text is None else str(text)).encode("utf-8")
        if len(payload) > _MAX_TEXT_BYTES:
            payload = payload[:_MAX_TEXT_BYTES]
        return self.save_bytes(
            flow_id=flow_id,
            run_id=run_id,
            node_id=node_id,
            node_label=node_label,
            name=name,
            raw=payload,
            kind=kind,
            mime=mime or infer_mime_for_kind(kind),
            source=source,
        )

    def save_json(
        self,
        *,
        flow_id: str,
        run_id: str,
        node_id: str,
        node_label: str,
        name: str,
        value: Any,
        source: str = "node_output",
    ) -> Dict[str, Any]:
        try:
            payload = json.dumps(value, indent=2, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            payload = json.dumps(str(value), ensure_ascii=False)
        return self.save_text(
            flow_id=flow_id,
            run_id=run_id,
            node_id=node_id,
            node_label=node_label,
            name=name,
            text=payload,
            kind="json",
            mime="application/json",
            source=source,
        )

    def save_data_url(
        self,
        *,
        flow_id: str,
        run_id: str,
        node_id: str,
        node_label: str,
        name: str,
        data_url: str,
        kind: str = "binary",
        source: str = "node_output",
    ) -> Optional[Dict[str, Any]]:
        """Persist a ``data:<mime>;base64,...`` payload (image/audio/video)."""
        mime, raw = _parse_data_url(data_url)
        if not raw:
            return None
        return self.save_bytes(
            flow_id=flow_id,
            run_id=run_id,
            node_id=node_id,
            node_label=node_label,
            name=name,
            raw=raw,
            kind=kind,
            mime=mime,
            source=source,
        )

    # --- Reading ------------------------------------------------------------
    def list_artefacts(self, flow_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """List artefacts for one flow (or every flow of the user)."""
        artefacts: List[Dict[str, Any]] = []
        if flow_id:
            flow_dirs = [self._safe_join(_safe_token(flow_id, "flow"))]
        else:
            flow_dirs = [p for p in self.root.iterdir() if p.is_dir()] if self.root.is_dir() else []

        for flow_dir in flow_dirs:
            if not flow_dir.is_dir():
                continue
            for run_dir in flow_dir.iterdir():
                if not run_dir.is_dir():
                    continue
                manifest = self._read_manifest(flow_dir.name, run_dir.name)
                for item in manifest.get("artefacts", []):
                    if isinstance(item, dict) and item.get("id"):
                        artefacts.append(item)
        artefacts.sort(key=lambda a: a.get("created_at") or "", reverse=True)
        return artefacts

    def resolve(self, artefact_id: str) -> Tuple[Dict[str, Any], Path]:
        """Locate an artefact by id across the user's flows.

        Raises ``FileNotFoundError`` when the artefact does not exist or its
        recorded file is missing; ``ValueError`` on any path violation.
        """
        if not artefact_id:
            raise FileNotFoundError("Empty artefact id")
        if not re.fullmatch(r"[A-Za-z0-9_\-]{8,64}", artefact_id):
            raise ValueError("Malformed artefact id")

        for flow_dir in (self.root.iterdir() if self.root.is_dir() else []):
            if not flow_dir.is_dir():
                continue
            for run_dir in flow_dir.iterdir():
                if not run_dir.is_dir():
                    continue
                manifest = self._read_manifest(flow_dir.name, run_dir.name)
                for item in manifest.get("artefacts", []):
                    if item.get("id") != artefact_id:
                        continue
                    relative = item.get("relative_path") or ""
                    path = self._safe_join(*relative.split("/"))
                    if not path.is_file():
                        raise FileNotFoundError("Artefact payload missing on disk")
                    return item, path
        raise FileNotFoundError(f"Artefact '{artefact_id}' not found")

    def delete(self, artefact_id: str) -> None:
        """Remove an artefact file, its manifest entry and its discussion copy."""
        item, path = self.resolve(artefact_id)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise RuntimeError(f"Could not delete artefact file: {exc}") from exc

        flow_id, run_id = item.get("flow_id"), item.get("run_id")
        if flow_id and run_id:
            manifest = self._read_manifest(flow_id, run_id)
            remaining = [a for a in manifest.get("artefacts", []) if a.get("id") != artefact_id]
            self._write_manifest(flow_id, run_id, remaining)

        disc_title = item.get("discussion_artefact_title")
        if flow_id and disc_title:
            try:
                discussion = self.get_flow_discussion(flow_id)
                if discussion is not None:
                    discussion.artefacts.remove(disc_title)
                    discussion.commit()
            except Exception:
                logger.debug("FlowArtefactStore: discussion delete failed", exc_info=True)


def is_capturable_output(key: str, value: Any, type_hint: str = "") -> bool:
    """Decide whether a node output slot warrants an artefact."""
    if value is None or value == "" or value == {} or value == []:
        return False

    hint = (type_hint or "").lower()
    if isinstance(value, str) and value.startswith("data:"):
        return True
    if hint in ("image", "audio", "video"):
        return isinstance(value, str) and (value.startswith("data:") or "+base64," in value)
    if isinstance(value, (bytes, bytearray)):
        return True
    if isinstance(value, str):
        lowered = key.lower()
        if lowered in ("model", "target_node_id", "datastore", "item_input"):
            return False
        return len(value.strip()) > 0
    if isinstance(value, (dict, list)):
        return True
    return False


def kind_for_output(key: str, value: Any, type_hint: str = "") -> str:
    hint = (type_hint or "").lower()
    if isinstance(value, str) and value.startswith("data:"):
        mime = value[5:].split(";", 1)[0].split(",", 1)[0].lower()
        if mime.startswith("image/"):
            return "image"
        if mime.startswith("audio/"):
            return "audio"
        if mime.startswith("video/"):
            return "video"
    if hint in _KIND_BY_OUTPUT:
        return _KIND_BY_OUTPUT[hint]
    lowered = key.lower()
    if "image" in lowered:
        return "image"
    if "audio" in lowered or "voice" in lowered:
        return "audio"
    if "video" in lowered:
        return "video"
    if isinstance(value, (dict, list)):
        return "json"
    return "text"
