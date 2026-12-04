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


import time  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest.mock import AsyncMock, patch  # noqa: E402

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.tigomonitor.const import DOMAIN  # noqa: E402
from fake_link import FakeLink  # noqa: E402

CCA = "04:C0:5B:12:34:56"
PROXY = "AA:00:00:00:00:01"  # an ESPHome proxy's source address; its name is proxy-garage


@pytest.fixture
async def setup_entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def bt():
    """Home Assistant's Bluetooth API as the integration calls it, with the
    devices and scanners each test sets."""
    state = SimpleNamespace(infos=[], scanners=1)

    def info(mac):
        return next((i for i in state.infos if i.address == mac), None)

    with patch.multiple(
        "homeassistant.components.bluetooth",
        async_discovered_service_info=lambda hass, connectable=True: list(state.infos),
        async_scanner_count=lambda hass, connectable=True: state.scanners,
        async_ble_device_from_address=lambda hass, mac, connectable=True: (
            SimpleNamespace(address=mac) if info(mac) else None),
        async_last_service_info=lambda hass, mac, connectable=True: info(mac),
        async_scanner_by_source=lambda hass, source: SimpleNamespace(
            name={PROXY: "proxy-garage"}.get(source, source)),
    ):
        yield state


def heard(mac, name, rssi, source):
    return SimpleNamespace(address=mac, name=name, rssi=rssi, source=source, time=time.monotonic() - 4)


@pytest.fixture
def discovered(bt):
    bt.infos = [heard(CCA, "Tigo CCA", -60, PROXY), heard("AA:BB:CC:00:11:22", "Speaker", -40, "hci0")]
    return bt


@pytest.fixture
def discovered_other_only(bt):
    bt.infos = [heard("AA:BB:CC:00:11:22", "Speaker", -40, "hci0")]
    return bt


@pytest.fixture
def no_scanners(bt):
    bt.scanners = 0
    return bt


@pytest.fixture
def fake_link():
    """connect_cca, giving each session its own FakeLink to the made-up CCA."""
    FakeLink.open_now = FakeLink.max_open = 0
    links = []

    async def connect(hass, mac):
        link = FakeLink()
        links.append(link)
        return await link.connect()

    with patch("custom_components.tigomonitor.services.connect_cca", AsyncMock(side_effect=connect)) as mock:
        yield SimpleNamespace(connect=mock, links=links)
