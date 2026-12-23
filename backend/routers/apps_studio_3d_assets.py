
# backend/routers/apps_studio_3d_assets.py
"""
Asset generation and inspection for Apps Studio, with first-class 3D support.

Why this exists
---------------
A game is not a form. It is a document that *loads binary assets* -- textures,
meshes, audio -- and fails silently when one is missing, misnamed, or the wrong
shape. Two things were missing:

**Generation.** Textures had to be produced by hand and uploaded through the
    browser. Nothing let the model that writes the game also produce the art it
    needs, so games were built against placeholder gradients.

**Inspection.** The model is blind. ``_list_file_artefacts`` only sees *text*
    artefacts, and uploaded binaries live in ``settings["assets"]`` as bare path
    strings. So the model cannot know that ``textures/wood.png`` is 96x96 (not
    power-of-two), that its GLB has no animations, or that the app references
    ``textures/rock.png`` which does not exist. It guesses, and the guess ships.

This module closes both gaps without adding a dependency: image dimensions and
glTF/GLB structure are read from the file headers directly (PNG IHDR, JPEG SOF,
WebP VP8/VP8L/VP8X, GIF LSD, and the GLB chunk table), so inspection works on a
stock install.

Design notes
------------
* Nothing here imports the rest of the package at module level. ``apps_studio``
  imports this module during router assembly, so eager imports would be circular
  -- the same contract every ``apps_studio_*`` helper follows.
* Binaries are written through the *same* path as a browser upload
  (``_ensure_project_workspace`` + ``settings["assets"]``), so the existing
  pruning, serving and export pipelines pick them up with no special casing.
* Everything the model reads is ASCII and line-oriented: a report it can reason
  about, not a JSON blob it has to re-derive.
"""

import json
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Extensions the studio recognises as binary scene/media assets. Text formats
# (.gltf, .obj, .mtl) are artefacts and are therefore already visible to the
# model; these are the ones it cannot read on its own.
BINARY_ASSET_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".bmp",
    ".glb", ".ktx2", ".basis", ".dds", ".hdr", ".exr",
    ".fbx", ".bin", ".mp3", ".ogg", ".wav", ".mp4", ".webm", ".woff2",
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".bmp"}
SCENE_EXTENSIONS = {".glb", ".gltf", ".fbx", ".obj"}

# Generous but bounded: a report must never grow to megabytes because an app
# ships a 40 MB audio file.
MAX_INVENTORY_ENTRIES = 200

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GLB_MAGIC = b"glTF"
GLB_CHUNK_JSON = 0x4E4F534A
GLB_CHUNK_BIN = 0x004E4942


# --------------------------------------------------------------------------- #
# Image headers -- dimensions without decoding the pixels
# --------------------------------------------------------------------------- #
def _png_size(data: bytes) -> Optional[Tuple[int, int]]:
    """Dimensions from a PNG IHDR chunk (bytes 16..24, big-endian)."""
    if len(data) < 24 or not data.startswith(PNG_MAGIC):
        return None
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def _gif_size(data: bytes) -> Optional[Tuple[int, int]]:
    """Dimensions from the GIF logical screen descriptor (little-endian)."""
    if len(data) < 10 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    width, height = struct.unpack("<HH", data[6:10])
    return int(width), int(height)


def _webp_size(data: bytes) -> Optional[Tuple[int, int]]:
    """
    Dimensions from a WebP container, covering all three payload flavours.

    VP8X (extended) stores canvas size minus one at 24..30, VP8 (lossy) stores
    it in the frame header, and VP8L (lossless) packs both axes into 4 bytes
    with a 14-bit offset. Guessing one variant is how tools report 0x0.
    """
    if len(data) < 30 or not data.startswith(b"RIFF") or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if chunk == b"VP8 ":
        marker = data.find(b"\x9d\x01\x2a", 20, 40)
        if marker == -1 or len(data) < marker + 7:
            return None
        width, height = struct.unpack("<HH", data[marker + 3:marker + 7])
        return int(width) & 0x3FFF, int(height) & 0x3FFF
    if chunk == b"VP8L":
        if len(data) < 25 or data[20] != 0x2F:
            return None
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def _jpeg_size(data: bytes) -> Optional[Tuple[int, int]]:
    """
    Dimensions from a JPEG by walking the marker segments to the first SOFn.

    A JPEG has no fixed header offset: the SOF marker sits after an arbitrary
    run of APPn/COM segments, so scanning is the only correct approach.
    """
    if len(data) < 4 or not data.startswith(b"\xff\xd8\xff"):
        return None
    index = 2
    total = len(data)
    while index < total - 9:
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        # Standalone markers carry no length field.
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        if marker == 0xFF:
            index += 1
            continue
        segment_length = struct.unpack(">H", data[index + 2:index + 4])[0]
        # SOF0..SOF15, excluding the non-frame markers DHT(C4), JPG(C8), DAC(CC).
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[index + 5:index + 9])
            return int(width), int(height)
        index += 2 + segment_length
    return None


