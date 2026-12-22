
"""Help documentation service.

Discovers the markdown docs under ``docs/markdown/help`` and exposes them as
structured data: a grouped catalog, per-topic documents with a table of
contents, and ranked full-text search. Parsing is cached and only invalidated
when the help directory changes, so requests stay cheap while edits to the
markdown files are picked up immediately.

Each doc starts with a tiny YAML-ish front matter block:

    ---
    title: Quick start
    summary: One-line description shown in cards and search results.
    group: getting-started
    order: 1
    audience: beginner
    aliases: level_0_beginner, beginner
    ---

The filename (without ``.md``) is the document slug.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Groups (fixed ordering and presentation; docs reference them by id)
# ---------------------------------------------------------------------------
HELP_GROUPS: List[Dict[str, object]] = [
    {
        "id": "getting-started",
        "title": "Getting started",
        "description": "The essentials: chat, personalities and personal settings.",
        "order": 1,
    },
    {
        "id": "features",
        "title": "Core features",
        "description": "RAG, image generation, notebooks, artefacts, notes and social.",
        "order": 2,
    },
    {
        "id": "studios",
        "title": "Studios",
        "description": "Purpose-built workspaces: Apps, Flow, Voices, Music, Comic, Character.",
        "order": 3,
    },
    {
        "id": "power-users",
        "title": "Power users",
        "description": "Bindings, models, API keys, the zoos and the REST API reference.",
        "order": 4,
    },
    {
        "id": "administration",
        "title": "Administration",
        "description": "Server management, users, security and moderation.",
        "order": 5,
        "admin_only": True,
    },
]

_GROUPS_BY_ID = {g["id"]: g for g in HELP_GROUPS}

# Legacy deep links (old ``level_*.md`` topics and a few cross-links) still work.
SLUG_ALIASES: Dict[str, str] = {
    "level_0_beginner": "quick-start",
    "level_2_intermediate": "data-stores-rag",
    "level_4_expert": "bindings-and-models",
    "beginner": "quick-start",
    "intermediate": "data-stores-rag",
    "expert": "bindings-and-models",
    "help_index": "quick-start",
}

_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$", re.MULTILINE)
_SECTION_RE = re.compile(r"\n(?=#{1,3}\s)")


def slugify(text: str) -> str:
    """Stable anchor slug shared with the frontend heading renderer."""
    slug = re.sub(r"[^\w\s-]", "", str(text or "").lower()).strip()
    slug = re.sub(r"[\s_]+", "-", slug)
    return re.sub(r"-{2,}", "-", slug).strip("-") or "section"


@dataclass
class TopicMeta:
    slug: str
    title: str
    summary: str
    group: str
    order: int
    audience: str
    minutes: int
    aliases: List[str] = field(default_factory=list)
    icon: str = ""
    admin_only: bool = False
    hidden: bool = False
    path: Optional[Path] = None
    toc: List[Dict[str, object]] = field(default_factory=list)


@dataclass
class HelpIndex:
    docs: Dict[str, TopicMeta]
    alias_map: Dict[str, str]
    signature: Tuple[Tuple[str, float, int], ...]


_cache_lock = threading.Lock()
_cached_index: Optional[HelpIndex] = None


def _directory_signature(help_dir: Path) -> Tuple[Tuple[str, float, int], ...]:
    try:
        entries = [
            (p.name, p.stat().st_mtime, p.stat().st_size)
            for p in sorted(help_dir.glob("*.md"))
            if p.is_file()
        ]
    except OSError:
        entries = []
    return tuple(entries)


def _parse_front_matter(markdown: str) -> Tuple[Dict[str, str], str]:
    # Strip a UTF-8 BOM and any leading blank lines so a front matter block
    # still parses when an author (or a file writer) leaves a blank line first.
    normalized = markdown.lstrip("\ufeff \t\r\n")
    match = _FRONT_MATTER_RE.match(normalized)
    if not match:
        return {}, normalized
    meta: Dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip().strip('"').strip("'")
    return meta, normalized[match.end():]


def _strip_code_fences(markdown: str) -> str:
    """Remove fenced code blocks so headings inside code are ignored."""
    return re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)


def extract_toc(markdown: str) -> List[Dict[str, object]]:
    """Build a table of contents from ``##`` and ``###`` headings (outside code fences)."""
    toc: List[Dict[str, object]] = []
    used: Dict[str, int] = {}
    for match in _HEADING_RE.finditer(_strip_code_fences(markdown)):
        level = len(match.group(1))
        text = match.group(2).strip()
        base = slugify(text)
        count = used.get(base, 0) + 1
        used[base] = count
        anchor = base if count == 1 else f"{base}-{count}"
        toc.append({"level": level, "text": text, "anchor": anchor})
    return toc


