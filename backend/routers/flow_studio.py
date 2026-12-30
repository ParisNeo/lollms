import base64
import copy
import io
import json
import re
import traceback
import uuid
import zipfile
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.flow import Flow as DBFlow, FlowNodeDefinition as DBFlowNodeDefinition
from backend.db.models.user import User as DBUser
from backend.flow_templates import (
    build_template_graph,
    get_template_meta,
    list_templates,
)
from backend.models.flow import (
    FlowCreate,
    FlowExecuteRequest,
    FlowInstantiateRequest,
    FlowNodeDefCreate,
    FlowNodeDefPublic,
    FlowOutputItem,
    FlowOutputsZipRequest,
    FlowPublic,
    FlowTemplatePublic,
    FlowUpdate,
)
from backend.security import send_generic_email, _convert_html_to_text
from backend.session import get_current_active_user, get_current_admin_user, build_lollms_client_from_params
from backend.models import UserAuthDetails, TaskInfo
from backend.task_manager import task_manager, Task
from backend.flow_engine import FlowEngine
from backend.settings import settings

router = APIRouter(prefix="/api/flows", tags=["Flow Studio"])

# --- Models for Code Gen/Test ---
class GenerateCodeRequest(BaseModel):
    prompt: str
    current_inputs: Optional[List[Dict[str, Any]]] = None 
    current_outputs: Optional[List[Dict[str, Any]]] = None

class TestCodeRequest(BaseModel):
    code: str
    inputs: Dict[str, Any]
    requirements: List[str] = []

# --- Flow Definitions (Nodes) ---

