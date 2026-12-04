"""cca_scan and cca_request: the CCA through whatever Bluetooth Home Assistant
has, admins only, and only the commands the CCA page sends."""
import asyncio
import json

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from custom_components.tigomonitor.const import DOMAIN
from fake_link import FakeLink

from conftest import CCA


async def call_request(hass, data):
    return await hass.services.async_call(DOMAIN, "cca_request", data, blocking=True, return_response=True)


async def test_scan_lists_only_cca_addresses(hass, setup_entry, discovered):
    r = await hass.services.async_call(DOMAIN, "cca_scan", {}, blocking=True, return_response=True)
    assert r["api"] == 1 and r["scanners"] == 1
    assert [d["mac"] for d in r["devices"]] == [CCA]
    assert r["devices"][0]["source"] == "proxy-garage"
    assert r["devices"][0]["rssi"] == -60 and r["devices"][0]["age_s"] == 4


async def test_request_runs_a_session(hass, setup_entry, discovered, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]})
    assert r["api"] == 1 and r["mac"] == CCA and r["error"] is None
    assert r["source"] == "proxy-garage"
    assert json.loads(r["device_info"])["serial"] == "00000000TEST"
    assert json.loads(r["replies"]["NETWORK_INFO"])["eth"]["ip"] == "192.0.2.10"


async def test_params_reach_the_cca(hass, setup_entry, discovered, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "NETWORK_WIFI_CONNECT", "params": "nid=My%20Net pwd=p%20w"}]})
    assert json.loads(r["replies"]["NETWORK_WIFI_CONNECT"]) == {"code": 0, "nid": "My Net", "pwd_len": 3}


async def test_lowercase_mac_is_found(hass, setup_entry, discovered, fake_link):
    r = await call_request(hass, {"mac": CCA.lower(), "commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["mac"] == CCA and r["error"] is None


async def test_off_list_command_refused_before_connecting(hass, setup_entry, discovered, fake_link):
    with pytest.raises(ServiceValidationError):
        await call_request(hass, {"commands": [{"cmd": "FACTORY_RESET"}]})
    fake_link.connect.assert_not_awaited()


# The params go to the CCA after the cmd and before a valid sid, so they are
# held to what the daemon builds: Wi-Fi join's nid and pwd, encoded, and
# nothing for any other command. Otherwise another command could ride in
# them past the allowlist.
@pytest.mark.parametrize("cmd, params", [
    ("NETWORK_INFO", "cmd=FACTORY_RESET"),
    ("NETWORK_INFO", "x=1"),
    ("NETWORK_WIFI_CONNECT", "nid=Net pwd=x cmd=FACTORY_RESET"),
    ("NETWORK_WIFI_CONNECT", "nid=Net pwd=x sid=0"),
    ("NETWORK_WIFI_CONNECT", "nid=My Net pwd=x"),
    ("NETWORK_WIFI_CONNECT", "nid= pwd=x"),
    ("NETWORK_WIFI_CONNECT", "pwd=x nid=Net"),
    ("NETWORK_WIFI_CONNECT", "nid=Net%2 pwd=x"),
    ("NETWORK_WIFI_CONNECT", "nid=Net pwd=x\n"),
])
async def test_params_beyond_what_the_page_sends_refused_before_connecting(
        hass, setup_entry, discovered, fake_link, cmd, params):
    with pytest.raises(ServiceValidationError):
        await call_request(hass, {"commands": [{"cmd": cmd, "params": params}]})
    fake_link.connect.assert_not_awaited()


async def test_wifi_join_with_an_open_network(hass, setup_entry, discovered, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "NETWORK_WIFI_CONNECT", "params": "nid=Open%7ENet pwd="}]})
    assert json.loads(r["replies"]["NETWORK_WIFI_CONNECT"]) == {"code": 0, "nid": "Open~Net", "pwd_len": 0}


async def test_admins_only(hass, setup_entry, discovered, hass_read_only_user):
    for service, data in (("cca_scan", {}), ("cca_request", {"commands": [{"cmd": "DEVICE_INFO"}]})):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True,
                                           context=Context(user_id=hass_read_only_user.id))


async def test_two_at_once_take_turns(hass, setup_entry, discovered, fake_link):
    a, b = await asyncio.gather(call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]}),
                                call_request(hass, {"commands": [{"cmd": "NETWORK_WIFI_SCAN"}]}))
    assert a["error"] is None and b["error"] is None
    assert FakeLink.max_open == 1


async def test_request_numbers_carry_on(hass, setup_entry, discovered, fake_link):
    await call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]})
    await call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]})
    assert hass.data[DOMAIN]["request_number"] == 4


async def test_no_scanner(hass, setup_entry, no_scanners, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["error"] == "Home Assistant has no Bluetooth adapter or proxy that can connect"
    fake_link.connect.assert_not_awaited()


async def test_none_found(hass, setup_entry, discovered_other_only, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["error"] == "no Tigo CCA found over Bluetooth; is it within range?"


async def test_not_heard(hass, setup_entry, discovered_other_only, fake_link):
    r = await call_request(hass, {"mac": CCA, "commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["error"].startswith("the CCA is not advertising over Bluetooth")
    fake_link.connect.assert_not_awaited()


async def test_unload_removes_services(hass, setup_entry):
    assert hass.services.has_service(DOMAIN, "cca_request")
    await hass.config_entries.async_unload(setup_entry.entry_id)
    assert not hass.services.has_service(DOMAIN, "cca_request")
    assert not hass.services.has_service(DOMAIN, "cca_scan")


def test_any_ssid_and_password_the_page_sends_passes():
    # The daemon encodes them as protocol.uri_encode does (the host tests hold
    # it to the C++ one), so every byte, and an empty password, must pass.
    from custom_components.tigomonitor.protocol import uri_encode
    from custom_components.tigomonitor.services import params_allowed
    every_byte = bytes(range(256)).decode("latin-1")
    for nid, pwd in [(every_byte, every_byte), ("Café ☀", ""), (" ", "%")]:
        assert params_allowed("NETWORK_WIFI_CONNECT", f"nid={uri_encode(nid)} pwd={uri_encode(pwd)}")
