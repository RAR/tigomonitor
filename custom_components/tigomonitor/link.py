"""A GattLink (session.py) over Home Assistant's Bluetooth: whichever
adapter or ESPHome proxy hears the CCA best, as Home Assistant chooses."""
from __future__ import annotations

from typing import Callable

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .protocol import SERVICE_UUID


class CcaNotHeard(Exception):
    """Home Assistant has no connectable advertisement from the CCA."""


class BleakGattLink:
    def __init__(self, client: BleakClientWithServiceCache) -> None:
        self._client = client

    def characteristics(self) -> list[tuple[object, set[str]]]:
        service = self._client.services.get_service(SERVICE_UUID)
        if service is None:
            return []
        return [(char, set(char.properties)) for char in service.characteristics]

    async def start_notify(self, char: object, callback: Callable[[bytes], None]) -> None:
        await self._client.start_notify(char, lambda _char, data: callback(bytes(data)))

    async def stop_notify(self, char: object) -> None:
        await self._client.stop_notify(char)

    async def write(self, char: object, data: bytes) -> None:
        # With response, as the firmware writes: a request longer than one
        # packet then goes as a long write, which the CCA reassembles.
        await self._client.write_gatt_char(char, data, response=True)

    async def disconnect(self) -> None:
        await self._client.disconnect()


async def connect_cca(hass: HomeAssistant, mac: str) -> BleakGattLink:
    device = bluetooth.async_ble_device_from_address(hass, mac, connectable=True)
    if device is None:
        raise CcaNotHeard(mac)
    client = await establish_connection(BleakClientWithServiceCache, device, "TigoMonitor CCA")
    return BleakGattLink(client)


def source_of(hass: HomeAssistant, mac: str) -> str:
    """The adapter or proxy that last heard mac, by its name when it has one."""
    info = bluetooth.async_last_service_info(hass, mac, connectable=True)
    return scanner_name(hass, info.source) if info else ""


def scanner_name(hass: HomeAssistant, source: str) -> str:
    scanner = bluetooth.async_scanner_by_source(hass, source)
    return getattr(scanner, "name", None) or source