def image_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    """Best-effort ``(width, height)`` for a supported image payload."""
    for reader in (_png_size, _gif_size, _webp_size, _jpeg_size):
        try:
            size = reader(data)
        except Exception:
            size = None
        if size:
            return size
    return None


# --------------------------------------------------------------------------- #
# glTF / GLB structure -- what the scene actually contains
# --------------------------------------------------------------------------- #
def _summarise_gltf_document(document: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a glTF JSON document to the facts an author needs."""
    meshes = document.get("meshes") or []
    materials = document.get("materials") or []
    textures = document.get("textures") or []
    images = document.get("images") or []
    animations = document.get("animations") or []
    nodes = document.get("nodes") or []

    primitive_count = 0
    for mesh in meshes:
        primitive_count += len(mesh.get("primitives") or [])

    # Which images are embedded (bufferView) versus external (a uri the app must
    # actually ship)? An external uri that is missing is the classic "model
    # loads but is untextured" bug.
    embedded = 0
    external: List[str] = []
    for image in images:
        if "bufferView" in image:
            embedded += 1
        elif image.get("uri"):
            uri = str(image["uri"])
            if not uri.startswith("data:"):
                external.append(uri)

    skinned = any("skin" in node for node in nodes)
    has_morph = any(
        mesh.get("primitives") and any("targets" in prim for prim in mesh["primitives"])
        for mesh in meshes
    )

    return {
        "generator": str((document.get("asset") or {}).get("generator") or ""),
        "version": str((document.get("asset") or {}).get("version") or ""),
        "nodes": len(nodes),
        "meshes": len(meshes),
        "primitives": primitive_count,
        "materials": len(materials),
        "textures": len(textures),
        "images": len(images),
        "images_embedded": embedded,
        "images_external": external[:12],
        "animations": [str(a.get("name") or f"animation_{i}") for i, a in enumerate(animations)][:12],
        "animation_count": len(animations),
        "skinned": skinned,
        "morph_targets": has_morph,
    }


def glb_summary(data: bytes) -> Optional[Dict[str, Any]]:
    """Parse a GLB container and summarise its JSON chunk."""
    if len(data) < 20 or not data.startswith(GLB_MAGIC):
        return None
    try:
        _magic, version, total_length = struct.unpack("<4sII", data[:12])
        chunk_length, chunk_type = struct.unpack("<II", data[12:20])
        if chunk_type != GLB_CHUNK_JSON:
            return None
        payload = data[20:20 + chunk_length]
        document = json.loads(payload.decode("utf-8", errors="replace").rstrip("\x00 "))
    except Exception:
        return None
    if not isinstance(document, dict):
        return None
    summary = _summarise_gltf_document(document)
    summary["container"] = "glb"
    summary["glb_version"] = int(version)
    summary["file_bytes"] = int(total_length)
    return summary


def gltf_summary(text: str) -> Optional[Dict[str, Any]]:
    """Summarise a plain-text .gltf document."""
    try:
        document = json.loads(text)
    except Exception:
        return None
    if not isinstance(document, dict):
        return None
    summary = _summarise_gltf_document(document)
    summary["container"] = "gltf"
    return summary


# --------------------------------------------------------------------------- #
# One asset, described
# --------------------------------------------------------------------------- #
def _is_power_of_two(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0


def describe_binary_asset(relative: str, data: bytes) -> Dict[str, Any]:
    """
    Report the facts an author needs about one binary asset.

    ``kind`` is the discriminator the caller switches on: ``image`` carries
    dimensions and a power-of-two verdict (the single most common cause of
    blurry or smeared textures on GPU-backed renderers), ``scene`` carries mesh
    and animation counts.
    """
    path = Path(relative)
    suffix = path.suffix.lower()
    report: Dict[str, Any] = {
        "path": relative,
        "extension": suffix,
        "bytes": len(data),
        "kind": "other",
    }
    if not data:
        report["problem"] = "The file is empty (0 bytes)."
        return report

    if suffix in IMAGE_EXTENSIONS:
        dimensions = image_dimensions(data)
        report["kind"] = "image"
        if dimensions:
            width, height = dimensions
            report["width"] = width
            report["height"] = height
            report["aspect"] = round(width / height, 3) if height else None
            # GPU samplers want power-of-two; non-PoT is legal but costs mips
            # and, on WebGL1, forbids repeat wrapping.
            report["power_of_two"] = _is_power_of_two(width) and _is_power_of_two(height)
            report["square"] = width == height
        else:
            report["problem"] = "Dimensions could not be read; the file may be truncated or not a real image."
        return report

    if suffix == ".glb":
        summary = glb_summary(data)
        report["kind"] = "scene"
        if summary:
            report.update(summary)
            if summary["meshes"] == 0:
                report["problem"] = "The GLB parses but contains no meshes -- nothing will render."
            elif summary["animation_count"] == 0:
                report["note"] = "No animations: the scene is static."
        else:
            report["problem"] = "Not a readable GLB container (bad magic, version, or JSON chunk)."
        return report

    if suffix == ".gltf":
        summary = gltf_summary(data.decode("utf-8", errors="replace"))
        report["kind"] = "scene"
        if summary:
            report.update(summary)
        else:
            report["problem"] = "Not valid glTF JSON."
        return report

    if suffix in BINARY_ASSET_EXTENSIONS:
        report["kind"] = "media"
    return report


def describe_text_asset(relative: str, text: str) -> Dict[str, Any]:
    """Describe a text asset the model can already read, without dumping it."""
    suffix = Path(relative).suffix.lower()
    report: Dict[str, Any] = {
        "path": relative,
        "extension": suffix,
        "bytes": len(text.encode("utf-8", errors="replace")),
        "kind": "text",
    }
    if suffix == ".gltf":
        summary = gltf_summary(text)
        report["kind"] = "scene"
        if summary:
            report.update(summary)
        else:
            report["problem"] = "Not valid glTF JSON."
        return report
    if suffix == ".obj":
        report["kind"] = "scene"
        vertices = sum(1 for line in text.splitlines() if line.startswith("v "))
        faces = sum(1 for line in text.splitlines() if line.startswith("f "))
        materials = [line.split(maxsplit=1)[1].strip() for line in text.splitlines() if line.startswith("mtllib ")]
        report.update({"vertices": vertices, "faces": faces, "material_libraries": materials[:6]})
        if faces == 0:
            report["problem"] = "The OBJ declares no faces -- nothing will render."
        return report
    report["lines"] = text.count("\n") + 1
    return report


# --------------------------------------------------------------------------- #
# Whole-app inventory
# --------------------------------------------------------------------------- #
def _asset_paths_from_settings(settings: Dict[str, Any]) -> List[str]:
    seen: List[str] = []
    for entry in settings.get("assets") or []:
        clean = str(entry or "").strip()
        if clean and clean not in seen:
            seen.append(clean)
    return seen[:MAX_INVENTORY_ENTRIES]


def _read_within(root: Path, relative: str) -> Optional[bytes]:
    """Read one asset, refusing anything that escapes the served root."""
    try:
        candidate = (root / relative).resolve()
        if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
            return None
        return candidate.read_bytes()
    except OSError:
        return None


def build_asset_inventory(root: Path, settings: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Describe every uploaded binary asset of an app."""
    inventory: List[Dict[str, Any]] = []
    for relative in _asset_paths_from_settings(settings):
        data = _read_within(root, relative)
        if data is None:
            inventory.append({
                "path": relative,
                "kind": "missing",
                "problem": "Registered in the app but absent on disk.",
            })
            continue
        inventory.append(describe_binary_asset(relative, data))
    return inventory


def _referenced_asset_paths(discussion, known: Set[str]) -> Dict[str, List[str]]:
    """
    Which known assets are actually referenced by the app's text files?

    An asset nobody references is dead weight (and often evidence that a rename
    broke the link), which is worth telling the author explicitly.
    """
    haystack = ""
    try:
        for path in discussion.list_artefacts() or []:
            title = str(path.get("title") or "")
            if title.startswith(".trash/"):
                continue
            if Path(title).suffix.lower() not in (".html", ".htm", ".css", ".js", ".mjs", ".json", ".gltf"):
                continue
            try:
                artefact = discussion.get_artefact(title=title)
            except Exception:
                artefact = None
            content = (artefact or {}).get("content")
            if isinstance(content, str):
                haystack += "\n" + content
    except Exception:
        return {}

    referenced: Dict[str, List[str]] = {}
    for relative in known:
        name = Path(relative).name
        if name and name in haystack:
            referenced[relative] = []
    return referenced


# --------------------------------------------------------------------------- #
# Model-facing report
# --------------------------------------------------------------------------- #
def _format_entries(entries: List[Dict[str, Any]]) -> List[str]:
    lines: List[str] = []
    for entry in entries:
        kind = entry.get("kind")
        path = entry.get("path")
        size = entry.get("bytes")
        if kind == "image":
            head = f"- `{path}` — image"
            if entry.get("width"):
                head += f", {entry['width']}x{entry['height']}px"
            head += f", {size} bytes"
            flags = []
            if entry.get("power_of_two") is False:
                flags.append("NOT power-of-two")
            if entry.get("square") is False:
                flags.append("not square")
            if flags:
                head += " [" + ", ".join(flags) + "]"
            lines.append(head)
        elif kind == "scene":
            lines.append(
                f"- `{path}` — scene ({entry.get('container', 'scene')}), "
                f"{entry.get('meshes', 0)} mesh(es), {entry.get('materials', 0)} material(s), "
                f"{entry.get('textures', 0)} texture(s), "
                f"{entry.get('animation_count', 0)} animation(s)"
            )
            animations = entry.get("animations") or []
            if animations:
                lines.append(f"    animations: {', '.join(animations)}")
            external = entry.get("images_external") or []
            if external:
                lines.append(
                    "    external images (must also exist in the app): "
                    + ", ".join(external)
                )
        elif kind == "missing":
            lines.append(f"- `{path}` — MISSING on disk")
        else:
            lines.append(f"- `{path}` — {kind}, {size} bytes")
        problem = entry.get("problem")
        if problem:
            lines.append(f"    PROBLEM: {problem}")
        note = entry.get("note")
        if note:
            lines.append(f"    note: {note}")
    return lines


def describe_for_agent(
    discussion,
    root: Path,
    settings: Dict[str, Any],
    only_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    The asset report the companion's tools return.

    ``only_path`` narrows the report to one asset, which is what an author wants
    after generating something ("did it land, and is it the right shape?").
    """
    inventory = build_asset_inventory(root, settings)
    if only_path:
        wanted = str(only_path).strip().lstrip("/")
        inventory = [
            entry for entry in inventory
            if entry.get("path") == wanted or entry.get("path", "").endswith("/" + wanted)
        ]
        if not inventory:
            return {
                "success": False,
                "report": f"No asset matches '{only_path}'. Call list_app_assets to see what exists.",
                "entries": [],
            }

    referenced = _referenced_asset_paths(discussion, {e["path"] for e in inventory})
    for entry in inventory:
        entry["referenced"] = entry["path"] in referenced

    if not inventory:
        return {
            "success": True,
            "report": (
                "This app has no binary assets yet. Generate textures with "
                "`generate_app_texture`, or upload files through the Assets panel."
            ),
            "entries": [],
        }

    lines = _format_entries(inventory)
    unreferenced = [e["path"] for e in inventory if e.get("referenced") is False]
    if unreferenced:
        lines.append("")
        lines.append(
            "Not referenced by any HTML/CSS/JS/glTF file (dead weight, or a broken "
            "rename): " + ", ".join(f"`{p}`" for p in unreferenced[:12])
        )

    problems = [e for e in inventory if e.get("problem")]
    return {
        "success": True,
        "report": "\n".join(lines),
        "entries": inventory,
        "problem_count": len(problems),
    }


# --------------------------------------------------------------------------- #
# Texture generation through the viewer's text-to-image binding
# --------------------------------------------------------------------------- #
# Texture work is not illustration: the engine has to be told it is producing a
# *material*, otherwise it pads the canvas with a framed composition, a caption
# or a subject lit from the front -- all of which tile into visible seams.
TEXTURE_STYLE_HINTS: Dict[str, str] = {
    "tileable": (
        "seamless tileable texture, flat even lighting, no shadows, no vignette, "
        "no border, no frame, no text, top-down orthographic view, fills the frame edge to edge"
    ),
    "sprite": (
        "single isolated game sprite, centred, plain flat background, no shadow, "
        "no text, crisp silhouette, readable at small size"
    ),
    "skybox": (
        "360 degree equirectangular panorama, horizon at the vertical centre, "
        "seamless left and right edges, no text, no watermark"
    ),
    "ui": (
        "flat game UI panel texture, subtle surface detail, no text, no icon, "
        "no border frame, uniform lighting"
    ),
    "concept": (
        "game art concept reference, clear shapes, readable silhouettes, "
        "neutral background for use as an asset reference"
    ),
}

TEXTURE_KINDS = tuple(TEXTURE_STYLE_HINTS.keys())
DEFAULT_TEXTURE_KIND = "tileable"

# Two stops keep generated art cheap to sample: 512 for props and UI, 1024 for
# ground planes and skyboxes. Anything larger is wasted VRAM in a browser game.
TEXTURE_SIZES = (256, 512, 1024)
MAX_TEXTURE_SIDE = 1024
DEFAULT_TEXTURE_SIDE = 512


def _nearest_texture_size(value: Any) -> int:
    """
    Snap a requested side length onto the supported power-of-two ladder.

    GPU texture sampling is defined for power-of-two dimensions; producing an
    arbitrary 300x300 texture and hoping the renderer copes is how games ship
    with stretched, mip-less art.
    """
    try:
        wanted = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TEXTURE_SIDE
    if wanted <= TEXTURE_SIZES[0]:
        return TEXTURE_SIZES[0]
    if wanted >= MAX_TEXTURE_SIDE:
        return MAX_TEXTURE_SIDE
    return min(TEXTURE_SIZES, key=lambda size: abs(size - wanted))


def build_texture_prompt(prompt: str, kind: str = DEFAULT_TEXTURE_KIND) -> str:
    """Compose the engine prompt: subject first, material constraints after."""
    subject = str(prompt or "").strip()
    hint = TEXTURE_STYLE_HINTS.get(str(kind or "").strip().lower(), TEXTURE_STYLE_HINTS[DEFAULT_TEXTURE_KIND])
    if not subject:
        subject = "neutral surface material"
    return f"{subject}. {hint}."


def _safe_texture_path(raw: str) -> str:
    """
    Validate a texture destination: a relative ``.png`` path inside the app.

    Textures are referenced from HTML/CSS/JS, so an absolute path or a traversal
    segment would both break the app and (worse) write outside the served root.
    """
    from backend.routers.apps_studio import _safe_rel_path

    candidate = _safe_rel_path(raw)
    lowered = candidate.lower()
    if not lowered.endswith((".png", ".jpg", ".jpeg", ".webp")):
        raise ValueError(
            "A texture path must end in .png, .jpg or .webp "
            f"(got '{candidate}')."
        )
    return candidate


async def generate_texture_bytes(
    current_user,
    prompt: str,
    kind: str,
    width: int,
    height: int,
) -> Tuple[bytes, str]:
    """
    Run the viewer's TTI binding and return ``(bytes, mime)``.

    Deliberately mirrors the ``image`` power route instead of duplicating its
    parameter probing: the same binding, the same two candidate signatures, the
    same off-loop execution and timeout. Only the prompt composition differs.
    """
    from backend.routers.apps_studio_powers import (
        _client_for,
        _engine_error,
        _normalize_media,
        _probe_call,
        _run_in_thread,
    )

    composed = build_texture_prompt(prompt, kind)
    try:
        client = await _client_for(current_user, "load_tti")
        engine = getattr(client, "tti", None)
        if engine is None:
            raise TypeError("Text-to-image is not configured for this user.")

        def _generate():
            for signature in (
                {"prompt": composed, "width": width, "height": height},
                {"prompt": composed},
            ):
                try:
                    return _probe_call(engine, ["generate_image", "generate"], **signature)
                except TypeError:
                    continue
            raise TypeError("No compatible image generation method.")

        raw = await _run_in_thread(_generate)
    except Exception as exc:
        raise _engine_error("texture", exc)

    try:
        return _normalize_media(raw, "image/png")
    except ValueError as exc:
        from backend.routers.apps_studio_powers import _engine_error as _raise

        raise _raise("texture", exc)


def write_texture(
    discussion,
    owner: str,
    project_id: str,
    relative: str,
    data: bytes,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """
    Store a generated texture as an app asset, exactly like a browser upload.

    Writing through ``settings["assets"]`` (rather than as an artefact) keeps one
    definition of "binary asset": the serve path, the pruning pass, the export
    bundle and the inventory all already understand it.
    """
    from backend.routers.apps_studio import (
        _bump_files_rev,
        _ensure_project_workspace,
        _purge_binary_artefacts,
        _read_settings,
        _write_settings,
    )

    from backend.routers.apps_studio import _normalize_asset_path
    relative = _normalize_asset_path(relative) or relative

    root = _ensure_project_workspace(owner, discussion, project_id)
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"Texture path escapes the app root: '{relative}'.")

    existed = target.is_file()
    if existed and not overwrite:
        return {
            "created": False,
            "path": relative,
            "reason": "The file already exists and overwrite was not requested.",
        }

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    # Any chat-tool stub artefact for this path (or its `app_files/` twin) must
    # go: syncing it later would overwrite the PNG we just wrote.
    _purge_binary_artefacts(discussion)

    settings = _read_settings(discussion)
    assets = list(settings.get("assets") or [])
    if relative not in assets:
        assets.append(relative)
    settings["assets"] = assets
    _write_settings(discussion, _bump_files_rev(settings))
    discussion.commit()

    return {"created": not existed, "overwritten": existed, "path": relative}


async def generate_texture_for_app(
    discussion,
    owner: str,
    project_id: str,
    current_user,
    prompt: str,
    target_path: str,
    kind: str = DEFAULT_TEXTURE_KIND,
    width: Any = DEFAULT_TEXTURE_SIDE,
    height: Any = DEFAULT_TEXTURE_SIDE,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """
    Generate one texture and report its real shape back to the caller.

    The report is built from the bytes that were actually written, not from the
    requested dimensions: an engine that ignores ``width``/``height`` is exactly
    the failure mode an author cannot see, so it is surfaced instead of assumed.
    """
    from backend.routers.apps_studio import _read_settings

    relative = _safe_texture_path(target_path)
    side_w = _nearest_texture_size(width)
    side_h = _nearest_texture_size(height)
    normalised_kind = str(kind or "").strip().lower()
    if normalised_kind not in TEXTURE_STYLE_HINTS:
        normalised_kind = DEFAULT_TEXTURE_KIND

    data, mime = await generate_texture_bytes(
        current_user, prompt, normalised_kind, side_w, side_h
    )
    if not data:
        return {"success": False, "error": "The image engine returned no data."}

    written = write_texture(
        discussion, owner, project_id, relative, data, overwrite=overwrite
    )
    # Verify the bytes actually landed at the canonical served root: a write
    # that "succeeds" into another project id would be a silent 404 later.
    try:
        from backend.routers.apps_studio import _ensure_project_workspace
        _canonical = _ensure_project_workspace(owner, discussion, str(discussion.id)) / relative
        if not _canonical.resolve().is_file():
            return {
                "success": False,
                "error": (
                    f"The texture '{relative}' could not be verified on disk at the "
                    f"app's served root ({_canonical}); it would 404. Nothing was saved."
                ),
            }
    except Exception as exc:
        return {"success": False, "error": f"Texture write verification failed: {exc}"}
    if written.get("created") is False and not written.get("overwritten"):
        return {
            "success": False,
            "error": written.get("reason") or "The texture was not written.",
            "path": relative,
        }

    report = describe_binary_asset(relative, data)
    report["mime"] = mime
    report["kind_requested"] = normalised_kind
    report["prompt"] = build_texture_prompt(prompt, normalised_kind)

    # A warning, not a failure: the texture is usable, but the app must add it to
    # settings.assets to be served and exported.
    hint = (
        f"Reference it in your code as `{relative}` (relative to index.html). "
        "It is served and exported automatically."
    )
    return {
        "success": True,
        "path": relative,
        "bytes": len(data),
        "width": report.get("width"),
        "height": report.get("height"),
        "power_of_two": report.get("power_of_two"),
        "kind": normalised_kind,
        "hint": hint,
        "asset": report,
    }
