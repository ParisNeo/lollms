
"""Host-side adapter over ``lollms_client.lollms_command_schema``.

The ``lollms_client`` binding-commands guide defines a single manifest contract
(``description.yaml``) with two peer command families:

* ``commands``         -> binding commands, invoked ``binding.<name>(**params)``
* ``profile_commands`` -> profile commands, invoked
                          ``binding.<name>(profile=<profile dict>, **params)``

``lollms_client`` ships ``lollms_command_schema`` as the single source of truth
for normalisation (parameter/output vocabularies, profile-aware hooks, rich
output envelope). This module is the *host* (admin backend) binding to that
contract so the REST API and the Vue admin UI never hard-code binding
knowledge and never drift from the documented schema.

Everything here is defensive: a missing/older ``lollms_command_schema`` must
not break manifest discovery, so each helper degrades to a local minimal
implementation identical to the documented shape.
"""
from __future__ import annotations

import inspect
from typing import Any, Dict, List, Optional

try:  # lollms_client is the authority; degrade gracefully when unavailable.
    from lollms_client import lollms_command_schema as _schema
except Exception:  # pragma: no cover - only hit when lollms_client is broken
    _schema = None

SCOPE_BINDING = "binding"
SCOPE_PROFILE = "profile"
SUPPORTED_SCOPES = (SCOPE_BINDING, SCOPE_PROFILE)

SUPPORTED_PARAM_TYPES = (
    "str", "int", "float", "bool",
    "file", "dir", "audio", "image", "voice", "select",
    "multiselect", "password", "textarea", "json", "color",
)
SUPPORTED_OUTPUT_TYPES = (
    "text", "markdown", "json", "table", "file", "path", "url",
    "image", "audio", "video", "options", "link", "action", "progress",
)


def _fallback_normalize_parameter(param: Any) -> Dict[str, Any]:
    """Local mirror of ``lollms_command_schema.normalize_parameter``."""
    param = param if isinstance(param, dict) else {}
    return {
        "name": str(param.get("name", "") or ""),
        "type": str(param.get("type", "str") or "str").lower(),
        "description": str(param.get("description", "") or ""),
        "mandatory": bool(param.get("mandatory", False)),
        "default": param.get("default"),
        "options": param.get("options"),
        "options_from": param.get("options_from") or param.get("choices_from"),
        "default_from": param.get("default_from"),
        "show_if": param.get("show_if"),
        "widget": param.get("widget"),
        "is_secret": bool(param.get("is_secret", False)),
    }


def normalize_parameter(param: Any) -> Dict[str, Any]:
    """Normalise one parameter declaration using lollms_client's vocabulary."""
    if _schema is not None and hasattr(_schema, "normalize_parameter"):
        try:
            return _schema.normalize_parameter(param)
        except Exception:
            pass
    return _fallback_normalize_parameter(param)


def normalize_command(cmd: Any, *, scope: str, invocable: bool) -> Dict[str, Any]:
    """Normalise one command declaration (either scope) into a UI-ready dict."""
    if _schema is not None and hasattr(_schema, "normalize_command"):
        try:
            return _schema.normalize_command(cmd, scope=scope, invocable=invocable)
        except Exception:
            pass
    cmd = cmd if isinstance(cmd, dict) else {}
    name = str(cmd.get("name", "") or "")
    templates = cmd.get("templates") if isinstance(cmd.get("templates"), list) else []
    co_commands = cmd.get("co_commands")
    if not isinstance(co_commands, list):
        co_commands = [cmd["co_command"]] if cmd.get("co_command") else []
    output = cmd.get("output")
    callback = cmd.get("callback")
    return {
        "name": name,
        "title": str(cmd.get("title") or name),
        "description": str(cmd.get("description", "") or ""),
        "scope": scope,
        "interactive": bool(cmd.get("interactive", False)),
        "parameters": [normalize_parameter(p) for p in (cmd.get("parameters") or [])],
        "output": [normalize_parameter(p) for p in output] if output else None,
        "callback": [normalize_parameter(p) for p in callback] if callback else None,
        "templates": templates,
        "co_commands": co_commands,
        "invocable": bool(name) and bool(invocable),
    }


def normalize_declared_commands(
    description: Dict[str, Any],
    method_names: Optional[set],
) -> Dict[str, List[Dict[str, Any]]]:
    """Return ``{"commands": [...], "profile_commands": [...]}`` normalized.

    ``method_names`` is the set of callables exposed by the binding class (or
    None when the class could not be resolved — then nothing is marked
    invocable, matching the discovery contract).
    """
    description = description if isinstance(description, dict) else {}
    result: Dict[str, List[Dict[str, Any]]] = {"commands": [], SCOPE_PROFILE + "_commands": []}

    def _is_invocable(name: str) -> bool:
        if not name or method_names is None:
            return False
        return name in method_names

    for scope, key in ((SCOPE_BINDING, "commands"), (SCOPE_PROFILE, "profile_commands")):
        block = description.get(key)
        if not isinstance(block, list):
            continue
        target = result["commands"] if scope == SCOPE_BINDING else result["profile_commands"]
        for raw in block:
            if not isinstance(raw, dict):
                continue
            cname = str(raw.get("name") or "").strip()
            if not cname:
                continue
            target.append(normalize_command(raw, scope=scope, invocable=_is_invocable(cname)))
    return result


def command_by_name(description: Dict[str, Any], command_name: str) -> Optional[Dict[str, Any]]:
    """Find a raw command declaration (any scope) by name."""
    description = description if isinstance(description, dict) else {}
    for key in ("commands", "profile_commands"):
        for entry in (description.get(key) or []):
            if isinstance(entry, dict) and str(entry.get("name") or "").strip() == command_name:
                return entry
    return None


