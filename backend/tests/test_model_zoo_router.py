
"""Unit tests for the hardware-aware Model Zoo admin router.

Scope: the router is a thin REST facade over ``lollms_client.LocalModelInstaller``.
These tests exercise the pure helpers (hardware payload, entry resolution) with a
stubbed installer so they stay fast and independent of the host's GPU/HF network.
"""
import pytest

from backend.routers.admin import model_zoo as zoo


class _FakeHardware:
    vram_gb = 16.0
    system_ram_gb = 32.0
    unified_memory = False
    effective_gpu_budget_gb = 16.0
    gpu_name = "Fake GPU"
    has_cuda = True
    platform = "linux"
    summary = "16 GB"

    def tier_label(self):
        return "16gb"


class _FakeEntry:
    def __init__(self, entry_id, filename, title="T", family="F"):
        self.id = entry_id
        self.title = title
        self.family = family
        self.artifacts = [type("A", (), {"filename": filename})()]


class _FakeInstaller:
    hardware = _FakeHardware()

    def list(self, modality=None):
        return [
            _FakeEntry("llama_cpp_server:org/repo/a.gguf", "a.gguf", "Model A", "A-family"),
            _FakeEntry("llama_cpp_server:org/repo/b.gguf", "b.gguf", "Model B", "B-family"),
        ]


def test_hardware_payload_exposes_tier_and_vram():
    payload = zoo._hardware_payload(_FakeInstaller())
    assert payload["vram_gb"] == 16.0
    assert payload["tier"] == "16gb"
    assert payload["gpu_name"] == "Fake GPU"


def test_resolve_entry_by_exact_id():
    entry = zoo._resolve_entry(_FakeInstaller(), "llama_cpp_server:org/repo/b.gguf")
    assert entry is not None and entry.title == "Model B"


def test_resolve_entry_by_filename_fallback():
    entry = zoo._resolve_entry(_FakeInstaller(), "a.gguf")
    assert entry is not None and entry.title == "Model A"


def test_resolve_entry_returns_none_when_absent():
    assert zoo._resolve_entry(_FakeInstaller(), "nope.gguf") is None


def test_install_request_defaults():
    req = zoo.ModelZooInstallRequest(entry_id="x")
    assert req.install_runtime is True and req.download is True


@pytest.mark.parametrize("modality", zoo.SUPPORTED_MODALITIES)
def test_supported_modalities_tuple(modality):
    assert modality in zoo.SUPPORTED_MODALITIES