@router.get("/nodes", response_model=List[FlowNodeDefPublic])
def list_node_definitions(
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    return db.query(DBFlowNodeDefinition).all()

@router.post("/nodes", response_model=FlowNodeDefPublic)
def create_node_definition(
    def_data: FlowNodeDefCreate,
    current_user: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBFlowNodeDefinition).filter(DBFlowNodeDefinition.name == def_data.name).first():
        raise HTTPException(status_code=400, detail="Node type name already exists")

    # Dual-Layer Security Audit (AST + Cognitive AI Review)
    from backend.security import verify_custom_node_code
    lc = build_lollms_client_from_params(current_user.username)
    is_safe, error_msg = verify_custom_node_code(def_data.code, lc)
    if not is_safe:
        raise HTTPException(status_code=400, detail=f"Security Rejection: {error_msg}")

    new_def = DBFlowNodeDefinition(**def_data.model_dump())
    db.add(new_def)
    db.commit()
    db.refresh(new_def)
    return new_def

@router.put("/nodes/{node_id}", response_model=FlowNodeDefPublic)
def update_node_definition(
    node_id: str,
    def_data: FlowNodeDefCreate,
    current_user: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    node = db.query(DBFlowNodeDefinition).filter(DBFlowNodeDefinition.id == node_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="Node definition not found")

    # Dual-Layer Security Audit (AST + Cognitive AI Review)
    from backend.security import verify_custom_node_code
    lc = build_lollms_client_from_params(current_user.username)
    is_safe, error_msg = verify_custom_node_code(def_data.code, lc)
    if not is_safe:
        raise HTTPException(status_code=400, detail=f"Security Rejection: {error_msg}")

    for field, value in def_data.model_dump().items():
        setattr(node, field, value)

    db.commit()
    db.refresh(node)
    return node

@router.delete("/nodes/{node_id}")
def delete_node_definition(
    node_id: str,
    current_user: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    node = db.query(DBFlowNodeDefinition).filter(DBFlowNodeDefinition.id == node_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="Node definition not found")
    db.delete(node)
    db.commit()
    return {"message": "Node definition deleted"}

@router.post("/nodes/{node_id}/flag")
def flag_node_as_unsafe(
    node_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    node = db.query(DBFlowNodeDefinition).filter(DBFlowNodeDefinition.id == node_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="Node definition not found")

    # Retrieve all system administrators
    admins = db.query(DBUser).filter(DBUser.is_admin == True).all()
    if not admins:
        raise HTTPException(status_code=500, detail="No system administrators configured to receive the security alert.")

    # Construct the security alert email
    subject = f"⚠️ SECURITY ALERT: Custom Node '{node.label}' Flagged as UNSAFE"
    body = f"""
    <p>Hello Administrator,</p>
    <p>An active user (<b>{current_user.username}</b>) has flagged the following custom node definition in the system as <b>UNSAFE / MALICIOUS</b>:</p>
    <ul>
        <li><b>Node ID:</b> {node.id}</li>
        <li><b>Node Name/Type:</b> {node.name}</li>
        <li><b>Node Label:</b> {node.label}</li>
        <li><b>Category:</b> {node.category}</li>
        <li><b>Description:</b> {node.description}</li>
    </ul>
    <p><b>CRITICAL SECURITY WARNING:</b> Since only administrators are authorized to publish custom node definitions, a user-flagged malicious node indicates a high probability of **compromise on one of your administrative accounts** or un-vetted third-party import.</p>
    <p>Please review the node's source code immediately in the Flow Studio admin panel or directly in the database. If necessary, delete the node or deactivate compromised accounts.</p>
    <p>This is an automated security broadcast from your LoLLMs instance.</p>
    """

    email_sent_count = 0
    text_content = _convert_html_to_text(body)
    for admin in admins:
        if admin.email:
            try:
                send_generic_email(
                    admin.email, 
                    subject, 
                    body, 
                    background_color="#fff1f0", # Light red alert tint
                    send_as_text=False
                )
                email_sent_count += 1
            except Exception as e:
                print(f"Failed to send security alert to admin {admin.username}: {e}")

    return {"message": "Node successfully flagged. Security alerts have been dispatched to system administrators.", "admins_notified": email_sent_count}

# --- Code Generation & Debugging ---

def extract_json_from_text(text: str):
    """Attempts to find and parse JSON object from text."""
    try: return json.loads(text)
    except json.JSONDecodeError: pass
    match = re.search(r'```json\s*(\{.*?\})\s*```', text, re.DOTALL)
    if match:
        try: return json.loads(match.group(1))
        except: pass
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1:
        try: return json.loads(text[start:end+1])
        except: pass
    return None

@router.post("/generate_code")
def generate_node_design(
    req: GenerateCodeRequest,
    current_user: UserAuthDetails = Depends(get_current_admin_user)
):
    client = build_lollms_client_from_params(current_user.username)
    supported_types = "string, int, float, boolean, image, node_ref, model_selection, list, any"
    
    system_prompt = f"""You are an expert Python developer for the Lollms Flow Studio.
Design a custom node based on the user's description.
Output a single valid JSON object.

### JSON Structure
{{
  "name": "snake_case_id",
  "label": "Human Label",
  "category": "General | AI Generation | Video | Audio | Transformers | Logic",
  "description": "Short description",
  "color": "Tailwind bg and border classes",
  "inputs": [ {{ "name": "var", "type": "valid_type" }} ],
  "outputs": [ {{ "name": "var", "type": "valid_type" }} ],
  "requirements": ["list", "of", "pip", "packages"],
  "code": "Python code string"
}}

### Code Requirements
- Class: `CustomNode`
- Method: `def execute(self, inputs, context):`
- `context.lollms_client`: Access to AI.
- `context.get_client(model_name=None)`: Get client for specific model.

IMPORTANT: Respond ONLY with JSON.
"""
    user_prompt = f"Design a node that: {req.prompt}"
    generated_text = client.generate_text(user_prompt, system_prompt=system_prompt, max_new_tokens=2048)
    data = extract_json_from_text(generated_text)
    if not data:
        raise HTTPException(status_code=500, detail="AI failed to generate valid JSON.")
    return data


@router.post("/test_code")
def test_node_code(
    req: TestCodeRequest,
    current_user: UserAuthDetails = Depends(get_current_admin_user)
):
    # Dual-Layer Security Audit (AST + Cognitive AI Review)
    from backend.security import verify_custom_node_code
    lc = build_lollms_client_from_params(current_user.username)
    is_safe, error_msg = verify_custom_node_code(req.code, lc)
    if not is_safe:
        return {"status": "error", "error": f"Security Rejection: {error_msg}"}

    try:
        # Handle Requirements
        import pipmaster
        for r in req.requirements:
            if not pipmaster.is_installed(r):
                pipmaster.install(r)

        local_scope = {}
        try:
            exec(req.code, {"__builtins__": {}}, local_scope)
        except Exception as e:
            return {"status": "error", "error": f"Compilation Error: {str(e)}", "traceback": traceback.format_exc()}
        
        NodeClass = local_scope.get("CustomNode")
        if not NodeClass:
            return {"status": "error", "error": "Class 'CustomNode' not found."}
            
        class MockContext:
            def __init__(self, user):
                self.username = user
                self.lollms_client = build_lollms_client_from_params(user)
            def get_client(self, model_name=None): return self.lollms_client

        node_instance = NodeClass()
        try:
            result = node_instance.execute(req.inputs, MockContext(current_user.username))
            return {"status": "success", "output": result} 
        except Exception as e:
            return {"status": "error", "error": f"Runtime Error: {str(e)}", "traceback": traceback.format_exc()}
    except Exception as e:
        return {"status": "error", "error": f"System Error: {str(e)}"}

# --- Output downloads ---

_MIME_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/ogg": "ogg",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


def _decode_data_url(data_url: str) -> bytes:
    """Decode a ``data:<mime>;base64,<payload>`` URL into raw bytes."""
    if not data_url:
        return b""
    header, sep, payload = data_url.partition(",")
    if not sep:
        payload = data_url
    return base64.b64decode(payload)


def _ext_for_data_url(data_url: str) -> str:
    match = re.match(r"^data:([^;,]+)", data_url or "")
    mime = (match.group(1).lower() if match else "")
    return _MIME_EXTENSIONS.get(mime, "bin")


@router.post("/outputs/zip")
def download_outputs_zip(
    payload: FlowOutputsZipRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Bundle a flow run's outputs (data URLs) into a downloadable zip archive."""
    if not payload.items:
        raise HTTPException(status_code=400, detail="No items to package.")
    if len(payload.items) > 200:
        raise HTTPException(status_code=400, detail="Too many items (max 200).")

    safe_base = re.sub(r"[^A-Za-z0-9_\-]+", "_", payload.base_name or "results").strip("_") or "results"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, item in enumerate(payload.items, start=1):
            raw = _decode_data_url(item.data_url)
            if not raw:
                continue
            ext = _ext_for_data_url(item.data_url)
            name = re.sub(r"[^A-Za-z0-9_\-]+", "_", item.name or f"item_{index}").strip("_") or f"item_{index}"
            archive.writestr(f"{name}.{ext}", raw)

    buffer.seek(0)
    filename = f"{safe_base}.zip"
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

# --- Text extraction for file uploads ---

_MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
_TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".rst"}


def _extract_pdf_text(raw: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            raise HTTPException(status_code=415, detail="PDF support unavailable (pypdf not installed).")
    reader = PdfReader(io.BytesIO(raw))
    return "\n".join((page.extract_text() or "") for page in reader.pages).strip()


def _extract_docx_text(raw: bytes) -> str:
    try:
        import docx  # python-docx
    except ImportError:
        raise HTTPException(status_code=415, detail="DOCX support unavailable (python-docx not installed).")
    document = docx.Document(io.BytesIO(raw))
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts).strip()


@router.post("/extract_text")
async def extract_text_from_upload(
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Extract plain text from an uploaded document (txt/md/csv/json/pdf/docx)."""
    filename = (file.filename or "upload").lower()
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(raw) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 5 MB).")

    suffix = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
    try:
        if suffix == ".pdf":
            text = _extract_pdf_text(raw)
        elif suffix == ".docx":
            text = _extract_docx_text(raw)
        elif suffix in _TEXT_EXTENSIONS or not suffix:
            text = raw.decode("utf-8", errors="replace")
        else:
            raise HTTPException(status_code=415, detail=f"Unsupported file type: {suffix}")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not extract text: {exc}")

    return {"filename": file.filename, "text": text[:200000], "length": len(text)}


# --- Templates ---

@router.get("/templates", response_model=List[FlowTemplatePublic])
def list_flow_templates(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Return the built-in workflow templates (capability requirements included)."""
    return list_templates()


@router.post("/templates/{template_id}/instantiate", response_model=FlowPublic)
def instantiate_template(
    template_id: str,
    payload: FlowInstantiateRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a new flow, pre-populated with the template's graph."""
    meta = get_template_meta(template_id)
    graph = build_template_graph(template_id)
    if not meta or not graph:
        raise HTTPException(status_code=404, detail="Template not found")

    name = (payload.name or "").strip() or meta["title"]
    description = (payload.description or "").strip() or meta["description"]

    new_flow = DBFlow(
        name=name,
        description=description,
        data=graph,
        owner_user_id=current_user.id,
    )
    db.add(new_flow)
    db.commit()
    db.refresh(new_flow)
    return new_flow


# --- Workflows ---

@router.get("", response_model=List[FlowPublic])
def list_flows(
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    return db.query(DBFlow).filter(DBFlow.owner_user_id == current_user.id).order_by(DBFlow.updated_at.desc()).all()

@router.post("", response_model=FlowPublic)
def create_flow(
    flow_data: FlowCreate,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    new_flow = DBFlow(
        name=flow_data.name,
        description=flow_data.description,
        data=flow_data.data,
        owner_user_id=current_user.id
    )
    db.add(new_flow)
    db.commit()
    db.refresh(new_flow)
    return new_flow

# --- Artefacts (persisted on the current user's disk space) ---
# NOTE: these routes are registered BEFORE ``GET /{flow_id}`` so the literal
# ``/artefacts`` segment is not captured by the flow-id path parameter.

def _artefact_store_for(current_user: UserAuthDetails):
    from backend.flow_artefacts import FlowArtefactStore

    return FlowArtefactStore(current_user.username)


@router.get("/artefacts")
def list_all_user_flow_artefacts(
    flow_id: Optional[str] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """List the user's flow artefacts (optionally scoped to one flow)."""
    store = _artefact_store_for(current_user)
    return {"artefacts": store.list_artefacts(flow_id)}


@router.get("/artefacts/{artefact_id}")
def download_flow_artefact(
    artefact_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Serve a stored flow artefact as a download (owner-scoped by construction)."""
    store = _artefact_store_for(current_user)
    try:
        item, path = store.resolve(artefact_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Artefact not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    mime = item.get("mime") or "application/octet-stream"
    filename = item.get("name") or "artefact"
    ext = item.get("ext") or "bin"
    return FileResponse(
        path,
        media_type=mime,
        filename=f"{filename}.{ext}",
        headers={"Cache-Control": "private, no-store"},
    )


@router.delete("/artefacts/{artefact_id}")
def delete_flow_artefact(
    artefact_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Delete one artefact file from the user's disk space."""
    store = _artefact_store_for(current_user)
    try:
        store.delete(artefact_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Artefact not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "Artefact deleted"}


@router.get("/{flow_id}/artefacts")
def list_flow_artefacts(
    flow_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List artefacts captured by past runs of a specific flow (owner-only)."""
    flow = db.query(DBFlow).filter(DBFlow.id == flow_id, DBFlow.owner_user_id == current_user.id).first()
    if not flow:
        raise HTTPException(status_code=404, detail="Flow not found")
    store = _artefact_store_for(current_user)
    return {"artefacts": store.list_artefacts(flow_id)}


@router.get("/{flow_id}", response_model=FlowPublic)
def get_flow(
    flow_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    flow = db.query(DBFlow).filter(DBFlow.id == flow_id, DBFlow.owner_user_id == current_user.id).first()
    if not flow:
        raise HTTPException(status_code=404, detail="Flow not found")
    return flow

@router.put("/{flow_id}", response_model=FlowPublic)
def update_flow(
    flow_id: str,
    flow_data: FlowUpdate,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    flow = db.query(DBFlow).filter(DBFlow.id == flow_id, DBFlow.owner_user_id == current_user.id).first()
    if not flow:
        raise HTTPException(status_code=404, detail="Flow not found")
    
    flow.name = flow_data.name
    flow.description = flow_data.description
    flow.data = flow_data.data
    db.commit()
    db.refresh(flow)
    return flow

@router.delete("/{flow_id}")
def delete_flow(
    flow_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    flow = db.query(DBFlow).filter(DBFlow.id == flow_id, DBFlow.owner_user_id == current_user.id).first()
    if not flow:
        raise HTTPException(status_code=404, detail="Flow not found")
    db.delete(flow)
    db.commit()
    return {"message": "Flow deleted"}



def _execute_flow_task(task: Task, username: str, flow_id: str, graph_data: dict, inputs: dict = None):
    """Run a flow in a background task, streaming node events to the task log."""
    # Work on a copy so the persisted flow document is never mutated by a run.
    graph = copy.deepcopy(graph_data or {"nodes": [], "edges": []})
    if inputs:
        node_map = {n["id"]: n for n in graph.get("nodes", [])}
        for node_id, node_inputs in inputs.items():
            if node_id in node_map:
                node_map[node_id].setdefault("data", {})
                node_map[node_id]["data"].update(node_inputs or {})

    def forward_event(event: Dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "node_start":
            task.log(f"Running: {event.get('label') or event.get('node_id')}")
        elif kind == "node_done":
            task.log(f"Done: {event.get('label') or event.get('node_id')}")
        elif kind == "node_error":
            task.log(
                f"Failed: {event.get('label') or event.get('node_id')} — {event.get('error')}",
                level="ERROR",
            )
        elif kind == "progress":
            # Reserve the last 5% for serialisation and cleanup.
            task.set_progress(max(5, min(95, int(event.get("progress", 0) * 0.95))))
        elif kind == "log":
            task.log(event.get("message", ""), level=event.get("level", "INFO"))

    run_id = uuid.uuid4().hex
    engine = FlowEngine(username, on_event=forward_event, flow_id=flow_id, run_id=run_id)
    task.log("Starting flow execution...")
    task.set_progress(5)
    try:
        results = engine.execute_graph(graph)
        task.set_progress(100)
        task.log(f"Flow execution completed. {len(engine.artefacts)} artefact(s) saved.")
        return {
            "flow_id": flow_id,
            "run_id": engine.run_id,
            "results": results,
            "artefacts": engine.artefacts,
        }
    except Exception as e:
        task.log(f"Execution failed: {str(e)}", level="ERROR")
        raise

@router.post("/execute", response_model=TaskInfo)
def execute_flow(
    request: FlowExecuteRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    flow = db.query(DBFlow).filter(DBFlow.id == request.flow_id, DBFlow.owner_user_id == current_user.id).first()
    if not flow:
        raise HTTPException(status_code=404, detail="Flow not found")
    
    task = task_manager.submit_task(
        name=f"Execute Flow: {flow.name}",
        target=_execute_flow_task,
        args=(current_user.username, flow.id, flow.data, request.inputs),
        description=f"Running workflow {flow.id}",
        owner_username=current_user.username
    )
    return task
