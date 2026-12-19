"""One CCA session as the TigoMonitor integration runs it
(custom_components/tigomonitor/session.py), against the mock CCA the Pi's
e2e tests use (linux/tools/mock_cca.py), over a fake GATT link
(linux/tools/fake_link.py) in place of Home Assistant's Bluetooth.
Standard library only, so it runs in the dev container. All values invented.
"""
import asyncio
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "linux/tools"))
sys.path.insert(0, str(root / "custom_components/tigomonitor"))
from fake_link import FakeLink  # noqa: E402
from session import run_session  # noqa: E402

fail = 0


def expect(what, got, want):
    global fail
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {what}: {got!r}" + ("" if ok else f", want {want!r}"))
    fail |= not ok


def run(cmds, link=None, connect=None, **kw):
    link = link or FakeLink()
    return asyncio.run(run_session(connect or link.connect, [(c, "") for c in cmds], **kw)), link


r, link = run(["NETWORK_INFO"])
expect("device info", json.loads(r.device_info)["serial"], "00000000TEST")
expect("network info", json.loads(r.replies["NETWORK_INFO"])["eth"]["ip"], "192.0.2.10")
expect("Latin-1 SSID", json.loads(r.replies["NETWORK_INFO"])["wlan"]["ssid"], "Caf�")
expect("no error", r.error, None)
expect("cmds in order", link.cmds, ["DEVICE_INFO", "NETWORK_INFO"])
expect("notify off and disconnected", link.log[-2:], ["notify-off", "disconnect"])
expect("request numbers carry on", run(["NETWORK_INFO"], request_number=r.request_number)[0].request_number,
       r.request_number + 2)

r, _ = run(["NETWORK_INFO"], FakeLink(uts=False))
expect("no uts", r.error, "the CCA's DEVICE_INFO had no uts, so no session key")
expect("device info kept anyway", json.loads(r.device_info)["serial"], "00000000TEST")

r, _ = run(["NETWORK_INFO"], FakeLink(accept_sid=False))
expect("bad key", r.error, "the CCA rejected the session key for NETWORK_INFO")

r, link = run(["NETWORK_INFO"], FakeLink(silent=True), reply_timeout=0.2)
expect("timeout", r.error, "the CCA did not answer within 0.2 s")
expect("disconnected anyway", link.log[-1], "disconnect")

r, link = run(["NETWORK_INFO"], FakeLink(has_service=False))
expect("no service", r.error, "the CCA's Tigo service did not appear")
expect("disconnected after no service", link.log[-1:], ["disconnect"])


async def refused():
    raise OSError("busy")


r, _ = run(["NETWORK_INFO"], connect=refused)
expect("connect failed", r.error, "could not connect to the CCA: busy")

r, _ = run(["NETWORK_WIFI_SCAN", "DISCOVERY_STATUS"])
expect("two commands, replies kept in order", list(r.replies), ["NETWORK_WIFI_SCAN", "DISCOVERY_STATUS"])
expect("wifi scan reply", json.loads(r.replies["NETWORK_WIFI_SCAN"]), [{"ssid": "ExampleNet", "rssi": -55}])

if fail:
    sys.exit(1)
print("ha_integration_session_test: all passed")
