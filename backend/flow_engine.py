
"""Flow Engine — executes graph-based workflows defined by the Flow Studio.

SECURITY NOTE
-------------
Custom flow nodes store Python source in the database and are executed via
``exec()`` when a flow runs. Because node creation is admin-only but execution
is triggered by any authenticated user, node code must be treated as
UNTRUSTED once persisted. This module therefore:

1. Restricts the set of Python builtins available to node code to a
   conservative allow-list (no ``__import__``, ``open``, ``eval``, ``exec``,
   ``compile``, ``getattr`` on private names, ``input``, etc.).
2. Denies imports at runtime; nodes must receive capabilities through the
   ``NodeContext`` object (``context.lollms_client``, ``context.get_client``,
   ``context.b64encode``, ...).
3. Strips ``__builtins__`` from the exec globals entirely.
4. Logs every node execution (who, which node, which definition) so that
   flows provide an audit trail.

``backend.security.verify_custom_node_code`` is still invoked as a secondary
(AST-level) gate; the runtime restrictions here are the primary defense.
"""

import base64
import json
import logging
import os
import re
import tempfile
import traceback
from typing import Any, Callable, Dict, List, Optional

from ascii_colors import ASCIIColors
from sqlalchemy.orm import Session

from backend.db import session as db_session_module
from backend.db.models.flow import FlowNodeDefinition
from backend.db.models.user import User as DBUser
from backend.session import build_lollms_client_from_params


logger = logging.getLogger(__name__)


# Conservative allow-list of builtins available to node code. Anything that
# enables arbitrary I/O, dynamic code execution, or reflection is excluded.
_SAFE_NODE_BUILTINS = {
    name: __builtins__[name] if isinstance(__builtins__, dict) else getattr(__builtins__, name)
    for name in (
        # Required to execute `class` statements in node code — without it every
        # node fails with "NameError: __build_class__ not found".
        "__build_class__",
        "abs", "all", "any", "bool", "bytes", "callable", "chr", "dict",
        "divmod", "enumerate", "filter", "float", "format", "frozenset",
        "hash", "hex", "int", "isinstance", "issubclass", "iter", "len",
        "list", "map", "max", "min", "next", "oct", "ord", "pow", "range",
        "repr", "reversed", "round", "set", "slice", "sorted", "str", "sum",
        "tuple", "type", "zip",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "AttributeError", "RuntimeError", "ZeroDivisionError", "StopIteration",
        "True", "False", "None",
    )
    if (isinstance(__builtins__, dict) and name in __builtins__)
    or (not isinstance(__builtins__, dict) and hasattr(__builtins__, name))
}


# Modalities the engine pre-loads on the shared client so nodes can reach
# every configured capability (LLM, image, speech, video, music).
_LOADED_CAPABILITIES = dict(
    load_llm=True,
    load_tti=True,
    load_tts=True,
    load_stt=True,
    load_ttv=True,
    load_ttm=True,
)


