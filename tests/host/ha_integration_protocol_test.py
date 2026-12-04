"""The TigoMonitor integration's CCA protocol (custom_components/tigomonitor/
protocol.py) against the shared header it copies,
components/tigo_monitor/tigo_cca_ble_protocol.h: the same vectors as
tests/host/cca_ble_protocol_test.cpp, so the Python and the C++ put the same
bytes on the air. Standard library only, so it runs in the dev container.
The SSIDs and nonces here are made up.
"""
import hashlib
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "custom_components/tigomonitor"))
from protocol import (  # noqa: E402
    ReplyBuffer,
    command_text,
    is_unauthorized,
    next_request_number,
    request_frame,
    session_key,
    session_key_input,
    uri_encode,
)

fail = 0


def expect(what, got, want):
    global fail
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {what}: {got!r}" + ("" if ok else f", want {want!r}"))
    fail |= not ok


expect("unreserved kept", uri_encode("Az09-_.~"), "Az09-_.~")
expect("space", uri_encode("My Net"), "My%20Net")
expect("app's extra set", uri_encode("a!'()*b"), "a%21%27%28%29%2Ab")
expect("= and &", uri_encode("p=w&d"), "p%3Dw%26d")
expect("UTF-8 bytes, uppercase hex", uri_encode("é"), "%C3%A9")
expect("bare", command_text("DEVICE_INFO", "", ""), "cmd=DEVICE_INFO")
expect("sid", command_text("NETWORK_INFO", "", "abc"), "cmd=NETWORK_INFO sid=abc")
expect("params before sid", command_text("NETWORK_WIFI_CONNECT", "nid=My%20Net pwd=x", "abc"),
       "cmd=NETWORK_WIFI_CONNECT nid=My%20Net pwd=x sid=abc")
expect("frame", request_frame(7, "cmd=X"), bytes([7]) + b"cmd=X\0")
expect("next", next_request_number(1), 2)
expect("wraps past 0", next_request_number(255), 1)
r = ReplyBuffer()
expect("short piece refused", r.add(bytes([7, 0, 0])), False)
expect("first piece", r.add(bytes([7, 0, 0]) + b'{"a'), True)
expect("not complete", r.complete, False)
r.add(bytes([7, 0, 0]) + b'"}\0')
expect("complete", r.complete, True)
expect("text", r.text(), '{"a"}')
r2 = ReplyBuffer()
r2.add(bytes([1, 0, 0]) + b'{"s":"Caf\xe9"}\0')
expect("Latin-1 byte replaced", r2.text(), '{"s":"Caf�"}')
expect("key input", session_key_input(1700000123), "1700159383")
expect("no 32-bit wrap", session_key_input(4294967295), "4295126555")
expect("key", session_key(1700000123), hashlib.sha512(b"1700159383").hexdigest())
expect("unauthorized", is_unauthorized('{"msg":"Unauthorized request"}'), True)
expect("ok", is_unauthorized('{"msg":"ok"}'), False)

if fail:
    sys.exit(1)
print("ha_integration_protocol_test: all passed")
