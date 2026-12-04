"""TigoMonitor: lets the TigoMonitor app reach the Tigo CCA through Home
Assistant's Bluetooth, its adapters and ESPHome proxies included.

The app calls two services, cca_scan and cca_request. The integration has
no entities: the app's MQTT discovery gives Home Assistant its sensors.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True
