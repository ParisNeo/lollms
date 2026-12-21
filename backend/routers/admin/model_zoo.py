
# backend/routers/admin/model_zoo.py
"""Hardware-aware Model Zoo admin API.

Thin REST surface over ``lollms_client.LocalModelInstaller`` — the same
unified installer used by the CLI setup wizard and the lollms-code GUI.
Exposes the detected ``HardwareProfile``, the catalogue (with hardware-adapted
launch configs and a ``fits`` flag), the recommended entry per modality, the
progressive-disclosure install plan, and an install task that streams stage
progress through the task manager.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ascii_colors import trace_exception

from backend.models import TaskInfo, UserAuthDetails
from backend.session import get_current_admin_user
from backend.task_manager import task_manager, Task

model_zoo_router = APIRouter()

SUPPORTED_MODALITIES = ("llm", "tti", "tts", "stt", "ttv", "ttm")


class ModelZooInstallRequest(BaseModel):
    """Install target: canonical ``ModelEntry.id`` (preferred) or filename."""

    entry_id: str
    install_runtime: bool = True
    download: bool = True


def _build_installer():
    """Instantiates the shared installer (auto-detects this host's hardware)."""
    from lollms_client import LocalModelInstaller

    return LocalModelInstaller()


def _hardware_payload(installer) -> Dict[str, Any]:
    hw = installer.hardware
    return {
        "vram_gb": getattr(hw, "vram_gb", None),
        "system_ram_gb": getattr(hw, "system_ram_gb", None),
        "unified_memory": getattr(hw, "unified_memory", False),
        "effective_gpu_budget_gb": getattr(hw, "effective_gpu_budget_gb", None),
        "gpu_name": getattr(hw, "gpu_name", None),
        "has_cuda": getattr(hw, "has_cuda", False),
        "platform": getattr(hw, "platform", None),
        "tier": hw.tier_label() if hasattr(hw, "tier_label") else None,
        "summary": getattr(hw, "summary", None),
    }


def _resolve_entry(installer, entry_id: str, modality: Optional[str] = None):
    """Finds a catalogue entry by canonical id, then by filename fallback."""
    entries = installer.list(modality=modality)
    for entry in entries:
        if entry.id == entry_id:
            return entry
    needle = entry_id.strip().lower()
    for entry in entries:
        names = [entry.id, entry.title, entry.family]
        names.extend(a.filename for a in entry.artifacts)
        if any(needle in str(n).lower() for n in names if n):
            return entry
    return None


@model_zoo_router.get("/model-zoo/hardware")
def get_model_zoo_hardware(
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Returns the hardware profile the zoo adapts its entries to."""
    try:
        installer = _build_installer()
        return _hardware_payload(installer)
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Hardware detection failed: {e}")


@model_zoo_router.get("/model-zoo/entries")
def list_model_zoo_entries(
    modality: Optional[str] = Query(None, description="llm | tti | tts | stt | ttv | ttm"),
    only_fitting: bool = Query(False, description="Only models fitting this machine"),
    capabilities: Optional[str] = Query(
        None, description="Comma-separated capability filter (vision, tools, reasoning, coding, moe)"
    ),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Lists the live zoo catalogue, hardware-adapted, with the recommended id."""
    if modality and modality not in SUPPORTED_MODALITIES:
        raise HTTPException(status_code=400, detail=f"Unsupported modality '{modality}'.")
    try:
        installer = _build_installer()
        caps = [c.strip() for c in (capabilities or "").split(",") if c.strip()]
        entries = installer.list(
            modality=modality,
            only_fitting=only_fitting,
            capabilities=caps or None,
        )
        recommended = installer.recommend(modality or "llm")
        return {
            "hardware": _hardware_payload(installer),
            "modality": modality,
            "total": len(entries),
            "recommended_id": recommended.id if recommended else None,
            "entries": [entry.to_dict() for entry in entries],
        }
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Model zoo listing failed: {e}")


@model_zoo_router.get("/model-zoo/plan")
def get_model_zoo_install_plan(
    entry_id: str = Query(..., description="Canonical ModelEntry.id"),
    modality: Optional[str] = Query(None),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Progressive-disclosure plan: what installing this entry will do."""
    try:
        installer = _build_installer()
        entry = _resolve_entry(installer, entry_id, modality)
        if entry is None:
            raise HTTPException(status_code=404, detail="Model zoo entry not found.")
        return installer.plan(entry).to_dict()
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Plan generation failed: {e}")


def _install_zoo_entry_task(
    task: Task,
    entry_id: str,
    modality: Optional[str],
    install_runtime: bool,
    download: bool,
):
    task.log(f"Resolving zoo entry '{entry_id}'…")
    task.set_progress(2)
    try:
        installer = _build_installer()
        entry = _resolve_entry(installer, entry_id, modality)
        if entry is None:
            raise Exception(f"Model zoo entry '{entry_id}' not found in the catalogue.")

        task.log(f"Installing {entry.title} (~{entry.size_gb or 0:.1f} GB) for {entry.modality.upper()}.")
        config_map: Dict[str, str] = {}

        def on_progress(event: dict) -> None:
            stage = event.get("stage") or "install"
            message = event.get("message") or ""
            percent = event.get("percent")
            if message:
                task.log(f"[{stage}] {message}")
            if isinstance(percent, (int, float)):
                task.set_progress(max(0, min(100, float(percent))))

        for event in installer.install(
            entry,
            config_map=config_map,
            install_runtime=install_runtime,
            download=download,
            progress_callback=on_progress,
        ):
            if event.get("error"):
                task.log(f"Stage '{event.get('stage')}' reported: {event.get('message')}", "ERROR")
                if event["error"] in ("download_failed",):
                    raise Exception(event.get("message") or "Download failed.")

        task.log("Model installed successfully.")
        task.set_progress(100)
        return {"status": "success", "entry_id": entry.id, "config": config_map}
    except Exception as e:
        task.log(f"Zoo installation failed: {e}", "ERROR")
        trace_exception(e)
        raise


@model_zoo_router.post("/model-zoo/install", response_model=TaskInfo, status_code=202)
def install_model_zoo_entry(
    payload: ModelZooInstallRequest,
    modality: Optional[str] = Query(None),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
):
    """Installs an entry (runtime + weights + projector + profile) as a task."""
    task = task_manager.submit_task(
        name=f"Install zoo model {payload.entry_id}",
        target=_install_zoo_entry_task,
        args=(
            payload.entry_id,
            modality,
            payload.install_runtime,
            payload.download,
        ),
        description=f"Installing '{payload.entry_id}' from the model zoo",
        owner_username=current_admin.username,
    )
    return task
