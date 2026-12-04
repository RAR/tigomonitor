"""One CCA session over any GATT link: what linux/src/cca_ble.cpp's session_()
does over BlueZ, for the TigoMonitor integration to run over Home
Assistant's Bluetooth.

Connect, find the Tigo service's two characteristics, DEVICE_INFO (whose
uts makes the session key), each command with that key, then stop
notifications and disconnect, always. The errors are the Pi build's words,
so the CCA page reads the same either way. Standard library only: the
host tests drive it with a fake link (linux/tools/fake_link.py).
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Protocol

try:
    from .protocol import (
        ReplyBuffer,
        command_text,
        is_unauthorized,
        next_request_number,
        request_frame,
        session_key,
    )
except ImportError:  # imported on its own, as the host tests do
    from protocol import (  # type: ignore[no-redef]
        ReplyBuffer,
        command_text,
        is_unauthorized,
        next_request_number,
        request_frame,
        session_key,
    )


class GattLink(Protocol):
    """A connected link to the CCA."""

    def characteristics(self) -> list[tuple[object, set[str]]]:
        """The Tigo service's characteristics with their property names, or
        [] if the CCA has no such service."""

    async def start_notify(self, char: object, callback: Callable[[bytes], None]) -> None: ...

    async def stop_notify(self, char: object) -> None: ...

    async def write(self, char: object, data: bytes) -> None:
        """Write with response."""

    async def disconnect(self) -> None: ...


@dataclass
class SessionResult:
    device_info: str | None = None
    replies: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    request_number: int = 0


class _Failed(Exception):
    pass


def _uts(device_info: str) -> int:
    """DEVICE_INFO's uts, as a number or a string of digits; 0 if neither."""
    try:
        info = json.loads(device_info)
    except ValueError:
        return 0
    uts = info.get("uts") if isinstance(info, dict) else None
    if isinstance(uts, int) and not isinstance(uts, bool) and uts > 0:
        return uts
    if isinstance(uts, str) and uts.isdigit():
        return int(uts)
    return 0


async def run_session(
    connect: Callable[[], Awaitable[GattLink]],
    commands: list[tuple[str, str]],
    *,
    request_number: int = 0,
    reply_timeout: float = 30.0,
) -> SessionResult:
    """Run DEVICE_INFO and then commands, each (cmd, encoded params), on one
    connection. Never raises: a failure is the result's error, with the
    replies that came before it."""
    result = SessionResult(request_number=request_number)
    try:
        link = await connect()
    except Exception as err:  # noqa: BLE001 - any failure to connect is reported, not raised
        result.error = f"could not connect to the CCA: {err}"
        return result

    notify_char = None
    reply = {"buffer": ReplyBuffer(), "done": asyncio.Event()}

    def on_value(value: bytes) -> None:
        if reply["buffer"].add(bytes(value)) and reply["buffer"].complete:
            reply["done"].set()

    async def exchange(char: object, text: str) -> str:
        result.request_number = next_request_number(result.request_number)
        reply["buffer"], reply["done"] = ReplyBuffer(), asyncio.Event()
        try:
            await link.write(char, request_frame(result.request_number, text))
        except Exception as err:  # noqa: BLE001
            raise _Failed(f"write to the CCA failed: {err}") from err
        try:
            await asyncio.wait_for(reply["done"].wait(), reply_timeout)
        except asyncio.TimeoutError as err:
            raise _Failed(f"the CCA did not answer within {reply_timeout:g} s") from err
        return reply["buffer"].text()

    try:
        write_char = None
        for char, props in link.characteristics():
            if props & {"notify", "indicate"}:
                notify_char = char
            if "write" in props:
                write_char = char
        if notify_char is None or write_char is None:
            notify_char = None
            raise _Failed("the CCA's Tigo service did not appear")
        await link.start_notify(notify_char, on_value)

        result.device_info = await exchange(write_char, command_text("DEVICE_INFO", "", ""))
        uts = _uts(result.device_info)
        if not uts:
            raise _Failed("the CCA's DEVICE_INFO had no uts, so no session key")
        sid = session_key(uts)
        for cmd, params in commands:
            text = await exchange(write_char, command_text(cmd, params, sid))
            if is_unauthorized(text):
                raise _Failed(f"the CCA rejected the session key for {cmd}")
            result.replies[cmd] = text
    except _Failed as err:
        result.error = str(err)
    finally:
        if notify_char is not None:
            try:
                await link.stop_notify(notify_char)
            except Exception:  # noqa: BLE001 - the link may already be gone
                pass
        try:
            await link.disconnect()
        except Exception:  # noqa: BLE001
            pass
    return result
