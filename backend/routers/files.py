# backend/routers/files.py
import base64
import io
import re
import shutil
import uuid
import os
import tempfile
import requests
import socket
import ipaddress
from urllib.parse import urlparse
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Form
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from werkzeug.utils import secure_filename
import markdown2 
from bs4 import BeautifulSoup 
from docx import Document as DocxDocument 
from docx.shared import Pt, Inches
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from pptx import Presentation 
from pptx.util import Inches as PptxInches, Pt as PptxPt
from markdown_pdf import MarkdownPdf, Section 
from docx.oxml import parse_xml
from docx.oxml.ns import qn
try:
    from latex2mathml.converter import convert as latex2mathml
except ImportError:
    latex2mathml = None
from PIL import Image

# Try to import optional document parsing libraries
try:
    from docx2python import docx2python
except ImportError:
    docx2python = None
try:
    from pptx.enum.shapes import MSO_SHAPE_TYPE
except ImportError:
    MSO_SHAPE_TYPE = None
try:
    import pandas as pd
except ImportError:
    pd = None
try:
    import extract_msg
except ImportError:
    extract_msg = None
try:
    import fitz 
except ImportError:
    fitz = None
try:
    from mdtopptx import parse_markdown as md_to_pptx_parse, create_ppt
except ImportError:
    md_to_pptx_parse = None
    create_ppt = None

from backend.session import (
    get_current_active_user, get_user_temp_uploads_path, get_user_data_root
)
from backend.models import UserAuthDetails
from backend.models.files import ContentExportRequest, ExtractionAndEmbeddingResponse
from backend.discussion import get_user_discussion
from ascii_colors import trace_exception
from backend.config import TEMP_UPLOADS_DIR_NAME
from backend.settings import settings

files_router = APIRouter(prefix="/api/files", tags=["Files"])
upload_router = APIRouter(prefix="/api/upload", tags=["Files"])
assets_router = APIRouter(prefix="/assets", tags=["Files"])

# --- Request / Response Models ---

class ExtractTextResponse(BaseModel):
    text_content: str

class FetchWebContentRequest(BaseModel):
    url: str
    depth: int = 0

class FetchYoutubeRequest(BaseModel):
    video_url: str
    language: str = "en"

class FetchWikipediaRequest(BaseModel):
    title: str
    url: Optional[str] = None

class FetchArxivRequest(BaseModel):
    id: str
    title: Optional[str] = None
    mode: str = "abstract"

class StagedContentResponse(BaseModel):
    title: str
    filename: str
    content: str


def _sanitize_svg_bytes(raw: bytes) -> bytes:
    """
    Sanitize an SVG document so it can never execute script in a browser.

    Strategy:
      - Reject DOCTYPE / entity declarations outright (blocks XXE and
        billion-laughs XML bombs; CWE-611 / CWE-776).
      - Parse with defusedxml when available (falls back to stdlib ElementTree
        after the DOCTYPE guard).
      - Walk the tree, dropping every element/attribute that can carry script
        or external references (on* handlers, javascript:/external hrefs,
        <script>, <foreignObject>, unknown tags).
      - Return re-serialized, canonical bytes that are safe to store.

    Raises HTTPException(400) if the SVG cannot be parsed or is not an <svg>.
    """
    lowered = raw.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise HTTPException(
            status_code=400,
            detail="SVG with DOCTYPE/ENTITY declarations is not allowed.",
        )

    try:
        from defusedxml import ElementTree as xml_etree  # type: ignore
    except Exception:
        import xml.etree.ElementTree as xml_etree

    try:
        parsed = xml_etree.fromstring(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed SVG content.")

    SVG_NS = "http://www.w3.org/2000/svg"
    XLINK_NS = "http://www.w3.org/1999/xlink"

    ALLOWED_TAGS = {
        "svg", "g", "defs", "symbol", "use", "path", "rect", "circle",
        "ellipse", "line", "polyline", "polygon", "text", "tspan", "title",
        "desc", "image", "lineargradient", "radialgradient", "stop", "pattern",
        "clippath", "mask", "style", "marker", "filter",
    }
    ALLOWED_ATTRS = {
        "id", "class", "style", "viewbox", "width", "height", "x", "y", "x1",
        "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "d", "points", "fill",
        "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
        "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "opacity",
        "transform", "offset", "stop-color", "stop-opacity", "gradientunits",
        "gradienttransform", "patternunits", "patterntransform", "clip-path",
        "mask", "marker-start", "marker-mid", "marker-end", "preserveaspectratio",
        "text-anchor", "font-family", "font-size", "font-weight", "font-style",
        "dominant-baseline", "version", "href", "xlink:href",
    }

    def _local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1] if "}" in tag else tag

    def _attr_local(name: str) -> str:
        if name.startswith("{%s}" % XLINK_NS):
            return "xlink:" + name.rsplit("}", 1)[-1]
        return name.rsplit("}", 1)[-1] if "}" in name else name

    def _is_safe_href(value: str) -> bool:
        v = (value or "").strip().lower()
        return v.startswith("#") or v.startswith(
            ("data:image/png", "data:image/jpeg", "data:image/gif", "data:image/webp")
        )

    def _clean_attrs(node) -> None:
        for attr in list(node.attrib.keys()):
            lname = _attr_local(attr).lower()
            if lname.startswith("on") or lname not in ALLOWED_ATTRS:
                del node.attrib[attr]
            elif lname in ("href", "xlink:href") and not _is_safe_href(node.attrib[attr]):
                del node.attrib[attr]

    def _walk(node) -> None:
        _clean_attrs(node)
        for child in list(node):
            if not isinstance(child.tag, str) or _local(child.tag).lower() not in ALLOWED_TAGS:
                node.remove(child)
                continue
            _walk(child)

    if _local(getattr(parsed, "tag", "")).lower() != "svg":
        raise HTTPException(status_code=400, detail="Not a valid SVG root element.")

    _walk(parsed)

    try:
        xml_etree.register_namespace("", SVG_NS)
        xml_etree.register_namespace("xlink", XLINK_NS)
    except Exception:
        pass

    return xml_etree.tostring(parsed, encoding="utf-8", xml_declaration=False)