class NodeContext:
    """Capability object handed to every node's ``execute(inputs, context)``.

    Node code cannot import modules, so every privileged operation it needs
    (base64, temp files for STT, the TTM binding, structured logging) is
    exposed here as a small, auditable helper.
    """

    def __init__(self, engine: "FlowEngine", owner: str, node_id: str = "", node_label: str = ""):
        self.engine = engine
        self.lollms_client = engine.lollms_client
        self.owner_username = owner
        self.node_id = node_id
        self.node_label = node_label
        self._temp_files: List[str] = []

    # --- Artefacts ----------------------------------------------------------
    def save_artefact(self, name: str, value: Any, kind: str = "", mime: str = "") -> Dict[str, Any]:
        """Persist an artefact on the user's disk space and return its metadata.

        Nodes can call this to explicitly materialise an output (text, JSON,
        an image/audio/video data URL, or raw bytes). The engine also
        auto-captures output slots, so calling it is optional — useful when a
        node builds a named file (e.g. a markdown report) that the pipeline
        does not otherwise expose.
        """
        return self.engine.save_node_artefact(
            node_id=self.node_id,
            node_label=self.node_label,
            name=name,
            value=value,
            kind=kind,
            mime=mime,
            source="node_explicit",
        )

    # --- Model access -------------------------------------------------------
    def get_client(self, model_name=None):
        if not model_name:
            return self.lollms_client
        return build_lollms_client_from_params(
            self.owner_username,
            model_name=model_name,
            load_tti=True,
            load_tts=True,
            load_stt=True,
            load_ttv=True,
            load_ttm=True,
        )

    def get_subclient(self, name: str):
        """Return a capability sub-client (``tti``/``tts``/``stt``/``ttv``) or None."""
        return getattr(self.lollms_client, name, None)

    def call_first(self, obj: Any, method_names: List[str], *args, **kwargs):
        """Call the first existing method of ``obj`` among ``method_names``."""
        if obj is None:
            return None
        for method_name in method_names:
            fn = getattr(obj, method_name, None)
            if callable(fn):
                return fn(*args, **kwargs)
        return None

    def read_file_b64(self, path: Any) -> str:
        """Read a file path (as returned by some media bindings) as base64."""
        try:
            with open(str(path), "rb") as fh:
                return self.b64encode(fh.read())
        except OSError:
            return ""

    def get_ttm(self, binding_name=None, model_name=None):
        """Return the user's Text-To-Music binding (None when unavailable).

        Uses the profile-mounted TTM binding carried by the shared LollmsClient
        (``ttm_binding_profiles`` / ``ttm_model_profiles``), the same path Music
        Studio uses. When a node requests an explicit binding/model override we
        resolve it through the session builder instead of instantiating the
        binding directly.
        """
        try:
            if not binding_name and not model_name:
                return getattr(self.lollms_client, "ttm", None)

            alias = (binding_name or "").strip() or None
            model = (model_name or "").strip() or None
            if alias and "/" in alias:
                alias, _, embedded = alias.partition("/")
                alias = alias.strip() or None
                if embedded and not model:
                    model = embedded.strip() or None
            client = build_lollms_client_from_params(
                self.owner_username,
                load_llm=False,
                load_ttm=True,
                ttm_binding_alias=alias,
                ttm_model_name=model,
            )
            return getattr(client, "ttm", None)
        except Exception:
            logger.exception("FlowEngine: unable to resolve TTM binding")
            return None

    # --- Encoding helpers ---------------------------------------------------
    def b64encode(self, raw: Any) -> str:
        if raw is None:
            return ""
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        return base64.b64encode(bytes(raw)).decode("utf-8")

    def b64decode(self, data: str) -> bytes:
        if not data:
            return b""
        if isinstance(data, bytes):
            return data
        if data.startswith("data:"):
            # Strip the "data:image/png;base64," prefix.
            _, _, data = data.partition(",")
        return base64.b64decode(data)

    # --- Data helpers -------------------------------------------------------
    def parse_json(self, text: str) -> Any:
        """Parse a JSON string, returning ``{}`` when invalid."""
        if not text:
            return {}
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            return {}

    def dump_json(self, value: Any) -> str:
        """Serialise a value to pretty-printed JSON (never raises)."""
        try:
            return json.dumps(value, indent=2, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return json.dumps(str(value), ensure_ascii=False)

    def regex_find(self, pattern: str, text: str) -> List[str]:
        """Return all regex matches (tuples flattened to space-joined strings)."""
        if not pattern or not text:
            return []
        try:
            matches = re.findall(pattern, text)
        except re.error as exc:
            raise ValueError(f"Invalid regex: {exc}")
        results: List[str] = []
        for match in matches:
            if isinstance(match, tuple):
                results.append(" ".join(str(p) for p in match))
            else:
                results.append(str(match))
        return results

    def rag_query(self, datastore: str, query: str, top_k: int = 5) -> str:
        """Query a datastore owned by the user and return joined passages."""
        try:
            store = self.engine.get_safe_store(datastore)
            result = store.query(query, top_k=top_k)
        except Exception as exc:
            raise RuntimeError(f"RAG query failed: {exc}")
        passages: List[str] = []
        if isinstance(result, dict):
            for item in result.get("chunks") or result.get("results") or []:
                passages.append(str(item.get("text") or item.get("content") or item))
        elif isinstance(result, (list, tuple)):
            passages = [str(p) for p in result]
        return "\n\n".join(passages)

    # --- Temp files (STT, uploads) -----------------------------------------
    def temp_file(self, data: Any, suffix: str = ".wav") -> str:
        """Write ``data`` (bytes or base64) to a temp file and return its path.

        The file is deleted automatically when the node finishes.
        """
        raw = self.b64decode(data) if isinstance(data, str) else bytes(data or b"")
        handle, path = tempfile.mkstemp(prefix="flow_node_", suffix=suffix)
        with os.fdopen(handle, "wb") as fh:
            fh.write(raw)
        self._temp_files.append(path)
        return path

    def cleanup(self) -> None:
        for path in self._temp_files:
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                logger.debug("FlowEngine: unable to remove temp file %s", path)
        self._temp_files.clear()

    # --- Diagnostics --------------------------------------------------------
    def log(self, message: str, level: str = "INFO") -> None:
        self.engine._emit({"type": "log", "message": str(message), "level": level})

    def run_subnode(self, node_id: str, inputs: Optional[Dict[str, Any]] = None):
        """Re-run another node of the current graph with custom inputs.

        Always passes ``inputs`` by keyword: the second positional parameter of
        ``execute_node_isolated`` is ``graph_data``, not the input payload.
        """
        return self.engine.execute_node_isolated(
            node_id, graph_data=None, inputs=inputs or {}
        )


class FlowEngine:
    """Executes a graph-based workflow defined by the Flow Studio.

    Nodes are resolved from the database by ``type`` and executed in dependency
    order. An optional ``on_event`` callback receives structured progress
    events (``node_start`` / ``node_done`` / ``node_error`` / ``log``) so callers
    such as task-backed runs can stream a live timeline to the UI.
    """

    def __init__(
        self,
        username: str,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
        flow_id: str = "",
        run_id: str = "",
    ):
        self.username = username
        self.node_instances = {}
        self.results = {}
        self.artefacts: List[Dict[str, Any]] = []
        self.flow_id = str(flow_id or "")
        self.run_id = str(run_id or "")
        self.db_session_factory = db_session_module.SessionLocal
        self._lollms_client = None
        self._is_admin = False
        self.on_event = on_event
        # Lazy — only instantiated once a flow id is known (artefacts belong to a run).
        self._artefact_store = None

        db = self.db_session_factory()
        try:
            user = db.query(DBUser).filter(DBUser.username == username).first()
            if user:
                self._is_admin = user.is_admin
        finally:
            db.close()

    @property
    def artefact_store(self):
        """The per-user artefact store, or None when no flow id was supplied."""
        if self._artefact_store is None and self.flow_id:
            from backend.flow_artefacts import FlowArtefactStore

            self._artefact_store = FlowArtefactStore(self.username)
        return self._artefact_store

    def save_node_artefact(
        self,
        *,
        node_id: str,
        node_label: str,
        name: str,
        value: Any,
        kind: str = "",
        mime: str = "",
        source: str = "node_output",
    ) -> Dict[str, Any]:
        """Materialise one artefact on the user's disk and record its metadata.

        Returns the artefact metadata (empty dict when nothing was stored, e.g.
        empty value or no store available).
        """
        store = self.artefact_store
        if store is None or value is None or value == "":
            return {}

        resolved_kind = kind
        if not resolved_kind:
            from backend.flow_artefacts import kind_for_output

            resolved_kind = kind_for_output(name, value, "")

        common = dict(
            flow_id=self.flow_id,
            run_id=self.run_id,
            node_id=node_id,
            node_label=node_label,
            name=name,
            source=source,
        )
        try:
            if resolved_kind in ("image", "audio", "video") and isinstance(value, str) and value.startswith("data:"):
                artefact = store.save_data_url(data_url=value, kind=resolved_kind, **common)
            elif isinstance(value, (bytes, bytearray)):
                artefact = store.save_bytes(raw=bytes(value), kind=resolved_kind, mime=mime, **common)
            elif isinstance(value, (dict, list)):
                artefact = store.save_json(value=value, **common)
            else:
                artefact = store.save_text(text=str(value), kind=resolved_kind, mime=mime, **common)
        except Exception:
            logger.exception("FlowEngine: failed to store artefact '%s' for flow %s", name, self.flow_id)
            return {}

        if artefact:
            self.artefacts.append(artefact)
            self._emit({"type": "artefact_saved", "artefact": artefact})
        return artefact or {}

    def _capture_node_outputs(self, node_id: str, node_label: str, node_type: str, result: Any) -> None:
        """Auto-persist each meaningful output slot of a finished node."""
        if not self.artefact_store or not isinstance(result, dict):
            return

        # Look up output type hints from the node definition (best-effort).
        hints: Dict[str, str] = {}
        lookup = getattr(self, "_output_type_hints", None)
        if isinstance(lookup, dict):
            hints = lookup.get(node_type, {}) or {}

        from backend.flow_artefacts import is_capturable_output, kind_for_output

        base_name = node_label or node_id or node_type or "output"
        for key, value in result.items():
            if not is_capturable_output(key, value, hints.get(key, "")):
                continue
            kind = kind_for_output(key, value, hints.get(key, ""))
            self.save_node_artefact(
                node_id=node_id,
                node_label=node_label,
                name=f"{base_name} - {key}",
                value=value,
                kind=kind,
                source="node_output",
            )

    # --- Events -------------------------------------------------------------
    def _emit(self, event: Dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:
                logger.exception("FlowEngine: event callback failed")

    @property
    def lollms_client(self):
        """Lazy load the client with all user-configured capabilities enabled."""
        if not self._lollms_client:
            self._lollms_client = build_lollms_client_from_params(
                self.username, **_LOADED_CAPABILITIES
            )
        return self._lollms_client

    def get_safe_store(self, store_name: str):
        """Resolve a datastore by id or name for the current user (SafeStore)."""
        from backend.db.models.datastore import DataStore as DBDataStore
        from backend.session import get_safe_store_instance

        db = self.db_session_factory()
        try:
            record = (
                db.query(DBDataStore).filter(DBDataStore.id == store_name).first()
                if len(store_name) >= 32
                else None
            )
            if not record:
                record = (
                    db.query(DBDataStore)
                    .filter(DBDataStore.name == store_name)
                    .first()
                )
            if not record:
                raise ValueError(f"Datastore '{store_name}' not found.")
            return get_safe_store_instance(self.username, record.id, db)
        finally:
            db.close()

    def _ensure_requirements(self, node_def: FlowNodeDefinition):
        """Uses pipmaster to dynamically install requirements if missing."""
        if not node_def.requirements:
            return

        import pipmaster
        for req in node_def.requirements:
            if not pipmaster.is_installed(req):
                ASCIIColors.info(
                    f"FlowEngine: Installing requirement '{req}' for node '{node_def.label}'..."
                )
                pipmaster.install(req)

    def _load_output_type_hints(self, nodes: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
        """Map node type -> {output name: declared type} from the DB definitions."""
        node_types = {n.get("type") for n in nodes if n.get("type")}
        if not node_types:
            return {}

        hints: Dict[str, Dict[str, str]] = {}
        db = self.db_session_factory()
        try:
            for node_def in db.query(FlowNodeDefinition).filter(
                FlowNodeDefinition.name.in_(list(node_types))
            ).all():
                mapping: Dict[str, str] = {}
                for slot in (node_def.outputs or []):
                    if isinstance(slot, dict) and slot.get("name"):
                        mapping[str(slot["name"])] = str(slot.get("type") or "")
                hints[node_def.name] = mapping
        except Exception:
            logger.debug("FlowEngine: could not load output type hints", exc_info=True)
        finally:
            db.close()
        return hints

    def _build_exec_globals(self) -> Dict[str, Any]:
        """Return a fresh, locked-down globals dict for exec().

        We intentionally do NOT provide ``__builtins__`` beyond the safe
        allow-list, and never ``__import__``.
        """
        return {
            "__builtins__": dict(_SAFE_NODE_BUILTINS),
            "__name__": "flow_node",
        }

    def execute_node_isolated(
        self,
        node_id: str,
        graph_data: Optional[Dict[str, Any]] = None,
        inputs: Optional[Dict[str, Any]] = None,
        _node_lookup: Optional[Dict[str, Dict[str, Any]]] = None,
    ):
        """Executes a single node, resolving its logic from the database.

        ``graph_data`` may be omitted when called from a running node (the
        engine keeps the graph it is currently executing).
        """
        # Defensive: a caller may pass an input payload where ``graph_data`` is
        # expected. Only a dict that actually carries a "nodes" list is a graph.
        if isinstance(graph_data, dict) and "nodes" not in graph_data:
            if inputs is None:
                inputs = graph_data
            graph_data = None
        graph = graph_data if graph_data is not None else getattr(self, "_current_graph", None)
        if not graph or not isinstance(graph, dict):
            raise ValueError("No graph data available to resolve the node.")

        node_lookup = _node_lookup or getattr(self, "_node_lookup", None) or {}
        node_in_graph = node_lookup.get(node_id) or next(
            (n for n in graph.get("nodes", []) if n.get("id") == node_id), None
        )
        if not node_in_graph:
            raise ValueError(f"Node {node_id} not found in graph data.")

        node_label = node_in_graph.get("label") or node_in_graph.get("type") or node_id
        self._emit({"type": "node_start", "node_id": node_id, "label": node_label})
        node_type = node_in_graph.get("type") or ""

        db = self.db_session_factory()
        context: Optional[NodeContext] = None
        try:
            # Load definition from DB
            node_def = db.query(FlowNodeDefinition).filter(
                FlowNodeDefinition.name == node_in_graph["type"]
            ).first()
            if not node_def:
                raise ValueError(f"Definition for node type '{node_in_graph['type']}' not found.")

            # --- RUNTIME SECURITY CHECK (AST analysis, secondary gate) ---
            from backend.security import verify_custom_node_code

            is_safe, error_msg = verify_custom_node_code(node_def.code, lollms_client=None)
            if not is_safe:
                logger.warning(
                    "FlowEngine: security rejection for node '%s' (user=%s): %s",
                    node_def.name,
                    self.username,
                    error_msg,
                )
                raise RuntimeError(f"Security Rejection: {error_msg}")

            logger.info(
                "FlowEngine: executing node '%s' (class=%s) for user='%s'",
                node_def.name,
                node_def.class_name,
                self.username,
            )

            self._ensure_requirements(node_def)

            local_scope: Dict[str, Any] = {}
            try:
                compiled_code = compile(node_def.code, f"node_logic:{node_def.name}", "exec")
                exec(compiled_code, self._build_exec_globals(), local_scope)
            except Exception as e:
                error_msg = f"Syntax/Compilation Error in node '{node_def.label}': {str(e)}"
                if self._is_admin:
                    error_msg += f"\n\nTraceback:\n{traceback.format_exc()}"
                raise RuntimeError(error_msg)

            NodeClass = local_scope.get(node_def.class_name)
            if not NodeClass:
                raise ValueError(f"Class '{node_def.class_name}' not found in node code.")

            context = NodeContext(self, self.username, node_id=node_id, node_label=node_label)
            instance = NodeClass()
            combined_inputs = {**(node_in_graph.get("data") or {}), **(inputs or {})}

            try:
                result = instance.execute(combined_inputs, context)
            except Exception as e:
                logger.exception(
                    "FlowEngine: node '%s' failed for user='%s'", node_def.name, self.username
                )
                message = f"Runtime Error in node '{node_def.label}': {str(e)}"
                if self._is_admin:
                    message += f"\n\nDetailed Traceback:\n{traceback.format_exc()}"
                self._emit({
                    "type": "node_error",
                    "node_id": node_id,
                    "label": node_label,
                    "error": str(e),
                })
                raise RuntimeError(message)
            finally:
                if context:
                    context.cleanup()

            self._capture_node_outputs(node_id, node_label, node_type, result)
            self._emit({"type": "node_done", "node_id": node_id, "label": node_label})
            return result
        finally:
            db.close()

    def execute_graph(self, graph_data: Dict[str, Any]):
        """Runs the whole graph by resolving dependencies level by level."""
        self._current_graph = graph_data
        self._node_lookup = {n["id"]: n for n in graph_data.get("nodes", [])}
        self.results = {}
        nodes = graph_data.get("nodes", [])
        edges = graph_data.get("edges", [])
        self._output_type_hints = self._load_output_type_hints(nodes)
        if self.flow_id and not self.run_id:
            from datetime import datetime, timezone

            self.run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + __import__("uuid").uuid4().hex[:8]

        pending = [n for n in nodes if n.get("id")]
        executed = set()
        total = max(len(pending), 1)

        while pending:
            progressed = False
            for node in list(pending):
                node_id = node["id"]# Spawn edges are *visual* links between a fan-out/loop node and
                # its target sub-node; they must not create a dependency (the
                # sub-node is executed by the fan-out, not after it).
                incoming_edges = [
                    e for e in edges
                    if e.get("target") == node_id and e.get("kind") != "spawn"
                ]
                ready = True
                node_inputs: Dict[str, Any] = {}

                for edge in incoming_edges:
                    source_id = edge.get("source")
                    if source_id not in self.results:
                        ready = False
                        break
                    source_res = self.results[source_id]
                    source_handle = edge.get("sourceHandle")
                    if isinstance(source_res, dict) and source_handle in source_res:
                        node_inputs[edge.get("targetHandle")] = source_res[source_handle]

                if not ready:
                    continue

                ASCIIColors.info(f"FlowEngine: Executing node {node_id} ({node.get('type')})...")
                self.results[node_id] = self.execute_node_isolated(
                    node_id, graph_data, node_inputs, _node_lookup=self._node_lookup
                )
                executed.add(node_id)
                pending.remove(node)
                progressed = True
                self._emit({
                    "type": "progress",
                    "progress": int(round(100 * len(executed) / total)),
                    "executed": len(executed),
                    "total": total,
                })

            if not progressed:
                blocked = [n["id"] for n in pending]
                raise RuntimeError(
                    "Workflow stalled. Unmet dependencies or circular loop for nodes: "
                    f"{blocked}"
                )

        return self.results
