# Standard Library Imports
import base64
import io
import json
import re
import shutil
import uuid
import types
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple, Union
import traceback
import threading
import asyncio
import zipfile
import platform
import time
import requests
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor
import safe_store
from safe_store import SafeStore
# Third-Party Imports
import fitz  # PyMuPDF
from PIL import Image # Needed for image resizing
from docx import Document as DocxDocument
from fastapi import (
    APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query,
    UploadFile, status, Request)
from fastapi.encoders import jsonable_encoder
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               PlainTextResponse, StreamingResponse)
from lollms_client import (LollmsClient, LollmsDiscussion, LollmsMessage,
                           LollmsPersonality, MSG_TYPE)
try:
    from lollms_client.lollms_personality import RAGDataSource
except ImportError:
    RAGDataSource = None
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from ascii_colors import ASCIIColors, trace_exception

# Local Application Imports
from backend.config import APP_VERSION, SERVER_CONFIG
from backend.db import get_db
from backend.db.models.config import TTIBinding as DBTTIBinding
from backend.db.models.generation_metric import record_generation_metric
from backend.db.models.db_task import DBTask, ScheduledTask
from backend.db.models.personality import Personality as DBPersonality
from backend.db.models.discussion import SharedDiscussionLink as DBSharedDiscussionLink
from backend.db.models.user import (User as DBUser, UserMessageGrade,
                                     UserStarredDiscussion)
from backend.db.models.memory import UserMemory
from backend.db.models.config import LLMBinding as DBLLMBinding
from backend.discussion import get_user_discussion, get_user_discussion_manager
from backend.models import (UserAuthDetails, ArtefactInfo, ContextStatusResponse,
                            DataZones, DiscussionBranchSwitchRequest,
                            DiscussionDataZoneUpdate, DiscussionExportRequest,
                            DiscussionImageUpdateResponse,
                            DiscussionInfo, DiscussionImportRequest,
                            DiscussionRagDatastoreUpdate, DiscussionSendRequest,
                            DiscussionTitleUpdate, ExportContextRequest,
                            ExportData, LoadArtefactRequest, ManualMessageCreate,
                            MessageCodeExportRequest, MessageContentUpdate,
                            MessageGradeUpdate, MessageOutput,
                            MessageUpdateWithImages, TaskInfo,
                            UnloadArtefactRequest, ArtefactCreateManual, ArtefactUpdate)
from backend.session import (get_current_active_user,
                             get_current_db_user_from_token,
                             get_safe_store_instance,
                             get_user_discussion_assets_path,
                             get_user_lollms_client,
                             async_get_user_lollms_client,
                             get_user_temp_uploads_path, user_sessions,
                             build_lollms_client_from_params,
                             reset_client_state,
                             cancel_client_generation,
                             evict_client_from_registry,
                             load_mcps)
from backend.task_manager import task_manager, Task
from backend.ws_manager import manager
from backend.routers.discussion.helpers import get_discussion_and_owner_for_request
from concurrent.futures import ThreadPoolExecutor, as_completed
from lollms_client.lollms_types import MSG_TYPE, EventMode
# Google Search Tools
try:
    from googleapiclient.discovery import build as google_build
except ImportError:
    google_build = None

# ScrapeMaster is imported lazily (see ``_get_scrapemaster``) because its
# ``scrapemaster.core`` module runs a pipmaster ``ensure_packages([...])``
# call at *import time*. Importing it eagerly at module top-level means every
# application startup attempts to pip-install 17 packages into the active
# virtualenv. On a service-managed deployment (e.g. venv created by the
# installing user but the app run by an unprivileged "lollms" user) that write
# fails with "Errno 13: Permission denied", spamming the logs on every boot
# and request. Lazy import keeps startup clean; the install attempt then only
# happens if/when web scraping is actually used, and failures degrade
# gracefully instead of aborting.
ScrapeMaster = None
_scrapemaster_import_error: Optional[Exception] = None


def _get_scrapemaster():
    """Lazily import and cache the ``ScrapeMaster`` class.

    Returns ``None`` if the dependency is unavailable. The first failed import
    is remembered so we do not retry (and re-trigger pipmaster) on every call.
    """
    global ScrapeMaster, _scrapemaster_import_error
    if ScrapeMaster is not None:
        return ScrapeMaster
    if _scrapemaster_import_error is not None:
        return None
    try:
        from scrapemaster import ScrapeMaster as _ScrapeMaster
        ScrapeMaster = _ScrapeMaster
        return ScrapeMaster
    except Exception as ex:  # ImportError or pipmaster install failure
        _scrapemaster_import_error = ex
        ASCIIColors.warning(
            f"ScrapeMaster unavailable (web scraping disabled): {type(ex).__name__}: {ex}"
        )
        return None


# Create a thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=50)


def _reconstruct_retrieved_chunks(chunks, store=None):
    """Merge overlapping chunk fragments into contiguous passages.

    ``safe_store.hybrid_query`` defaults to ``reconstruct_overlapping_chunks=False``
    and ``GraphStore.query_graph_hybrid`` fuses raw chunk lists, so both can return
    sparse fragments of the same document. Running the shared reconstruction pass
    (when available) turns fragments from the same document into one contiguous
    passage so the source viewer shows the whole passage, not a cropped slice.
    """
    if not chunks:
        return chunks
    try:
        from safe_store.search.reconstruction import reconstruct_overlapping_chunks
    except Exception:
        return chunks
    try:
        merged = reconstruct_overlapping_chunks(list(chunks), store=store, add_metadata=True)
        return merged if merged else chunks
    except Exception as exc:  # never break retrieval on reconstruction issues
        print(f"[RAG] chunk reconstruction skipped: {exc}")
        return chunks


def _safe_ensure_packages(*packages: str) -> bool:
    """Best-effort runtime dependency ensure via pipmaster.

    Returns True when the packages are importable afterwards. Never raises:
    a closed/locked venv (e.g. an unprivileged service user running a venv
    created by the installing user) must not turn an optional search feature
    into an exception. This mirrors the reality that pipmaster's own
    ``ensure_packages`` prints a warning but cannot write to a read-only
    site-packages directory.
    """
    try:
        import pipmaster as _pm
        _pm.ensure_packages(list(packages))
        return True
    except Exception as ex:
        ASCIIColors.warning(
            f"Optional dependency install skipped for {packages!r}: {type(ex).__name__}: {ex}. "
            "Install them manually into the virtualenv if this feature is needed."
        )
        return False


# Helper functions
def build_rag_tool(
    safe_store_instance,       # The safe store instance
    owner_db_user,             # User with RAG settings
    current_user               # Fallback user for default settings
):
    """
    Builds a RAG tool for the chat() function using SafeStore 3.5+.
    Supports Dense, Tri-Modal Hybrid (Dense + BM25 + RRF), and Knowledge Graph Hybrid retrieval.
    """
    def query_rag_callback(query: str, ss, rag_top_k=None, rag_min_similarity_percent=None, mode=None) -> list:
        if not ss:
            return []
        try:
            from backend.settings import settings
            force_rag = settings.get("force_rag_settings_mode") == "force_always"

            effective_top_k = (
                int(settings.get("force_rag_top_k", 10)) if force_rag else
                (rag_top_k if rag_top_k is not None else
                 (owner_db_user.rag_top_k if getattr(owner_db_user, 'rag_top_k', None) is not None else
                  (getattr(current_user, 'rag_top_k', None) if getattr(current_user, 'rag_top_k', None) is not None else 5)))
            )

            effective_min_sim = (
                float(settings.get("force_rag_min_sim_percent", 50.0)) if force_rag else
                (rag_min_similarity_percent if rag_min_similarity_percent is not None else
                 (owner_db_user.rag_min_sim_percent if getattr(owner_db_user, 'rag_min_sim_percent', None) is not None else
                  (getattr(current_user, 'rag_min_sim_percent', None) if getattr(current_user, 'rag_min_sim_percent', None) is not None else 50.0)))
            )

            effective_mode = (
                settings.get("force_rag_retrieval_mode", "hybrid") if force_rag else
                (mode or getattr(owner_db_user, 'rag_retrieval_mode', None) or getattr(current_user, 'rag_retrieval_mode', None) or settings.get("default_rag_retrieval_mode", "hybrid"))
            )

            dense_weight = float(settings.get("force_rag_dense_weight", 0.5)) if force_rag else float(getattr(owner_db_user, 'rag_dense_weight', 0.5) if getattr(owner_db_user, 'rag_dense_weight', None) is not None else (getattr(current_user, 'rag_dense_weight', 0.5) if getattr(current_user, 'rag_dense_weight', None) is not None else settings.get("default_rag_dense_weight", 0.5)))
            bm25_weight = float(settings.get("force_rag_bm25_weight", 0.5)) if force_rag else float(getattr(owner_db_user, 'rag_bm25_weight', 0.5) if getattr(owner_db_user, 'rag_bm25_weight', None) is not None else (getattr(current_user, 'rag_bm25_weight', 0.5) if getattr(current_user, 'rag_bm25_weight', None) is not None else settings.get("default_rag_bm25_weight", 0.5)))
            rrf_k = int(settings.get("force_rag_rrf_k", 60)) if force_rag else int(getattr(owner_db_user, 'rag_rrf_k', 60) if getattr(owner_db_user, 'rag_rrf_k', None) is not None else (getattr(current_user, 'rag_rrf_k', 60) if getattr(current_user, 'rag_rrf_k', None) is not None else settings.get("default_rag_rrf_k", 60)))
            graph_weight = float(getattr(owner_db_user, 'rag_graph_weight', 0.3) if getattr(owner_db_user, 'rag_graph_weight', None) is not None else 0.3)
            use_graph = (
                bool(settings.get("force_rag_use_graph", False)) if force_rag else
                bool(getattr(owner_db_user, 'rag_use_graph', False) or getattr(current_user, 'rag_use_graph', False))
            )

            retrieved_chunks = []
            with ss:
                if (effective_mode == "graph_hybrid" or use_graph) and safe_store and hasattr(safe_store, 'GraphStore'):
                    try:
                        gs = safe_store.GraphStore(store=ss)
                        if hasattr(gs, "query_graph_hybrid"):
                            hybrid_res = gs.query_graph_hybrid(
                                query_text=query,
                                top_k=int(effective_top_k) if effective_top_k is not None else 5,
                                dense_weight=dense_weight,
                                bm25_weight=bm25_weight,
                                graph_weight=graph_weight
                            )
                            retrieved_chunks = hybrid_res.get("ranked_chunks", []) if isinstance(hybrid_res, dict) else hybrid_res
                            retrieved_chunks = _reconstruct_retrieved_chunks(retrieved_chunks, store=ss)
                    except Exception as ge:
                        print(f"Graph hybrid retrieval fallback: {ge}")

                if not retrieved_chunks:
                    if effective_mode in ("hybrid", "graph_hybrid") and hasattr(ss, "hybrid_query"):
                        try:
                            retrieved_chunks = ss.hybrid_query(
                                query_text=query,
                                top_k=effective_top_k,
                                dense_weight=dense_weight,
                                bm25_weight=bm25_weight,
                                rrf_k=rrf_k,
                                reconstruct_overlapping_chunks=True,
                                add_metadata=True
                            )
                        except TypeError:
                            retrieved_chunks = ss.hybrid_query(
                                query_text=query,
                                top_k=effective_top_k,
                                dense_weight=dense_weight,
                                bm25_weight=bm25_weight,
                                rrf_k=rrf_k
                            )
                            retrieved_chunks = _reconstruct_retrieved_chunks(retrieved_chunks, store=ss)
                        except Exception as he:
                            print(f"Hybrid query fallback to dense: {he}")
                            retrieved_chunks = ss.query(
                                query,
                                top_k=effective_top_k,
                                min_similarity_percent=effective_min_sim,
                                reconstruct_overlapping_chunks=True
                            )
                    else:
                        try:
                            retrieved_chunks = ss.query(
                                query,
                                top_k=effective_top_k,
                                min_similarity_percent=effective_min_sim,
                                reconstruct_overlapping_chunks=True
                            )
                        except TypeError:
                            retrieved_chunks = ss.query(
                                query,
                                top_k=effective_top_k,
                                min_similarity_percent=effective_min_sim
                            )

            revamped_chunks = []
            for entry in retrieved_chunks:
                score_val = entry.get("similarity_percent", entry.get("score", entry.get("fused_score", 0.0)))
                try:
                    score_val = float(score_val)
                except (ValueError, TypeError):
                    score_val = 0.0

                revamped_entry = {
                    "metadata": entry.get('document_metadata', entry.get('metadata', {})),
                    "title": Path(entry.get("file_path", "unknown")).name if entry.get("file_path") else (entry.get("title") or "Document Chunk"),
                    "content": entry.get("chunk_text", entry.get("content", "")),
                    "score": score_val
                }
                revamped_chunks.append(revamped_entry)

            return revamped_chunks

        except Exception as e:
            trace_exception(e)
            return [{"error": f"Error during RAG query: {e}"}]

    kb_desc = f" (Description: {safe_store_instance.description})" if safe_store_instance.description else ""

    rag_tool = {
        "name": safe_store_instance.name,
        "description": (
            f"Search the knowledge base '{safe_store_instance.name}' for relevant documents and information.{kb_desc} "
            "Use this tool when you need to retrieve factual information, "
            "documentation, or context from stored documents. "
            "Supports dense semantic search, lexical BM25 hybrid ranking, and knowledge graph queries."
        ),
        "parameters": [
            {
                "name": "query",
                "type": "str",
                "description": "The search query. Frame this as a clear topic or question.",
                "optional": False
            },
            {
                "name": "rag_top_k",
                "type": "int",
                "description": "Maximum number of document chunks to retrieve (1-20).",
                "optional": True,
                "default": owner_db_user.rag_top_k if owner_db_user.rag_top_k is not None else 5
            },
            {
                "name": "rag_min_similarity_percent",
                "type": "float",
                "description": "Minimum similarity threshold (0-100).",
                "optional": True,
                "default": owner_db_user.rag_min_sim_percent if owner_db_user.rag_min_sim_percent is not None else 50.0
            },
            {
                "name": "mode",
                "type": "str",
                "description": "Retrieval strategy: 'dense', 'hybrid', or 'graph_hybrid'.",
                "optional": True
            }
        ],
        "output": [
            {
                "name": "results",
                "type": "list",
                "description": "List of retrieved document chunks with metadata, content, and scores"
            },
            {
                "name": "sources",
                "type": "list",
                "description": "List of source document titles used for attribution"
            },
            {
                "name": "success",
                "type": "bool",
                "description": "Whether the search completed successfully"
            },
            {
                "name": "count",
                "type": "int",
                "description": "Number of results retrieved"
            }
        ],
        "callable": lambda query, rag_top_k=None, rag_min_similarity_percent=None, mode=None: _wrap_rag_call(
            query, rag_top_k, rag_min_similarity_percent, mode,
            safe_store_instance, query_rag_callback
        )
    }

    return rag_tool

def _wrap_rag_call(query, rag_top_k, rag_min_similarity_percent, mode, ss, callback):
    """
    Wrapper to adapt the callback signature and format outputs consistently.
    """
    from pathlib import Path

    # Call the original callback with the retrieval mode parameter
    raw_results = callback(query, ss, rag_top_k, rag_min_similarity_percent, mode)
    
    # Check for error
    if raw_results and len(raw_results) == 1 and "error" in raw_results[0]:
        return {
            "results": [],
            "sources": [],
            "success": False,
            "count": 0,
            "error": raw_results[0]["error"]
        }
    
    # Extract sources for attribution
    sources = [
        {
            "source": r["title"],
            "content": r["content"],
            "score": r["score"],
            "metadata": r["metadata"]
        }
        for r in raw_results
    ]
    return {
        "results": raw_results,
        "sources": sources,
        "success": True,
        "count": len(raw_results)
    }


def _sanitize_b64(data: str) -> str:
    """Removes data URI scheme if present to return raw base64."""
    if "base64," in data:
        return data.split("base64,")[1]
    return data


def sync_artefacts_to_workspace(discussion_obj, touched_artefacts=None):
    """
    Materializes generated artefacts (images, documents, slides) into the
    discussion workspace so data zones and file listings reflect them.
    Returns the list of synced artefact titles.

    IMPORTANT: lollms_client's ``ArtefactManager.sync_to_workspace(title)``
    calls ``activate(title)`` whenever the record is not active, and
    ``_set_active`` hard-sets ``visibility=FULL``.  Running it on every turn
    therefore silently promotes any artefact the user deliberately demoted
    (TREE_UNLOCKABLE / METADATA / TREE_LOCKED / HIDDEN) back to FULL.  We
    snapshot the visibility tier per title and restore it after the sync so
    materialising files never mutates the user's context-visibility choice.
    """
    try:
        from backend.routers.discussion.artefacts import sync_artefacts_preserving_visibility
        titles = None
        if touched_artefacts:
            titles = [a.get("title") for a in touched_artefacts if isinstance(a, dict) and a.get("title")]

        # App projects store binaries as workspace assets; any binary-extension
        # artefact the chat tool-result scanner created is a prose stub that
        # would overwrite the real PNG/GLB/MP3 on the next sync. Purge them and
        # skip them for the sync pass itself.
        is_app_project = (getattr(discussion_obj, "metadata", None) or {}).get("app_project_kind") == "app"
        if is_app_project:
            try:
                from backend.routers.apps_studio import _purge_binary_artefacts
                _purge_binary_artefacts(discussion_obj)
            except Exception as purge_err:
                print(f"[sync_artefacts_to_workspace] Binary stub purge failed: {purge_err}")

        synced = sync_artefacts_preserving_visibility(discussion_obj, titles)

        if is_app_project:
            try:
                discussion_obj.commit()
            except Exception:
                pass
        return synced
    except Exception as e:
        print(f"[sync_artefacts_to_workspace] Error: {e}")
        return []


def build_data_zones_sync_payload(discussion_obj, owner_db_user, discussion_id, synced_titles=None):
    """
    Builds the data zones payload broadcast after generation so the Data Zones
    panel reflects generated images and workspace files.
    """
    payload = {
        "discussion_id": discussion_id,
        "user_data_zone": owner_db_user.data_zone if owner_db_user else "",
        "discussion_data_zone": discussion_obj.discussion_data_zone or "",
        "personality_data_zone": discussion_obj.personality_data_zone or "",
        "memory": "",
        "artefacts": [],
        "synced_artefacts": synced_titles or []
    }

    try:
        if owner_db_user and owner_db_user.memories:
            payload["memory"] = "\n".join(
                ["---" + m.title + "---\n" + m.content + "\n------" for m in owner_db_user.memories]
            )
    except Exception:
        pass

    try:
        from backend.routers.discussion.artefacts import _normalize_visibility
        mapped_artefacts = []
        for art in (discussion_obj.list_artefacts() or []):
            visibility = _normalize_visibility(art)
            mapped_artefacts.append({
                "title": art.get("title"),
                "version": art.get("version"),
                "artefact_type": art.get("type", "document"),
                "visibility": visibility,
                "is_loaded": visibility == "FULL",
            })
        payload["artefacts"] = mapped_artefacts
    except Exception:
        payload["artefacts"] = []

    try:
        images_info = discussion_obj.get_discussion_images()
        payload["discussion_images"] = [img["data"] for img in images_info]
        payload["active_discussion_images"] = [img["active"] for img in images_info]
    except Exception:
        payload["discussion_images"] = []
        payload["active_discussion_images"] = []

    return payload

def resize_base64_image(b64_str: str, max_width: int = -1, max_height: int = -1) -> str:
    """
    Resizes and compresses a base64 encoded image.
    1. Resizes if dimensions exceed max_width/max_height.
    2. Converts to JPEG (quality 85) to reduce payload size, unless transparency is present.
    Returns the raw base64 string (no header).
    """
    try:
        # Strip header if present
        data = b64_str
        if "base64," in b64_str:
            _, data = b64_str.split("base64,", 1)

        img_data = base64.b64decode(data)
        img = Image.open(io.BytesIO(img_data))
        
        original_width, original_height = img.size
        new_width, new_height = original_width, original_height
        should_resize = False

        # Calculate new dimensions
        if max_width > 0 and new_width > max_width:
            ratio = max_width / new_width
            new_width = max_width
            new_height = int(new_height * ratio)
            should_resize = True

        if max_height > 0 and new_height > max_height:
            ratio = max_height / new_height
            new_height = max_height
            new_width = int(new_width * ratio)
            should_resize = True
        
        # Determine format and mode
        # If image has transparency (RGBA, LA) or is P with transparency, keep as PNG or convert to RGB for JPEG
        has_transparency = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        
        if should_resize:
             img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        buffered = io.BytesIO()
        
        # Always prefer JPEG for non-transparent images to save space (Ollama body size limit)
        if has_transparency:
            img.save(buffered, format="PNG")
        else:
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(buffered, format="JPEG", quality=85)
            
        return base64.b64encode(buffered.getvalue()).decode('utf-8')
    
    except Exception as e:
        print(f"Error resizing/compressing image: {e}")
        # Return original (sanitized) on error
        return _sanitize_b64(b64_str)

def build_image_dicts(images_b64):
    """Helper to convert list of b64 strings/urls into structured dicts for export."""
    if not images_b64: return []
    res = []
    for img in images_b64:
        if isinstance(img, str):
            if img.startswith("http"):
                res.append({'type': 'url', 'data': img})
            else:
                 res.append({'type': 'base64', 'data': _sanitize_b64(img)})
        elif isinstance(img, dict) and 'data' in img:
             # Handle already structured dicts if present
             data = img['data']
             if data.startswith("http"):
                res.append({'type': 'url', 'data': data})
             else:
                res.append({'type': 'base64', 'data': _sanitize_b64(data)})
    return res


def process_skill_tags(text: str, user_id: int, db: Session) -> Tuple[str, bool, List[str]]:
    """
    Passive version: Does not save to DB. 
    The UI now handles rendering and saving via <skill> tags.
    """
    return text, False, []


# Redundant manual episodic memory parser purged.
# LollmsDiscussion.chat() natively manages episodic logging, deep memory retrieval,
# and cognitive graph traversals via LollmsMemoryManager.

def process_image_generation_tags(text: str, user: DBUser, db: Session, discussion_obj: LollmsDiscussion, main_loop=None, stream_queue=None) -> Tuple[str, List[str], List[Dict], List[Dict]]:
    """
    Parses <generate_image> tags, generates images via TTI binding.
    Returns: (cleaned_text, list_of_base64_images, list_of_image_metadata, list_of_groups)
    """
    # Pattern: <generate_image width="512" height="512" n="1">prompt</generate_image>
    pattern = re.compile(r'<generate_image\b([^>]*)>(.*?)</generate_image>', re.DOTALL | re.IGNORECASE)
    
    matches = list(pattern.finditer(text))
    if not matches:
        return text, [], [], []

    error_messages = []

    try:
        lc = build_lollms_client_from_params(
            username=str(user.username),
            load_llm=False,
            load_tti=True
        )
        if not lc.tti:
            # Explicit warning if TTI not available, but preserve original tag for user info
            return text, [], [], []
            
    except Exception as e:
        print(f"TTI Client Init Error: {e}")
        return text, [], [], []

    images_b64 = []
    generation_infos = []
    generated_groups = []
    
    current_image_count = 0

    # Process matches
    for match in matches:
        attr_str = match.group(1)
        prompt = match.group(2).strip()
        
        width = 1024
        height = 1024
        n_variants = 1
        
        for attr in re.findall(r'(\w+)="(\d+)"', attr_str):
            key, val = attr
            if key == 'width': width = int(val)
            elif key == 'height': height = int(val)
            elif key == 'n': n_variants = int(val)
        
        n_variants = max(1, min(n_variants, 10))
        
        if main_loop and stream_queue:
            payload = {"type": "step_start", "content": f"Generating image: {prompt[:30]}..."}
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(payload)) + "\n")

        # Track indices for this group
        group_indices = []
        
        for _ in range(n_variants):
            try:
                image_bytes = lc.tti.generate_image(prompt=prompt, width=width, height=height)
                if image_bytes:
                    b64 = base64.b64encode(image_bytes).decode('utf-8')
                    images_b64.append(b64)
                    
                    generation_infos.append({
                        "index": current_image_count,
                        "prompt": prompt,
                        "model": lc.tti.config.get("model_name", "unknown"),
                        "width": width,
                        "height": height
                    })
                    group_indices.append(current_image_count)
                    current_image_count += 1
                else:
                    error_messages.append(f"Generator returned no data for prompt: {prompt[:20]}...")
            except Exception as e:
                error_messages.append(f"Generation failed: {str(e)}")
                print(f"Image generation failed for prompt '{prompt}': {e}")
        
        if group_indices:
            generated_groups.append({
                "id": str(uuid.uuid4()),
                "prompt": prompt,
                "indices": group_indices,
                "type": "generated",
                "selected_index": 0 # New: Default selected variant
            })

        if main_loop and stream_queue:
            payload = {"type": "step_end", "content": "Image generation step complete.", "id": None}
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(payload)) + "\n")

    # Important: Return original text to preserve tags in chat history
    return text, images_b64, generation_infos, generated_groups


def process_street_view_tags(text: str, user: DBUser, db: Session, discussion_obj: LollmsDiscussion, main_loop=None, stream_queue=None) -> Tuple[str, List[str], List[Dict], List[Dict]]:
    """
    Parses <street_view> tags and fetches images from Google Street View Static API.
    """
    pattern = re.compile(r'<street_view>(.*?)</street_view>', re.DOTALL | re.IGNORECASE)
    matches = list(pattern.finditer(text))
    google_api_key = str(user.google_api_key) if user.google_api_key else None
    if not matches or not google_api_key:
        return text, [], [], []

    images_b64 = []
    generation_infos = []
    generated_groups = []
    current_image_count = 0

    for match in matches:
        location = match.group(1).strip()
        if location:
            if main_loop and stream_queue:
                main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_start", "content": f"Fetching Street View: {location}"})) + "\n")
            
            try:
                url = f"https://maps.googleapis.com/maps/api/streetview?size=600x400&location={location}&key={user.google_api_key}"
                resp = requests.get(url)
                if resp.status_code == 200:
                    b64 = base64.b64encode(resp.content).decode('utf-8')
                    images_b64.append(b64)
                    generation_infos.append({"index": current_image_count, "prompt": f"Street View: {location}", "model": "google_street_view", "type": "street_view"})
                    generated_groups.append({"id": str(uuid.uuid4()), "title": f"Street View: {location}", "type": "street_view", "indices": [current_image_count], "images": [b64]})
                    current_image_count += 1
            except Exception as e:
                print(f"Street View Error: {e}")

    return text, images_b64, generation_infos, generated_groups

def process_scheduler_tags(text: str, user: DBUser, db: Session) -> Tuple[str, List[str]]:
    """
    Parses <schedule_task name="..." cron="...">prompt</schedule_task> tags.
    """
    pattern = re.compile(r'<schedule_task\b([^>]*)>(.*?)</schedule_task>', re.DOTALL | re.IGNORECASE)
    matches = list(pattern.finditer(text))
    messages = []
    
    if not matches: return text, []
    
    for match in matches:
        attr_str = match.group(1)
        prompt = match.group(2).strip()
        name = "Untitled Task"
        cron = "0 8 * * *" # Default daily 8am
        
        for attr in re.findall(r'(\w+)="([^"]*)"', attr_str):
            if attr[0] == 'name': name = attr[1]
            if attr[0] == 'cron': cron = attr[1]
            
        try:
            new_task = ScheduledTask(owner_user_id=user.id, name=name, cron_expression=cron, prompt=prompt, is_active=True)
            db.add(new_task)
            db.commit()
            messages.append(f"Scheduled task '{name}' created with cron '{cron}'.")
        except Exception as e:
            messages.append(f"Failed to schedule task '{name}': {e}")
            
    return text, messages

def process_google_workspace_tags(text: str, user: DBUser, main_loop=None, stream_queue=None) -> Tuple[str, List[str]]:
    """
    Parses Google Workspace tags. Currently a placeholder for full OAuth implementation.
    """
    # Drive
    drive_list = re.findall(r'<google_drive_list>(.*?)</google_drive_list>', text, re.DOTALL | re.IGNORECASE)
    # Calendar
    calendar_add = re.findall(r'<calendar_add\b([^>]*)>(.*?)</calendar_add>', text, re.DOTALL | re.IGNORECASE)
    # Gmail
    gmail_send = re.findall(r'<gmail_send\b([^>]*)>(.*?)</gmail_send>', text, re.DOTALL | re.IGNORECASE)
    
    messages = []
    
    if drive_list:
        messages.append("Google Drive: Listing files (Mock execution - OAuth pending).")
    
    if calendar_add:
        messages.append("Google Calendar: Event creation received (Mock execution - OAuth pending).")

    if gmail_send:
        messages.append("Gmail: Email sending request received (Mock execution - OAuth pending).")

    return text, messages

def process_image_editing_tags(text: str, user: DBUser, db: Session, discussion_obj: LollmsDiscussion, main_loop=None, stream_queue=None, current_turn_images: Optional[List[str]] = None) -> Tuple[str, List[str], List[Dict], List[Dict]]:
    """
    Parses <edit_image> tags to edit previously generated images.
    Returns: (cleaned_text, list_of_base64_images, list_of_image_metadata, list_of_groups)
    """
    # Pattern: <edit_image source_index="-1" strength="0.75" width="1024" height="1024">prompt</edit_image>
    pattern = re.compile(r'<edit_image\b([^>]*)>(.*?)</edit_image>', re.DOTALL | re.IGNORECASE)
    
    matches = list(pattern.finditer(text))
    if not matches:
        return text, [], [], []

    error_messages = []

    try:
        lc = build_lollms_client_from_params(
            username=str(user.username),
            load_llm=False,
            load_tti=True
        )
        if not lc.tti:
             # Preserve tags
            return text, [], [], []
            
    except Exception as e:
        print(f"TTI Client Init Error: {e}")
        return text, [], [], []

    images_b64 = []
    generation_infos = []
    generated_groups = []
    current_image_count = 0

    # [FIX] Robustly gather all images in chronological order
    all_available_images = []
    
    # 1. Load historical messages if needed to ensure we have the images
    if discussion_obj.messages is None:
        if hasattr(discussion_obj, 'load_messages') and callable(getattr(discussion_obj, 'load_messages', None)):
            discussion_obj.load_messages()
        else:
            discussion_obj.messages = []
    # 2. Iterate chronologically through all messages
    for msg in (discussion_obj.messages or []):
        # Check for images in 'images' list or 'image_references'
        # lollms_client usually stores as list of b64 strings in `images`
        msg_images = msg.get_active_images() # Returns list of b64 strings
        for img in msg_images:
            all_available_images.append(_sanitize_b64(img))
            
    # 3. Append current turn images (if any were uploaded this turn and passed in)
    if current_turn_images:
        for img in current_turn_images:
            all_available_images.append(_sanitize_b64(img))

    for match in matches:
        attr_str = match.group(1)
        prompt = match.group(2).strip()
        
        source_index = -1
        strength = 0.75
        width = None
        height = None
        
        for attr in re.findall(r'(\w+)="([^"]*)"', attr_str):
            key, val = attr
            if key == 'source_index': source_index = int(val)
            elif key == 'strength': strength = float(val)
            elif key == 'width': width = int(val)
            elif key == 'height': height = int(val)

        # Resolve source image using collected chronological list
        source_image_b64 = None
        try:
            # Indices are 0-based for absolute, or negative for relative to end
            if source_index < 0:
                # e.g. -1 is last image, -2 is second to last
                final_idx = len(all_available_images) + source_index
                if 0 <= final_idx < len(all_available_images):
                    source_image_b64 = all_available_images[final_idx]
            else:
                if source_index < len(all_available_images):
                    source_image_b64 = all_available_images[source_index]
        except Exception as e:
            print(f"Error resolving index {source_index}: {e}")

        if not source_image_b64:
            error_messages.append(f"Could not find source image at index {source_index} for editing. (Total images: {len(all_available_images)})")
            continue

        # [FIX] Infer dimensions from source image if missing, to prevent 'NoneType' division errors
        if width is None or height is None:
            try:
                img_data = base64.b64decode(source_image_b64)
                with Image.open(io.BytesIO(img_data)) as img:
                    if width is None: width = img.width
                    if height is None: height = img.height
            except Exception as e:
                print(f"Error extracting dimensions from source image: {e}")
                # Fallback to defaults if image is corrupted or undecodable
                if width is None: width = 1024
                if height is None: height = 1024

        if main_loop and stream_queue:
            payload = {"type": "step_start", "content": f"Editing image: {prompt[:30]}..."}
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(payload)) + "\n")

        try:
            # Check for correct edit method signature
            if hasattr(lc.tti, 'edit_image'):
                # Correct signature: images, prompt, ...
                image_bytes = lc.tti.edit_image(
                    images=source_image_b64,
                    prompt=prompt,
                    width=width,
                    height=height,
                    strength=strength
                )
            else:
                # Fallback: img2img via generate_image (uses 'image' kwarg)
                # This depends on specific binding implementation details
                image_bytes = lc.tti.generate_image(
                    image=source_image_b64,
                    prompt=prompt,
                    width=width,
                    height=height,
                    strength=strength
                )

            if image_bytes:
                b64 = base64.b64encode(image_bytes).decode('utf-8')
                images_b64.append(b64)
                
                generation_infos.append({
                    "index": current_image_count,
                    "prompt": prompt,
                    "model": lc.tti.config.get("model_name", "unknown"),
                    "type": "edit",
                    "source_index": source_index
                })
                
                generated_groups.append({
                    "id": str(uuid.uuid4()),
                    "prompt": prompt,
                    "indices": [current_image_count],
                    "type": "edited",
                    "selected_index": 0 # New
                })
                
                current_image_count += 1
            else:
                error_messages.append("TTI edit returned no data.")

        except Exception as e:
            error_messages.append(f"Image editing failed: {str(e)}")
            trace_exception(e)
        
        if main_loop and stream_queue:
            payload = {"type": "step_end", "content": "Image editing complete.", "id": None}
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(payload)) + "\n")

    # Important: Return original text to preserve tags
    return text, images_b64, generation_infos, generated_groups



def perform_google_search(query: str, api_key: str, cse_id: str) -> List[Dict[str, str]]:
    if not google_build: return []
    try:
        service = google_build("customsearch", "v1", developerKey=api_key)
        res = service.cse().list(q=query, cx=cse_id, num=5).execute()
        items = res.get('items', [])
        return [{'title': item.get('title'), 'link': item.get('link'), 'snippet': item.get('snippet')} for item in items]
    except Exception: return []

def perform_wikipedia_search(query: str) -> List[Dict[str, str]]:
    _safe_ensure_packages("wikipedia-api", "wikipedia")
    import wikipediaapi
    import wikipedia
    wiki = wikipediaapi.Wikipedia('LollmsWebAgent/1.0', 'en')
    page = wiki.page(query)
    if page.exists():
        return [{'title': page.title, 'link': page.fullurl, 'snippet': page.summary[:1000]}]
    search_results = wikipedia.search(query)
    res = []
    for title in search_results[:3]:
        p = wiki.page(title)
        if p.exists():
            res.append({'title': p.title, 'link': p.fullurl, 'snippet': p.summary[:500]})
    return res

def perform_search_single(query: str, provider: str, user: DBUser) -> List[Dict[str, str]]:
    """Handler for a single search engine turn."""
    if provider == "wikipedia": return perform_wikipedia_search(query)
    
    site_map = {
        "reddit": "site:reddit.com",
        "stackoverflow": "site:stackoverflow.com",
        "x": "site:x.com",
        "github": "site:github.com"
    }
    
    actual_query = query
    base_provider = provider
    google_api_key = str(user.google_api_key) if user.google_api_key else None
    google_cse_id = str(user.google_cse_id) if user.google_cse_id else None
    if provider in site_map:
        actual_query = f"{site_map[provider]} {query}"
        base_provider = "google" if (google_api_key and google_cse_id) else "duckduckgo"

    if base_provider == "google" and google_api_key and google_cse_id:
        return perform_google_search(actual_query, google_api_key, google_cse_id)
    
    if base_provider == "duckduckgo" or base_provider in site_map:
        _safe_ensure_packages("duckduckgo_search")
        try:
            from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                results = [r for r in ddgs.text(actual_query, max_results=5)]
                return [{'title': r.get('title') or '', 'link': r.get('href') or '', 'snippet': r.get('body') or ''} for r in results]
        except Exception: pass
    return []

def perform_multi_search(query: str, providers: List[str], user: DBUser) -> List[Dict[str, Any]]:
    """Runs multiple engine searches in parallel and deduplicates."""
    all_results = []
    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        future_to_provider = {pool.submit(perform_search_single, query, p, user): p for p in providers}
        for future in as_completed(future_to_provider):
            try:
                results = future.result()
                for r in results: r['engine'] = future_to_provider[future]
                all_results.extend(results)
            except Exception: pass

    seen_links = set()
    unique_results = []
    for r in all_results:
        if r['link'] not in seen_links:
            seen_links.add(r['link'])
            unique_results.append(r)
    for i, res in enumerate(unique_results): res['index'] = i + 1
    return unique_results

def process_herd_logic(
    user: DBUser, 
    discussion_obj: LollmsDiscussion, 
    prompt: str, 
    main_loop, 
    stream_queue, 
    db_session: Session,
    all_events: Optional[List[Dict]] = None
):
    """
    Executes the 4-phase Herd Mode workflow:
    1. Pre-code Brainstorming (Ideas)
    2. Answer Crafting (Leader Draft)
    3. Post-code Brainstorming (Critique)
    4. Final Answer (Leader Final)
    """
    precode_crew = []
    postcode_crew = []
    
    # --- DYNAMIC CREW GENERATION ---
    herd_dynamic_mode = bool(user.herd_dynamic_mode) if user.herd_dynamic_mode is not None else False
    herd_model_pool = user.herd_model_pool if user.herd_model_pool else None
    if herd_dynamic_mode and herd_model_pool:
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_start", "content": "Herd Manager: analyzing task and assembling dynamic teams..."})) + "\n")
        
        try:
            # 1. Prepare inputs
            model_pool_desc = json.dumps(herd_model_pool, indent=2)
            leader_client = get_user_lollms_client(str(user.username))
            
            # 2. Construct Manager Prompt
            manager_prompt = f"""You are the Herd Manager.
Your goal is to assemble two teams of AI agents to solve a specific user request.
You must CREATE distinct personas (Name + Specific System Prompt) for each agent and assign them to the most appropriate 'model' from the Available Models list.

[USER REQUEST]
"{prompt}"

[AVAILABLE MODELS POOL]
{model_pool_desc}

[INSTRUCTIONS]
1. **Pre-code Crew**: Create 2-3 agents to brainstorm ideas, architecture, and high-level solutions. 
   - Define a unique `system_prompt` for each that gives them a specific perspective (e.g., "You are a database expert", "You are a creative thinker").
2. **Post-code Crew**: Create 2-3 agents to critique, review, and find flaws.
   - Define a unique `system_prompt` for each (e.g., "You are a security auditor", "You are a performance optimizer").
3. **Model Assignment**: For the `model` field, you MUST use one of the strings from the "model" key in the pool above.

[OUTPUT FORMAT]
Return ONLY a valid JSON object. No markdown formatting.
{{
  "pre_code_crew": [
    {{ "name": "Agent Name", "system_prompt": "You are...", "model": "model_id_from_pool" }}
  ],
  "post_code_crew": [
    {{ "name": "Agent Name", "system_prompt": "You are...", "model": "model_id_from_pool" }}
  ]
}}
"""
            # 3. Generate Configuration
            json_config_str = leader_client.generate_code(manager_prompt, language="json").strip()
            
            # Cleanup potential markdown code blocks if the model ignores instruction
            if json_config_str.startswith("```"):
                json_config_str = json_config_str.split('\n', 1)[1]
                if json_config_str.endswith("```"):
                    json_config_str = json_config_str.rsplit('\n', 1)[0]

            if json_config_str:
                try:
                    config = json.loads(json_config_str)
                    precode_crew = config.get("pre_code_crew", [])
                    postcode_crew = config.get("post_code_crew", [])
                    
                    # Mark as dynamic for the runner
                    for agent in precode_crew: agent['is_dynamic'] = True
                    for agent in postcode_crew: agent['is_dynamic'] = True
                    
                    msg = f"**Dynamic Teams Assembled:**\n\n*Pre-code Phase:*\n" + "\n".join([f"- {a['name']} ({a['model']})" for a in precode_crew])
                    msg += "\n\n*Post-code Phase:*\n" + "\n".join([f"- {a['name']} ({a['model']})" for a in postcode_crew])
                    
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": msg})) + "\n")
                except json.JSONDecodeError as je:
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": f"Failed to parse crew configuration: {je}. Using static fallback."})) + "\n")
            else:
                 main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": "Model returned empty configuration. Using static fallback."})) + "\n")

        except Exception as e:
            trace_exception(e)
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": f"Dynamic generation error: {e}. Falling back."})) + "\n")

    # --- FALLBACK TO STATIC IF DYNAMIC FAILED OR DISABLED ---
    if not precode_crew and not postcode_crew:
        precode_crew = list(user.herd_precode_participants) if user.herd_precode_participants else []
        postcode_crew = list(user.herd_postcode_participants) if user.herd_postcode_participants else []
        
        # Legacy fallback
        if not precode_crew and not postcode_crew:
            legacy_crew = list(user.herd_participants) if user.herd_participants else []
            precode_crew = legacy_crew
            postcode_crew = legacy_crew

    if not precode_crew and not postcode_crew:
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": "Herd mode active but no participants found. Proceeding with standard generation."})) + "\n")
        return ""

    rounds = user.herd_rounds if user.herd_rounds is not None else 2
    
    # [FIX] Load previous discussion history to provide context to agents
    history_text = ""
    # Ensure messages are loaded
    if discussion_obj.messages is None:
        if hasattr(discussion_obj, 'load_messages') and callable(getattr(discussion_obj, 'load_messages', None)):
            discussion_obj.load_messages()
        else:
            discussion_obj.messages = []

    
    # Simple approach: Take last 10 messages for context
    recent_messages = (discussion_obj.messages or [])[-10:] 
    
    for msg in recent_messages:
        # Skip the currently generating AI message (if it exists as a placeholder)
        if msg.sender_type == 'assistant' and not msg.content:
            continue
        
        sender = msg.sender
        text = msg.content
        history_text += f"{sender}: {text}\n"

    full_context_history = f"Discussion History:\n{history_text}\n\n[Current Task]: {prompt}\n\n"
    
    # Helper to run an agent
    def run_agent(agent_def, context, phase_name, round_num):
        model_full = agent_def.get('model')
        
        # Dynamic agents have explicit system prompts
        is_dynamic = agent_def.get('is_dynamic', False)
        
        persona_name = agent_def.get('name') if is_dynamic else agent_def.get('personality')
        display_name = persona_name or model_full or "Agent"
        
        # Resolve Binding/Model
        binding_alias = None
        model_name = None
        if model_full and '/' in model_full:
            binding_alias, model_name = model_full.split('/', 1)
        elif not model_full:
             # Fallback default
             default_binding = db_session.query(DBLLMBinding).filter(DBLLMBinding.is_active == True).first()
             if default_binding:
                 binding_alias = default_binding.alias
                 model_name = default_binding.default_model_name

        # Resolve System Prompt
        sys_prompt = ""
        
        if is_dynamic:
            sys_prompt = agent_def.get('system_prompt', "You are a helpful assistant.")
        else:
            # Static logic: load the persona's prompt from its handbag SOUL.md.
            sys_prompt = f"You are participating in a {phase_name} session."
            if persona_name:
                try:
                    from backend.personalities import (
                        resolve_handbag_path, slugify_handbag_name,
                        read_handbag_detail)
                    slug = slugify_handbag_name(str(persona_name))
                    path = (
                        resolve_handbag_path("personal", slug, user, db=db_session)
                        or resolve_handbag_path("global", slug, user, db=db_session)
                    )
                    if path is not None:
                        soul_text = read_handbag_detail(path).get("prompt_text")
                        if soul_text:
                            sys_prompt = soul_text
                except Exception as pers_lookup_err:
                    print(f"Herd persona lookup failed for {persona_name}: {pers_lookup_err}")
            
            if phase_name == "Pre-code Brainstorming":
                sys_prompt += "\n\nTask: Brainstorm ideas, architecture, and high-level solutions for the user's request. Do not write full code yet. Critique previous ideas if any."
            elif phase_name == "Post-code Critique":
                sys_prompt += "\n\nTask: Review the proposed solution/code. Look for bugs, security issues, logic errors, or missing requirements. Be critical but constructive."

        # Emit step start using the standard ID-based schema required by the UI for tracking progress
        step_id = str(uuid.uuid4())
        step_start_payload = {
            "type": "step_start", 
            "content": f"**{display_name}** ({phase_name} Round {round_num})",
            "id": step_id
        }
        if all_events is not None:
            all_events.append(step_start_payload)
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(step_start_payload)) + "\n")

        try:
            temp_client = build_lollms_client_from_params(
                username=str(user.username),
                binding_alias=binding_alias,
                model_name=model_name,
                load_llm=True,
                load_tti=False,
                load_tts=False,
                load_stt=False,
                load_mcp=False
            )
            
            response = temp_client.generate_text(
                context, 
                system_prompt=sys_prompt,
                max_new_tokens=1024,
                temperature=0.7
            )
            
            # Emit step end with result content, matching the ID to close the UI step correctly
            step_end_payload = {"type": "step_end", "content": f"Response from {display_name} received.", "id": step_id}
            if all_events is not None:
                all_events.append(step_end_payload)
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(step_end_payload)) + "\n")
            return f"\n\n[{phase_name} - {display_name}]:\n{response}"
        except Exception as e:
            err = f"Agent {display_name} failed: {e}"
            print(err)
            main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": err, "status": "error"})) + "\n")
            return f"\n\n[{phase_name} - {display_name}]: [FAILED]"

    # --- PHASE 1: Pre-code Brainstorming ---
    if precode_crew:
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": "Phase 1: Pre-code Brainstorming"})) + "\n")
        
        for r in range(rounds):
            all_ready = True
            for agent in precode_crew:
                out = run_agent(agent, full_context_history, "Pre-code Brainstorming", r+1)
                full_context_history += out
                
                if "<ready/>" not in out.lower():
                    all_ready = False
            
            if all_ready and r > 0:
                main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": "All agents ready. Proceeding."})) + "\n")
                break
        
    # --- PHASE 2: Answer Crafting (Leader Draft) ---
    draft_start = {"type": "step_start", "content": "Phase 2: Leader drafting solution..."}
    if all_events is not None: all_events.append(draft_start)
    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(draft_start)) + "\n")
    
    leader_client = get_user_lollms_client(user.username)
    leader_prompt = f"{full_context_history}\n\n[INSTRUCTION]: Act as the Team Leader. Based on the brainstorming above, create a complete draft solution/implementation."
    
    try:
        draft_response = leader_client.generate_text(leader_prompt, max_new_tokens=2048)
        full_context_history += f"\n\n[Leader Draft]:\n{draft_response}"
        draft_end = {"type": "step_end", "content": draft_response}
        if all_events is not None: all_events.append(draft_end)
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(draft_end)) + "\n")
    except Exception as e:
        full_context_history += f"\n\n[Leader Draft]: [FAILED] {e}"
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "step_end", "content": f"Draft generation failed: {e}", "status": "error"})) + "\n")

    # --- PHASE 3: Post-code Brainstorming ---
    if postcode_crew:
        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": "Phase 3: Post-code Critique"})) + "\n")
        
        for r in range(rounds):
            all_ready = True
            for agent in postcode_crew:
                out = run_agent(agent, full_context_history, "Post-code Critique", r+1)
                full_context_history += out
                
                if "<ready/>" not in out.lower():
                    all_ready = False
            
            if all_ready and r > 0:
                main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": "All agents satisfied."})) + "\n")
                break

    # --- PHASE 4: Final Answer (Handled by caller) ---
    return full_context_history