def _estimate_minutes(markdown: str) -> int:
    words = len(re.findall(r"\w+", markdown))
    return max(1, round(words / 200))


def _parse_doc(help_dir: Path, path: Path) -> Optional[TopicMeta]:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None

    meta, body = _parse_front_matter(raw)
    # Slugs are hyphenated ("apps-studio-guide") so links stay consistent
    # regardless of whether an author named the file with underscores.
    slug = path.stem.replace("_", "-")
    if not meta and not body.strip():
        return None

    title = meta.get("title") or (body.lstrip("# ").splitlines()[0].strip() if body.strip() else slug.replace("-", " ").title())
    group = meta.get("group", "getting-started")
    if group not in _GROUPS_BY_ID:
        group = "getting-started"

    try:
        order = int(meta.get("order", "999"))
    except ValueError:
        order = 999

    try:
        minutes = int(meta["minutes"]) if "minutes" in meta else _estimate_minutes(body)
    except ValueError:
        minutes = _estimate_minutes(body)

    admin_only = meta.get("admin_only", "").lower() in {"1", "true", "yes"} or bool(
        _GROUPS_BY_ID[group].get("admin_only")
    )
    hidden = meta.get("hidden", "").lower() in {"1", "true", "yes"}

    aliases = [a.strip().replace("_", "-") for a in meta.get("aliases", "").split(",") if a.strip()]
    # Keep the raw filename stem (and underscore form) reachable as an alias.
    for legacy in {path.stem, path.stem.replace("-", "_")}:
        if legacy and legacy != slug and legacy not in aliases:
            aliases.append(legacy)

    return TopicMeta(
        slug=slug,
        title=title,
        summary=meta.get("summary", ""),
        group=group,
        order=order,
        audience=meta.get("audience", "beginner"),
        minutes=minutes,
        aliases=aliases,
        icon=meta.get("icon", ""),
        admin_only=admin_only,
        hidden=hidden,
        path=path,
        toc=extract_toc(body),
    )


def get_index(help_dir: Path) -> HelpIndex:
    """Load (and cache) metadata for every help document."""
    global _cached_index
    signature = _directory_signature(help_dir)

    with _cache_lock:
        if _cached_index is not None and _cached_index.signature == signature:
            return _cached_index

        docs: Dict[str, TopicMeta] = {}
        alias_map: Dict[str, str] = dict(SLUG_ALIASES)

        if help_dir.exists():
            for path in sorted(help_dir.glob("*.md")):
                meta = _parse_doc(help_dir, path)
                if meta is None:
                    continue
                docs[meta.slug] = meta
                for alias in meta.aliases:
                    alias_map[alias] = meta.slug

        _cached_index = HelpIndex(docs=docs, alias_map=alias_map, signature=signature)
        return _cached_index


def resolve_slug(help_dir: Path, slug: str) -> Optional[str]:
    index = get_index(help_dir)
    candidate = slug.strip()
    if candidate.endswith(".md"):
        candidate = candidate[:-3]
    if candidate in index.docs:
        return candidate
    return index.alias_map.get(candidate)


def load_markdown(meta: TopicMeta) -> str:
    if meta.path is None or not meta.path.is_file():
        return ""
    try:
        raw = meta.path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""
    _, body = _parse_front_matter(raw)
    return body.strip()


def _ordered_topics(help_dir: Path, include_admin: bool) -> List[TopicMeta]:
    index = get_index(help_dir)
    topics = [
        t
        for t in index.docs.values()
        if not t.hidden and (include_admin or not t.admin_only)
    ]
    group_order = {g["id"]: int(g["order"]) for g in HELP_GROUPS}
    topics.sort(key=lambda t: (group_order.get(t.group, 99), t.order, t.title.lower()))
    return topics


def build_catalog(help_dir: Path, include_admin: bool = False) -> Dict[str, object]:
    """Grouped catalog consumed by the Help UI navigation and landing page."""
    topics = _ordered_topics(help_dir, include_admin)
    by_group: Dict[str, List[Dict[str, object]]] = {}

    for topic in topics:
        by_group.setdefault(topic.group, []).append({
            "slug": topic.slug,
            "title": topic.title,
            "summary": topic.summary,
            "audience": topic.audience,
            "minutes": topic.minutes,
            "icon": topic.icon,
            "group": topic.group,
        })

    groups = []
    for group in sorted(HELP_GROUPS, key=lambda g: int(g["order"])):
        if group.get("admin_only") and not include_admin:
            continue
        if group["id"] not in by_group:
            continue
        groups.append({
            "id": group["id"],
            "title": group["title"],
            "description": group["description"],
            "topics": by_group[group["id"]],
        })

    return {
        "groups": groups,
        "total": sum(len(g["topics"]) for g in groups),
    }


