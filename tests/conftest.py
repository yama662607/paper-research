"""Pytest helpers for paper-download-kyoto-u tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def save_to_zotero():
    script_path = Path(__file__).resolve().parent.parent / "skills" / "paper-research" / "scripts" / "save_to_zotero.py"
    spec = importlib.util.spec_from_file_location("save_to_zotero", script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
