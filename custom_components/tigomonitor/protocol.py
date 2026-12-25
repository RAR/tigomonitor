"""The Tigo CCA's Bluetooth command protocol, as the Tigo app speaks it.

A copy of components/tigo_monitor/tigo_cca_ble_protocol.h, which the ESP32
and the Pi build share; tests/host/ha_integration_protocol_test.py holds the
two to the same vectors. Change one and you change the other.

    request  = [reqNum] "cmd=X[ params]" '\\0', written with response to one
               characteristic of the Tigo service; reqNum is 1..255.
    reply    = notifications on another characteristic: byte 0 echoes
               reqNum, bytes 1-2 are overhead, the body is from byte 3 on,
               and the reply is complete at a body byte '\\0'.
    session  = protected commands carry sid = SHA-512 hex of (uts + 159260),
               uts being the nonce in the CCA's DEVICE_INFO reply.

Standard library only: the host tests run it without Home Assistant.
"""
from __future__ import annotations

import hashlib

SERVICE_UUID = "d3dadcba-e4fa-4016-ba33-8bcc671999a7"
SESSION_SEED = 159260  # the app's constant

_UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~")


def session_key_input(uts: int) -> str:
    """What gets hashed for the session key."""
    return str(uts + SESSION_SEED)


def session_key(uts: int) -> str:
    """The sid protected commands carry: SHA-512 hex, lowercase."""
    return hashlib.sha512(session_key_input(uts).encode()).hexdigest()


def is_unauthorized(reply: str) -> bool:
    """The reply a protected command gets with a missing or stale sid."""
    return "Unauthorized request" in reply


def uri_encode(value: str) -> str:
    """Encode a parameter as the app's CK() does: RFC 3986 unreserved
    characters kept, every other UTF-8 byte as %XX in uppercase hex."""
    return "".join(chr(b) if b in _UNRESERVED else f"%{b:02X}" for b in value.encode())


def command_text(cmd: str, params: str, sid: str) -> str:
    """"cmd=X", then params (already encoded) and the sid, in the app's order."""
    text = "cmd=" + cmd
    if params:
        text += " " + params
    if sid:
        text += " sid=" + sid
    return text


def next_request_number(n: int) -> int:
    """The request number after n; 0 is never used."""
    n = (n + 1) & 0xFF
    return n or 1


def request_frame(n: int, text: str) -> bytes:
    """The bytes to write for one request."""
    return bytes([n]) + text.encode() + b"\0"


class ReplyBuffer:
    """One reply, gathered from its notifications."""

    def __init__(self) -> None:
        self._body = bytearray()

    def add(self, value: bytes) -> bool:
        """Add one notification's body. False for one too short to carry one."""
        if len(value) < 4:
            return False
        self._body += value[3:]
        return True

    @property
    def complete(self) -> bool:
        return bool(self._body) and self._body[-1] == 0

    def text(self) -> str:
        """The reply without its terminating zero. A CCA's bytes need not be
        UTF-8 (an SSID is bytes), so those that aren't become U+FFFD, as the
        Pi build's JSON does."""
        body = self._body[:-1] if self.complete else self._body
        return body.decode("utf-8", errors="replace")
