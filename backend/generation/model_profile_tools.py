
"""AI-callable tools for model-profile management.

Exposes the *same* capabilities the admin bindings surface offers, so an
administrator can drive model profiles and run binding commands from chat:

* ``list_bindings``            - available bindings (name/modality/commands)
* ``get_model_profile_schema`` - a binding's declared per-model fields
* ``list_model_profiles``      - the profiles (aliases) on a binding
* ``save_model_profile``       - create/update a profile (schema-driven)
* ``delete_model_profile``     - remove a profile
* ``run_binding_command``      - run a declared ``commands``/``profile_commands``
                                 entry (e.g. ``pull_model``)

Every tool is **admin-gated**: the factory returns an empty dict for non-admin
owners, so a regular user's chat never acquires these capabilities.

The module is import-light (no FastAPI dependency) and reuses the binding
description + command-schema helpers so field names never get hard-coded.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# Modality -> (binding model class attr, command-schema scope, alias field)
_MODALITY_TABLES = {
    "llm": ("LLMBinding", "model_aliases"),
    "tti": ("TTIBinding", "model_aliases"),
    "tts": ("TTSBinding", "model_aliases"),
    "stt": ("STTBinding", "model_aliases"),
    "ttv": ("TTVBinding", "model_aliases"),
    "ttm": ("TTMBinding", "model_aliases"),
    "rag": ("RAGBinding", "model_aliases"),
}


def _binding_cls(modality: str):
    """Resolve the ORM class for a modality, or None when unknown."""
    # Local import: avoid a module-level cycle with the DB model package.
    from backend.db.models.config import (
        LLMBinding,
        RAGBinding,
        STTBinding,
        TTIBinding,
        TTSBinding,
        TTMBinding,
        TTVBinding,
    )

    mapping = {
        "llm": LLMBinding,
        "tti": TTIBinding,
        "tts": TTSBinding,
        "stt": STTBinding,
        "ttv": TTVBinding,
        "ttm": TTMBinding,
        "rag": RAGBinding,
    }
    return mapping.get((modality or "llm").lower())


def _find_binding(db, modality: str, binding: Any = None):
    """Locate a binding by id/alias/name. Returns (binding, modality)."""
    mod = (modality or "llm").lower()
    cls = _binding_cls(mod)
    if cls is None:
        return None, mod
    if binding is None:
        return None, mod
    if isinstance(binding, int) or str(binding).isdigit():
        return db.query(cls).filter(cls.id == int(binding)).first(), mod
    key = str(binding)
    row = db.query(cls).filter(cls.alias == key).first()
    if row is None:
        row = db.query(cls).filter(cls.name == key).first()
    return row, mod


def _binding_data(binding) -> Dict[str, Any]:
    return {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }


def _profiles_of(binding) -> Dict[str, Any]:
    """The binding's stored profiles (aliases), tolerant of None shapes."""
    aliases = binding.model_aliases or {}
    if not isinstance(aliases, dict):
        return {}
    return {str(k): (v if isinstance(v, dict) else {}) for k, v in aliases.items()}


def _normalized_desc(binding, modality: str) -> Dict[str, Any]:
    """Binding description (description.yaml) normalized like the admin router."""
    try:
        from backend.routers.admin.bindings_management import (
            _normalize_binding_desc,
            get_binding_desc,
        )

        return _normalize_binding_desc(binding.name, get_binding_desc(binding.name, modality), modality)
    except Exception:
        return {}