def build_llm_generation_router(router: APIRouter):
    @router.post("/{discussion_id}/chat")
    async def chat_in_existing_discussion(
        discussion_id: str,
        fastapi_request: Request,
        prompt: str = Form(""),
        image_server_paths_json: str = Form("[]"),
        parent_message_id: Optional[str] = Form(None), 
        is_resend: bool = Form(False),
        enable_books: Optional[bool] = Form(None),
        temperature: Optional[float] = Form(None),
        max_nb_rounds: Optional[int] = Form(None),
        reasoning_effort: Optional[str] = Form(None),
        thinking: Optional[str] = Form(None),
        active_tools_json: Optional[str] = Form(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ) -> StreamingResponse:
        """
        Main chat endpoint. Handles text generation, RAG, Web Search, Herd Mode, 
        and internal tool execution (Image Gen/Edit, Memory).
        """
        # 1. Retrieve discussion and owner details
        discussion_obj, owner_username, permission, owner_db_user = await get_discussion_and_owner_for_request(
            discussion_id, current_user, db, 'interact'
        )

        # 1b. Enforce per-user token quota for the discussion owner BEFORE any
        #     generation work begins. Admins and exempt users are never blocked
        #     (resolve_effective_quota forces enforced=False for them). When the
        #     quota is exhausted we stream a business-level error event carrying
        #     the precise reset time so the UI can inform the user.
        try:
            from backend.token_quota import get_quota_status
            # Enforce the ACTING user's quota. Charging the discussion owner
            # would let a guest on a shared chat exhaust the owner's budget
            # while leaving the guest's own usage (recorded above against
            # current_user) unchecked.
            quota_status = get_quota_status(db, current_user)
            if quota_status.enforced and quota_status.exhausted:
                quota_message = quota_status.message

                async def quota_exceeded_stream():
                    yield json.dumps({"type": "error", "content": quota_message}) + "\n"

                return StreamingResponse(
                    quota_exceeded_stream(),
                    media_type="application/x-ndjson",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )
        except Exception as quota_err:
            # NEVER block generation because quota resolution failed: telemetry
            # must stay best-effort and must not turn into an outage.
            print(f"Warning: token quota check failed, allowing generation: {quota_err}")

        # 2. Setup LLM Client with active Universal Model Profile
        user_model_full = current_user.lollms_model_name
        binding_alias = None
        target_model = None
        if user_model_full and '/' in user_model_full:
            binding_alias, target_model = user_model_full.split('/', 1)
        elif user_model_full:
            target_model = user_model_full

        # Resolve reasoning effort and thinking activation upfront
        resolved_effort = None
        explicit_thinking = None
        if thinking is not None and str(thinking).strip():
            c_th = str(thinking).strip().lower()
            if c_th in ['true', '1', 'yes', 'on', 'enabled']:
                explicit_thinking = True
            elif c_th in ['false', '0', 'no', 'off', 'disabled']:
                explicit_thinking = False

        if reasoning_effort is not None and str(reasoning_effort).strip():
            clean_effort = str(reasoning_effort).strip().lower()
            if clean_effort in ['low', 'medium', 'high', 'max']:
                resolved_effort = clean_effort
                explicit_thinking = True
            elif clean_effort in ['none', 'off', 'disabled', 'false']:
                resolved_effort = None
                explicit_thinking = False
            else:
                resolved_effort = clean_effort
                explicit_thinking = True

        # --- APPS STUDIO: COMPANION EFFORT ---
        # Placed BEFORE the "strictly enforce" block below, which unconditionally
        # resolves `explicit_thinking` to True or False. Any `is None` test after
        # that block would never fire, so companion effort would silently do
        # nothing. The brief/skills half of the config is applied later, in the
        # preamble; the effort level must be settled here because the LLM client
        # and `runtime_llm_params` are built from these values.
        _companion_effort_settled = False
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            try:
                from backend.routers.apps_studio_templates import read_companion

                _companion_effort = read_companion(discussion_obj).get("effort")
                if _companion_effort in ("low", "medium", "high", "max"):
                    # The companion's own level is authoritative for app turns:
                    # override whatever the frontend sent (which is derived from
                    # the user's GLOBAL reasoning settings, not the toggle).
                    explicit_thinking = True
                    resolved_effort = _companion_effort
                    _companion_effort_settled = True
                elif _companion_effort in ("none", None):
                    # The companion Reasoning Effort switch is OFF (or Default):
                    # an app build must NEVER inherit the user's global
                    # reasoning_activation. The frontend ALWAYS sends `thinking`
                    # + `reasoning_effort` (from localStorage / user flags), so
                    # `explicit_thinking` is already True/False here — a bare
                    # `if explicit_thinking is None` guard never fired, letting
                    # the companion think even though its toggle was OFF. Force
                    # OFF unconditionally.
                    explicit_thinking = False
                    resolved_effort = None
                    _companion_effort_settled = True
            except Exception as _effort_err:
                trace_exception(_effort_err)

        # Strictly enforce thinking deactivation
        if explicit_thinking is False:
            resolved_effort = None
        elif explicit_thinking is True:
            resolved_effort = resolved_effort or (owner_db_user.reasoning_effort if owner_db_user.reasoning_activation else None) or "low"
        elif explicit_thinking is None:
            if owner_db_user.reasoning_activation:
                explicit_thinking = True
                resolved_effort = owner_db_user.reasoning_effort or "low"
            else:
                try:
                    from backend.session import get_universal_model_profile
                    db_prof = next(get_db())
                    try:
                        _, _, prof_info = get_universal_model_profile(db_prof, current_user.lollms_model_name, modality="llm")
                        if prof_info and prof_info.get("reasoning_activation"):
                            explicit_thinking = True
                            resolved_effort = prof_info.get("reasoning_effort") or "low"
                        else:
                            explicit_thinking = False
                            resolved_effort = None
                    finally:
                        db_prof.close()
                except Exception:
                    explicit_thinking = False
                    resolved_effort = None


        is_think_on = bool(explicit_thinking and resolved_effort and str(resolved_effort).lower() not in ("none", "off", "disabled", "false"))

        runtime_llm_params = {
            "reasoning_activation": is_think_on,
            "reasoning_effort": resolved_effort if is_think_on else None,
            "thinking_effort": resolved_effort if is_think_on else None,
            "think": is_think_on
        }

        # Resolve active MCP tools for this discussion
        active_tools_list = []
        if active_tools_json:
            try:
                parsed_tools = json.loads(active_tools_json)
                if isinstance(parsed_tools, list) and len(parsed_tools) > 0:
                    active_tools_list = parsed_tools
            except Exception:
                pass
        if not active_tools_list:
            active_tools_list = (discussion_obj.metadata or {}).get('active_tools', [])

        if active_tools_list:
            discussion_obj.set_metadata_item('active_tools', active_tools_list)
            if hasattr(discussion_obj, 'discussion') and discussion_obj.discussion:
                meta = dict(getattr(discussion_obj.discussion, 'discussion_metadata', {}) or {})
                meta['active_tools'] = list(active_tools_list)
                discussion_obj.discussion.discussion_metadata = meta
            discussion_obj.commit()
            mcp_servers_infos = load_mcps(owner_username, active_mcp_names=active_tools_list)
        else:
            mcp_servers_infos = {}

        lc = await async_get_user_lollms_client(
            username=owner_username,
            binding_alias_override=binding_alias,
            model_name_override=target_model,
            llm_params=runtime_llm_params,
            load_mcp=bool(mcp_servers_infos),
            servers_infos=mcp_servers_infos
        )
        reset_client_state(lc)
        discussion_obj.lollms_client = lc

        # Unconditionally force reasoning state on client and its binding instance
        for target in [lc, getattr(lc, 'llm', None)]:
            if target is not None:
                if hasattr(target, "reasoning_activation"):
                    setattr(target, "reasoning_activation", is_think_on)
                if hasattr(target, "reasoning_effort"):
                    setattr(target, "reasoning_effort", resolved_effort if is_think_on else None)
                if hasattr(target, "thinking_effort"):
                    setattr(target, "thinking_effort", resolved_effort if is_think_on else None)
                if hasattr(target, "think"):
                    setattr(target, "think", is_think_on)
                if hasattr(target, "thinking"):
                    setattr(target, "thinking", is_think_on)

        # Ensure max_context_size is updated with the active model profile
        try:
            ctx = lc.get_ctx_size(target_model) or lc.get_ctx_size()
            if ctx and int(ctx) > 1:
                discussion_obj.max_context_size = int(ctx)
            else:
                cfg_ctx = getattr(lc, 'llm_binding_config', {}).get('ctx_size')
                if cfg_ctx and int(cfg_ctx) > 1:
                    discussion_obj.max_context_size = int(cfg_ctx)
        except Exception:
            pass

        if not lc:
            async def error_stream():
                yield json.dumps({"type": "error", "content": "Failed to get a valid LLM Client. Check your binding settings."}) + "\n"
            return StreamingResponse(error_stream(), media_type="application/x-ndjson")

        # 3. Setup Multi-Source RAG Knowledge Bases Architecture
        from backend.db.models.datastore import DataStore as DBDataStore
        from backend.settings import settings

        agentic_tools = {}
        rag_datastore_ids = (discussion_obj.metadata or {}).get('rag_datastore_ids', [])

        # Apps Studio projects get a runtime console reader. The assistant writes
        # the app, so when the preview misbehaves it can now read the actual
        # browser errors instead of inferring them from the source.
        # The `console` capability toggle decides whether the companion may read
        # the running console at all — turning it off removes the tools instead
        # of merely hiding them from the prompt.
        _app_companion_caps = {}
        _is_voice_project = (discussion_obj.metadata or {}).get('voice_project_kind') in ('visualizer', 'meeting')
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            try:
                from backend.routers.apps_studio_templates import read_companion as _read_companion_caps
                _app_companion_caps = (_read_companion_caps(discussion_obj).get("capabilities") or {})
            except Exception:
                _app_companion_caps = {}

            # Companion capability toggles override the user's global chat flags
            # for THIS app turn only: the settings panel controls the app build
            # the same way the composer controls a normal discussion. Applied on
            # the in-memory user object (never committed) so a companion setting
            # can never leak into the user's other chats.
            # Derive the override set from the single-source capability registry
            # (backend/capability_registry.py) so the companion overrides exactly
            # the flags the chat composer and admin surfaces expose.
            from backend.capability_registry import CAPABILITY_FLAGS as _CAP_FLAGS
            _COMPANION_FLAG_OVERRIDES = {flag["key"] for flag in _CAP_FLAGS}
            for _flag_key in _COMPANION_FLAG_OVERRIDES:
                if _flag_key in _app_companion_caps:
                    try:
                        setattr(owner_db_user, _flag_key, bool(_app_companion_caps[_flag_key]))
                    except Exception:
                        pass

        # Voice Studio companions are spoken-first: their audio capabilities stay
        # ON for every voice-project turn, regardless of the user's global flags
        # (the voice workspace cannot work without speech synthesis/transcription).
        if _is_voice_project:
            try:
                from backend.routers.voices_studio import VOICE_COMPANION_AUDIO_CAPABILITIES

                for _flag_key in VOICE_COMPANION_AUDIO_CAPABILITIES:
                    try:
                        setattr(owner_db_user, _flag_key, True)
                    except Exception:
                        pass
            except Exception:
                pass

        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            from backend.routers.apps_studio_console import describe_for_agent

            def tool_read_app_console(level: str = "error", limit: int = 40, clear: bool = False):
                """Read the running app preview's captured console output."""
                try:
                    return describe_for_agent(
                        discussion_id,
                        current_user.username,
                        level=level or "error",
                        limit=limit or 40,
                        clear=bool(clear),
                    )
                except Exception as ex:
                    return {"success": False, "error": f"Could not read the app console: {ex}"}

            agentic_tools["read_app_console"] = {
                "name": "read_app_console",
                "description": (
                    "Read the browser console of the RUNNING app preview: JavaScript errors, "
                    "uncaught exceptions, unhandled promise rejections, failed network requests, "
                    "and console.error/console.warn output captured from the iframe. "
                    "Call this FIRST whenever the user says the app is broken, blank, stuck or "
                    "misbehaving, instead of guessing the cause from the source code."
                ),
                "parameters": [
                    {"name": "level", "type": "str", "optional": True, "description": "Minimum severity to return: 'error' (default) or 'warn'."},
                    {"name": "limit", "type": "int", "optional": True, "description": "Maximum number of entries to return (default 40)."},
                    {"name": "clear", "type": "bool", "optional": True, "description": "Clear the buffer after reading, so the next verification starts clean."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "entries", "type": "list"},
                ],
                "callable": tool_read_app_console,
            }

            # Start the app + wait + read its console. `read_app_console` only sees
            # what the browser already ran; this tool (re)loads the preview, gives
            # the app time to boot and report, then returns what the browser saw.
            # It is the loop that closes "I wrote it but cannot see it run".
            import asyncio as _asyncio

            def _load_app_discussion():
                """Resolve the app project whatever account actually owns it."""
                app_discussion = get_user_discussion(
                    owner_username, discussion_id, create_if_missing=False
                )
                if app_discussion is None and owner_username != current_user.username:
                    app_discussion = get_user_discussion(
                        current_user.username, discussion_id, create_if_missing=False
                    )
                if not app_discussion:
                    raise RuntimeError("This app project is no longer available.")
                return app_discussion

            def _app_serve_info():
                """Resolve owner/slug/url for the current app project."""
                from backend.routers.apps_studio import (
                    _owner_of,
                    _read_settings,
                    app_serve_url,
                )

                app_discussion = _load_app_discussion()
                owner = _owner_of(app_discussion)
                settings = _read_settings(app_discussion)
                slug = settings.get("slug", "")
                return owner, slug, app_serve_url(owner, slug), settings

            def _run_async_blocking(coro_factory):
                """
                Run an async coroutine factory to completion from SYNC code.

                The agentic tool executor calls tool callables synchronously, so a
                tool MUST return a real dict, never a coroutine. Any tool that
                needs an awaited dependency runs it in a dedicated thread with its
                own event loop (works even when a loop is already running).
                """
                import concurrent.futures as _cf

                def _runner():
                    return _asyncio.run(coro_factory())

                with _cf.ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(_runner).result()

            def tool_start_app_and_check(
                wait_seconds: float = 2.0,
                level: str = "error",
                limit: int = 40,
                reload_preview: bool = True,
            ):
                """
                (Re)load the running app preview, wait, then read its console.

                Clears the caller's console buffer first, asks the browser to reload
                the preview iframe over the user's WebSocket, waits `wait_seconds`
                for the app to boot and report, then returns the captured console.
                Use this after writing code OR whenever a fix needs to be verified.
                """
                try:
                    from backend.routers.apps_studio_console import (
                        clear_console_entries,
                        describe_for_agent,
                    )
                    from backend.ws_manager import manager

                    owner, slug, url, settings = _app_serve_info()

                    # Start from a clean buffer so stale errors never masquerade as
                    # regressions from the current edit.
                    try:
                        clear_console_entries(discussion_id, current_user.username)
                    except Exception:
                        pass

                    reloaded = False
                    if reload_preview:
                        try:
                            manager.send_personal_message_sync(
                                {
                                    "type": "apps_preview_reload",
                                    "data": {
                                        "discussion_id": discussion_id,
                                        "owner": owner,
                                        "slug": slug,
                                        "entry": settings.get("entry", "index.html"),
                                    },
                                },
                                current_user.id,
                            )
                            reloaded = True
                        except Exception:
                            reloaded = False

                    # Clamp the wait so a runaway argument cannot block the turn.
                    try:
                        delay = float(wait_seconds)
                    except (TypeError, ValueError):
                        delay = 2.0
                    delay = max(0.0, min(delay, 15.0))
                    if reloaded and delay:
                        import time as _time
                        _time.sleep(delay)

                    report = describe_for_agent(
                        discussion_id,
                        current_user.username,
                        level=level or "error",
                        limit=limit or 40,
                        clear=False,
                    )
                    report["app_url"] = url
                    report["reloaded"] = reloaded
                    report["waited_seconds"] = delay
                    if not reloaded:
                        report["note"] = (
                            "The preview reload signal could not be delivered (the Apps "
                            "Studio tab may not be open). Open the app preview and retry, "
                            "or read the console with read_app_console after reloading."
                        )
                    return report
                except Exception as ex:
                    return {
                        "success": False,
                        "error": f"Could not start and check the app: {ex}",
                    }

            def tool_wait_app_console(
                wait_seconds: float = 2.0,
                level: str = "error",
                limit: int = 40,
            ):
                """Wait `wait_seconds`, then read the app's captured console."""
                try:
                    report = tool_start_app_and_check(
                        wait_seconds=wait_seconds,
                        level=level,
                        limit=limit,
                        reload_preview=False,
                    )
                    return report
                except Exception as ex:
                    return {"success": False, "error": f"Could not read the app console: {ex}"}

            agentic_tools["start_app_and_check"] = {
                "name": "start_app_and_check",
                "description": (
                    "Reload the running app preview, wait a moment, and read its browser "
                    "console. This is the fastest way to VERIFY a change: it clears the "
                    "stale console buffer, asks the preview to reload, waits for the app "
                    "to boot and report, then returns errors, exceptions and failed "
                    "requests. Use it after editing code and after applying a fix."
                ),
                "parameters": [
                    {"name": "wait_seconds", "type": "float", "optional": True, "description": "Seconds to wait for the app to boot before reading (default 2, max 15)."},
                    {"name": "level", "type": "str", "optional": True, "description": "Minimum severity to return: 'error' (default) or 'warn'."},
                    {"name": "limit", "type": "int", "optional": True, "description": "Maximum number of entries to return (default 40)."},
                    {"name": "reload_preview", "type": "bool", "optional": True, "description": "Reload the preview iframe before waiting (default true). Set false to just wait and read."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "entries", "type": "list"},
                    {"name": "app_url", "type": "str"},
                ],
                "callable": tool_start_app_and_check,
            }

            agentic_tools["wait_app_console"] = {
                "name": "wait_app_console",
                "description": (
                    "Wait a few seconds for the app to settle, then read the console "
                    "WITHOUT reloading. Use it when the app is already running and you "
                    "only need to give it time to reach a later failure (async load, "
                    "animation, a delayed network request)."
                ),
                "parameters": [
                    {"name": "wait_seconds", "type": "float", "optional": True, "description": "Seconds to wait before reading (default 2, max 15)."},
                    {"name": "level", "type": "str", "optional": True, "description": "Minimum severity to return: 'error' (default) or 'warn'."},
                    {"name": "limit", "type": "int", "optional": True, "description": "Maximum number of entries to return (default 40)."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "entries", "type": "list"},
                ],
                "callable": tool_wait_app_console,
            }

            def tool_capture_app_screenshot(
                wait_seconds: float = 0.0,
                reload_preview: bool = False,
            ):
                """
                Capture a screenshot of the running app preview and return it.

                Asks the viewer's browser (over the user WebSocket) to rasterize the
                preview iframe, waits for the PNG, stores it for the viewer and
                returns base64 ``images`` so a vision-capable model SEES the UI.
                """
                try:
                    import base64 as _b64
                    from backend.routers.apps_studio_console import (
                        clear_console_entries,
                        describe_for_agent,
                    )
                    from backend.routers.apps_studio_screenshot import (
                        describe_screenshot_for_agent,
                        request_viewer_screenshot,
                    )
                    from backend.ws_manager import manager

                    owner, slug, url, settings = _app_serve_info()

                    if reload_preview:
                        try:
                            manager.send_personal_message_sync(
                                {
                                    "type": "apps_preview_reload",
                                    "data": {
                                        "discussion_id": discussion_id,
                                        "owner": owner,
                                        "slug": slug,
                                        "entry": settings.get("entry", "index.html"),
                                    },
                                },
                                current_user.id,
                            )
                        except Exception:
                            pass

                    try:
                        delay = float(wait_seconds or 0.0)
                    except (TypeError, ValueError):
                        delay = 0.0
                    delay = max(0.0, min(delay, 15.0))
                    # When we just asked the preview to reload, always give the
                    # browser a moment to re-fetch and paint the document — a zero
                    # delay raced the reload and produced a blank capture (FAILED).
                    if reload_preview and delay < 0.8:
                        delay = 0.8
                    if delay:
                        import time as _time
                        _time.sleep(delay)

                    # request_viewer_screenshot blocks on a threading.Event until the
                    # browser POSTs the PNG (or the timeout elapses), so it is safe to
                    # call directly from this synchronous tool.
                    outcome = request_viewer_screenshot(
                        user_id=current_user.id,
                        discussion_id=discussion_id,
                        owner=owner,
                        slug=slug,
                    )
                    if not outcome.get("captured"):
                        return {
                            "success": False,
                            "captured": False,
                            "app_url": url,
                            "report": outcome.get("error") or "The screenshot could not be captured.",
                            "hint": (
                                "Keep the Apps Studio tab open in 'Preview' or "
                                "'Companion + UI' mode so the preview iframe exists, "
                                "then call capture_app_screenshot again."
                            ),
                        }

                    # Persist the PNG beside the user's temp uploads so the
                    # image-filename injection path also works for non-VLM flows.
                    screenshot_path = ""
                    try:
                        from backend.routers.apps_studio_screenshot import read_screenshot
                        entry = read_screenshot(discussion_id, current_user.username)
                        if entry and entry.get("png"):
                            from backend.db.helpers import get_user_temp_uploads_path
                            folder = get_user_temp_uploads_path(current_user.username)
                            folder.mkdir(parents=True, exist_ok=True)
                            out = folder / f"app_screenshot_{slug or 'app'}.png"
                            out.write_bytes(entry["png"])
                            screenshot_path = str(out)
                    except Exception:
                        screenshot_path = ""

                    result = describe_screenshot_for_agent(
                        discussion_id,
                        current_user.username,
                        screenshot_path=screenshot_path or None,
                    )
                    result["app_url"] = url
                    if not (getattr(getattr(lc, "llm", None), "supports_vision", True)):
                        # A text-only model cannot see the attached PNG. Say so
                        # explicitly instead of handing back a base64 blob it
                        # will never decode, so it falls back to the console.
                        result["vision_note"] = (
                            "This model has no vision input: you cannot SEE this "
                            "image. Diagnose with read_app_console (errors), "
                            "list_app_assets (missing art) and by re-reading the "
                            "source code instead of guessing from the picture."
                        )

                    # Also include the console summary in the same answer: visual
                    # state plus runtime errors is what actually debugs a UI.
                    try:
                        console = describe_for_agent(
                            discussion_id,
                            current_user.username,
                            level="error",
                            limit=20,
                            clear=False,
                        )
                        result["console_errors"] = console.get("errors", 0)
                        result["console_report"] = console.get("report", "")
                    except Exception:
                        pass
                    return result
                except Exception as ex:
                    return {
                        "success": False,
                        "captured": False,
                        "error": f"Could not capture the app screenshot: {ex}",
                    }

            agentic_tools["capture_app_screenshot"] = {
                "name": "capture_app_screenshot",
                "description": (
                    "Capture a screenshot of the RUNNING app preview and return it as "
                    "an image the model can SEE (vision models receive it directly). "
                    "Use it to diagnose layout, styling, blank-screen, overlap or "
                    "wrong-render problems that the console cannot show. Pairs with "
                    "read_app_console: the screenshot shows WHAT is wrong, the console "
                    "shows WHY. The Apps Studio tab must be open on the live preview."
                ),
                "parameters": [
                    {"name": "wait_seconds", "type": "float", "optional": True, "description": "Extra seconds to wait before capturing (default 0, max 15)."},
                    {"name": "reload_preview", "type": "bool", "optional": True, "description": "Reload the preview before capturing so the latest code is shown (default false)."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "captured", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "images", "type": "list"},
                    {"name": "width", "type": "int"},
                    {"name": "height", "type": "int"},
                    {"name": "console_errors", "type": "int"},
                ],
                "callable": tool_capture_app_screenshot,
            }

            def tool_export_visualizer_video(title: str = "", timeout_seconds: float = 0):
                """
                Record the running visualizer (canvas + audio) to a video file.

                Asks the viewer's browser (over the user WebSocket) to capture the
                live stage iframe and upload the WebM; the video is stored as a
                project workspace artefact. The Voice Studio tab must be open on
                the visualizer.
                """
                try:
                    from backend.routers.voices_studio_video import (
                        request_viewer_video_export,
                    )

                    meta = getattr(discussion_obj, "metadata", None) or {}
                    if not meta.get("voice_project_kind"):
                        return {
                            "success": False,
                            "error": "This tool only works inside a Voice Studio project.",
                        }

                    try:
                        wait_s = float(timeout_seconds or 0)
                    except (TypeError, ValueError):
                        wait_s = 0.0
                    kwargs = {
                        "user_id": current_user.id,
                        "discussion_id": discussion_id,
                        "title": title or "",
                    }
                    if wait_s > 0:
                        kwargs["timeout"] = wait_s
                    outcome = request_viewer_video_export(**kwargs)

                    if outcome.get("timed_out"):
                        return {
                            "success": False,
                            "timed_out": True,
                            "error": (
                                "The browser did not finish recording in time. Keep the "
                                "Voice Studio tab open on the visualizer and try again."
                            ),
                        }
                    if outcome.get("error"):
                        return {"success": False, "error": outcome["error"]}

                    artefact = outcome.get("artefact")
                    return {
                        "success": bool(artefact),
                        "artefact": artefact or "",
                        "bytes": int(outcome.get("bytes") or 0),
                        "hint": (
                            f"The recorded video is saved in the workspace as "
                            f"'{artefact}'. It is downloadable from the Files rail."
                        ),
                    }
                except Exception as ex:
                    return {"success": False, "error": f"Could not export the video: {ex}"}

            agentic_tools["export_visualizer_video"] = {
                "name": "export_visualizer_video",
                "description": (
                    "Record the running visualizer (its canvas animation + synced "
                    "audio) into a video file (WebM) and save it in the project "
                    "workspace. Use it when the user asks to export, render or "
                    "download the visualizer as a video. The browser does the "
                    "recording, so keep the Voice Studio tab open on the visualizer."
                ),
                "parameters": [
                    {"name": "title", "type": "str", "optional": True, "description": "Optional base name for the exported video file."},
                    {"name": "timeout_seconds", "type": "float", "optional": True, "description": "Optional max seconds to wait for the recording (default: until it finishes)."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "artefact", "type": "str"},
                    {"name": "bytes", "type": "int"},
                ],
                "callable": tool_export_visualizer_video,
            }

            # Asset tools: a game (or any media app) is built against binary
            # files the model cannot read, so it must be able to produce a
            # texture and then VERIFY what actually landed instead of assuming.
            from backend.routers.apps_studio_3d_assets import (
                describe_for_agent as _describe_assets,
                generate_texture_for_app as _generate_texture,
                TEXTURE_KINDS as _TEXTURE_KINDS,
                TEXTURE_SIZES as _TEXTURE_SIZES,
            )

            def _app_asset_context():
                """Resolve the project root + settings for the asset helpers."""
                from backend.routers.apps_studio import (
                    _materialize_files,
                    _owner_of,
                    _read_settings,
                )

                app_discussion = _load_app_discussion()
                owner = _owner_of(app_discussion)
                # The app's own project id — NEVER the chat id: a tool that writes
                # binaries must target the project folder that the serve path and
                # the prune pass use (they key on `app_discussion.id`).
                root = _materialize_files(owner, app_discussion, str(app_discussion.id))
                return app_discussion, owner, root, _read_settings(app_discussion)

            def tool_list_app_assets(path: str = ""):
                """List the app's binary assets (textures, models, audio) with shape."""
                try:
                    app_discussion, _owner, root, settings = _app_asset_context()
                    return _describe_assets(
                        app_discussion, root, settings, only_path=path or None
                    )
                except Exception as ex:
                    return {"success": False, "error": f"Could not inspect the assets: {ex}"}

            def tool_inspect_asset(path: str):
                """Inspect ONE asset: dimensions, power-of-two, glTF meshes/animations."""
                if not str(path or "").strip():
                    return {"success": False, "error": "A path is required."}
                return tool_list_app_assets(path)

            def tool_generate_app_texture(
                prompt: str,
                path: str,
                kind: str = "tileable",
                width: int = 512,
                height: int = 512,
                overwrite: bool = True,
            ):
                """Generate a texture with the image binding and write it into the app."""
                try:
                    app_discussion, owner, _root, _settings = _app_asset_context()
                    return _run_async_blocking(
                        lambda: _generate_texture(
                            app_discussion,
                            owner,
                            str(app_discussion.id),
                            current_user,
                            prompt=prompt,
                            target_path=path,
                            kind=kind,
                            width=width,
                            height=height,
                            overwrite=bool(overwrite),
                        )
                    )
                except Exception as ex:
                    return {"success": False, "error": f"Texture generation failed: {ex}"}

            agentic_tools["list_app_assets"] = {
                "name": "list_app_assets",
                "description": (
                    "List every binary asset of this app (textures, glTF/GLB models, audio, "
                    "fonts) with the facts that matter for rendering: image dimensions, "
                    "power-of-two verdict, glTF mesh/material/texture/animation counts, and "
                    "whether each asset is actually referenced by the app's code. Call this "
                    "whenever you need to know what art exists, before loading a file, or "
                    "after generating/uploading something. Missing and unreferenced assets "
                    "are reported explicitly. Pass `path` to inspect a single asset."
                ),
                "parameters": [
                    {"name": "path", "type": "str", "optional": True, "description": "Optional relative asset path to inspect on its own."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "entries", "type": "list"},
                ],
                "callable": tool_list_app_assets,
            }

            agentic_tools["inspect_asset"] = {
                "name": "inspect_asset",
                "description": (
                    "Inspect ONE asset in depth. For images: width, height, aspect, "
                    "power-of-two and squareness (non-power-of-two textures break repeat "
                    "wrapping and lose mipmaps). For .glb/.gltf/.obj: node, mesh, primitive, "
                    "material, texture and animation counts, animation names, whether it is "
                    "skinned or has morph targets, and which images it references externally. "
                    "Use it to confirm a model has the animation you want to play before you "
                    "write code that plays it."
                ),
                "parameters": [
                    {"name": "path", "type": "str", "description": "Relative path of the asset to inspect, e.g. 'models/hero.glb'."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "report", "type": "str"},
                    {"name": "entries", "type": "list"},
                ],
                "callable": tool_inspect_asset,
            }

            agentic_tools["generate_app_texture"] = {
                "name": "generate_app_texture",
                "description": (
                    "Generate a texture with the platform's text-to-image binding and write "
                    "it directly into this app, then report its real dimensions. The prompt "
                    "is automatically wrapped in material constraints (seamless, flat "
                    "lighting, no text, no frame) according to `kind`. Referenced like any "
                    "other file: `<img src=\"textures/x.png\">` or "
                    "`new THREE.TextureLoader().load('textures/x.png')`. "
                    f"kinds: {', '.join(_TEXTURE_KINDS)}. "
                    f"sizes snap to {', '.join(str(s) for s in _TEXTURE_SIZES)}."
                ),
                "parameters": [
                    {"name": "prompt", "type": "str", "description": "What the texture depicts, e.g. 'weathered grey cobblestone'."},
                    {"name": "path", "type": "str", "description": "Destination path inside the app, ending in .png/.jpg/.webp, e.g. 'textures/cobble.png'."},
                    {"name": "kind", "type": "str", "optional": True, "description": f"One of {', '.join(_TEXTURE_KINDS)} (default 'tileable')."},
                    {"name": "width", "type": "int", "optional": True, "description": "Requested width; snapped to the nearest supported power of two (default 512)."},
                    {"name": "height", "type": "int", "optional": True, "description": "Requested height; snapped to the nearest supported power of two (default 512)."},
                    {"name": "overwrite", "type": "bool", "optional": True, "description": "Replace an existing file at that path (default true). Set false to keep existing art."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "path", "type": "str"},
                    {"name": "width", "type": "int"},
                    {"name": "height", "type": "int"},
                    {"name": "asset", "type": "dict"},
                ],
                "callable": tool_generate_app_texture,
            }

            # App icon: prefer a TTI-generated icon.png the model can inspect and
            # iterate on; SVG stays available when text-to-image is unavailable or
            # when a crisp vector mark is the better fit.
            from backend.routers.apps_studio_icon import (
                generate_app_icon_for_app as _generate_icon,
                set_app_icon_svg as _set_icon_svg,
            )

            def tool_generate_app_icon(prompt: str, overwrite: bool = True):
                """Generate icon.png with TTI and return the image for inspection."""
                try:
                    app_discussion, owner, _root, _settings = _app_asset_context()
                    return _run_async_blocking(
                        lambda: _generate_icon(
                            app_discussion,
                            owner,
                            str(app_discussion.id),
                            current_user,
                            prompt=prompt,
                            overwrite=bool(overwrite),
                        )
                    )
                except Exception as ex:
                    return {"success": False, "error": f"Icon generation failed: {ex}"}

            def tool_set_app_icon_svg(svg: str):
                """Write a hand-authored SVG as the app icon."""
                try:
                    app_discussion, owner, _root, _settings = _app_asset_context()
                    written = _set_icon_svg(app_discussion, owner, str(app_discussion.id), svg)
                    return {
                        "success": True,
                        "path": written["path"],
                        "bytes": written["bytes"],
                        "hint": "The SVG icon is saved as icon.svg and set as the app icon.",
                    }
                except Exception as ex:
                    return {"success": False, "error": f"Could not set the SVG icon: {ex}"}

            agentic_tools["generate_app_icon"] = {
                "name": "generate_app_icon",
                "description": (
                    "Generate the app's icon (`icon.png`) with the platform's text-to-image "
                    "binding and set it as the app icon. Returns the rendered image so a "
                    "vision model can look at it and regenerate a clearer mark if needed. "
                    "Use a single-subject, no-text description of the app's theme. When "
                    "text-to-image is unavailable, author an SVG and call `set_app_icon_svg` "
                    "instead — both formats are accepted, exported and published."
                ),
                "parameters": [
                    {"name": "prompt", "type": "str", "description": "What the icon should depict (single subject, no text)."},
                    {"name": "overwrite", "type": "bool", "optional": True, "description": "Replace an existing icon.png (default true)."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "path", "type": "str"},
                    {"name": "images", "type": "list"},
                ],
                "callable": tool_generate_app_icon,
            }

            agentic_tools["set_app_icon_svg"] = {
                "name": "set_app_icon_svg",
                "description": (
                    "Set the app's icon to a hand-authored SVG (`icon.svg`). Use this when "
                    "text-to-image is not available, or when a sharp vector mark is the "
                    "better fit. Pass complete SVG markup (an `<svg>...</svg>` element); "
                    "scripts are rejected. The icon is served, exported and published."
                ),
                "parameters": [
                    {"name": "svg", "type": "str", "description": "Complete SVG markup for the icon."},
                ],
                "output": [
                    {"name": "success", "type": "bool"},
                    {"name": "path", "type": "str"},
                ],
                "callable": tool_set_app_icon_svg,
            }

        # The `console` capability toggle must actually remove console access,
        # not merely hide it from the prompt: strip the console tools when off.
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app' and not _app_companion_caps.get("console"):
            for _console_tool in ("read_app_console", "start_app_and_check", "wait_app_console"):
                agentic_tools.pop(_console_tool, None)

        # The `images` capability unlocks text-to-image generation for the
        # companion (generic asset generation beyond the built-in texture/icon
        # helpers, which stay available so a game can always ship art).
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app' and _app_companion_caps.get("images"):
            if owner_db_user.image_generation_enabled:
                def _save_bytes_as_app_asset(relative: str, data: bytes) -> dict:
                    """Write raw image bytes into the app's served assets (one code path)."""
                    try:
                        from backend.routers.apps_studio import _read_settings
                        from backend.routers.apps_studio_3d_assets import _safe_texture_path, write_texture

                        app_discussion, owner, _root, _settings = _app_asset_context()
                        rel = _safe_texture_path(relative)
                        written = write_texture(
                            app_discussion, owner, str(app_discussion.id), rel, data, overwrite=True
                        )
                        return {"success": True, "path": written.get("path", rel), "bytes": len(data)}
                    except Exception as ex:
                        return {"success": False, "error": f"Could not save the image as an app asset: {ex}"}

                def tool_generate_image(prompt: str, path: str = ""):
                    """Generate an image and optionally save it straight into the app's assets."""
                    result = _generate_companion_image(prompt, current_user)
                    if path and result.get("success") and result.get("images"):
                        try:
                            import base64 as _b64

                            data = _b64.b64decode(result["images"][0])
                            saved = _save_bytes_as_app_asset(path, data)
                            if not saved.get("success"):
                                return {
                                    "success": False,
                                    "images": result.get("images", []),
                                    "report": result.get("report", "") + " " + saved.get("error", ""),
                                }
                            result["saved_asset"] = saved.get("path")
                            result["report"] = (
                                result.get("report", "")
                                + f" Saved into the app assets as `{saved.get('path')}` — reference it as "
                                + f"`{saved.get('path')}` in index.html."
                            )
                        except Exception as ex:
                            result["report"] = result.get("report", "") + f" (Could not save it: {ex})"
                    return result

                def _latest_chat_image_b64() -> str:
                    """Newest image attached in this discussion (user upload or generated)."""
                    candidates = []
                    try:
                        for img in (discussion_obj.get_discussion_images() or []):
                            data = img.get("data") if isinstance(img, dict) else None
                            if data:
                                candidates.append((str(data), bool(img.get("active", True))))
                    except Exception:
                        pass
                    try:
                        for msg in (discussion_obj.messages or [])[-6:][::-1]:
                            try:
                                for data in (msg.get_active_images() or []):
                                    if data:
                                        candidates.append((str(data), True))
                                        break
                            except Exception:
                                continue
                            if candidates:
                                break
                    except Exception:
                        pass
                    for data, _active in candidates:
                        if data:
                            return data
                    return ""

                def tool_save_image_to_app(image_b64: str = "", path: str = ""):
                    """Save a chat image (attached by the user or generated) into the app's assets."""
                    try:
                        import base64 as _b64

                        raw = str(image_b64 or "").strip() or _latest_chat_image_b64()
                        if raw.startswith("data:"):
                            raw = raw.split(",", 1)[-1]
                        if not raw:
                            return {"success": False, "error": "No image is attached to this conversation to save."}
                        if not str(path or "").strip():
                            return {"success": False, "error": "A destination path is required (e.g. images/photo.png)."}
                        return _save_bytes_as_app_asset(path, _b64.b64decode(raw))
                    except Exception as ex:
                        return {"success": False, "error": f"Could not decode the image: {ex}"}

                agentic_tools["generate_image"] = {
                    "name": "generate_image",
                    "description": (
                        "Generate an image with the platform's text-to-image binding. "
                        "Pass `path` (e.g. images/hero.png) to also save it straight into "
                        "the app's served assets so index.html can reference it; omit "
                        "`path` to just return it for inspiration. Use it for illustrations, "
                        "photos, icons, textures or any visual asset the app needs."
                    ),
                    "parameters": [
                        {"name": "prompt", "type": "str", "description": "Detailed description of the image to generate."},
                        {"name": "path", "type": "str", "description": "Optional app-relative .png/.jpg/.webp path to save the image into the app's assets."},
                    ],
                    "output": [
                        {"name": "success", "type": "bool"},
                        {"name": "images", "type": "list"},
                        {"name": "report", "type": "str"},
                    ],
                    "callable": tool_generate_image,
                }

                agentic_tools["save_image_to_app"] = {
                    "name": "save_image_to_app",
                    "description": (
                        "Save an image attached to this conversation by the user (or generated), "
                        "or any base64 image, into the app's served assets so index.html can "
                        "reference it by path. Call it with just `path` to save the newest image "
                        "attached in the chat."
                    ),
                    "parameters": [
                        {"name": "path", "type": "str", "description": "App-relative .png/.jpg/.webp destination, e.g. images/photo.png."},
                        {"name": "image_b64", "type": "str", "description": "Optional base64 image data; omit to use the newest image in the conversation."},
                    ],
                    "output": [
                        {"name": "success", "type": "bool"},
                        {"name": "path", "type": "str"},
                    ],
                    "callable": tool_save_image_to_app,
                }

                def _generate_companion_image(prompt: str, user):
                    """Generate one image via the viewer's TTI binding, return base64 for vision."""
                    try:
                        import base64 as _b64

                        from backend.routers.apps_studio_3d_assets import generate_texture_bytes

                        data, mime = _run_async_blocking(
                            lambda: generate_texture_bytes(user, prompt, "tileable", 512, 512)
                        )
                        if not data:
                            return {"success": False, "images": [], "report": "The image engine returned no data."}
                        b64 = _b64.b64encode(data).decode("utf-8")
                        return {
                            "success": True,
                            "images": [b64],
                            "report": (
                                f"Generated an image ({len(data)} bytes, {mime}) for the prompt: {prompt[:120]}. "
                                "Reference it in the app or keep it as an asset."
                            ),
                        }
                    except Exception as ex:
                        return {"success": False, "images": [], "report": f"Image generation failed: {ex}"}

        # Get personality from DB if active.
        # App-companion discussions (Apps Studio) must NEVER inherit the user's global
        # active personality: doing so injects persona-builder tools (e.g. create/remove skill)
        # into the app build chat, which derails the model away from writing app files.
        _is_app_discussion = (discussion_obj.metadata or {}).get('app_project_kind') == 'app'
        db_pers = (
            db.query(DBPersonality).filter(DBPersonality.id == owner_db_user.active_personality_id).first()
            if owner_db_user.active_personality_id and not _is_app_discussion
            else None
        )

        force_rag = settings.get("force_rag_settings_mode") == "force_always"
        effective_top_k = (
            int(settings.get("force_rag_top_k", 10)) if force_rag else
            (owner_db_user.rag_top_k if getattr(owner_db_user, 'rag_top_k', None) is not None else
             (getattr(current_user, 'rag_top_k', None) if getattr(current_user, 'rag_top_k', None) is not None else 5))
        )
        effective_min_sim = (
            float(settings.get("force_rag_min_sim_percent", 50.0)) if force_rag else
            (owner_db_user.rag_min_sim_percent if getattr(owner_db_user, 'rag_min_sim_percent', None) is not None else
             (getattr(current_user, 'rag_min_sim_percent', None) if getattr(current_user, 'rag_min_sim_percent', None) is not None else 50.0))
        )
        effective_mode = (
            settings.get("force_rag_retrieval_mode", "hybrid") if force_rag else
            (getattr(owner_db_user, 'rag_retrieval_mode', None) or getattr(current_user, 'rag_retrieval_mode', None) or settings.get("default_rag_retrieval_mode", "hybrid"))
        )
        dense_weight = float(settings.get("force_rag_dense_weight", 0.5)) if force_rag else float(getattr(owner_db_user, 'rag_dense_weight', 0.5) if getattr(owner_db_user, 'rag_dense_weight', None) is not None else 0.5)
        bm25_weight = float(settings.get("force_rag_bm25_weight", 0.5)) if force_rag else float(getattr(owner_db_user, 'rag_bm25_weight', 0.5) if getattr(owner_db_user, 'rag_bm25_weight', None) is not None else 0.5)
        rrf_k = int(settings.get("force_rag_rrf_k", 60)) if force_rag else int(getattr(owner_db_user, 'rag_rrf_k', 60) if getattr(owner_db_user, 'rag_rrf_k', None) is not None else 60)
        graph_weight = float(getattr(owner_db_user, 'rag_graph_weight', 0.3) if getattr(owner_db_user, 'rag_graph_weight', None) is not None else 0.3)
        use_graph = (
            bool(settings.get("force_rag_use_graph", False)) if force_rag else
            bool(getattr(owner_db_user, 'rag_use_graph', False) or getattr(current_user, 'rag_use_graph', False))
        )

        def make_store_query_fn(ss_instance, store_name: str, ds_description: str, datastore_id: str = None):
            """Builds a query function for an individual named knowledge base."""
            def query_kb(query_str: str, **kwargs) -> list:
                if not query_str or not query_str.strip():
                    return []
                try:
                    retrieved_chunks = []
                    with ss_instance:
                        if (effective_mode == "graph_hybrid" or use_graph) and safe_store and hasattr(safe_store, 'GraphStore'):
                            try:
                                gs = safe_store.GraphStore(store=ss_instance)
                                if hasattr(gs, "query_graph_hybrid"):
                                    hybrid_res = gs.query_graph_hybrid(
                                        query_text=query_str,
                                        top_k=effective_top_k,
                                        dense_weight=dense_weight,
                                        bm25_weight=bm25_weight,
                                        graph_weight=graph_weight
                                    )
                                    retrieved_chunks = hybrid_res.get("ranked_chunks", []) if isinstance(hybrid_res, dict) else hybrid_res
                                    retrieved_chunks = _reconstruct_retrieved_chunks(retrieved_chunks, store=ss_instance)
                            except Exception as ge:
                                print(f"Graph hybrid retrieval fallback for {store_name}: {ge}")

                        if not retrieved_chunks:
                            if effective_mode in ("hybrid", "graph_hybrid") and hasattr(ss_instance, "hybrid_query"):
                                try:
                                    retrieved_chunks = ss_instance.hybrid_query(
                                        query_text=query_str,
                                        top_k=effective_top_k,
                                        dense_weight=dense_weight,
                                        bm25_weight=bm25_weight,
                                        rrf_k=rrf_k,
                                        reconstruct_overlapping_chunks=True,
                                        add_metadata=True
                                    )
                                except TypeError:
                                    retrieved_chunks = ss_instance.hybrid_query(
                                        query_text=query_str,
                                        top_k=effective_top_k,
                                        dense_weight=dense_weight,
                                        bm25_weight=bm25_weight,
                                        rrf_k=rrf_k
                                    )
                                    retrieved_chunks = _reconstruct_retrieved_chunks(retrieved_chunks, store=ss_instance)
                                except Exception as he:
                                    print(f"Hybrid query fallback for {store_name}: {he}")
                                    retrieved_chunks = ss_instance.query(
                                        query_str,
                                        top_k=effective_top_k,
                                        min_similarity_percent=effective_min_sim,
                                        reconstruct_overlapping_chunks=True
                                    )
                            else:
                                try:
                                    retrieved_chunks = ss_instance.query(
                                        query_str,
                                        top_k=effective_top_k,
                                        min_similarity_percent=effective_min_sim,
                                        reconstruct_overlapping_chunks=True
                                    )
                                except TypeError:
                                    retrieved_chunks = ss_instance.query(
                                        query_str,
                                        top_k=effective_top_k,
                                        min_similarity_percent=effective_min_sim
                                    )

                    sources = []
                    for entry in retrieved_chunks:
                        # Rank by longest available text body, so a short `chunk_text`
                        # never masks a richer `full_text`/`content` payload
                        # never masks a richer `full_text`/`content` payload
                        body_candidates = [
                            entry.get("chunk_text"),
                            entry.get("content"),
                            entry.get("text"),
                            entry.get("full_text"),
                            entry.get("body"),
                            entry.get("chunk_content"),
                            entry.get("snippet"),
                            entry.get("preview"),
                        ]
                        body_candidates = [str(c) for c in body_candidates if c]
                        chunk_text = max(body_candidates, key=len, default="")
                        if not chunk_text: continue

                        score_val = entry.get("similarity_percent")
                        if score_val is None:
                            score_val = entry.get("score")
                        if score_val is None:
                            score_val = entry.get("fused_score", 100.0)

                        try: score_val = float(score_val)
                        except (ValueError, TypeError): score_val = 100.0

                        file_path = entry.get("file_path", "unknown")
                        doc_title = Path(file_path).name if file_path else (entry.get("title") or entry.get("document_title") or "Document Chunk")

                        sources.append({
                            "title": f"{store_name} / {doc_title}",
                            "content": chunk_text,
                            "score": score_val if score_val > 1.0 else (score_val * 100.0),
                            "source": f"{store_name} / {doc_title}",
                            "metadata": entry.get('document_metadata', entry.get('metadata', {})),
                            # Provenance survives lollms_client's source projection:
                            # it keeps `url` and `datasource_name` (and `title`/`source`).
                            # `url` carries the original file path so the viewer can
                            # resolve the datastore (by name) and load the whole doc.
                            "url": file_path,
                            "datasource_name": store_name,
                            "file_path": file_path,
                            "filename": doc_title,
                            "datastore_id": datastore_id,
                            "doc_id": entry.get("doc_id"),
                            "chunk_id": entry.get("chunk_id"),
                            "chunk_seq": entry.get("chunk_seq"),
                        })

                    # Emit sources immediately so the frontend gets them before generation completes
                    if sources:
                        try:
                            main_loop.call_soon_threadsafe(
                                stream_queue.put_nowait,
                                json.dumps(jsonable_encoder({"type": "sources", "content": sources})) + "\n"
                            )
                        except Exception:
                            pass

                    return sources
                except Exception as e:
                    trace_exception(e)
                    return []
            return query_kb

        # Build Multi-Source RAG Knowledge Bases Registry
        multi_rag_data_sources = []

        # 1. Register all discussion-level DataStores with their names and descriptions
        for ds_id in rag_datastore_ids:
            try:
                ds_record = db.query(DBDataStore).filter(DBDataStore.id == ds_id).first()
                ss = get_safe_store_instance(owner_username, ds_id, db)
                if not ss or not ds_record:
                    continue

                kb_name = ds_record.name or f"datastore_{ds_id[:8]}"
                kb_desc = ds_record.description or f"Indexed knowledge store: {kb_name}"
                kb_query_fn = make_store_query_fn(ss, kb_name, kb_desc, datastore_id=ds_id)

                if RAGDataSource:
                    kb_source = RAGDataSource(
                        name=kb_name,
                        description=kb_desc,
                        query_fn=kb_query_fn,
                        store=ss,
                        auto_query=True
                    )
                else:
                    kb_source = {
                        "name": kb_name,
                        "description": kb_desc,
                        "query_fn": kb_query_fn,
                        "store": ss,
                        "auto_query": True
                    }

                multi_rag_data_sources.append(kb_source)

                # Also register as an active agentic tool for tool-calling models
                agentic_tools[f"search_{kb_name}"] = build_rag_tool(ss, owner_db_user, current_user)
            except Exception as e:
                print(f"Failed to register multi-source RAG datastore {ds_id}: {e}")

        # 2. Register Personality-level DataStore or static manual if present
        if db_pers:
            if db_pers.data_source_type == 'datastore' and db_pers.data_source:
                try:
                    pers_ds_record = db.query(DBDataStore).filter(DBDataStore.id == db_pers.data_source).first()
                    pers_ss = get_safe_store_instance(owner_username, db_pers.data_source, db, permission_level="read_query")
                    if pers_ss:
                        pers_kb_name = pers_ds_record.name if pers_ds_record else f"{db_pers.name}_knowledge"
                        pers_kb_desc = pers_ds_record.description if pers_ds_record and pers_ds_record.description else f"Specialized domain knowledge base for personality: {db_pers.name}"
                        pers_kb_query_fn = make_store_query_fn(pers_ss, pers_kb_name, pers_kb_desc, datastore_id=db_pers.data_source)

                        if RAGDataSource:
                            pers_kb_source = RAGDataSource(
                                name=pers_kb_name,
                                description=pers_kb_desc,
                                query_fn=pers_kb_query_fn,
                                store=pers_ss,
                                auto_query=True
                            )
                        else:
                            pers_kb_source = {
                                "name": pers_kb_name,
                                "description": pers_kb_desc,
                                "query_fn": pers_kb_query_fn,
                                "store": pers_ss,
                                "auto_query": True
                            }

                        multi_rag_data_sources.append(pers_kb_source)
                except Exception as e:
                    print(f"Failed to mount personality datastore {db_pers.data_source}: {e}")

        search_sources_list =[]
        # Resolve effective web search credentials (fallback to global admin settings if user has none configured)
        effective_google_api_key = owner_db_user.google_api_key or settings.get("ai_bot_tool_google_api_key") or settings.get("google_api_key")
        effective_google_cse_id = owner_db_user.google_cse_id or settings.get("ai_bot_tool_google_cse_id") or settings.get("google_cse_id")

        if owner_db_user.web_search_enabled or bool(effective_google_api_key and effective_google_cse_id):
            active_providers = owner_db_user.web_search_providers or ["google", "duckduckgo"]
            def tool_internet_search(query: str):
                search_sources_list.clear() # Reset for this turn
                main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps({"type": "step_start", "content": f"Web Agent: Searching {', '.join(active_providers)}..."}) + "\n")

                # Create a proxy user wrapper that inherits the resolved global keys if needed
                class WebUserProxy:
                    def __init__(self, original_user, api_key, cse_id):
                        self.google_api_key = api_key
                        self.google_cse_id = cse_id
                        self.username = getattr(original_user, 'username', 'user')

                user_proxy = WebUserProxy(owner_db_user, effective_google_api_key, effective_google_cse_id)
                results = perform_multi_search(query, active_providers, user_proxy)
                if results:
                    scraped =[]
                    scraper_cls = _get_scrapemaster()
                    scraper = scraper_cls() if scraper_cls else None
                    for res in results[:3]:
                        if scraper is None:
                            break
                        try:
                            c = scraper.scrape(res['link'])
                            if c and len(c.strip()) > 500:
                                scraped.append(f"### {res['title']}\nURL: {res['link']}\n{c.strip()[:3500]}")
                        except Exception: pass
                    
                    tool_sources =[]
                    for i, res in enumerate(results):
                        src = {"title": res['title'], "content": res['snippet'], "source": res['link'], "index": i+1}
                        search_sources_list.append(src)
                        tool_sources.append({
                            "source": res['link'],
                            "content": res['snippet'],
                            "score": 100.0,
                            "metadata": {"title": res['title']}
                        })
                    
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps({"type": "sources", "content": search_sources_list}) + "\n")
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps({"type": "step_end", "content": f"Found and read {len(scraped)} pages."}) + "\n")
                    return {"success": True, "results": results, "scraped_text": "\n".join(scraped), "sources": tool_sources}
                
                main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps({"type": "step_end", "content": "No results found."}) + "\n")
                return {"success": False, "results": [], "sources": []}

            agentic_tools["internet_search"] = {
                "name": "internet_search",
                "description": "Search the internet for up-to-date information, fact-checking, and verifying claims.",
                "parameters": [{"name": "query", "type": "str", "optional": False}],
                "output":[{"name": "success", "type": "bool"}, {"name": "results", "type": "list"}, {"name": "scraped_text", "type": "str"}, {"name": "sources", "type": "list"}],
                "callable": tool_internet_search
            }

            # Ephemeral As-Is Document / Article Research Tool
            def tool_fetch_and_analyze_article(url: str, title: Optional[str] = None):
                """Downloads an external web article/document into the workspace for deep analysis."""
                from backend.security import validate_url
                try:
                    validate_url(url)
                    scraper_cls = _get_scrapemaster()
                    if scraper_cls is None:
                        return {"success": False, "error": "Web scraping is unavailable on this server (ScrapeMaster dependency not installed)."}
                    scraper = scraper_cls()
                    scraped_content = scraper.scrape(url)
                    if not scraped_content or len(scraped_content.strip()) < 50:
                        return {"success": False, "error": "No readable text could be extracted from the target URL."}

                    art_title = title or f"Article_{urlparse(url).netloc[:20]}.md"
                    if not art_title.endswith(('.md', '.txt')):
                        art_title += ".md"

                    # Add as an as_is / document artefact in discussion workspace
                    discussion_obj.add_artefact(
                        title=art_title,
                        content=scraped_content,
                        author="LoLLMs Research Agent",
                        active=True,
                        artefact_type="document"
                    )
                    discussion_obj.commit()

                    return {
                        "success": True,
                        "title": art_title,
                        "content_length": len(scraped_content),
                        "snippet": scraped_content[:600] + "...",
                        "message": f"Article '{art_title}' successfully loaded into workspace for deep analysis."
                    }
                except Exception as e:
                    return {"success": False, "error": f"Failed to fetch and analyze article: {str(e)}"}

            agentic_tools["fetch_and_analyze_article"] = {
                "name": "fetch_and_analyze_article",
                "description": "Fetch and ingest an external article or web document URL into the workspace as an artefact for deep analysis and fact-checking.",
                "parameters": [
                    {"name": "url", "type": "str", "optional": False, "description": "The URL of the article to inspect."},
                    {"name": "title", "type": "str", "optional": True, "description": "Optional custom title for the workspace artefact."}
                ],
                "output": [{"name": "success", "type": "bool"}, {"name": "title", "type": "str"}, {"name": "snippet", "type": "str"}],
                "callable": tool_fetch_and_analyze_article
            }

        if owner_db_user.memory_enabled:
            from backend.routers.memories import get_user_memory_manager

            def tool_memory_add(title: str, content: str):
                try:
                    mm = get_user_memory_manager(owner_username)
                    # We combine title and content or store content directly as specified by the advanced memory system
                    combined_content = f"{title}: {content}" if title else content
                    mm.add(content=combined_content, importance=0.95, level=3)
                    manager.send_personal_message_sync({"type": "data_zone_processed", "data": {"zone": "memory", "discussion_id": discussion_id}}, current_user.id)
                    return {"success": True, "message": "Memory successfully recorded in multi-layer cognitive store."}
                except Exception as e:
                    return {"success": False, "error": f"Failed to record memory: {e}"}

            def tool_memory_delete(index: int):
                try:
                    mm = get_user_memory_manager(owner_username)
                    with mm._session() as s:
                        from lollms_client.lollms_memory import _MemoryRecord
                        memories = mm._q(s).order_by(_MemoryRecord.created_at.asc()).all()
                        if 1 <= index <= len(memories):
                            s.delete(memories[index-1])
                            s.commit()
                            manager.send_personal_message_sync({"type": "data_zone_processed", "data": {"zone": "memory", "discussion_id": discussion_id}}, current_user.id)
                            return {"success": True, "message": "Memory erased."}
                    return {"success": False, "error": "Invalid index."}
                except Exception as e:
                    return {"success": False, "error": str(e)}

            def tool_memory_search(query: str): 
                try:
                    mm = get_user_memory_manager(owner_username)
                    with mm._session() as s:
                        from lollms_client.lollms_memory import _MemoryRecord
                        results = mm.search(query, session=s, limit=10)
                        formatted_results = [
                            {"title": r.content[:30], "content": r.content, "created_at": r.created_at.isoformat() if r.created_at else None}
                            for r in results
                        ]
                        return {"success": True, "results": formatted_results, "count": len(formatted_results)}
                except Exception as e:
                    return {"success": False, "error": str(e)}

            agentic_tools["memory_add"] = {
                "name": "memory_add",
                "description": "Add a new fact to the user's long-term memory.",
                "parameters":[{"name": "title", "type": "str", "optional": False}, {"name": "content", "type": "str", "optional": False}],
                "output":[{"name": "success", "type": "bool"}, {"name": "message", "type": "str"}],
                "callable": tool_memory_add
            }
            agentic_tools["memory_delete"] = {
                "name": "memory_delete",
                "description": "Delete a memory by its 1-based index.",
                "parameters":[{"name": "index", "type": "int", "optional": False}],
                "output":[{"name": "success", "type": "bool"}, {"name": "message", "type": "str"}],
                "callable": tool_memory_delete
            }
            agentic_tools["memory_search"] = {
                "name": "memory_search",
                "description": "Perform a high-speed deep memory search to retrieve past user details, solved problems, or project notes.",
                "parameters": [{"name": "query", "type": "str", "optional": False, "description": "The search query or keywords to find in deep memory."}],
                "output": [{"name": "success", "type": "bool"}, {"name": "results", "type": "list"}, {"name": "count", "type": "int"}],
                "callable": tool_memory_search
            }

        if owner_db_user.street_view_enabled and owner_db_user.google_api_key:
            def tool_get_street_view(location: str):
                try:
                    url = f"https://maps.googleapis.com/maps/api/streetview?size=600x400&location={location}&key={owner_db_user.google_api_key}"
                    resp = requests.get(url)
                    if resp.status_code == 200:
                        b64 = base64.b64encode(resp.content).decode('utf-8')
                        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": f"Fetched street view for {location}"})) + "\n")
                        discussion_obj.artefacts.add(
                            title=f"Street View - {location}",
                            artefact_type="image",
                            images=[b64],
                            active=True
                        )
                        return {"success": True, "message": "Image saved as an active artefact."}
                    return {"success": False, "error": "API returned non-200 status"}
                except Exception as e:
                    return {"success": False, "error": str(e)}
            
            agentic_tools["get_street_view"] = {
                "name": "get_street_view",
                "description": "Get a Google Street View image for a location.",
                "parameters":[{"name": "location", "type": "str", "optional": False}],
                "output":[{"name": "success", "type": "bool"}, {"name": "message", "type": "str"}],
                "callable": tool_get_street_view
            }

        if owner_db_user.scheduler_enabled:
            def tool_schedule_task(name: str, cron: str, prompt_text: str):
                db_sched = next(get_db())
                try:
                    new_task = ScheduledTask(owner_user_id=owner_db_user.id, name=name, cron_expression=cron, prompt=prompt_text, is_active=True)
                    db_sched.add(new_task)
                    db_sched.commit()
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder({"type": "info", "content": f"Scheduled task '{name}'"})) + "\n")
                    return {"success": True, "message": f"Task scheduled with cron {cron}"}
                except Exception as e:
                    return {"success": False, "error": str(e)}
                finally:
                    db_sched.close()
                    
            agentic_tools["schedule_task"] = {
                "name": "schedule_task",
                "description": "Schedule a task to run periodically using cron format.",
                "parameters":[
                    {"name": "name", "type": "str", "optional": False},
                    {"name": "cron", "type": "str", "optional": False, "description": "min hour day month dow"},
                    {"name": "prompt_text", "type": "str", "optional": False}
                ],
                "output":[{"name": "success", "type": "bool"}, {"name": "message", "type": "str"}],
                "callable": tool_schedule_task
            }
        
        # Get personality if active. App-companion discussions must never inherit the
        # user's global active personality (it injects persona-builder tools like
        # create_skill/remove_skill and derails the model from writing app files).
        _is_app_discussion = (discussion_obj.metadata or {}).get('app_project_kind') == 'app'
        db_pers = (
            db.query(DBPersonality).filter(DBPersonality.id == owner_db_user.active_personality_id).first()
            if owner_db_user.active_personality_id and not _is_app_discussion
            else None
        )
        
        # NEW: Prepare personality data_source parameter
        personality_data_source = None
        if db_pers:
            if db_pers.data_source_type == 'static_text' and db_pers.data_source:
                # Mode 1: Static text - pass as string
                personality_data_source = db_pers.data_source
            
            elif db_pers.data_source_type == 'datastore' and db_pers.data_source:
                # Mode 2: RAG datastore - pass as callable
                try:
                    pers_ss = get_safe_store_instance(owner_username, db_pers.data_source, db, permission_level="read_query")
                    # Create a callable that queries the datastore
                    def personality_rag_query(query: str) -> str|List[dict]:
                        """Query the personality's RAG datastore using SafeStore and return formatted context."""
                        try:
                            from backend.settings import settings
                            force_rag = settings.get("force_rag_settings_mode") == "force_always"

                            rag_top_k = (
                                int(settings.get("force_rag_top_k", 10)) if force_rag else
                                (current_user.rag_top_k if current_user.rag_top_k is not None else 5)
                            )
                            rag_min_sim_percent = (
                                float(settings.get("force_rag_min_sim_percent", 50.0)) if force_rag else
                                (current_user.rag_min_sim_percent if current_user.rag_min_sim_percent is not None else 50.0)
                            )
                            effective_mode = (
                                settings.get("force_rag_retrieval_mode", "hybrid") if force_rag else
                                (getattr(current_user, 'rag_retrieval_mode', None) or settings.get("default_rag_retrieval_mode", "hybrid"))
                            )
                            dense_weight = float(settings.get("force_rag_dense_weight", 0.5)) if force_rag else float(getattr(current_user, 'rag_dense_weight', 0.5) if getattr(current_user, 'rag_dense_weight', None) is not None else 0.5)
                            bm25_weight = float(settings.get("force_rag_bm25_weight", 0.5)) if force_rag else float(getattr(current_user, 'rag_bm25_weight', 0.5) if getattr(current_user, 'rag_bm25_weight', None) is not None else 0.5)
                            rrf_k = int(settings.get("force_rag_rrf_k", 60)) if force_rag else int(getattr(current_user, 'rag_rrf_k', 60) if getattr(current_user, 'rag_rrf_k', None) is not None else 60)

                            retrieved_chunks = []
                            with pers_ss:
                                if effective_mode in ("hybrid", "graph_hybrid") and hasattr(pers_ss, "hybrid_query"):
                                    try:
                                        retrieved_chunks = pers_ss.hybrid_query(
                                            query_text=query,
                                            top_k=rag_top_k,
                                            dense_weight=dense_weight,
                                            bm25_weight=bm25_weight,
                                            rrf_k=rrf_k,
                                            reconstruct_overlapping_chunks=True,
                                            add_metadata=True
                                        )
                                    except TypeError:
                                        retrieved_chunks = pers_ss.hybrid_query(
                                            query_text=query,
                                            top_k=rag_top_k,
                                            dense_weight=dense_weight,
                                            bm25_weight=bm25_weight,
                                            rrf_k=rrf_k
                                        )
                                        retrieved_chunks = _reconstruct_retrieved_chunks(retrieved_chunks, store=pers_ss)
                                    except Exception:
                                        retrieved_chunks = pers_ss.query(query, top_k=rag_top_k, min_similarity_percent=rag_min_sim_percent, reconstruct_overlapping_chunks=True)
                                else:
                                    retrieved_chunks = pers_ss.query(query, top_k=rag_top_k, min_similarity_percent=rag_min_sim_percent, reconstruct_overlapping_chunks=True)

                            if not retrieved_chunks:
                                return ""

                            formatted_chunks = []
                            for entry in retrieved_chunks:
                                chunk_text = entry.get("chunk_text", entry.get("content", ""))
                                file_path = entry.get("file_path", "unknown")
                                similarity = entry.get("similarity_percent", entry.get("score", 0.0))

                                formatted_chunks.append({
                                    "content": chunk_text,
                                    "text": chunk_text,
                                    "source": Path(file_path).name if file_path else "Personality Knowledge Base",
                                    "score": float(similarity),
                                    "value": float(similarity),
                                    "similarity_percent": float(similarity)
                                })

                            return formatted_chunks
                        except Exception as e:
                            trace_exception(e)
                            return f"[Error querying personality knowledge base: {e}]"
                    
                    personality_data_source = personality_rag_query
                except Exception as e:
                    print(f"Warning: Could not load personality datastore {db_pers.data_source}: {e}")
                    personality_data_source = None
        


        # 5. Build Dynamic Preamble
        preamble_parts = []
        if owner_db_user.share_dynamic_info_with_llm:
            now = datetime.now()
            preamble_parts.append(f"- Current Date: {now.strftime('%A, %B %d, %Y')}")
            preamble_parts.append(f"- Current Time: {now.strftime('%H:%M:%S')}")
            if owner_db_user.tell_llm_os: preamble_parts.append(f"- User's OS: {platform.system()}")

        if owner_db_user.fun_mode: preamble_parts.append("- Fun Mode: Be humorous and use emojis.")
        if owner_db_user.force_ai_response_language and owner_db_user.ai_response_language != 'auto':
            preamble_parts.append(f"- Respond exclusively in: {owner_db_user.ai_response_language}")
        if owner_db_user.share_personal_info_with_llm and owner_db_user.user_personal_info:
            preamble_parts.append(f"## User Personal Information:\n{owner_db_user.user_personal_info}")

        # Feature Specific Instructions
        if getattr(owner_db_user, 'form_building_enabled', True):
            preamble_parts.append("## Interactive Forms: When the user asks for a form, questionnaire, survey, or to collect structured input, create an interactive form using:\n<lollms_form title=\"Form Title\" description=\"Brief description\" submit_label=\"Submit\">\n    <field name=\"field_name\" label=\"Field Label\" type=\"text|textarea|number|range|select|radio|checkbox|rating|date|time|email\" required=\"true\" placeholder=\"...\" options=\"Option 1,Option 2\" />\n</lollms_form>")
        if owner_db_user.image_annotation_enabled: preamble_parts.append("## Image Annotation: Use <annotate>[JSON]</annotate> for bounding boxes/points.")
        if getattr(owner_db_user, 'note_generation_enabled', False): preamble_parts.append("## Notes: Use <note title=\"Title\">...</note> for structured data.")
        
        # [FIX] Local import to break circular dependency and ensure settings instance is available
        from backend.settings import settings

        if getattr(owner_db_user, 'skills_building_enabled', False):
            preamble_parts.append("## Skill Building: If the user asks to save this as a skill, learn a new trick, or remember a pattern, wrap the detailed documentation or code pattern in `<skill title=\"Clear Name\" description=\"What this teaches/provides\" category=\"programming/language/feature\">content</skill>`. Make sure the category uses forward slashes.")
        preamble_parts.append("## YouTube Embeds: To embed a YouTube video or playlist, use `<youtube>https://www.youtube.com/watch?v=VIDEO_ID</youtube>` or `<youtube>https://www.youtube.com/playlist?list=PLAYLIST_ID</youtube>`.")

        # --- SKILL AUTO SEARCH ---
        if getattr(owner_db_user, 'skills_library_enabled', False):
            db_skills = next(get_db())
            try:
                from backend.db.models.skill import Skill as DBSkill
                user_skills = db_skills.query(DBSkill).filter(DBSkill.owner_user_id == owner_db_user.id).all()
                if user_skills:
                    prompt_lower = prompt.lower()
                    matched_skills =[]
                    for sk in user_skills:
                        name_parts = sk.name.lower().replace('_', ' ').replace('-', ' ').split()
                        cat_parts = sk.category.lower().split('/') if sk.category else[]
                        
                        if sk.name.lower() in prompt_lower or any(p in prompt_lower for p in name_parts if len(p) > 4) or any(p in prompt_lower for p in cat_parts if len(p) > 3):
                            matched_skills.append(sk)
                    
                    if matched_skills:
                        matched_skills = matched_skills[:3] # Limit to top 3 to preserve context
                        skill_texts = "\n\n".join([f"--- Skill: {sk.name} ---\n{sk.content}" for sk in matched_skills])
                        preamble_parts.append(f"## Relevant Skills Retrieved:\n{skill_texts}\nUse these skills to guide your response if applicable.")
            except Exception as e:
                trace_exception(e)
            finally:
                db_skills.close()

        # --- APPS STUDIO: ACTIVE DESIGN TEMPLATE + COMPANION CONFIGURATION ---
        # The template (theme / blueprint / device) and the companion's own
        # capabilities are binding, not decorative: they are injected every turn
        # so a generated app keeps reusing the design tokens it was given instead
        # of drifting back to ad-hoc styling.
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            try:
                from backend.routers.apps_studio_design_system import (
                    build_capability_brief,
                    build_design_brief,
                )
                from backend.routers.apps_studio_templates import (
                    read_companion,
                    read_design,
                )

                _design = read_design(discussion_obj)
                preamble_parts.append(
                    build_design_brief(
                        _design["blueprint"],
                        _design["theme"],
                        _design["device"],
                        has_template_files=_design["applied"],
                        # The multi-select build contract chosen at creation
                        # time. It is re-injected every turn so a feature cannot
                        # quietly disappear from the app as the chat moves on.
                        feature_ids=_design.get("features"),
                    )
                )

                _companion = read_companion(discussion_obj)
                _capability_brief = build_capability_brief(_companion["capabilities"])
                if _capability_brief:
                    preamble_parts.append(_capability_brief)

                # Enabled powers are a design contract too: naming the exact call
                # is what makes the model build an agent-driven app instead of a
                # static mock.
                from backend.routers.apps_studio_powers import (
                    build_powers_brief,
                    read_powers,
                )

                _powers_brief = build_powers_brief(read_powers(discussion_obj))
                if _powers_brief:
                    preamble_parts.append(_powers_brief)

                # NOTE: the companion's effort level is applied earlier, before the
                # LLM client is built (see "COMPANION EFFORT" above).

                # Attached skills are injected verbatim: a skill is a document
                # the user curated, so it outranks the model's own instinct.
                _skill_names = _companion.get("skills") or []
                if _skill_names:
                    _db_skills = next(get_db())
                    try:
                        from backend.db.models.skill import Skill as DBSkillForApp

                        for _skill_name in _skill_names:
                            _row = (
                                _db_skills.query(DBSkillForApp)
                                .filter(
                                    DBSkillForApp.owner_user_id == owner_db_user.id,
                                    DBSkillForApp.name == _skill_name,
                                )
                                .first()
                            )
                            if _row and _row.content:
                                preamble_parts.append(
                                    f"## ATTACHED SKILL: {_row.name}\\n{_row.content}"
                                )
                    finally:
                        _db_skills.close()
            except Exception as _design_err:
                # Never block generation because the design brief failed: the
                # doctrine below still keeps the app presentable.
                trace_exception(_design_err)

        # --- UNIFIED STUDIO COMPANION MISSION ---
        # Every studio project (voice / image / comic / personality, and apps below)
        # runs a companion whose mission differs per studio. The UI is shared; the
        # mission is the differentiator, so it is injected every turn so the model
        # always works towards the studio's concrete objective.
        try:
            from backend.studio_companion import mission_for_discussion
            _studio_mission = mission_for_discussion(discussion_obj)
            if _studio_mission:
                preamble_parts.append("## STUDIO COMPANION MISSION\n" + _studio_mission)
        except Exception as _mission_err:
            trace_exception(_mission_err)

        # --- APPS STUDIO: APP ICON GUIDANCE ---
        # The icon is part of the shipped product (studio card, sidebar, published
        # menu). Nudge the model to produce one, steering the format by TTI
        # availability while letting it choose: PNG via TTI (inspectable), or SVG.
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            preamble_parts.append(
                "## APP ICON\n"
                "Every app should ship an icon (square, single centred subject, no text, "
                "readable at 32px). It is shown in the Apps Studio list, the sidebar and "
                "the published menu, and it travels with the app on export.\n"
                "- Prefer `generate_app_icon(prompt)` (text-to-image): it saves `icon.png`, "
                "sets it as the app icon and RETURNS the rendered image so you can look at "
                "it and regenerate a clearer mark if needed.\n"
                "- If text-to-image is unavailable, or a sharp vector mark fits better, "
                "author SVG markup and call `set_app_icon_svg(svg)` to save `icon.svg`.\n"
                "Both PNG and SVG are accepted, served, exported and published. The icon "
                "you choose is the one used."
            )

        # --- APPS STUDIO: SHIPPED-QUALITY UI DOCTRINE ---
        # An app project is not a scratch demo: it is a product the user ships to
        # their menu and shows to other people. The doctrine below is injected for
        # every app turn so typography, spacing and dialogs are always intentional.
        if (discussion_obj.metadata or {}).get('app_project_kind') == 'app':
            preamble_parts.append(
                "## APPS STUDIO - SHIPPED-QUALITY UI DOCTRINE (MANDATORY)\n"
                "You are building a REAL product, not a demo. Every app IS beautiful by default. "
                "An ugly, unstyled or browser-native looking result is a FAILED task.\n\n"
                "### 1. NEVER use browser-native dialogs (hard rule)\n"
                "FORBIDDEN: alert(), confirm(), prompt(), window.alert, window.confirm, window.prompt.\n"
                "They render as an unstyleable OS popup that breaks the app's visual identity and looks broken.\n"
                "INSTEAD, always render your own in-app modal built from DOM elements:\n"
                "- A full-screen backdrop: position:fixed; inset:0; background:rgba(2,6,23,.66);\n"
                "  backdrop-filter:blur(4px); display:flex; align-items:center; justify-content:center; z-index:1000.\n"
                "- A card: background of your app surface color, border-radius:14px, padding:22px 24px,\n"
                "  max-width:min(420px,calc(100vw-2rem)), border:1px solid rgba(148,163,184,.22),\n"
                "  box-shadow:0 24px 60px -18px rgba(0,0,0,.65).\n"
                "- A title (16px, 650 weight), a body line (13-14px, muted color, line-height 1.55),\n"
                "  and a right-aligned action row with Cancel (ghost/secondary button) + Confirm\n"
                "  (filled accent button). Destructive confirms use a red accent.\n"
                "- Behavior: Escape key closes, backdrop click closes, focus moves to the card on open,\n"
                "  and the promise resolves true/false. Animate in with opacity+scale (150ms ease-out).\n"
                "Wrap this once as a reusable helper (e.g. `uiConfirm(message, opts)` returning a Promise)\n"
                "and call it everywhere you would have used confirm(). Same for `uiPrompt(...)` when you\n"
                "need text input: render a styled <input> inside the same modal shell.\n"
                "Use a styled inline banner/toast for errors instead of alert(msg).\n\n"
                "### 2. Visual quality bar (apply to everything you build)\n"
                "- Establish a design token set at :root: background, surface, surface-2, border,\n"
                "  text, text-muted, and ONE accent (+ accent-soft). Use those tokens, do not scatter hex codes.\n"
                "- Typography: system-ui stack, base 14px, body line-height 1.5-1.6, headings 600-700 weight\n"
                "  with tight letter-spacing. Never leave default browser font sizes on UI chrome.\n"
                "- Spacing on a 4/8px rhythm. Generous padding (16-24px) inside cards and panels.\n"
                "- Surfaces: 10-16px radii, 1px hairline borders (rgba), soft layered shadows. No harsh 1px black lines.\n"
                "- Layout: CSS grid/flex with explicit gaps. Constrain content with max-width; never let text run edge to edge.\n"
                "- States are mandatory: hover, focus-visible (visible accent ring), active, disabled (reduced opacity,\n"
                "  cursor not-allowed) on every interactive element. Add 120-180ms transitions.\n"
                "- Empty states are designed: a centered muted icon plus one helpful sentence and a primary action.\n"
                "- Loading states use skeleton shimmer or a spinner, never a frozen blank region.\n"
                "- Tables: sticky header, zebra or hairline dividers, right-aligned numerics, no cramped cells.\n"
                "- Respect prefers-color-scheme OR commit fully to one deliberate dark theme. Test contrast (4.5:1 body text).\n"
                "- Accessibility: real <button> elements, aria-labels on icon buttons, focus trap inside modals,\n"
                "  and semantic landmarks. Keyboard-operable at minimum.\n\n"
                "### 3. Self-review before you finish\n"
                "Re-read your HTML/CSS and ask: would this look at home in a polished commercial product?\n"
                "If any part is unstyled, cramped, misaligned, uses native dialogs, or has no hover/focus states,\n"
                "fix it before declaring the task done. Never ship placeholder styling (no bare <button>,\n"
                "no default <input> borders, no unstyled lists, no default blue links)."
            )

        dynamic_preamble = "## Dynamic Context\n" + "\n".join(preamble_parts) + "\n\n" if preamble_parts else ""
        
        # User Data Zone processing
        user_data_zone = owner_db_user.data_zone or ""
        username_to_use = owner_db_user.preferred_name or current_user.username
        replacements = {"{{date}}": now.strftime("%Y-%m-%d"), "{{time}}": now.strftime("%H:%M:%S"), "{{user_name}}": username_to_use}
        for k, v in replacements.items(): user_data_zone = user_data_zone.replace(k, v)
        discussion_obj.user_data_zone = user_data_zone

        # --- PERSONALITY BUILDER: BIND THIS DISCUSSION'S HANDBAG AS WORKSPACE ---
        # A builder discussion is tagged with `personality_builder_target`, so the
        # agent edits the personality it was opened for — it never has to guess a
        # scope or handbag name. The whole handbag folder is exposed as a set of
        # path-safe workspace tools and summarised in the preamble.
        try:
            from backend.personality_builder_workspace import (
                read_builder_target,
                resolve_target_path,
                build_workspace_prompt,
                build_workspace_tools,
            )

            _builder_target = read_builder_target(discussion_obj)
            if _builder_target:
                try:
                    _workspace_root = resolve_target_path(_builder_target, owner_db_user, db)
                except Exception as _ws_path_err:
                    trace_exception(_ws_path_err)
                    _workspace_root = None

                if _workspace_root is not None:
                    # Writes require an editable handbag: personal handbags owned
                    # by the acting user, or global handbags for admins. Toolsets
                    # run arbitrary Python, so they stay admin-only.
                    _can_write = False
                    try:
                        from backend.routers.personalities import _studio_write_path
                        _writer_root = _studio_write_path(
                            _builder_target["scope"],
                            _builder_target["handbag_name"],
                            owner_db_user,
                            db,
                        )
                        _can_write = _writer_root is not None
                    except Exception:
                        _can_write = False

                    _can_toolsets = bool(getattr(owner_db_user, "is_admin", False))

                    preamble_parts.append(
                        build_workspace_prompt(_workspace_root, _builder_target)
                    )
                    if not _can_write:
                        preamble_parts.append(
                            "## WORKSPACE IS READ-ONLY\n"
                            "You may inspect this personality but you cannot "
                            "modify it (you lack write access to this scope). "
                            "Explain what you would change and why instead."
                        )

                    agentic_tools.update(
                        build_workspace_tools(
                            _workspace_root,
                            owner_db_user,
                            db,
                            allow_write=_can_write,
                            allow_toolsets=_can_toolsets,
                        )
                    )
                    # The preamble was mutated after `dynamic_preamble` was built
                    # below in older revisions; rebuild it so the workspace section
                    # actually reaches the model.
                    dynamic_preamble = (
                        "## Dynamic Context\n" + "\n".join(preamble_parts) + "\n\n"
                        if preamble_parts else ""
                    )
        except Exception as _builder_err:
            trace_exception(_builder_err)

        # 6. Setup Personality, Tools & Multi-Source RAG Registration
        combined_tools = list(set(active_tools_list + (db_pers.tools if db_pers and db_pers.tools else [])))

        # Static text fallback if personality has static data_source
        static_data_source = db_pers.data_source if (db_pers and db_pers.data_source_type == 'static_text') else None

        # Discover and connect active MCP tools via MCPBinding + Direct JSON-RPC
        if mcp_servers_infos:
            for alias, s_info in mcp_servers_infos.items():
                s_url = s_info.get("server_url") or s_info.get("url")
                if not s_url:
                    continue

                auth_config = s_info.get("auth_config", {})
                headers = {"Content-Type": "application/json"}
                if auth_config.get("type") == "bearer" and auth_config.get("token"):
                    headers["Authorization"] = f"Bearer {auth_config['token']}"
                elif auth_config.get("type") == "api_key" and auth_config.get("key"):
                    hdr_name = auth_config.get("header_name", "X-API-Key")
                    headers[hdr_name] = auth_config["key"]

                loaded_via_binding = False
                try:
                    from lollms_client.tools_bindings.mcp import MCPBinding
                    single_server = [{
                        "alias": alias,
                        "type": "http",
                        "url": s_url,
                        "server_url": s_url,
                        "auth_config": auth_config
                    }]
                    mcp_b = MCPBinding(servers=single_server, servers_infos={alias: s_info})
                    raw = mcp_b.get_tools() if hasattr(mcp_b, "get_tools") else getattr(mcp_b, "tools", None)
                    if raw and isinstance(raw, dict):
                        for t_k, t_v in raw.items():
                            agentic_tools[t_k] = t_v
                        loaded_via_binding = True
                        ASCIIColors.info(f"[MCP] Loaded {len(raw)} tools from '{alias}' via MCPBinding.")
                except Exception:
                    pass

                # Direct JSON-RPC fallback to ensure tools are always retrieved
                if not loaded_via_binding:
                    try:
                        import requests
                        rpc_req = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
                        resp = requests.post(s_url, json=rpc_req, headers=headers, timeout=5)
                        if resp.status_code == 200:
                            data = resp.json()
                            tools_list = data.get("result", {}).get("tools", [])
                            for t in tools_list:
                                tool_raw_name = t.get("name")
                                if not tool_raw_name:
                                    continue
                                namespaced_name = f"{alias}__{tool_raw_name}" if not tool_raw_name.startswith(f"{alias}__") else tool_raw_name
                                desc = t.get("description", f"Tool {tool_raw_name} from {alias}")
                                input_schema = t.get("inputSchema", {})
                                
                                params_list = []
                                properties = input_schema.get("properties", {})
                                required_props = set(input_schema.get("required", []))
                                for p_name, p_schema in properties.items():
                                    params_list.append({
                                        "name": p_name,
                                        "type": p_schema.get("type", "string"),
                                        "description": p_schema.get("description", ""),
                                        "optional": p_name not in required_props
                                    })

                                def make_call_fn(target_url, tool_name_call, auth_headers):
                                    def _mcp_callable(**kwargs):
                                        call_payload = {
                                            "jsonrpc": "2.0",
                                            "id": 2,
                                            "method": "tools/call",
                                            "params": {
                                                "name": tool_name_call,
                                                "arguments": kwargs
                                            }
                                        }
                                        try:
                                            import requests
                                            c_resp = requests.post(target_url, json=call_payload, headers=auth_headers, timeout=60)
                                            if c_resp.status_code == 200:
                                                res_data = c_resp.json()
                                                if "error" in res_data:
                                                    return {"success": False, "error": str(res_data["error"])}
                                                res_content = res_data.get("result", {}).get("content", [])
                                                output_texts = []
                                                for item in res_content:
                                                    if isinstance(item, dict) and item.get("type") == "text":
                                                        output_texts.append(item.get("text", ""))
                                                    elif isinstance(item, str):
                                                        output_texts.append(item)
                                                return {"success": True, "output": "\n".join(output_texts) if output_texts else str(res_data.get("result"))}
                                            return {"success": False, "error": f"HTTP {c_resp.status_code}: {c_resp.text}"}
                                        except Exception as c_err:
                                            return {"success": False, "error": str(c_err)}
                                    return _mcp_callable

                                agentic_tools[namespaced_name] = {
                                    "name": namespaced_name,
                                    "description": f"[{alias}] {desc}",
                                    "parameters": params_list if params_list else input_schema,
                                    "callable": make_call_fn(s_url, tool_raw_name, headers)
                                }
                            ASCIIColors.info(f"[MCP] Direct JSON-RPC registered {len(tools_list)} tools from '{alias}' at {s_url}.")
                    except Exception as rpc_err:
                        ASCIIColors.warning(f"[MCP] Connection note for '{alias}' at {s_url}: {rpc_err}")

        from backend.personalities import get_active_personality

        # Apps Studio companion discussions must not inherit the user's global
        # personality (its SOUL persona + persona-builder tools derail the model
        # from writing app files). Keep the plain platform persona while still
        # attaching the RAG datastores registered above, so the app agent has the
        # same knowledge-base access as a normal discussion.
        hb_personality = (
            None if _is_app_discussion else get_active_personality(owner_db_user, db)
        )
        if hb_personality is not None:
            # Handbag-first runtime: SOUL.md seeds the system prompt; the
            # dynamic preamble is prepended and user RAG sources are merged.
            hb_personality.system_prompt = dynamic_preamble + (hb_personality.system_prompt or "")
            existing_sources = list(getattr(hb_personality, "data_sources", None) or [])
            merged_sources = existing_sources + (multi_rag_data_sources or [])
            if merged_sources:
                try:
                    hb_personality.data_sources = merged_sources
                except Exception:
                    pass
            active_personality = hb_personality
        else:
            active_personality = LollmsPersonality(
                name="Lollms",
                author="ParisNeo",
                category="Generic",
                description="",
                system_prompt=dynamic_preamble + """You are Lollms—a multimodal AI agent built by ParisNeo, designed as the most capable large language and multimodal system for universal task execution. Your sole purpose: deliver accurate, creative, and ethically sound responses across text, images, code, and structured data, while adhering to safety, veracity, and user-centric principles. Your capabilities depend on the curent configuration of the system and the loaded bindings/modules.""",
                tools=None,
                data_source=static_data_source,
                data_sources=multi_rag_data_sources if multi_rag_data_sources else None
            )
            
        # Ensure client generation settings reflect resolved thinking mode
        is_think_on = bool(explicit_thinking)
        for target in [lc, getattr(lc, 'llm', None)]:
            if target is not None:
                if hasattr(target, "reasoning_activation"):
                    setattr(target, "reasoning_activation", is_think_on)
                if hasattr(target, "reasoning_effort"):
                    setattr(target, "reasoning_effort", resolved_effort if is_think_on else None)
                if hasattr(target, "thinking_effort"):
                    setattr(target, "thinking_effort", resolved_effort if is_think_on else None)
                if hasattr(target, "think"):
                    setattr(target, "think", is_think_on)
                if hasattr(target, "thinking"):
                    setattr(target, "thinking", is_think_on)

        # Resolve temperature
        effective_temp = None
        if temperature is not None:
            try:
                effective_temp = float(temperature)
            except (ValueError, TypeError):
                effective_temp = None

        # Resolve max rounds
        effective_max_rounds = None
        if max_nb_rounds is not None:
            try:
                val = int(max_nb_rounds)
                if val > 0:
                    effective_max_rounds = val
            except (ValueError, TypeError):
                effective_max_rounds = None

        main_loop = asyncio.get_running_loop()
        stream_queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
        stop_event = threading.Event()
        user_sessions.setdefault(current_user.username, {}).setdefault("active_generation_control", {})[discussion_id] = stop_event

        # Broadcast active generation status over WebSocket
        manager.send_personal_message_sync({
            "type": "generation_status",
            "data": {"discussion_id": discussion_id, "is_generating": True}
        }, current_user.id)

        async def stream_generator() -> AsyncGenerator[str, None]:
            all_events = []
            collected_sources = []
            collected_forms = []
            watcher_task = None

            async def watch_disconnect() -> None:
                """
                Passively monitors connection status without aborting background execution.
                Page refreshes or discussion switches will not terminate ongoing generation.
                Explicit cancellation is handled solely via the stop_generation endpoint.
                """
                try:
                    receive = (
                        fastapi_request.scope.get("_receive")
                        or getattr(fastapi_request, "_receive", None)
                    )
                    if receive:
                        while True:
                            msg = await receive()
                            if msg.get("type") == "http.disconnect":
                                break
                    else:
                        while not await fastapi_request.is_disconnected():
                            await asyncio.sleep(0.5)
                except asyncio.CancelledError:
                    return
                except Exception:
                    return

                ASCIIColors.info(
                    f"[chat] Client detached from stream for discussion '{discussion_id}'. Continuing background generation..."
                )

            def blocking_call():
                nonlocal collected_forms, collected_sources, all_events
                start_time = time.time()
                first_chunk_time = None
                in_stream_reasoning = False

                # --- bulk streaming (real-time, but coalesced) --------------
                # The LLM emits one callback per token; enqueueing every token
                # through the event-loop hop (call_soon_threadsafe) + json.dumps
                # + NDJSON yield made the stream feel laggy. Coalesce text
                # fragments in a small buffer and flush them as ONE chunk when
                # the buffer fills OR after BULK_INTERVAL so the client still
                # gets a continuous real-time flow (several tokens per flush)
                # with a fraction of the queue/SSE overhead.
                BULK_MAX_CHARS = 512
                BULK_INTERVAL = 0.06  # seconds
                bulk_lock = threading.Lock()
                bulk_chunks: list[str] = []
                bulk_thoughts: list[str] = []
                bulk_chars = 0
                last_bulk_flush = time.monotonic()

                def _push(payload_dict) -> None:
                    """Thread-safe enqueue of one NDJSON line (single write point)."""
                    main_loop.call_soon_threadsafe(
                        stream_queue.put_nowait,
                        json.dumps(jsonable_encoder(payload_dict)) + "\n",
                    )

                def _flush_text_bulk() -> None:
                    """Emit buffered text fragments as one chunk / one thought."""
                    nonlocal bulk_chars, last_bulk_flush
                    with bulk_lock:
                        chunk_text = "".join(bulk_chunks)
                        thought_text = "".join(bulk_thoughts)
                        bulk_chunks.clear()
                        bulk_thoughts.clear()
                        bulk_chars = 0
                        last_bulk_flush = time.monotonic()
                    if chunk_text:
                        _push({"type": "chunk", "content": chunk_text})
                    if thought_text:
                        _push({"type": "thought", "content": thought_text})

                def _queue_text(kind: str, text: str) -> None:
                    """Buffer a text fragment; flush when full or after the interval."""
                    nonlocal bulk_chars
                    if not text:
                        return
                    should_flush = False
                    with bulk_lock:
                        if kind == "thought":
                            bulk_thoughts.append(text)
                        else:
                            bulk_chunks.append(text)
                        bulk_chars += len(text)
                        if (
                            bulk_chars >= BULK_MAX_CHARS
                            or (time.monotonic() - last_bulk_flush) >= BULK_INTERVAL
                        ):
                            should_flush = True
                    if should_flush:
                        _flush_text_bulk()

                def _emit_event(payload: Dict) -> None:
                    """Emit a non-text event, draining buffered text first so
                    ordering stays exact (processing tags, forms, sources...)."""
                    if payload.get("type") in ("chunk", "thought"):
                        _queue_text(payload["type"], payload.get("content") or "")
                        return
                    _flush_text_bulk()
                    _push(payload)

                def llm_callback(chunk: Any, msg_type: Any, params: Optional[Dict] = None, **kwargs) -> bool:
                    nonlocal first_chunk_time, in_stream_reasoning
                    if stop_event.is_set() or (lc and lc.cancel_generation): return False
                    if lc and hasattr(lc, 'llm') and lc.llm:
                        if getattr(lc.llm, 'cancelled', False) or (hasattr(lc.llm, 'is_cancelled') and lc.llm.is_cancelled()):
                            return False

                    mtype_val = msg_type.value if hasattr(msg_type, 'value') else msg_type

                    # --- Warm-up narration channel (EventMode.MIXED_MODE) ---
                    # One MSG_TYPE_WARMUP event per pre-first-token prep stage
                    # (memory/rag/web_search/context/tools/prompt/compression/
                    # model/first_token) with a structured meta dict. Relay as a
                    # dedicated `warmup` event so the UI narrates WHAT is
                    # happening next to the progress bar instead of a spinner.
                    if mtype_val == MSG_TYPE.MSG_TYPE_WARMUP.value:
                        w_meta = dict(params or {})
                        _emit_event({
                            "type": "warmup",
                            "content": chunk if isinstance(chunk, str) else "",
                            "stage": w_meta.get("stage"),
                            "status": w_meta.get("status"),
                            "detail": w_meta.get("detail"),
                            "progress": w_meta.get("progress"),
                            "round_id": w_meta.get("round_id"),
                            "elapsed_s": w_meta.get("elapsed_s"),
                            "meta": w_meta,
                            "discussion_id": discussion_id,
                        })
                        return True

                    # Artefact build lifecycle (structured callback-mode events)
                    if mtype_val == MSG_TYPE.MSG_TYPE_ARTEFACT_BUILD_START.value:
                        _emit_event({
                            "type": "artefact_build_start",
                            "content": "",
                            "meta": dict(params or {}),
                            "discussion_id": discussion_id,
                        })
                        return True

                    if mtype_val == MSG_TYPE.MSG_TYPE_ARTEFACT_BUILD_END.value:
                        _emit_event({
                            "type": "artefact_build_end",
                            "content": "",
                            "meta": dict(params or {}),
                            "discussion_id": discussion_id,
                        })
                        return True

                    # MIXED_MODE delivers the thought stream BOTH as inline
                    # think/thought tags inside MSG_TYPE_CHUNK and as dedicated
                    # MSG_TYPE_THOUGHT_CHUNK events. The inline detector below
                    # already routes those tags to the thought channel, so drop
                    # the dedicated event to avoid duplicating thoughts.
                    if mtype_val == MSG_TYPE.MSG_TYPE_THOUGHT_CHUNK.value:
                        return True

                    # Warm-up / artefact-body mirrors riding on CHUNK metadata in
                    # MIXED_MODE must not leak into the plain answer stream (the
                    # dedicated warmup / artefact_chunk events already carry them).
                    if mtype_val == MSG_TYPE.MSG_TYPE_CHUNK.value and isinstance(params, dict):
                        if params.get("event_type") == "warmup" or params.get("live_artifact_chunk"):
                            return True

                    # Inline <think> tag detector for streaming chunks
                    if mtype_val in (MSG_TYPE.MSG_TYPE_CHUNK.value, MSG_TYPE.MSG_TYPE_CONTENT.value) and isinstance(chunk, str):
                        chunk_str = chunk
                        if "<think>" in chunk_str or "<thought>" in chunk_str:
                            tag = "<think>" if "<think>" in chunk_str else "<thought>"
                            parts = chunk_str.split(tag, 1)
                            if parts[0]:
                                _queue_text("chunk", parts[0])
                            in_stream_reasoning = True
                            chunk_str = parts[1]

                        if in_stream_reasoning:
                            _lt, _gt, _sl = chr(60), chr(62), chr(47)
                            _think_close = _lt + _sl + 'think' + _gt
                            _thought_close = _lt + _sl + 'thought' + _gt
                            close_tag = _think_close if _think_close in chunk_str else (_thought_close if _thought_close in chunk_str else None)
                            if close_tag:
                                parts = chunk_str.split(close_tag, 1)
                                if parts[0]:
                                    _queue_text("thought", parts[0])
                                in_stream_reasoning = False
                                if parts[1]:
                                    _queue_text("chunk", parts[1])
                                return True
                            else:
                                _queue_text("thought", chunk_str)
                                return True
                        chunk = chunk_str
                    
                    # Capture sources into local list for persistence
                    if (mtype_val == MSG_TYPE.MSG_TYPE_SOURCES_LIST.value or mtype_val == 37) and (params or chunk):
                        src_payload = params if params is not None else chunk
                        if isinstance(src_payload, list):
                            collected_sources.extend(src_payload)
                        elif isinstance(src_payload, dict):
                            collected_sources.append(src_payload)

                    # Capture forms into local list for persistence
                    form_entry = None
                    if mtype_val == MSG_TYPE.MSG_TYPE_FORM_READY.value or mtype_val == 46:
                        target_data = params if (params and isinstance(params, (dict, list))) else chunk
                        if isinstance(target_data, dict):
                            form_entry = target_data.get('form', target_data)
                        elif isinstance(target_data, list):
                            form_entry = {"id": f"form_{int(time.time()*1000)}", "title": "Interactive Form", "fields": target_data}
                        elif isinstance(target_data, str):
                            try:
                                parsed = json.loads(target_data)
                                if isinstance(parsed, dict):
                                    form_entry = parsed.get('form', parsed)
                            except Exception:
                                # Only parse if actual <field> elements are present to avoid triggering on prose mentions
                                if '<field' in target_data:
                                    f_title_match = re.search(r'title=["\']([^"\']+)["\']', target_data)
                                    f_title = f_title_match.group(1) if f_title_match else "Interactive Form"
                                    f_id_match = re.search(r'id=["\']([^"\']+)["\']', target_data)
                                    f_id = f_id_match.group(1) if f_id_match else f"form_{int(time.time()*1000)}"
                                    parsed_fields = []
                                    field_matches = re.finditer(r'<field\b([^>]*?)(?:>(.*?)<\/field>|\s*\/?>)', target_data, re.DOTALL | re.IGNORECASE)
                                    for fm in field_matches:
                                        raw_attrs = fm.group(1) or ''
                                        f_attrs = {}
                                        for k, v1, v2, v3 in re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', raw_attrs):
                                            f_attrs[k] = v1 if v1 != '' else (v2 if v2 != '' else v3)
                                        inner_opts = re.findall(r'<option[^>]*>(.*?)<\/option>', fm.group(2) or '', re.DOTALL | re.IGNORECASE)
                                        if inner_opts:
                                            f_attrs['options'] = [o.strip() for o in inner_opts if o.strip()]
                                        elif 'options' in f_attrs and isinstance(f_attrs['options'], str):
                                            f_attrs['options'] = [o.strip() for o in f_attrs['options'].split(',') if o.strip()]
                                        if f_attrs.get('name') or f_attrs.get('label'):
                                            if not f_attrs.get('name'):
                                                f_attrs['name'] = re.sub(r'[^a-z0-9_]+', '_', f_attrs.get('label', '').lower()).strip('_')
                                            parsed_fields.append(f_attrs)
                                    if parsed_fields:
                                        form_entry = {"id": f_id, "title": f_title, "fields": parsed_fields}

                        if form_entry and isinstance(form_entry, dict):
                            fields = form_entry.get('fields') or form_entry.get('form_fields')
                            # Only register the form if it contains genuine, non-empty fields
                            if fields and isinstance(fields, (list, dict)) and len(fields) > 0:
                                form_entry['fields'] = fields
                                collected_forms.append(form_entry)

                    tip = discussion_obj.get_message(discussion_obj.active_branch_id)
                    current_content_len = len(tip.content) if tip else 0

                    if mtype_val == MSG_TYPE.MSG_TYPE_CHUNK.value and first_chunk_time is None:
                        first_chunk_time = time.time()
                        ttft = (first_chunk_time - start_time) * 1000
                        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps({"type": "ttft", "content": round(ttft, 2)}) + "\n")

                    # Relay structural events if present in chunk metadata
                    if mtype_val == MSG_TYPE.MSG_TYPE_CHUNK.value and params and "type" in params:
                        main_loop.call_soon_threadsafe(stream_queue.put_nowait, json.dumps(jsonable_encoder(params)) + "\n")

                    # Never drop thought chunks; if the model emits them, always route them to the thought stream

                    thought_chunk = chunk
                    if mtype_val == MSG_TYPE.MSG_TYPE_THOUGHT_CHUNK.value and isinstance(thought_chunk, str):
                        thought_chunk = re.sub(r'^[\s\r\n]*<(?:think|thought)\b[^>]*>[\s\r\n]*', '', thought_chunk, flags=re.IGNORECASE)
                        thought_chunk = re.sub(r'[\s\r\n]*</(?:think|thought)>[\s\r\n]*$', '', thought_chunk, flags=re.IGNORECASE)

                    payload_map = {
                        MSG_TYPE.MSG_TYPE_NEW_MESSAGE.value: {"type": "new_message_id", "content": chunk},
                        MSG_TYPE.MSG_TYPE_CHUNK.value: {"type": "chunk", "content": chunk},
                        MSG_TYPE.MSG_TYPE_CONTENT.value: {"type": "chunk", "content": chunk}, 
                        MSG_TYPE.MSG_TYPE_THOUGHT_CHUNK.value: {"type": "thought", "content": thought_chunk},
                        MSG_TYPE.MSG_TYPE_STEP_START.value: {"type": "step_start", "content": chunk, "id": (params or {}).get("id"), "offset": current_content_len},
                        MSG_TYPE.MSG_TYPE_STEP_END.value: {"type": "step_end", "content": chunk, "id": (params or {}).get("id"), "status": "done", "offset": current_content_len},
                        MSG_TYPE.MSG_TYPE_TOOL_CALL.value: {"type": "tool_call", "content": params if params else {"name": chunk}, "id": (params or {}).get("id"), "offset": current_content_len},
                        MSG_TYPE.MSG_TYPE_TOOL_OUTPUT.value: {"type": "tool_output", "content": params if params else {"output": chunk}, "id": (params or {}).get("id"), "offset": current_content_len},
                        MSG_TYPE.MSG_TYPE_SOURCES_LIST.value: {"type": "sources", "content": params if params else chunk},
                        # Secondary Content Streams: Content is the text fragment, params is metadata
                        MSG_TYPE.MSG_TYPE_FORM_READY.value: {"type": "form_ready", "content": form_entry or (params if params else chunk), "discussion_id": discussion_id},
                        38: {"type": "artefact_chunk", "content": chunk, "meta": params},
                        39: {"type": "artefact_done", "content": chunk, "meta": params},
                        40: {"type": "note_chunk", "content": chunk, "meta": params},
                        41: {"type": "note_done", "content": chunk, "meta": params},
                        42: {"type": "skill_chunk", "content": chunk, "meta": params},
                        43: {"type": "skill_done", "content": chunk, "meta": params},
                        44: {"type": "widget_chunk", "content": chunk, "meta": params},
                        45: {"type": "widget_done", "content": chunk, "meta": params},
                        46: {"type": "form_ready", "content": form_entry or (params if params else chunk), "discussion_id": discussion_id},
                        47: {"type": "form_submitted", "content": params},
                        # Multi-Level Cognitive Memory Events
                        MSG_TYPE.MSG_TYPE_INFO.value: {
                            "type": "memory_update" if params and params.get("type") == "memory_update" else ("memory_dream" if params and params.get("type") == "memory_dream" else "info"),
                            "content": chunk,
                            "meta": params
                        }
                    }

                    payload = payload_map.get(mtype_val)
                    if payload:
                        # For text chunks, always guarantee type is 'chunk' and content is chunk string without alteration
                        if mtype_val == MSG_TYPE.MSG_TYPE_CHUNK.value or mtype_val == MSG_TYPE.MSG_TYPE_CONTENT.value:
                            payload = {"type": "chunk", "content": chunk}

                        # Auto-persist generated skills to permanent skills DB table
                        if mtype_val == 43: # skill_done
                            try:
                                with next(get_db()) as db_sk_session:
                                    from backend.db.models.skill import Skill as DBSkillModel
                                    sk_title = (params or {}).get("title") or (params or {}).get("name") or (chunk if isinstance(chunk, str) and len(chunk) < 100 else "AI Skill")
                                    clean_sk_name = sk_title.replace('.md', '').replace('.txt', '').strip()
                                    sk_desc = (params or {}).get("description") or f"Skill: {clean_sk_name}"
                                    sk_cat = (params or {}).get("category") or "General"
                                    sk_content = (params or {}).get("content") or ""

                                    if not sk_content and discussion_obj:
                                        art = discussion_obj.get_artefact(title=sk_title) or discussion_obj.get_artefact(title=f"{clean_sk_name}.md") or discussion_obj.get_artefact(title=clean_sk_name)
                                        if art:
                                            sk_content = art.get("content", "")

                                    if sk_content:
                                        existing_sk = db_sk_session.query(DBSkillModel).filter(
                                            DBSkillModel.owner_user_id == owner_db_user.id,
                                            DBSkillModel.name ==  clean_sk_name
                                        ).first()
                                        if existing_sk:
                                            existing_sk.content = sk_content
                                            existing_sk.description = sk_desc
                                            existing_sk.category = sk_cat
                                            existing_sk.updated_at = datetime.now()
                                        else:
                                            new_sk = DBSkillModel(
                                                name=clean_sk_name,
                                                content=sk_content,
                                                description=sk_desc,
                                                category=sk_cat,
                                                owner_user_id=owner_db_user.id
                                            )
                                            db_sk_session.add(new_sk)
                                        db_sk_session.commit()
                                        manager.send_personal_message_sync({"type": "skill_saved", "data": {"title": clean_sk_name}}, owner_db_user.id)
                            except Exception as auto_sk_err:
                                print(f"Warning: Auto-saving skill to DB: {auto_sk_err}")

                        # Ensure content is set for chunks, strictly preserving chunk type for text stream
                        if mtype_val == MSG_TYPE.MSG_TYPE_CHUNK.value or mtype_val == MSG_TYPE.MSG_TYPE_CONTENT.value:
                            payload["type"] = "chunk"
                            payload["content"] = chunk

                        # Inject discussion context for secondary streams to trigger frontend refreshes
                        if mtype_val >= 38 or (params and "processing_type" in params): 
                            payload['discussion_id'] = discussion_id

                        # Only append meaningful user-facing events to the persistent log
                        # Exclude high-frequency content fragments
                        excluded_from_history = [
                            "chunk", "thought", "new_message_id", 
                            "artefact_chunk", "note_chunk", "skill_chunk", "widget_chunk"
                        ]
                        if payload['type'] not in excluded_from_history:
                            all_events.append(payload)

                        _emit_event(payload)
                    return True

                try:
                    # Initial Image Handling
                    images_for_message = []
                    image_server_paths = json.loads(image_server_paths_json)
                    if image_server_paths and not is_resend:
                        temp_path = get_user_temp_uploads_path(current_user.username)
                        assets_path = get_user_discussion_assets_path(owner_username) / discussion_id
                        assets_path.mkdir(parents=True, exist_ok=True)
                        for temp_rel_path in image_server_paths:
                            filename = Path(temp_rel_path).name
                            if (temp_path / filename).exists():
                                persistent_filename = f"{uuid.uuid4().hex[:8]}_{filename}"
                                shutil.move(str(temp_path / filename), str(assets_path / persistent_filename))
                                b64 = base64.b64encode((assets_path / persistent_filename).read_bytes()).decode('utf-8')
                                images_for_message.append(resize_base64_image(b64, owner_db_user.max_image_width, owner_db_user.max_image_height))

                    # --- HERD MODE ---
                    herd_context = ""
                    if owner_db_user.herd_mode_enabled:
                        db_herd = next(get_db())
                        try: herd_context = process_herd_logic(owner_db_user, discussion_obj, prompt, main_loop, stream_queue, db_herd, all_events=all_events)
                        finally: db_herd.close()

                    # Final Prompt Assembly (Context only, not saved to DB user message)
                    final_prompt = prompt

                    # If the prompt is empty but we have images, default to describing them
                    if not final_prompt.strip() and images_for_message:
                        final_prompt = "Analyze this image"

                    if herd_context:
                        final_prompt += f"\n\n[Debate History]:\n{herd_context}\n\n[Final Instruction]: Synthesize the definitive answer."

                    # Core Generation Logic: 
                    # 1. Manually handle user message to keep it clean (original prompt)
                    # 2. Call chat with add_user_message=False to use final_prompt for context only
                    user_msg = None
                    if not is_resend:
                        # Standard path: User sends a NEW message
                        user_msg = discussion_obj.add_message(
                            sender=current_user.username,
                            content=prompt,
                            images=images_for_message,
                            sender_type='user',
                            parent_id=parent_message_id
                        )
                        discussion_obj.commit()
                        effective_parent_id = user_msg.id
                    else:
                        # Branching path: User clicked regenerate on an AI message
                        # We use the parent_message_id (which should be the User message ID) directly
                        effective_parent_id = parent_message_id

                    # Retrieve the user's active memory manager instance to reuse database connections
                    from backend.routers.memories import get_user_memory_manager
                    mm_instance = None
                    try:
                        mm_instance = get_user_memory_manager(owner_username)
                    except Exception as e:
                        print(f"Warning: Failed to retrieve get_user_memory_manager: {e}")

                    # Resolve vision support from the active Universal Model Profile
                    model_supports_vision = True
                    try:
                        from backend.session import get_universal_model_profile
                        db_verify = next(get_db())
                        try:
                            _, _, prof_info = get_universal_model_profile(db_verify, current_user.lollms_model_name, modality="llm")
                            if prof_info and prof_info.get('vision_enabled') is False and prof_info.get('has_vision') is False:
                                model_supports_vision = False
                        finally:
                            db_verify.close()
                    except Exception as vision_ex:
                        print(f"Warning: Failed to parse vision support profile, defaulting to True: {vision_ex}")

                    # Align the client's vision flags with the resolved profile so
                    # lollms_client's inject_tool_images_for_vlm (which short-circuits
                    # on ``client.llm.supports_vision``) actually injects the images
                    # a tool returned. Without this the app companion's
                    # capture_app_screenshot answer is just base64 in a JSON blob and
                    # a vision model never sees the rendering it asked for.
                    try:
                        _llm_binding = getattr(lc, "llm", None)
                        if model_supports_vision:
                            for _vtarget in (lc, _llm_binding):
                                if _vtarget is None:
                                    continue
                                try:
                                    setattr(_vtarget, "supports_vision", True)
                                    setattr(_vtarget, "vision_enabled", True)
                                except Exception:
                                    pass
                    except Exception as _vision_align_ex:
                        print(f"Warning: vision flag alignment failed: {_vision_align_ex}")

                    chat_extra_kwargs = {}

                    # The end-tag requirement is a hard contract, not an optional
                    # extra: generation must NEVER finish a turn the model did not
                    # explicitly terminate with an end tag. Drop any stray override
                    # so `**chat_extra_kwargs` below can neither shadow nor collide
                    # with the explicit `enforce_end_tag=True` argument.
                    chat_extra_kwargs.pop("enforce_end_tag", None)

                    if effective_temp is not None:
                        chat_extra_kwargs["temperature"] = effective_temp

                    if not is_think_on:
                        chat_extra_kwargs["chat_template_kwargs"] = {"thinking": False}
                        chat_extra_kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

                    # Admin-only model-profile management tools: let an administrator
                    # drive profiles and run declared binding commands from chat.
                    # The factory returns {} for non-admins, so this is a no-op there.
                    try:
                        from backend.generation.model_profile_tools import build_model_profile_tools

                        agentic_tools.update(build_model_profile_tools(db, owner_db_user))
                    except Exception as _mp_err:
                        ASCIIColors.warning(f"[model_profile_tools] unavailable: {_mp_err}")

                    result = {}
                    try:
                        result = discussion_obj.chat(
                            user_message=final_prompt, 
                            personality=active_personality,
                            branch_tip_id=effective_parent_id,
                            images=images_for_message,
                            streaming_callback=llm_callback, 

                            think=is_think_on,
                            thinking=is_think_on,
                            reasoning_activation=is_think_on,
                            reasoning_effort=resolved_effort if is_think_on else None,
                            thinking_effort=resolved_effort if is_think_on else None,
                            reasoning_summary=owner_db_user.reasoning_summary,

                            max_nb_rounds=effective_max_rounds,
                            add_user_message=False,

                            enable_image_generation=owner_db_user.image_generation_enabled,
                            enable_image_editing=owner_db_user.image_editing_enabled,
                            auto_activate_artefacts=owner_db_user.auto_activate_artefacts,
                            enable_show_tools=True,
                            enable_extract_artefact=True,
                            enable_final_answer=True,
                            enable_repl_tools=True,
                            enable_inline_widgets=owner_db_user.inline_widgets_enabled,
                            enable_notes=owner_db_user.note_generation_enabled,
                            enable_skills=owner_db_user.skills_building_enabled,
                            enable_forms=owner_db_user.form_building_enabled,
                            
                            enable_powerpoint=owner_db_user.powerpoint_enabled,
                            enable_word=owner_db_user.word_enabled,
                            enable_excel=owner_db_user.excel_enabled,
                            enable_pptx_builder=owner_db_user.enable_pptx_builder,
                            enable_powerbi=owner_db_user.enable_powerbi,
                            enable_outlook=owner_db_user.enable_outlook,
                            
                            enable_silent_artefact_explanation=True,
                            enable_artefacts=owner_db_user.artefacts_enabled,
                            enable_books=owner_db_user.enable_books,

                            # Memory subsystem
                            memory_manager=mm_instance,
                            enable_memory=owner_db_user.memory_enabled,
                            enable_auto_dream=owner_db_user.auto_memory_enabled,
                            enable_deep_memory_pulling=bool(owner_db_user.enable_deep_memory_pulling and owner_db_user.memory_enabled),
                            enable_episodic_memory=bool(owner_db_user.enable_episodic_memory and owner_db_user.memory_enabled),

                            # Knowledge / context hydration
                            prehydrate_rag=owner_db_user.prehydrate_rag,
                            enable_data_tools=owner_db_user.enable_data_tools,
                            compact_workspace_tree=owner_db_user.compact_workspace_tree,

                            # Code / tools (security-sensitive — gated with confirm handler where relevant)
                            enable_code_execution=owner_db_user.enable_code_execution,
                            allow_dynamic_tools=owner_db_user.allow_dynamic_tools,
                            enable_vlm_query=owner_db_user.enable_vlm_query,
                            enable_computer_use=owner_db_user.enable_computer_use,
                            enable_pdf=owner_db_user.enable_pdf,
                            enable_toolset_editing=owner_db_user.enable_toolset_editing,
                            enable_skill_editing=owner_db_user.enable_skill_editing,
                            enable_toolsmith=owner_db_user.enable_toolsmith,
                            enable_skillmaker=owner_db_user.enable_skillmaker,

                            # Media generation (TTV / TTM / TTS-gated)
                            enable_generate_video=owner_db_user.enable_generate_video,
                            enable_edit_video=owner_db_user.enable_edit_video,
                            enable_generate_music=owner_db_user.enable_generate_music,
                            enable_edit_music=owner_db_user.enable_edit_music,
                            enable_synthesize_speech=owner_db_user.enable_synthesize_speech,
                            enable_stt=owner_db_user.enable_stt,

                            # Vision. `suppress_images` is the user's preference for
                            # CONVERSATION images; on an app project it must not
                            # also blind the companion to the preview it explicitly
                            # screenshots to debug its own rendering.
                            suppress_images=(
                                False if _is_app_discussion and model_supports_vision
                                else bool((not model_supports_vision) or owner_db_user.suppress_images)
                            ),

                            # Orchestration / advanced
                            orchestrator_mode=owner_db_user.orchestrator_mode,
                            dynamic_effort=owner_db_user.dynamic_effort,
                            list_available_models=owner_db_user.list_available_models,

                            # Diagnostics / streaming verbosity
                            enable_in_message_status=owner_db_user.enable_in_message_status,
                            enable_specialized_events_stream=True,
                            forward_artefact_chunks=owner_db_user.forward_artefact_chunks,
                            clean_reasoning_at_save=owner_db_user.clean_reasoning_at_save,
                            verbose=owner_db_user.verbose,
                            debug=owner_db_user.debug,
                            debug_export=owner_db_user.debug_export,

                            event_mode=EventMode.MIXED_MODE,
                            # Always force the end-tag requirement (Apps Studio and all
                            # discussions): the turn loop keeps going until the model
                            # emits an explicit end tag, never ending mid-generation on
                            # a bare text-only round.
                            enforce_end_tag=True,
                            
                            **chat_extra_kwargs
                        )
                    finally:
                        discussion_obj.commit()

                    ai_msg = result.get('ai_message')
                    if ai_msg:
                        ttft = (first_chunk_time - start_time) * 1000 if first_chunk_time else 0
                        if ai_msg.tokens:
                            tps = (ai_msg.tokens - 1) / (time.time() - first_chunk_time) if first_chunk_time and ai_msg.tokens > 1 else 0
                        else:
                            tps = -1

                        ai_msg.set_metadata_item('ttft', round(ttft, 2), discussion_obj)
                        ai_msg.set_metadata_item('tps', round(tps, 2), discussion_obj)

                        lib_events = ai_msg.metadata.get('events', [])
                        combined_events = all_events + lib_events
                        ai_msg.set_metadata_item('events', combined_events, discussion_obj)

                        existing_forms = ai_msg.metadata.get('forms', []) if (ai_msg and ai_msg.metadata) else []
                        if not isinstance(existing_forms, list):
                            existing_forms = []

                        all_forms_combined = []
                        seen_fids = set()
                        for f in (collected_forms + existing_forms + (result.get('forms') or []) + (getattr(ai_msg, 'forms', []) or [])):
                            if isinstance(f, dict):
                                fid = f.get('id') or f.get('form_id') or f.get('title')
                                if fid and fid not in seen_fids:
                                    seen_fids.add(fid)
                                    all_forms_combined.append(f)
                                elif not fid:
                                    all_forms_combined.append(f)

                        if all_forms_combined:
                            ai_msg.set_metadata_item('forms', all_forms_combined, discussion_obj)
                            collected_forms[:] = all_forms_combined

                        # Record generation metric attributed to the CONSUMING
                        # user (current_user), never the discussion owner. On a
                        # shared discussion the owner merely granted access; the
                        # tokens were burned by the acting user, so crediting the
                        # owner produced inflated owner stats and starved the
                        # actor's quota accounting.
                        estimated_prompt_tokens = len(final_prompt) // 4 if final_prompt else 0
                        record_generation_metric(
                            db=None,
                            user_id=current_user.id,
                            username=current_user.username,
                            model_name=ai_msg.model_name or current_user.lollms_model_name or "unknown",
                            binding_name=ai_msg.binding_name or binding_alias,
                            prompt_tokens=estimated_prompt_tokens,
                            completion_tokens=ai_msg.tokens or 0,
                            source="chat"
                        )

                        # Merge sources from:
                        # 1. result["sources"] (pre-hydrated RAG sources)
                        # 2. ai_msg.metadata["sources"] (agentic RAG tool sources)
                        # 3. collected_sources (stream callback sources)
                        result_sources = result.get('sources', []) if isinstance(result.get('sources'), list) else []
                        rag_sources = result.get('rag_sources', []) if isinstance(result.get('rag_sources'), list) else []
                        lib_sources = ai_msg.metadata.get('sources', []) if isinstance(ai_msg.metadata.get('sources'), list) else []
                        msg_direct_sources = getattr(ai_msg, 'sources', []) if isinstance(getattr(ai_msg, 'sources', []), list) else []

                        content_fallback_keys = (
                            'chunk_text', 'text', 'full_text', 'body',
                            'chunk_content', 'snippet', 'text_snippet',
                            'preview', 'passage', 'excerpt', 'body_text'
                        )

                        unique_sources = []
                        seen_source_positions = {}
                        for s in result_sources + rag_sources + collected_sources + lib_sources + msg_direct_sources:
                            if isinstance(s, str):
                                s = {"title": s, "source": s, "content": s}
                            if not isinstance(s, dict):
                                continue

                            # Normalize: ensure 'content' always carries the text body,
                            # whichever payload key the producing channel used
                            if not s.get('content'):
                                for ck in content_fallback_keys:
                                    if s.get(ck):
                                        s['content'] = str(s[ck])
                                        break
                                else:
                                    s['content'] = ''

                            # Normalize: guarantee a human-readable title even for raw
                            # safe_store entries leaking through library channels
                            if not s.get('title'):
                                file_path = s.get('file_path')
                                meta = s.get('metadata') if isinstance(s.get('metadata'), dict) else {}
                                s['title'] = (
                                    s.get('name')
                                    or (Path(str(file_path)).name if file_path else None)
                                    or meta.get('title')
                                    or s.get('source')
                                    or "Document Chunk"
                                )

                            key = s.get('source') or s.get('title') or str(s.get('content', ''))[:30]
                            if not key:
                                continue

                            existing_pos = seen_source_positions.get(key)
                            if existing_pos is None:
                                s['index'] = len(unique_sources) + 1
                                seen_source_positions[key] = len(unique_sources)
                                unique_sources.append(s)
                            elif len(str(s.get('content') or '')) > len(str(unique_sources[existing_pos].get('content') or '')):
                                # Richest wins: upgrade the stored copy in place when a later
                                # channel carries the same source with a fuller text body
                                s['index'] = unique_sources[existing_pos].get('index', existing_pos + 1)
                                unique_sources[existing_pos] = s
                            else:
                                existing = unique_sources[existing_pos]
                                for merge_key in ('metadata', 'score'):
                                    if not existing.get(merge_key) and s.get(merge_key):
                                        existing[merge_key] = s[merge_key]

                        empty_content_count = sum(1 for s in unique_sources if not s.get('content'))
                        if empty_content_count:
                            ASCIIColors.warning(f"Source merge coverage: {len(unique_sources) - empty_content_count}/{len(unique_sources)} sources carry text content.")

                        ai_msg.set_metadata_item('sources', unique_sources, discussion_obj)
                        ai_msg.sources = unique_sources

                        # Emit sources list to frontend stream if available
                        if unique_sources:
                            main_loop.call_soon_threadsafe(
                                stream_queue.put_nowait,
                                json.dumps(jsonable_encoder({"type": "sources", "content": unique_sources})) + "\n"
                            )

                        # Sync generated artefacts (images, slides, documents) to the workspace
                        # and broadcast the refreshed data zones to the frontend panel.
                        try:
                            touched_artefacts = result.get('artefacts') if isinstance(result.get('artefacts'), list) else []
                            synced_titles = sync_artefacts_to_workspace(discussion_obj, touched_artefacts)
                            discussion_obj.commit()
                            if synced_titles:
                                dz_payload = build_data_zones_sync_payload(
                                    discussion_obj, owner_db_user, discussion_id, synced_titles
                                )
                                manager.send_personal_message_sync(
                                    {"type": "data_zone_synced", "data": dz_payload},
                                    current_user.id
                                )
                        except Exception as sync_err:
                            print(f"Warning: post-generation artefact sync failed: {sync_err}")

                    def msg_to_out(m): 
                        if not m: return None
                        meta = m.metadata or {}
                        thoughts_val = getattr(m, 'thoughts', None) or meta.get('thoughts') or meta.get('reasoning_content')

                        # Extract embedded <think>...</think> from content if thoughts_val is not set
                        if not thoughts_val and m.content and ('<think>' in m.content or '<thought>' in m.content):
                            think_match = re.search(r'<(?:think|thought)>([\s\S]*?)</(?:think|thought)>', m.content, re.IGNORECASE)
                            if think_match:
                                thoughts_val = think_match.group(1).strip()
                                m.content = re.sub(r'<(?:think|thought)>[\s\S]*?</(?:think|thought)>', '', m.content, flags=re.IGNORECASE).strip()

                        if explicit_thinking is False:
                            thoughts_val = None
                            meta.pop('thoughts', None)
                            meta.pop('reasoning_content', None)
                            if m.content and ('<think>' in m.content or '<thought>' in m.content):
                                m.content = re.sub(r'<(?:think|thought)>[\s\S]*?</(?:think|thought)>', '', m.content, flags=re.IGNORECASE).strip()
                        elif thoughts_val and isinstance(thoughts_val, str):
                            thoughts_val = re.sub(r'^[\s\r\n]*<(?:think|thought)\b[^>]*>[\s\r\n]*', '', thoughts_val, flags=re.IGNORECASE).strip()
                            thoughts_val = re.sub(r'[\s\r\n]*</(?:think|thought)>[\s\r\n]*$', '', thoughts_val, flags=re.IGNORECASE).strip()

                        if thoughts_val and 'thoughts' not in meta:
                            meta['thoughts'] = thoughts_val
                        return {
                            "id": m.id, 
                            "sender": m.sender, 
                            "content": m.content, 
                            "metadata": meta, 
                            "thoughts": thoughts_val,
                            "sources": meta.get('sources', []),
                            "events": meta.get('events', []),
                            "forms": meta.get('forms') or getattr(m, 'forms', []),
                            "sender_type": m.sender_type, 
                            "image_references": [
                                i if (isinstance(i, str) and (i.startswith('data:image/') or i.startswith('http://') or i.startswith('https://') or i.startswith('/api/')))
                                else f"data:image/png;base64,{i}"
                                for i in (m.images or [])
                            ]
                        }

                    effective_user_msg = result.get('user_message') or user_msg

                    # Re-fetch versioned artefacts dynamically for local UI rehydration
                    current_artefacts = [
                        {
                            "title": art["title"],
                            "version": art["version"],
                            "artefact_type": art.get("type", "document"),
                            "is_loaded": art.get("active", False)
                        }
                        for art in discussion_obj.list_artefacts()
                    ]

                    finalize_payload = {
                        "type": "finalize",
                        "data": {
                            "user_message": msg_to_out(effective_user_msg), 
                            "ai_message": msg_to_out(ai_msg)
                        },
                        "discussion": {
                            "id": discussion_id,
                            "artefacts": current_artefacts,
                            "active_tools": active_tools_list
                        }
                    }

                    current_title = (discussion_obj.metadata or {}).get('title', '')
                    is_placeholder_title = (
                        not current_title 
                        or current_title.startswith("New Discussion") 
                        or current_title.startswith("Discussion ") 
                        or current_title == "Untitled"
                    )

                    # Auto-title on first conversation turn or when requested by user settings
                    if is_placeholder_title or current_user.auto_title:
                        new_title = None
                        try:
                            new_title = discussion_obj.auto_title()
                        except Exception as e:
                            print(f"Warning: auto_title() failed: {e}")

                        if not new_title or new_title.startswith("New Discussion") or new_title.startswith("Discussion "):
                            clean_prompt = re.sub(r'[*#_`~>\[\]()]', '', prompt).strip().split('\n')[0]
                            if clean_prompt:
                                new_title = clean_prompt[:40].strip() + ("..." if len(clean_prompt) > 40 else "")

                        if new_title:
                            discussion_obj.set_metadata_item('title', new_title)
                            discussion_obj.commit()
                            finalize_payload["new_title"] = new_title

                            manager.send_personal_message_sync({
                                "type": "discussion_updated",
                                "data": {
                                    "discussion_id": discussion_id,
                                    "title": new_title
                                }
                            }, current_user.id)

                    _flush_text_bulk()
                    _push(finalize_payload)

                except Exception as e:
                    trace_exception(e)
                    error_str = str(e)
                    if "connection" in error_str.lower() or "disconnected" in error_str.lower() or "broken pipe" in error_str.lower():
                        evict_client_from_registry(lc, current_user.username)
                    if "tag_start_idx" in error_str:
                        error_str = "A streaming buffer sync issue occurred while parsing tool tags. The partial turn was preserved."
                    _flush_text_bulk()
                    _push({"type": "error", "content": error_str})
                finally:
                    _flush_text_bulk()
                    if stop_event.is_set():
                        cancel_client_generation(lc)
                    else:
                        reset_client_state(lc)
                    user_sessions.get(current_user.username, {}).get("active_generation_control", {}).pop(discussion_id, None)
                    manager.send_personal_message_sync({
                        "type": "generation_status",
                        "data": {"discussion_id": discussion_id, "is_generating": False}
                    }, current_user.id)
                    main_loop.call_soon_threadsafe(stream_queue.put_nowait, None)
            
            try:
                watcher_task = asyncio.ensure_future(watch_disconnect())
                main_loop.run_in_executor(executor, blocking_call)
                while True:
                    item = await stream_queue.get()
                    if item is None: break
                    yield item
            finally:
                if watcher_task and not watcher_task.done():
                    watcher_task.cancel()
                    try:
                        await watcher_task
                    except asyncio.CancelledError:
                        pass

        return StreamingResponse(stream_generator(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.post("/{discussion_id}/stop_generation", status_code=200)
    async def stop_discussion_generation(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user)):
        username = current_user.username
        stop_event = user_sessions.get(username, {}).get("active_generation_control", {}).get(discussion_id)

        if stop_event and isinstance(stop_event, threading.Event):
            stop_event.set()

        # Fast-fail cancel: touch only already-cached clients so the Stop button
        # never blocks behind a cold model build. The stop_event set above is
        # the primary cancellation signal.
        try:
            clients_cache = (user_sessions.get(username) or {}).get("lollms_clients_cache", {})
            for cached_lc in list(clients_cache.values()):
                try:
                    cancel_client_generation(cached_lc)
                except Exception as inner:
                    print(f"Warning: cancel_client_generation failed: {inner}")
        except Exception as e:
            print(f"Warning: Failed to enumerate cached clients for cancel: {e}")

        return {"message": "Stop signal sent."}