def command_scope(description: Dict[str, Any], command_name: str) -> Optional[str]:
    """Return 'binding' or 'profile' for a declared command name (None if absent)."""
    description = description if isinstance(description, dict) else {}
    for entry in (description.get("commands") or []):
        if isinstance(entry, dict) and str(entry.get("name") or "").strip() == command_name:
            return SCOPE_BINDING
    for entry in (description.get("profile_commands") or []):
        if isinstance(entry, dict) and str(entry.get("name") or "").strip() == command_name:
            return SCOPE_PROFILE
    return None


def build_profile_dict(
    binding_data: Dict[str, Any],
    profile_alias: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Assemble the profile dict handed to a profile command.

    The guide specifies the profile dict aggregates every per-profile config key
    (lower-cased) plus an ``alias`` entry — e.g. ``{"alias": "my_voice",
    "binding_alias": "xtts1", "model_name": "xtts_v2", "voice": "af_heart"}``.

    Sources, in order of precedence (later wins):
      1. the binding's default profile (``default_model_name`` as model_name)
      2. the ``model_aliases`` entry matching ``profile_alias`` (or the binding
         default when no alias is given).
    """
    if not isinstance(binding_data, dict):
        return None

    binding_alias = binding_data.get("alias")
    model_aliases = binding_data.get("model_aliases") or {}
    default_model = binding_data.get("default_model_name")

    profile: Dict[str, Any] = {
        "alias": profile_alias or None,
        "binding_alias": binding_alias,
    }

    selected: Optional[Dict[str, Any]] = None
    if profile_alias and isinstance(model_aliases, dict):
        raw = model_aliases.get(profile_alias)
        if isinstance(raw, dict):
            selected = raw
    if selected is None and isinstance(model_aliases, dict):
        # Fall back to any profile flagged default, else the first entry.
        for alias_name, raw in model_aliases.items():
            if isinstance(raw, dict) and raw.get("is_default"):
                selected = raw
                profile["alias"] = profile.get("alias") or alias_name
                break
    if selected is not None:
        for key, value in selected.items():
            if key is None:
                continue
            profile[str(key).lower()] = value
        if not profile.get("model_name") and default_model:
            profile["model_name"] = selected.get("model_name") or default_model
    elif default_model:
        profile["model_name"] = default_model

    if not profile.get("model_name") and default_model:
        profile["model_name"] = default_model

    return profile


def invoke_profile_aware(fn: Any, profile: Optional[Dict[str, Any]] = None) -> Any:
    """Call a dynamic hook forwarding ``profile`` only when it accepts it."""
    if _schema is not None and hasattr(_schema, "invoke_profile_aware"):
        try:
            return _schema.invoke_profile_aware(fn, profile=profile)
        except Exception:
            pass
    if not callable(fn):
        return None
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        try:
            return fn(profile=profile)
        except TypeError:
            return fn()
    params = sig.parameters
    accepts_profile = (
        "profile" in params
        or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    )
    return fn(profile=profile) if accepts_profile else fn()


def resolve_options(
    binding: Any,
    param: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
) -> List[Any]:
    """Resolve a parameter's options honoring ``options_from`` (never raises)."""
    if _schema is not None and hasattr(_schema, "resolve_options"):
        try:
            return _schema.resolve_options(binding, param, profile=profile)
        except Exception:
            pass
    options = param.get("options") if isinstance(param, dict) else None
    options_from = param.get("options_from") if isinstance(param, dict) else None
    if options_from and binding is not None:
        fn = getattr(binding, str(options_from), None)
        if callable(fn):
            try:
                dyn = invoke_profile_aware(fn, profile=profile)
                if isinstance(dyn, dict):
                    dyn = list(dyn.keys())
                elif isinstance(dyn, (list, tuple, set)):
                    dyn = list(dyn)
                if dyn:
                    return dyn
            except Exception:
                pass
    if isinstance(options, (list, tuple)):
        return list(options)
    return []


def resolve_default(
    binding: Any,
    param: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
) -> Any:
    """Resolve a parameter's default honoring ``default_from`` (never raises)."""
    if _schema is not None and hasattr(_schema, "resolve_default"):
        try:
            return _schema.resolve_default(binding, param, profile=profile)
        except Exception:
            pass
    default = param.get("default") if isinstance(param, dict) else None
    default_from = param.get("default_from") if isinstance(param, dict) else None
    if default_from and binding is not None:
        fn = getattr(binding, str(default_from), None)
        if callable(fn):
            try:
                dyn = invoke_profile_aware(fn, profile=profile)
                if dyn is not None:
                    return dyn
            except Exception:
                pass
    return default


def extract_rich_outputs(result: Any) -> List[Dict[str, Any]]:
    """Extract the documented ``outputs[]`` envelope from a command result."""
    if _schema is not None and hasattr(_schema, "extract_rich_outputs"):
        try:
            return _schema.extract_rich_outputs(result)
        except Exception:
            pass
    if not isinstance(result, dict):
        return []
    raw = result.get("outputs")
    if not isinstance(raw, list):
        return []
    items: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        itype = str(item.get("type") or "text").lower()
        if itype not in SUPPORTED_OUTPUT_TYPES:
            itype = "json"
        norm = dict(item)
        norm["type"] = itype
        items.append(norm)
    return items


def is_command_success(result: Any) -> bool:
    """Judge a command return value as success/failure per the documented contract."""
    if _schema is not None and hasattr(_schema, "is_command_success"):
        try:
            return _schema.is_command_success(result)
        except Exception:
            pass
    if isinstance(result, dict):
        status = result.get("status", result.get("success"))
        if status is None:
            return not bool(result.get("error"))
        return bool(status) and not bool(result.get("error"))
    if isinstance(result, bool):
        return result
    return True