def _schema_fields(desc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Per-model configurable fields (model_input_parameters + legacy block)."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for key in ("model_input_parameters", "model_profiles_input_parameters"):
        block = desc.get(key)
        if not isinstance(block, list):
            continue
        for field in block:
            if not isinstance(field, dict):
                continue
            name = str(field.get("name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            out.append(
                {
                    "name": name,
                    "type": field.get("type", "str"),
                    "description": field.get("description", ""),
                    "default": field.get("default"),
                    "mandatory": bool(field.get("mandatory", False)),
                }
            )
    return out


def _declared_commands(desc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten ``commands`` + ``profile_commands`` into one list."""
    commands: List[Dict[str, Any]] = []
    for key in ("commands", "profile_commands"):
        block = desc.get(key)
        if not isinstance(block, list):
            continue
        for cmd in block:
            if isinstance(cmd, dict):
                commands.append(cmd)
    return commands


def build_model_profile_tools(db, owner_db_user) -> Dict[str, Dict[str, Any]]:
    """Return the ``agentic_tools``-shaped dict for an **admin** owner only.

    A non-admin (or a missing owner) yields ``{}`` so the capability simply
    never appears in their chat.
    """
    if owner_db_user is None or not getattr(owner_db_user, "is_admin", False):
        return {}

    def tool_list_bindings(modality: str = "llm"):
        mod = (modality or "llm").lower()
        cls = _binding_cls(mod)
        if cls is None:
            return {"success": False, "error": f"Unknown modality '{modality}'."}
        rows = db.query(cls).all()
        out = []
        for row in rows:
            desc = _normalized_desc(row, mod)
            out.append(
                {
                    "id": row.id,
                    "alias": row.alias,
                    "binding_name": row.name,
                    "modality": mod,
                    "profile_count": len(_profiles_of(row)),
                    "commands": [
                        {
                            "name": c.get("name"),
                            "scope": c.get("scope"),
                            "description": c.get("description", ""),
                            "parameters": [
                                {
                                    "name": p.get("name"),
                                    "type": p.get("type", "str"),
                                    "mandatory": bool(p.get("mandatory", False)),
                                    "default": p.get("default"),
                                }
                                for p in (c.get("parameters") or [])
                                if isinstance(p, dict)
                            ],
                        }
                        for c in _declared_commands(desc)
                    ],
                }
            )
        return {"success": True, "modality": mod, "bindings": out}

    def tool_get_model_profile_schema(binding: Any, modality: str = "llm"):
        row, mod = _find_binding(db, modality, binding)
        if row is None:
            return {"success": False, "error": f"Binding '{binding}' not found in modality '{mod}'."}
        desc = _normalized_desc(row, mod)
        fields = _schema_fields(desc)
        return {
            "success": True,
            "binding": {"id": row.id, "alias": row.alias, "binding_name": row.name, "modality": mod},
            "fields": fields,
            "commands": [
                {
                    "name": c.get("name"),
                    "scope": c.get("scope"),
                    "description": c.get("description", ""),
                    "parameters": c.get("parameters") or [],
                    "templates": c.get("templates") or [],
                }
                for c in _declared_commands(desc)
            ],
        }

    def tool_list_model_profiles(binding: Any, modality: str = "llm"):
        row, mod = _find_binding(db, modality, binding)
        if row is None:
            return {"success": False, "error": f"Binding '{binding}' not found in modality '{mod}'."}
        profiles = _profiles_of(row)
        return {
            "success": True,
            "binding_id": row.id,
            "binding_alias": row.alias,
            "modality": mod,
            "count": len(profiles),
            "profiles": [
                {
                    "profile_name": name,
                    "model_name": data.get("model_name"),
                    "ctx_size": data.get("ctx_size"),
                    "vision": bool(data.get("has_vision") or data.get("vision_enabled")),
                    "config": data,
                }
                for name, data in profiles.items()
            ],
        }

    def tool_save_model_profile(
        binding: Any,
        profile_name: str,
        config: Optional[Dict[str, Any]] = None,
        model_name: Optional[str] = None,
        modality: str = "llm",
    ):
        """Create or update a model profile (alias) on a binding."""
        row, mod = _find_binding(db, modality, binding)
        if row is None:
            return {"success": False, "error": f"Binding '{binding}' not found in modality '{mod}'."}
        name = str(profile_name or "").strip()
        if not name:
            return {"success": False, "error": "A profile_name is required."}

        desc = _normalized_desc(row, mod)
        fields = _schema_fields(desc)
        stored = _profiles_of(row)
        existing = dict(stored.get(name) or {})

        # Seed from declared schema defaults, then apply the incoming config.
        merged: Dict[str, Any] = {}
        for field in fields:
            if field.get("default") is not None:
                merged[field["name"]] = field["default"]
        merged.update(existing)
        if isinstance(config, dict):
            merged.update(config)
        if model_name:
            merged["model_name"] = model_name
        merged["title"] = name

        if not merged.get("model_name"):
            return {
                "success": False,
                "error": "model_name is required (declare it in `config` or via the model_name argument).",
            }

        # Validate the payload against the declared schema: reject unknown keys so
        # a typo never silently becomes a stored setting.
        known = {f["name"] for f in fields} | {"title", "model_name", "has_vision", "vision_enabled",
                                                "ctx_size", "forced_context_size"}
        unknown = sorted(k for k in merged if k not in known)
        if unknown:
            return {
                "success": False,
                "error": f"Unknown profile field(s): {', '.join(unknown)}.",
                "declared_fields": sorted(known),
            }

        stored[name] = merged
        # Re-assign (SQLAlchemy JSON column needs a new object to detect change).
        row.model_aliases = dict(stored)
        db.commit()
        db.refresh(row)
        return {"success": True, "profile_name": name, "binding_alias": row.alias,
                "profile": merged, "report": f"Profile '{name}' saved on '{row.alias}'."}

    def tool_delete_model_profile(binding: Any, profile_name: str, modality: str = "llm"):
        row, mod = _find_binding(db, modality, binding)
        if row is None:
            return {"success": False, "error": f"Binding '{binding}' not found in modality '{mod}'."}
        name = str(profile_name or "").strip()
        stored = _profiles_of(row)
        if name not in stored:
            return {"success": False, "error": f"Profile '{name}' not found on binding '{row.alias}'."}
        stored.pop(name, None)
        row.model_aliases = dict(stored)
        db.commit()
        db.refresh(row)
        return {"success": True, "deleted": name, "binding_alias": row.alias,
                "report": f"Profile '{name}' deleted from '{row.alias}'."}

    def tool_run_binding_command(
        binding: Any,
        command_name: str,
        parameters: Optional[Dict[str, Any]] = None,
        modality: str = "llm",
        profile_alias: Optional[str] = None,
        profile: Optional[Dict[str, Any]] = None,
    ):
        """Run a command declared in the binding's description.yaml.

        Reuses the admin router's executor so scope handling (binding vs
        profile_commands) and parameter normalization stay identical.
        """
        row, mod = _find_binding(db, modality, binding)
        if row is None:
            return {"success": False, "error": f"Binding '{binding}' not found in modality '{mod}'."}
        cmd = str(command_name or "").strip()
        if not cmd:
            return {"success": False, "error": "A command_name is required."}

        desc = _normalized_desc(row, mod)
        declared = {str(c.get("name")): c for c in _declared_commands(desc) if c.get("name")}
        if cmd not in declared:
            return {
                "success": False,
                "error": f"'{cmd}' is not declared by binding '{row.name}'.",
                "available_commands": sorted(declared),
            }

        username = getattr(owner_db_user, "username", "admin")
        params = dict(parameters or {})
        try:
            # ``_execute_binding_command_task`` is a task worker (first arg is the
            # Task), so submit it exactly like the admin router does and poll the
            # resulting DB row for the outcome.
            from backend.routers.admin.bindings_management import _execute_binding_command_task
            from backend.task_manager import task_manager

            task_info = task_manager.submit_task(
                name=f"Execute {cmd} on {row.alias}",
                target=_execute_binding_command_task,
                args=(mod, _binding_data(row), cmd, params, username, profile_alias, profile),
                description=f"Executing {cmd} on {mod.upper()} binding {row.alias}",
                owner_username=username,
            )
            task_id = getattr(task_info, "id", None) or (task_info.get("id") if isinstance(task_info, dict) else None)
            if not task_id:
                return {"success": False, "error": f"Could not submit command '{cmd}'."}

            import time

            deadline = time.time() + 300
            status = "pending"
            task_row = None
            while time.time() < deadline:
                time.sleep(1.0)
                task_row = task_manager.get_task(task_id)
                if task_row is None:
                    break
                status = str(getattr(task_row, "status", "") or "").lower()
                if status in {"completed", "failed", "error", "cancelled", "canceled"}:
                    break

            output = getattr(task_row, "result", None) or getattr(task_row, "output", None) or getattr(task_row, "error", None)
            ok = status in {"completed", "done", "success", "finished"}
            return {
                "success": ok,
                "command": cmd,
                "binding_alias": row.alias,
                "task_id": task_id,
                "status": status,
                "result": output,
                "report": (
                    f"Ran '{cmd}' on '{row.alias}' ({status})."
                    if ok
                    else f"Command '{cmd}' on '{row.alias}' ended with status '{status}': {output}"
                ),
            }
        except Exception as ex:  # pragma: no cover - runtime path
            return {"success": False, "error": f"Command '{cmd}' failed: {ex}"}

    return {
        "list_bindings": {
            "name": "list_bindings",
            "description": (
                "List the platform's bindings for a modality (llm/tti/tts/stt/ttv/ttm/rag) "
                "with their profile counts and the commands each binding declares in its "
                "description.yaml (e.g. `pull_model`). Admin only."
            ),
            "parameters": [
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
            ],
            "output": [{"name": "success", "type": "bool"}, {"name": "bindings", "type": "list"}],
            "callable": tool_list_bindings,
        },
        "get_model_profile_schema": {
            "name": "get_model_profile_schema",
            "description": (
                "Return the configurable per-model fields declared by a binding "
                "(`model_input_parameters`) plus its declared commands. Call this BEFORE "
                "saving a profile so every key you set is one the binding actually honours."
            ),
            "parameters": [
                {"name": "binding", "type": "str", "description": "Binding id, alias or binding name."},
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
            ],
            "output": [{"name": "success", "type": "bool"}, {"name": "fields", "type": "list"}],
            "callable": tool_get_model_profile_schema,
        },
        "list_model_profiles": {
            "name": "list_model_profiles",
            "description": "List the model profiles (aliases) stored on a binding.",
            "parameters": [
                {"name": "binding", "type": "str", "description": "Binding id, alias or binding name."},
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
            ],
            "output": [{"name": "success", "type": "bool"}, {"name": "profiles", "type": "list"}],
            "callable": tool_list_model_profiles,
        },
        "save_model_profile": {
            "name": "save_model_profile",
            "description": (
                "Create or update a model profile on a binding. Provide `profile_name` (the "
                "profile identity), `model_name` and any schema-declared knobs (ctx_size, "
                "n_gpu_layers, ...). Unknown keys are rejected so nothing silently drifts."
            ),
            "parameters": [
                {"name": "binding", "type": "str", "description": "Binding id, alias or binding name."},
                {"name": "profile_name", "type": "str", "description": "Profile identity (stored key)."},
                {"name": "model_name", "type": "str", "description": "Engine model to load."},
                {"name": "config", "type": "json", "description": "Schema-declared per-model settings."},
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
            ],
            "output": [{"name": "success", "type": "bool"}, {"name": "profile", "type": "json"}],
            "callable": tool_save_model_profile,
        },
        "delete_model_profile": {
            "name": "delete_model_profile",
            "description": "Delete a model profile from a binding by its profile name.",
            "parameters": [
                {"name": "binding", "type": "str", "description": "Binding id, alias or binding name."},
                {"name": "profile_name", "type": "str", "description": "Profile identity to delete."},
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
            ],
            "output": [{"name": "success", "type": "bool"}],
            "callable": tool_delete_model_profile,
        },
        "run_binding_command": {
            "name": "run_binding_command",
            "description": (
                "Run a command declared by a binding's description.yaml (e.g. `pull_model` to "
                "download a zoo model). Pass the command's declared parameters; for "
                "profile-scoped commands pass `profile_alias` to select the profile whose "
                "config the binding should read."
            ),
            "parameters": [
                {"name": "binding", "type": "str", "description": "Binding id, alias or binding name."},
                {"name": "command_name", "type": "str", "description": "Declared command name."},
                {"name": "parameters", "type": "json", "description": "Command parameter dict."},
                {"name": "modality", "type": "str", "description": "Binding modality (default llm)."},
                {"name": "profile_alias", "type": "str", "description": "Optional profile to resolve for profile-scoped commands."},
            ],
            "output": [{"name": "success", "type": "bool"}, {"name": "result", "type": "json"}],
            "callable": tool_run_binding_command,
        },
    }
