"""The two services the TigoMonitor app calls through the Supervisor's Core API.

cca_scan lists the CCAs Home Assistant hears; cca_request runs one CCA
session (DEVICE_INFO, then the commands) and returns the replies. Both are
for admins only (the Supervisor's own user is one), and cca_request sends
only the commands the CCA page sends. The responses carry API, which the
app checks before it reads them.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import voluptuous as vol
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import ALLOWED_COMMANDS, API, CCA_PREFIX, COMMAND_PARAMS, DOMAIN, SERVICE_REQUEST, SERVICE_SCAN
from .link import connect_cca, scanner_name, source_of
from .session import run_session

NO_SCANNER = "Home Assistant has no Bluetooth adapter or proxy that can connect"
NONE_FOUND = "no Tigo CCA found over Bluetooth; is it within range?"
# The Pi build's words (linux/src/cca_ble.cpp), so the page reads the same.
NOT_ADVERTISING = (
    "the CCA is not advertising over Bluetooth. It stops while another device is connected to it, "
    "such as the Tigo app or an ESP32 monitor; try again in a minute"
)

SCAN_SCHEMA = vol.Schema({})
REQUEST_SCHEMA = vol.Schema({
    vol.Optional("mac"): cv.string,
    vol.Required("commands"): [vol.Schema({
        vol.Required("cmd"): cv.string,
        vol.Optional("params", default=""): str,
    })],
})


def scan_response(hass: HomeAssistant) -> dict[str, Any]:
    now = time.monotonic()
    devices = [
        {
            "mac": info.address,
            "name": info.name or "",
            "rssi": info.rssi,
            "source": scanner_name(hass, info.source),
            "age_s": max(0, int(now - info.time)),
        }
        for info in bluetooth.async_discovered_service_info(hass, connectable=True)
        if info.address.upper().startswith(CCA_PREFIX)
    ]
    return {"api": API, "scanners": bluetooth.async_scanner_count(hass, connectable=True), "devices": devices}


def params_allowed(cmd: str, params: str) -> bool:
    pattern = COMMAND_PARAMS.get(cmd)
    return pattern.fullmatch(params) is not None if pattern else params == ""


async def request_response(hass: HomeAssistant, mac: str | None, commands: list[dict]) -> dict[str, Any]:
    for command in commands:
        if command["cmd"] not in ALLOWED_COMMANDS:
            raise ServiceValidationError(f"{command['cmd']} is not a command TigoMonitor sends")
        if not params_allowed(command["cmd"], command.get("params", "")):
            raise ServiceValidationError(f"those aren't params TigoMonitor sends with {command['cmd']}")
    out: dict[str, Any] = {"api": API, "mac": "", "source": "", "device_info": None, "replies": {}, "error": None}
    if bluetooth.async_scanner_count(hass, connectable=True) == 0:
        out["error"] = NO_SCANNER
        return out
    if mac:
        mac = mac.upper()
    else:
        # With no saved CCA, the one heard loudest, as the Pi build picks it.
        devices = scan_response(hass)["devices"]
        if not devices:
            out["error"] = NONE_FOUND
            return out
        mac = max(devices, key=lambda d: d["rssi"])["mac"]
    out["mac"] = mac

    state = hass.data[DOMAIN]
    async with state["lock"]:  # the CCA takes one connection at a time
        if bluetooth.async_ble_device_from_address(hass, mac, connectable=True) is None:
            out["error"] = NOT_ADVERTISING
            return out
        out["source"] = source_of(hass, mac)
        result = await run_session(
            lambda: connect_cca(hass, mac),
            [(c["cmd"], c.get("params", "")) for c in commands],
            request_number=state["request_number"],
        )
        state["request_number"] = result.request_number
    out.update(device_info=result.device_info, replies=result.replies, error=result.error)
    return out


def async_register_services(hass: HomeAssistant) -> None:
    hass.data[DOMAIN] = {"lock": asyncio.Lock(), "request_number": 0}

    async def handle_scan(call: ServiceCall) -> dict[str, Any]:
        return scan_response(hass)

    async def handle_request(call: ServiceCall) -> dict[str, Any]:
        return await request_response(hass, call.data.get("mac"), call.data["commands"])

    async_register_admin_service(hass, DOMAIN, SERVICE_SCAN, handle_scan, SCAN_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)
    async_register_admin_service(hass, DOMAIN, SERVICE_REQUEST, handle_request, REQUEST_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)


def async_unregister_services(hass: HomeAssistant) -> None:
    hass.services.async_remove(DOMAIN, SERVICE_SCAN)
    hass.services.async_remove(DOMAIN, SERVICE_REQUEST)
    hass.data.pop(DOMAIN, None)
