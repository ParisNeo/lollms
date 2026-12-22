
"""Regression tests for the Apps Zoo install payload contract.

Bug being locked down
---------------------
Apps are served by the platform under their Apps Studio sub-path: they never
own a port. ``AppInstallModal.vue`` therefore sends **only**
``{repository, folder_name}`` for apps (port/autostart are MCP-only fields).
``AppInstallRequest.port`` used to be a *required* ``int`` constrained to
``1024 < port < 65536``, so FastAPI answered every app install with **422
Unprocessable Entity** -- the "Install" button did nothing.

These tests pin the contract:
* an app install payload without ``port`` must validate;
* an explicit port must still be range-checked;
* an out-of-range port must be rejected (for MCP installs, which keep one).
"""

import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError


def _load_service_models():
    """Load ``backend/models/service.py`` in isolation.

    Importing the package would drag in ``backend.models.user`` (which uses
    ``EmailStr`` and therefore needs the optional ``email-validator`` extra).
    These tests only care about the install payload contract, so the module is
    executed directly by path.
    """
    module_path = Path(__file__).resolve().parents[1] / "models" / "service.py"
    spec = importlib.util.spec_from_file_location("_service_models_for_test", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_service_models = _load_service_models()
AppInstallRequest = _service_models.AppInstallRequest


# The exact payload AppInstallModal.vue sends for an *app* install.
APP_PAYLOAD = {
    "repository": "Official LoLLMs Apps Zoo",
    "folder_name": "system_prompt_crafter",
}


class TestAppInstallRequestAcceptsPortlessAppPayload:
    def test_port_is_optional(self):
        req = AppInstallRequest(**APP_PAYLOAD)
        assert req.repository == APP_PAYLOAD["repository"]
        assert req.folder_name == APP_PAYLOAD["folder_name"]
        assert req.port is None

    def test_autostart_defaults_to_false(self):
        req = AppInstallRequest(**APP_PAYLOAD)
        assert req.autostart is False

    def test_missing_repository_is_still_rejected(self):
        with pytest.raises(ValidationError):
            AppInstallRequest(folder_name="system_prompt_crafter")

    def test_missing_folder_name_is_still_rejected(self):
        with pytest.raises(ValidationError):
            AppInstallRequest(repository="Official LoLLMs Apps Zoo")


class TestAppInstallRequestPortValidation:
    """MCP installs still send a port; the range constraint stays enforced."""

    def test_valid_port_is_accepted(self):
        req = AppInstallRequest(**APP_PAYLOAD, port=9601)
        assert req.port == 9601

    def test_lower_bound_is_inclusive_exclusive(self):
        with pytest.raises(ValidationError):
            AppInstallRequest(**APP_PAYLOAD, port=1024)  # gt=1024
        assert AppInstallRequest(**APP_PAYLOAD, port=1025).port == 1025

    def test_upper_bound_is_exclusive(self):
        with pytest.raises(ValidationError):
            AppInstallRequest(**APP_PAYLOAD, port=65536)  # lt=65536
        assert AppInstallRequest(**APP_PAYLOAD, port=65535).port == 65535

    def test_negative_port_rejected(self):
        with pytest.raises(ValidationError):
            AppInstallRequest(**APP_PAYLOAD, port=-1)