@assets_router.post("/fun-facts/upload")
async def upload_fun_fact_asset(
    file: UploadFile = File(...),
    current_admin: UserAuthDetails = Depends(get_current_active_user)
):
    """
    Securely uploads an image for fun facts into the public assets folder.

    Hardened against:
      - Stored XSS via SVG (CWE-79): SVG is sanitized with an allowlist that
        strips <script>, <foreignObject>, on* event handlers and
        javascript:/data: hrefs before it is ever written to disk, so the
        public asset is genuinely inert (defence in depth behind the serving
        CSP).
      - XXE / XML bomb (CWE-611 / CWE-776): DOCTYPE declarations and external
        entities are rejected outright.
      - Unbounded upload / disk-memory exhaustion (CWE-400): a hard size cap.
      - Path traversal (CWE-22): the on-disk name is a server-generated UUID.
    """
    if not current_admin.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can upload system assets.")

    MAX_ASSET_BYTES = 5 * 1024 * 1024

    allowed_types = ["image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Unsupported image type.")

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_ASSET_BYTES:
        raise HTTPException(status_code=400, detail="Asset is too large (max 5MB).")
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty file.")

    is_svg = file.content_type == "image/svg+xml"

    if is_svg:
        raw_bytes = _sanitize_svg_bytes(raw_bytes)
    else:
        try:
            Image.open(io.BytesIO(raw_bytes)).verify()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid image content detected. Spoofing attempt blocked.")

    from backend.config import APP_DATA_DIR
    base_dir = (APP_DATA_DIR / "assets" / "fun_facts").resolve()
    base_dir.mkdir(parents=True, exist_ok=True)

    ext = ".svg" if is_svg else Path(file.filename).suffix.lower()
    unique_name = f"{uuid.uuid4().hex}{ext}"
    final_path = (base_dir / unique_name).resolve()

    if not final_path.is_relative_to(base_dir):
        raise HTTPException(status_code=400, detail="Security violation: Invalid path.")

    try:
        final_path.write_bytes(raw_bytes)
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail="Failed to write file to disk.")

    return {"url": f"/api/files/public/fun-facts/{unique_name}"}


@files_router.get("/public/fun-facts/{filename}")
async def get_public_fun_fact_image(filename: str):
    """
    Serves fun fact assets publicly.

    Hardened against stored XSS (CWE-79):
      - A boundary-safe containment check (Path.is_relative_to) prevents
        sibling-directory path confusion that a string `startswith` allows
        (e.g. base `.../fun_facts` vs sibling `.../fun_facts_evil`) (CWE-22).
      - Every asset is served with `X-Content-Type-Options: nosniff` and a
        restrictive CSP so an SVG can never execute script in the app origin,
        even if a malicious file somehow reached disk.
      - SVG is additionally forced to `Content-Disposition: attachment` so it
        is downloaded rather than rendered inline (defence in depth).
    """
    from backend.config import APP_DATA_DIR
    base_dir = (APP_DATA_DIR / "assets" / "fun_facts").resolve()
    file_path = (base_dir / filename).resolve()

    if not file_path.is_relative_to(base_dir) or not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Asset not found.")

    is_svg = file_path.suffix.lower() == ".svg"
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
        "Cache-Control": "public, max-age=3600",
    }
    if is_svg:
        headers["Content-Disposition"] = f'attachment; filename="{file_path.name}"'

    return FileResponse(file_path, headers=headers)

# ── Per-user generated media (TTS audio, generated images) ────────────────
# Tasks write under ``<user_data_root>/generated_audio`` and
# ``<user_data_root>/generated_images`` and hand the UI a URL of the shape
# ``/api/files/generated_audio/<name>`` / ``/api/files/generated/<name>``.
# These routes were referenced but never registered, so the browser got a 404
# and the player showed 0:00 / non-playable. Both are authenticated and
# strictly scoped to the caller's own data root.

_GENERATED_MEDIA_DIRS = {
    "generated_audio": "generated_audio",
    "generated": "generated_images",
}

_GENERATED_MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def _serve_generated_media(subdir_key: str, filename: str, username: str) -> FileResponse:
    """Serve a generated media file from the caller's own data root."""
    subdir_name = _GENERATED_MEDIA_DIRS[subdir_key]
    base_dir = (get_user_data_root(username) / subdir_name).resolve()
    # Refuse path separators / traversal outright before touching the FS.
    if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid file name.")
    file_path = (base_dir / filename).resolve()
    if not file_path.is_relative_to(base_dir) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Generated media not found.")

    media_type = _GENERATED_MEDIA_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        file_path,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )


@files_router.get("/generated_audio/{filename}")
async def get_generated_audio(
    filename: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Serve TTS audio generated for the current user's messages."""
    return _serve_generated_media("generated_audio", filename, current_user.username)


@files_router.get("/generated/{filename}")
async def get_generated_image(
    filename: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Serve TTS images generated for the current user (service API parity)."""
    return _serve_generated_media("generated", filename, current_user.username)


def _process_msg_attachment(att_bytes: bytes, att_name: str, images: List[str], extract_images: bool = True) -> Optional[str]:
    """Helper to process a single attachment from an MSG file."""
    att_ext = Path(att_name).suffix.lower()
    
    if att_ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"]:
        if extract_images:
            images.append(base64.b64encode(att_bytes).decode("utf-8"))
        return None 
    
    try:
        text_guess = att_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text_guess = att_bytes.decode("latin-1", errors="replace")
        except Exception:
            text_guess = ""
    
    CODE_EXTENSIONS = {
        ".txt": "text", ".md": "markdown", ".py": "python", ".js": "javascript", ".ts": "typescript", ".html": "html", ".css": "css",
        ".c": "c", ".cpp": "cpp", ".h": "cpp", ".hpp": "cpp", ".cs": "csharp", ".java": "java",
        ".json": "json", ".xml": "xml", ".sh": "bash", ".vhd": "vhdl", ".v": "verilog",
        ".rb": "ruby", ".php": "php", ".go": "go", ".rs": "rust", ".swift": "swift", ".kt": "kotlin",
        ".yaml": "yaml", ".yml": "yaml", ".sql": "sql", ".log": "text", ".csv": "csv"
    }
    
    if att_ext in CODE_EXTENSIONS:
        lang = CODE_EXTENSIONS[att_ext]
        return f"### Attachment: {att_name}\n\n````{lang}\n{text_guess}\n````"
    
    return f"- Attachment: {att_name} ({len(att_bytes)} bytes - content ignored)"


AUDIO_FILE_EXTENSIONS = {".mp3", ".wav", ".ogg", ".oga", ".m4a", ".flac", ".webm", ".aac", ".opus", ".wma", ".mpga"}

def extract_text_from_file_bytes(file_bytes: bytes, filename: str, extract_images: bool = True) -> Tuple[str, List[str]]:
    """
    Extracts text and embedded/generated images (as base64) from file bytes.
    Returns: (extracted_text, list_of_base64_images)
    """
    extension = Path(filename).suffix.lower()
    
    extracted_text = ""
    images: List[str] = []
    
    # --- Binary Audio Guard: never feed audio bytes into text decoding paths ---
    if extension in AUDIO_FILE_EXTENSIONS:
        return (
            f"[Audio file: {filename} — {len(file_bytes)} bytes. "
            f"Binary audio content is not text-extractable. Use the audio player or transcription tools.]",
            [],
        )
    
    # --- Document Type Handling ---
    
    if extension == ".pdf" and fitz:
        try:
            with fitz.open(stream=file_bytes, filetype="pdf") as pdf_doc:
                text_parts = []
                image_count = 0
                for page in pdf_doc:
                    text_parts.append(page.get_text())
                    if extract_images:
                        img_list = page.get_images(full=True)
                        image_count += len(img_list)
                        for img_info in img_list:
                            xref = img_info[0]
                            base_image = pdf_doc.extract_image(xref)
                            images.append(base64.b64encode(base_image["image"]).decode('utf-8'))
                extracted_text = "\n".join(text_parts).strip()
                
                if not extracted_text and image_count > 0:
                    raise ValueError("This appears to be a scanned PDF with no text layer. LoLLMs cannot process it directly. Please use an OCR (Optical Character Recognition) tool to convert it to a text-based PDF or extract the text manually before uploading.")

        except ValueError as e:
             raise e
        except Exception as e:
            extracted_text = f"[Error processing PDF file: {e}. Is PyMuPDF (fitz) installed?]"
            
    elif extension == ".docx" and docx2python:
        try:
            with io.BytesIO(file_bytes) as docx_io:
                result = docx2python(docx_io)
                extracted_text = result.text
                if result.images and extract_images:
                    for image_bytes in result.images.values():
                        images.append(base64.b64encode(image_bytes).decode("utf-8"))
        except Exception as e:
            extracted_text = f"[Error processing DOCX file: {e}. Is docx2python installed?]"
            
    elif (extension == ".xlsx" or "spreadsheetml" in filename.lower()) and pd:
        try:
            xls = pd.read_excel(io.BytesIO(file_bytes), sheet_name=None)
            md_parts = []
            for sheet_name, df in xls.items():
                md_parts.append(f"### {sheet_name}\n\n{df.to_markdown(index=False)}")
            extracted_text = "\n\n".join(md_parts)
        except Exception as e:
            extracted_text = f"[Error processing XLSX file: {e}. Is pandas installed?]"

    elif extension == ".pptx" and MSO_SHAPE_TYPE:
        try:
            with io.BytesIO(file_bytes) as pptx_io:
                prs = Presentation(pptx_io)
                slide_texts: List[str] = []
                for idx, slide in enumerate(prs.slides, start=1):
                    slide_parts: List[str] = []
                    for shape in slide.shapes:
                        if hasattr(shape, "text"):
                            txt = (shape.text or "").strip()
                            if txt: slide_parts.append(txt)
                        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and extract_images:
                            images.append(base64.b64encode(shape.image.blob).decode("utf-8"))
                    if slide_parts: slide_texts.append(f"--- Slide {idx} ---\n" + "\n".join(slide_parts))
                extracted_text = "\n\n".join(slide_texts)
        except Exception as e:
            extracted_text = f"[Error processing PPTX file: {e}]"
            
    elif extension == ".msg" and extract_msg:
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".msg") as tf:
                tf.write(file_bytes)
                temp_path = tf.name
            try:
                msg = extract_msg.Message(temp_path)
                header_lines = []
                if getattr(msg, "subject", ""): header_lines.append(f"# {getattr(msg, 'subject', '')}")
                meta = []
                if getattr(msg, "sender", None) or getattr(msg, "from_", None): meta.append(f"From: {getattr(msg, 'sender', None) or getattr(msg, 'from_', None)}")
                if getattr(msg, "to", ""): meta.append(f"To: {getattr(msg, 'to', '')}")
                if getattr(msg, "date", ""): meta.append(f"Date: {getattr(msg, 'date', '')}")
                if meta: header_lines.append("\n".join(meta))
                header = "\n\n".join(header_lines)

                msg_body = (getattr(msg, "body", "") or "").strip()
                if not msg_body and getattr(msg, "htmlBody", None):
                    msg_body = BeautifulSoup(getattr(msg, "htmlBody"), "html.parser").get_text()

                attachment_text_parts: List[str] = [header, msg_body]
                for att in msg.attachments:
                    text_part = _process_msg_attachment(att.data or b"", att.longFilename or att.shortFilename or "attachment", images, extract_images=extract_images)
                    if text_part: attachment_text_parts.append(text_part)

                extracted_text = "\n\n".join([p for p in attachment_text_parts if p.strip()])

            finally:
                os.unlink(temp_path)
        except Exception as e:
            extracted_text = f"[Error processing MSG file: {e}. Is extract_msg installed?]"

    # 6. Plain Text / Code
    else:
        try:
            extracted_text = file_bytes.decode('utf-8')
        except UnicodeDecodeError:
            extracted_text = file_bytes.decode('latin-1', errors='replace')

    # Add markdown code fence for recognized code files
    CODE_EXTENSIONS = {
        ".py", ".js", ".ts", ".html", ".css", ".c", ".cpp", ".h", ".hpp", ".cs", ".java",
        ".json", ".xml", ".sh", ".vhd", ".v", ".rb", ".php", ".go", ".rs", ".swift", ".kt",
        ".yaml", ".yml", ".sql", ".log", ".csv", ".txt", ".md"
    }
    if extension in CODE_EXTENSIONS:
        lang = extension.strip('.').replace('c++', 'cpp').replace('c#', 'csharp')
        if not extracted_text.startswith('```'):
            extracted_text = f"````{lang}\n{extracted_text}\n````"
            
    return extracted_text, images

@files_router.post("/extract-text", response_model=ExtractTextResponse)
async def extract_text_from_file(
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """
    Extracts text content from a single uploaded file.
    Supports various formats like PDF, DOCX, TXT, etc.
    """
    try:
        content_bytes = await file.read()
        text_content, _ = extract_text_from_file_bytes(content_bytes, file.filename, extract_images=False)
        return {"text_content": text_content}
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to extract text from file: {str(e)}")

# --- Content Fetching Endpoints for Multi-Source Ingestion Staging ---

@files_router.post("/fetch-youtube-transcript", response_model=StagedContentResponse)
async def fetch_youtube_transcript_for_staging(
    payload: FetchYoutubeRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Fetches YouTube video transcript and returns markdown for staging."""
    import pipmaster as pm
    pm.ensure_packages(["youtube-transcript-api"])
    from youtube_transcript_api import YouTubeTranscriptApi

    video_id_match = re.search(r'(?:v=|\/|youtu\.be\/|embed\/|shorts\/)([0-9A-Za-z_-]{11})', payload.video_url)
    if not video_id_match:
        raise HTTPException(status_code=400, detail="Invalid YouTube URL.")
    video_id = video_id_match.group(1)

    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        transcript = None

        # 1. Try manual transcript in requested language
        try:
            transcript = transcript_list.find_transcript([payload.language])
        except Exception:
            pass

        # 2. Try auto-generated transcript in requested language
        if not transcript:
            try:
                transcript = transcript_list.find_generated_transcript([payload.language])
            except Exception:
                pass

        # 3. Fallback to any transcript and translate to requested language
        if not transcript:
            for t in transcript_list:
                try:
                    transcript = t.translate(payload.language)
                    break
                except Exception:
                    transcript = t
                    break

        if not transcript:
            raise HTTPException(status_code=404, detail="No suitable transcript found for this video.")

        data = transcript.fetch()
        lines = []
        for entry in data:
            start = int(entry.get('start', 0))
            minutes = start // 60
            seconds = start % 60
            lines.append(f"[{minutes:02d}:{seconds:02d}] {entry.get('text', '')}")

        full_text = "\n".join(lines)
        title_clean = f"YouTube_Transcript_{video_id}"
        content_md = f"# YouTube Transcript ({video_id})\nSource: {payload.video_url}\n\n{full_text}"

        return StagedContentResponse(
            title=title_clean,
            filename=f"{title_clean}.md",
            content=content_md
        )
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to fetch YouTube transcript: {str(e)}")

@files_router.post("/fetch-web-content", response_model=StagedContentResponse)
async def fetch_web_content_for_staging(
    payload: FetchWebContentRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Scrapes a web page URL and returns clean markdown for staging."""
    _validate_url(payload.url)
    # Lazy import: scrapemaster.core runs pipmaster.ensure_packages() at import
    # time, which fails (Errno 13) on a venv the service user cannot write to.
    # Guard it so the endpoint degrades gracefully instead of 500-ing / spamming.
    try:
        from scrapemaster import ScrapeMaster
    except Exception as ex:  # ImportError or pipmaster install failure
        raise HTTPException(
            status_code=503,
            detail=f"Web scraping is unavailable on this server (ScrapeMaster not installed: {type(ex).__name__})."
        )

    try:
        scraper = ScrapeMaster(payload.url, strategy=["selenium", "beautifulsoup"], headless=True)
        results = scraper.scrape_all(max_depth=payload.depth, convert_to_markdown=True)
        markdown_content = results.get('markdown') or "\n\n".join(results.get('texts', []))
        if not markdown_content:
            raise HTTPException(status_code=404, detail="No readable text extracted from URL.")

        safe_url_name = "".join(c for c in payload.url if c.isalnum() or c in ('-', '_')).rstrip()[:40]
        title_clean = f"Web_Scrape_{safe_url_name}"
        content_md = f"# Web Scrape from {payload.url}\n\n{markdown_content}"

        return StagedContentResponse(
            title=title_clean,
            filename=f"{title_clean}.md",
            content=content_md
        )
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Scraping failed: {str(e)}")

@files_router.post("/fetch-wikipedia-content", response_model=StagedContentResponse)
async def fetch_wikipedia_content_for_staging(
    payload: FetchWikipediaRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Fetches Wikipedia article and returns markdown for staging."""
    import pipmaster as pm
    pm.ensure_packages(["wikipedia"])
    import wikipedia

    try:
        page = wikipedia.page(payload.title, auto_suggest=False)
        content_md = f"# Wikipedia: {page.title}\nSource: {page.url}\n\n{page.content}"
        safe_title = "".join(c for c in page.title if c.isalnum() or c in ('-', '_', ' ')).rstrip()
        clean_name = f"Wikipedia_{safe_title.replace(' ', '_')}"

        return StagedContentResponse(
            title=clean_name,
            filename=f"{clean_name}.md",
            content=content_md
        )
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to fetch Wikipedia page: {str(e)}")

@files_router.post("/fetch-arxiv-content", response_model=StagedContentResponse)
async def fetch_arxiv_content_for_staging(
    payload: FetchArxivRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Fetches ArXiv paper abstract or text and returns markdown for staging."""
    import pipmaster as pm
    pm.ensure_packages(["arxiv"])
    import arxiv

    try:
        client = arxiv.Client()
        search = arxiv.Search(id_list=[payload.id])
        paper = next(client.results(search), None)
        if not paper:
            raise HTTPException(status_code=404, detail="ArXiv paper not found.")

        title_clean = f"ArXiv_{payload.id}_{paper.title[:30]}".replace(' ', '_')
        authors_str = ", ".join(a.name for a in paper.authors)
        content_md = f"# {paper.title}\n**Authors**: {authors_str}\n**Published**: {paper.published}\n**ArXiv ID**: {payload.id}\n**PDF**: {paper.pdf_url}\n\n## Abstract\n{paper.summary}"

        return StagedContentResponse(
            title=title_clean,
            filename=f"{title_clean}.md",
            content=content_md
        )
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to fetch ArXiv paper: {str(e)}")


@files_router.post("/export-markdown")
async def export_as_markdown(
    content: str = Form(...),
    filename: str = Form("export.md"),
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """
    Accepts text content and returns it as a downloadable Markdown file.
    """
    safe_filename = secure_filename(filename)
    if not safe_filename.endswith('.md'):
        safe_filename += '.md'
    
    headers = {
        'Content-Disposition': f'attachment; filename="{safe_filename}"'
    }
    return Response(content=content, media_type='text/markdown', headers=headers)

def md2_to_html(md_text: str) -> str:
    extras = [
        "fenced-code-blocks",
        "tables",
        "footnotes",
        "smarty-pants",
        "strike",
        "spoiler",
        "code-friendly",
        "cuddled-lists",
        "header-ids",
        "toc"
    ]
    return markdown2.markdown(md_text, extras=extras)

from backend.security import validate_url as _validate_url, safe_requests_get

def _download_image_to_temp(src: str) -> str:
    if src.startswith("data:"):
        head, b64data = src.split(",", 1)
        suffix = ".png"
        if ";base64" in head and "image/" in head:
            mime = head.split(":")[1].split(";")[0]
            ext = "." + mime.split("/")[1]
            suffix = ext
        data = base64.b64decode(b64data)
        tf = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tf.write(data)
        tf.flush(); tf.close()
        return tf.name

    # SECURITY: Validate URL and safely download with multi-hop redirect SSRF protection
    try:
        r = safe_requests_get(src, timeout=10)
        r.raise_for_status()
    except Exception as e:
        print(f"SSRF Protection prevented access to: {src}. Reason: {e}")
        raise e

    ext = os.path.splitext(src)[1] or ".png"
    tf = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    tf.write(r.content)
    tf.flush(); tf.close()
    return tf.name

def _insert_math(p, latex):
    if not latex2mathml:
        p.add_run(f" ${latex}$ ")
        return
    try:
        mathml = latex2mathml(latex)
        omath_xml = (
            f'<m:oMathPara xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
            f'<m:oMath>'
            f'{mathml}'
            f'</m:oMath>'
            f'</m:oMathPara>'
        )
        omath_element = parse_xml(omath_xml)
        p._p.append(omath_element)
    except Exception:
        p.add_run(f" ${latex}$ ")
    
def html_to_docx_bytes(html: str) -> bytes:
    soup = BeautifulSoup(html, "html.parser")
    doc = DocxDocument()

    def add_inline_runs(p, node):
        for child in node.children:
            if isinstance(child, str):
                parts = re.split(r'(\\\(.+?\\\)|\\\[.+?\\\])', child)
                for part in parts:
                    if part.startswith(r'\(') and part.endswith(r'\)'):
                        latex = part[2:-2].strip()
                        _insert_math(p, latex)
                    elif part.startswith(r'\[') and part.endswith(r'\]'):
                        latex = part[2:-2].strip()
                        _insert_math(p, latex)
                    else:
                        p.add_run(part)
                continue
            tag = getattr(child, "name", "").lower()
            if tag in ("strong", "b"):
                run = p.add_run(child.get_text()); run.bold = True
            elif tag in ("em", "i"):
                run = p.add_run(child.get_text()); run.italic = True
            elif tag == "code":
                run = p.add_run(child.get_text()); run.font.name = "Consolas"; run.font.size = Pt(10)
            elif tag == "a":
                text = child.get_text(); href = child.get("href") or ""
                run = p.add_run(text + f" ({href})"); run.underline = True
            else:
                add_inline_runs(p, child)

    def handle_block(el):
        if not getattr(el, "name", None):
            return
        name = el.name.lower()

        if name in [f"h{i}" for i in range(1, 7)]:
            lvl = int(name[1]); doc.add_heading(el.get_text(), level=min(9, lvl)); return

        if name == "p":
            p = doc.add_paragraph(); add_inline_runs(p, el); return

        if name in ("ul", "ol"):
            style = "List Bullet" if name == "ul" else "List Number"
            for li in el.find_all("li", recursive=False):
                p = doc.add_paragraph(style=style); add_inline_runs(p, li)
            return

        if name == "blockquote":
            p = doc.add_paragraph(style="Intense Quote"); add_inline_runs(p, el); return

        if name == "pre":
            code_text = el.get_text()
            p = doc.add_paragraph(); run = p.add_run(code_text)
            run.font.name = "Consolas"; run.font.size = Pt(10); return

        if name == "table":
            rows = el.find_all("tr")
            if not rows: return
            cols = rows[0].find_all(["th", "td"])
            table = doc.add_table(rows=len(rows), cols=len(cols))
            for i, row in enumerate(rows):
                cells = row.find_all(["th", "td"])
                for j, cell in enumerate(cells):
                    table.cell(i, j).text = cell.get_text()
            return

        if name == "img":
            src = el.get("src")
            alt = el.get("alt") or "[image]"
            tmp = None
            try:
                if src.startswith("data:image/svg+xml"):
                    try:
                        import cairosvg
                        header, b64data = src.split(",", 1)
                        svg_code = base64.b64decode(b64data).decode('utf-8')
                        png_data = cairosvg.svg2png(bytestring=svg_code)
                        tmp_bio = io.BytesIO(png_data)
                        doc.add_picture(tmp_bio, width=Inches(5.5))
                    except ImportError:
                        print("cairosvg not installed, skipping SVG embedding in DOCX")
                        doc.add_paragraph(f"[Diagram: {alt} - Static rendering requires cairosvg on server]")
                else:
                    tmp = _download_image_to_temp(src)
                    img = Image.open(tmp)
                    width, height = img.size
                    pixel_width_in_inches = width / 96.0
                    use_width = min(Inches(5.5), Inches(pixel_width_in_inches))
                    doc.add_picture(tmp, width=use_width)
            except Exception as e:
                print(f"Failed to add image to DOCX: {e}")
                doc.add_paragraph(f"[Image: {alt} - Could not be loaded]")
            finally:
                try:
                    if tmp and os.path.exists(tmp): os.unlink(tmp)
                except Exception:
                    pass
            return

        for child in el.children:
            handle_block(child)

    body = soup.body or soup
    for child in body.children:
        handle_block(child)

    bio = io.BytesIO(); doc.save(bio); return bio.getvalue()

def _save_pdf(pdf: MarkdownPdf, out_path: str) -> None:
    try:
        pdf.save(out_path)
    except ValueError as exc:
        if "hierarchy level of item 0 must be 1" in str(exc):
            pdf = MarkdownPdf(toc_level=0)
            raise RuntimeError(
                "PDF generation failed due to invalid TOC hierarchy. "
                "Retry with toc_level=0."
            ) from exc
        else:
            raise

    with open(out_path, "rb") as f:
        pdf_bytes = f.read()

    try:
        os.unlink(out_path)
    except Exception:
        pass

    return pdf_bytes

def html_to_pdf_bytes(html_content: str) -> bytes:
    """Converts raw HTML (Books) to high-quality PDF, preserving CSS."""
    try:
        import pipmaster as pm
        pm.ensure_package("weasyprint")
        from weasyprint import HTML
        
        if "<html>" not in html_content.lower():
            html_content = f"<html><body>{html_content}</body></html>"
            
        pdf_bytes = HTML(string=html_content).write_pdf()
        return pdf_bytes
    except Exception as e:
        print(f"WeasyPrint failed, falling back to xhtml2pdf: {e}")
        try:
            pm.ensure_package("xhtml2pdf")
            from xhtml2pdf import pisa
            result = io.BytesIO()
            pisa.createPDF(html_content, dest=result)
            return result.getvalue()
        except Exception as ex:
            raise Exception(f"All PDF conversion paths failed: {ex}")


def md_to_pdf_bytes(
    md_text: str,
    toc_level: int = 3,
    extra_images: Optional[List[str]] = None,
) -> bytes:
    if extra_images is None:
        extra_images = []

    if not md_text.strip() and extra_images:
        pdf = MarkdownPdf(toc_level=0)
        for img_b64 in extra_images:
            if "base64," in img_b64:
                img_b64 = img_b64.split("base64,")[1]
            section_md = f"![](data:image/png;base64,{img_b64})\n"
            pdf.add_section(Section(section_md, toc=False))

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf:
            out_path = tf.name
        return _save_pdf(pdf, out_path)

    if extra_images:
        for img_b64 in extra_images:
            if "base64," in img_b64:
                img_b64 = img_b64.split("base64,")[1]
            md_text += f"\n\n![](data:image/png;base64,{img_b64})\n"

    pdf = MarkdownPdf(toc_level=toc_level)
    pdf.add_section(Section(md_text))

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf:
        out_path = tf.name

    try:
        pdf.save(out_path)
    except ValueError as exc:
        if "hierarchy level of item 0 must be 1" in str(exc):
            pdf = MarkdownPdf(toc_level=0)
            pdf.add_section(Section(md_text))
            pdf.save(out_path)
        else:
            raise

    with open(out_path, "rb") as f:
        pdf_bytes = f.read()

    try:
        os.unlink(out_path)
    except Exception:
        pass

    return pdf_bytes

def md_to_pptx_bytes(md_text: str, extra_images: List[str] = None) -> bytes:
    prs = Presentation()
    prs.slide_width = PptxInches(13.3333)
    prs.slide_height = PptxInches(7.5)

    def add_title_slide(title, subtitle=""):
        slide_layout = prs.slide_layouts[0]
        slide = prs.slides.add_slide(slide_layout)
        slide.shapes.title.text = title if title else "Presentation"
        if subtitle and len(slide.placeholders) > 1:
            slide.placeholders[1].text = subtitle

    def add_content_slide(title, body_text):
        slide_layout = prs.slide_layouts[1]
        slide = prs.slides.add_slide(slide_layout)
        slide.shapes.title.text = title
        clean_body = body_text.replace('* ', '• ').replace('- ', '• ')
        tf = slide.placeholders[1].text_frame
        tf.text = clean_body

    def add_image_slide(image_src):
        slide_layout = prs.slide_layouts[6] 
        slide = prs.slides.add_slide(slide_layout)
        
        tmp_path = None
        try:
            tmp_path = _download_image_to_temp(image_src)
            pic = slide.shapes.add_picture(tmp_path, 0, 0)
            image_ratio = pic.width / pic.height
            slide_ratio = prs.slide_width / prs.slide_height
            
            if image_ratio > slide_ratio:
                pic.width = prs.slide_width
                pic.height = int(prs.slide_width / image_ratio)
                pic.left = 0
                pic.top = int((prs.slide_height - pic.height) / 2)
            else:
                pic.height = prs.slide_height
                pic.width = int(prs.slide_height * image_ratio)
                pic.top = 0
                pic.left = int((prs.slide_width - pic.width) / 2)

        except Exception as e:
            print(f"Failed to add image to slide: {e}")
            txBox = slide.shapes.add_textbox(PptxInches(1), PptxInches(1), PptxInches(8), PptxInches(5))
            tf = txBox.text_frame
            tf.text = "[Image could not be loaded]"
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try: os.unlink(tmp_path)
                except: pass

    is_image_only_mode = (not md_text or not md_text.strip()) and extra_images and len(extra_images) > 0

    if is_image_only_mode:
        add_title_slide("Generated Slideshow", "AI Generated Presentation")
        for img_b64 in extra_images:
            if "base64," in img_b64:
                src = img_b64
            else:
                src = f"data:image/png;base64,{img_b64}"
            add_image_slide(src)
            
        bio = io.BytesIO()
        prs.save(bio)
        return bio.getvalue()

    image_pattern = re.compile(r'!\[.*?\]\((.*?)\)')
    found_images = image_pattern.findall(md_text)
    clean_text = image_pattern.sub('', md_text).strip()
    chunks = []
    segments = re.split(r'\n---\n', clean_text)
    
    for segment in segments:
        if not segment.strip(): continue
        header_parts = re.split(r'\n(#+ )', '\n' + segment)
        current_title = "Slide"
        current_body = ""
        i = 0
        while i < len(header_parts):
            part = header_parts[i]
            if part.strip().startswith('#'):
                if i + 1 < len(header_parts):
                    full_line = header_parts[i+1].split('\n', 1)
                    current_title = full_line[0].strip()
                    rest_of_section = full_line[1] if len(full_line) > 1 else ""
                    if current_body.strip():
                        chunks.append({'title': "Content", 'body': current_body.strip()})
                        current_body = ""
                    current_body = rest_of_section
                    i += 2
                else:
                    i += 1
            else:
                current_body += part
                i += 1
        
        if current_body.strip():
            MAX_CHARS = 700
            if len(current_body) > MAX_CHARS:
                paras = current_body.split('\n\n')
                temp_chunk = ""
                for para in paras:
                    if len(temp_chunk) + len(para) < MAX_CHARS:
                        temp_chunk += para + "\n\n"
                    else:
                        chunks.append({'title': current_title, 'body': temp_chunk.strip()})
                        temp_chunk = para + "\n\n"
                if temp_chunk.strip():
                     chunks.append({'title': current_title, 'body': temp_chunk.strip()})
            else:
                chunks.append({'title': current_title, 'body': current_body.strip()})

    for chunk in chunks:
        add_content_slide(chunk['title'], chunk['body'])

    for img_src in found_images:
        add_image_slide(img_src)
    
    if extra_images:
        for img_b64 in extra_images:
            if "base64," in img_b64:
                src = img_b64
            else:
                src = f"data:image/png;base64,{img_b64}"
            add_image_slide(src)

    if len(prs.slides) == 0:
        add_title_slide("Empty Presentation")

    bio = io.BytesIO()
    prs.save(bio)
    return bio.getvalue()

def html_wrapper(html_body: str, title: str = "Export") -> bytes:
    return f"<html><head><meta charset='utf-8'><title>{title}</title></head><body>{html_body}</body></html>".encode("utf-8")

@files_router.post("/export-content")
async def export_content(
    payload: ContentExportRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    export_format = payload.format.lower()
    setting_key_format = 'markdown' if export_format == 'md' else export_format
    setting_key = f"export_to_{setting_key_format}_enabled"

    if not settings.get(setting_key, False):
        raise HTTPException(status_code=403, detail=f"Export to '{export_format}' is disabled by the administrator.")

    content = payload.content

    base_filename = "export"
    if getattr(payload, 'filename', None):
        base_filename = Path(payload.filename).stem

    safe_base = secure_filename(base_filename) or "export"
    filename = f"{safe_base}.{export_format}"

    media_type = "application/octet-stream"
    file_content = b''

    try:
        if export_format == 'txt':
            media_type = "text/plain"
            file_content = content.encode('utf-8')

        elif export_format in ['md', 'markdown']:
            media_type = "text/markdown"
            file_content = content.encode('utf-8')

        elif export_format == 'html':
            html_content = md2_to_html(content)
            media_type = "text/html"
            file_content = html_wrapper(html_content, title="Export")

        elif export_format == 'pdf':
            media_type = "application/pdf"
            safe_content = content if content else f"# {payload.filename or 'Export'}\n(No content)"
            file_content = md_to_pdf_bytes(safe_content)

        elif export_format == 'docx':
            media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            html_content = md2_to_html(content)
            file_content = html_to_docx_bytes(html_content)

        elif export_format == 'pptx':
            media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            file_content = md_to_pptx_bytes(content)

        elif export_format == 'xlsx':
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            wb = Workbook()
            table_regex = re.compile(r'(\|.*\|(?:\r?\n|\r)?\|[-| :]*\|(?:\r?\n|\r)?(?:\|.*\|(?:\r?\n|\r)?)+)')
            tables = table_regex.findall(content)

            if tables:
                for i, table_md in enumerate(tables):
                    ws = wb.create_sheet(title=f"Table {i+1}")
                    lines = [line.strip() for line in table_md.strip().split('\n')]
                    data_rows = [line for line in lines if not re.match(r'^\|[-| :]*\|$', line)]
                    for row_idx, line in enumerate(data_rows):
                        cells = [cell.strip() for cell in line.strip('|').split('|')]
                        for col_idx, cell_text in enumerate(cells):
                            ws.cell(row=row_idx + 1, column=col_idx + 1, value=cell_text)
                    for col in ws.columns:
                        max_length = 0
                        column = get_column_letter(col[0].column)
                        for cell in col:
                            if cell.value and len(str(cell.value)) > max_length:
                                max_length = len(str(cell.value))
                        ws.column_dimensions[column].width = (max_length + 2)
                if wb.sheetnames[0] == 'Sheet':
                    wb.remove(wb['Sheet'])
            else:
                ws = wb.active
                ws.title = "Content"
                ws['A1'] = content
                ws.column_dimensions['A'].width = 100
                ws['A1'].alignment = ws['A1'].alignment.copy(wrapText=True)

            bio = io.BytesIO(); wb.save(bio); file_content = bio.getvalue()

        elif export_format == 'epub':
            media_type = "application/epub+zip"
            html_content = md2_to_html(content)
            file_content = html_wrapper(html_content, title="Export")

        elif export_format == 'odt':
            media_type = "application/vnd.oasis.opendocument.text"
            html_content = md2_to_html(content)
            file_content = html_wrapper(html_content, title="Export")

        elif export_format == 'rtf':
            media_type = "application/rtf"
            text = BeautifulSoup(md2_to_html(content), "html.parser").get_text()
            rtf = r"{\rtf1\ansi " + text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\par ") + "}"
            file_content = rtf.encode("utf-8", errors="ignore")

        elif export_format in ['tex', 'latex']:
            media_type = "application/x-tex"
            text = BeautifulSoup(md2_to_html(content), "html.parser").get_text()
            def esc(t: str) -> str:
                rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
                for k, v in rep.items(): t = t.replace(k, v)
                return t
            tex = "\\documentclass{article}\n\\usepackage[utf8]{inputenc}\n\\begin{document}\n" + esc(text) + "\n\\end{document}\n"
            file_content = tex.encode("utf-8")

        else:
            raise HTTPException(status_code=400, detail="Unsupported export format")

    except ImportError as e:
        raise HTTPException(status_code=501, detail=f"A required library for '{export_format}' export is missing: {e.name}")
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to generate export file: {e}")

    headers = {'Content-Disposition': f'attachment; filename=\"{filename}\"'}
    return Response(content=file_content, media_type=media_type, headers=headers)

@files_router.post("/extract_and_embed/{discussion_id}", response_model=ExtractionAndEmbeddingResponse)
async def extract_and_embed_files(
    discussion_id: str,
    files: List[UploadFile] = File(...),
    extract_images: bool = Form(True),
    pdf_mode: str = Form("text_images"),
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    discussion = get_user_discussion(current_user.username, discussion_id)
    if not discussion:
        raise HTTPException(status_code=404, detail="Discussion not found.")

    all_extracted_text = ""

    mode_map = {
        "as_is": "as_is",
        "text_images": "text_images",
        "text_embedded_images": "text_embedded_images",
        "text": "text",
        "images_only": "images_only",
        "ocr": "ocr",
        "data": "data"
    }
    import_mode = mode_map.get(pdf_mode, "text_images" if extract_images else "text")

    for file in files:
        suffix = Path(file.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = Path(tmp.name)

        try:
            result = discussion.import_file(
                path=tmp_path,
                mode=import_mode,
                title=file.filename,
                activate=True,
                on_conflict="suffix"
            )

            text_art = result.get("text_artefact")
            if text_art and "content" in text_art:
                extracted_text = text_art["content"]
            else:
                extracted_text = ""

            file_text = f"\n\n--- Document: {file.filename} ---\n"
            file_text += extracted_text
            file_text += f"\n--- End Document: {file.filename} ---\n"
            all_extracted_text += file_text

        except Exception as e:
            trace_exception(e)            
            all_extracted_text += f"\n\n--- Error processing {file.filename}: {str(e)} ---\n\n"
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass

    discussion.discussion_data_zone = all_extracted_text + (discussion.discussion_data_zone or "")
    discussion.commit()
    all_images_info = discussion.get_discussion_images()

    return ExtractionAndEmbeddingResponse(
        text_content=discussion.discussion_data_zone,
        discussion_images=[img_info['data'] for img_info in all_images_info],
        active_discussion_images=[img_info['active'] for img_info in all_images_info]
    )

@upload_router.post("/chat_image", response_model=List[Dict[str, str]])
async def upload_chat_image(
    files: List[UploadFile] = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Handles image uploads specifically for attaching to a chat message before sending."""
    temp_path = get_user_temp_uploads_path(current_user.username)
    uploaded_files = []
    
    ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "image/tiff"}

    for file in files:
        if file.content_type not in ALLOWED_MIME_TYPES:
             raise HTTPException(status_code=400, detail=f"Invalid file type: {file.content_type}. Only images are allowed.")
        
        file.file.seek(0, os.SEEK_END)
        size = file.file.tell()
        file.file.seek(0)
        if size > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"File {file.filename} is too large (max 10MB).")

        try:
            file.file.seek(0)
            img = Image.open(file.file)
            img.verify()
            
            if img.format.upper() not in ["JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF"]:
                 raise HTTPException(status_code=400, detail="Unsupported image format.")
                 
            file.file.seek(0)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid or corrupted image file.")

        s_filename = secure_filename(file.filename)
        unique_filename = f"{uuid.uuid4().hex[:8]}_{s_filename}"
        file_path = temp_path / unique_filename
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        uploaded_files.append({"filename": s_filename, "server_path": unique_filename})
        
    return uploaded_files