def build_document(help_dir: Path, slug: str, include_admin: bool = False) -> Optional[Dict[str, object]]:
    """Return one document with markdown, TOC and prev/next navigation."""
    resolved = resolve_slug(help_dir, slug)
    if not resolved:
        return None

    index = get_index(help_dir)
    meta = index.docs[resolved]
    if meta.admin_only and not include_admin:
        raise PermissionError("This documentation is restricted to administrators.")

    ordered = _ordered_topics(help_dir, include_admin)
    slugs = [t.slug for t in ordered]
    position = slugs.index(resolved)

    def neighbour(offset: int) -> Optional[Dict[str, str]]:
        pos = position + offset
        if 0 <= pos < len(ordered):
            other = ordered[pos]
            return {"slug": other.slug, "title": other.title}
        return None

    group = _GROUPS_BY_ID.get(meta.group, {})

    return {
        "slug": meta.slug,
        "title": meta.title,
        "summary": meta.summary,
        "group": meta.group,
        "group_title": group.get("title", "Documentation"),
        "audience": meta.audience,
        "minutes": meta.minutes,
        "toc": meta.toc,
        "markdown": load_markdown(meta),
        "prev": neighbour(-1),
        "next": neighbour(1),
    }


def _snippet(text: str, needle: str, radius: int = 120) -> str:
    """Extract a snippet centred on the first occurrence of ``needle``."""
    flat = re.sub(r"\s+", " ", re.sub(r"[#*`>|_-]+", " ", text)).strip()
    if not flat:
        return ""
    pos = flat.lower().find(needle.lower())
    if pos < 0:
        pos = 0
    start = max(0, pos - radius)
    end = min(len(flat), pos + len(needle) + radius)
    piece = flat[start:end].strip()
    if start > 0:
        piece = "…" + piece
    if end < len(flat):
        piece = piece + "…"
    return piece


def search_help(help_dir: Path, query: str, include_admin: bool = False, limit: int = 40) -> Dict[str, object]:
    """Ranked full-text search over every help document."""
    terms = [t for t in re.split(r"\s+", query.strip().lower()) if len(t) >= 2]
    if not terms:
        return {"query": query, "hits": [], "total": 0}

    hits: List[Dict[str, object]] = []

    for meta in _ordered_topics(help_dir, include_admin):
        body = load_markdown(meta)
        haystack = body.lower()
        title_l = meta.title.lower()
        summary_l = meta.summary.lower()

        # A topic only qualifies when every term appears somewhere in it.
        if not all(term in haystack or term in title_l or term in summary_l for term in terms):
            continue

        sections = _SECTION_RE.split(body)
        matched_section = False

        for section in sections:
            section_l = section.lower()
            if not any(term in section_l for term in terms):
                continue
            matched_section = True

            heading_match = re.match(r"^(#{1,3})\s+(.+?)\s*$", section)
            heading_text = heading_match.group(2).strip() if heading_match else meta.title
            anchor = slugify(heading_text) if heading_match else "top"

            score = 0
            if heading_text.lower() != meta.title.lower():
                score += sum(4 for term in terms if term in heading_text.lower())
            score += sum(min(section_l.count(term), 8) for term in terms)
            if all(term in section_l for term in terms):
                score += 3

            first_term = next((t for t in terms if t in section_l), terms[0])
            hits.append({
                "slug": meta.slug,
                "title": meta.title,
                "group": _GROUPS_BY_ID.get(meta.group, {}).get("title", ""),
                "section": heading_text,
                "anchor": anchor,
                "snippet": _snippet(section, first_term),
                "score": score,
            })

        if not matched_section and all(term in title_l or term in summary_l or term in haystack for term in terms):
            term_score = sum(8 for term in terms if term in title_l) + sum(
                2 for term in terms if term in summary_l
            )
            hits.append({
                "slug": meta.slug,
                "title": meta.title,
                "group": _GROUPS_BY_ID.get(meta.group, {}).get("title", ""),
                "section": meta.title,
                "anchor": "top",
                "snippet": _snippet(meta.summary or body, terms[0]),
                "score": max(term_score, 1),
            })

    # De-dupe repeated (slug, anchor) pairs, keeping the best-scored snippet.
    best: Dict[Tuple[str, str], Dict[str, object]] = {}
    for hit in hits:
        key = (str(hit["slug"]), str(hit["anchor"]))
        if key not in best or int(hit["score"]) > int(best[key]["score"]):
            best[key] = hit

    ranked = sorted(best.values(), key=lambda h: (-int(h["score"]), str(h["title"]), str(h["section"])))
    return {"query": query, "hits": ranked[:limit], "total": len(ranked)}


def iter_markdown_files(help_dir: Path) -> Iterable[Path]:
    if not help_dir.exists():
        return []
    return sorted(help_dir.glob("*.md"))
