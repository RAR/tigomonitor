"""Fixtures for the TigoMonitor integration's tests, run in Home Assistant's
own test harness (pytest-homeassistant-custom-component). The repository
root goes on sys.path so Home Assistant finds custom_components/, and
linux/tools for the made-up CCA (fake_link.py) the host tests use too."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "linux/tools"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield
