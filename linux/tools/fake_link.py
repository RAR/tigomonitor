"""A stand-in GATT link to the made-up CCA in mock_cca.py, shaped like the
TigoMonitor integration's GattLink (custom_components/tigomonitor/session.py):
what Home Assistant's Bluetooth would give it, without Home Assistant.
Used by the session host test, the integration's pytest and the mock
Supervisor (mock_supervisor.py).
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_cca import parse_request, pieces, replies  # noqa: E402


class FakeLink:
    open_now = 0  # links connected at once, across every FakeLink
    max_open = 0

    def __init__(self, *, uts=True, accept_sid=True, silent=False, has_service=True):
        self.uts, self.accept_sid, self.silent, self.has_service = uts, accept_sid, silent, has_service
        self.log, self.cmds = [], []
        self._callback = None
        self._tasks = set()

    async def connect(self):
        FakeLink.open_now += 1
        FakeLink.max_open = max(FakeLink.max_open, FakeLink.open_now)
        await asyncio.sleep(0)
        return self

    def characteristics(self):
        return [('notify-char', {'notify'}), ('write-char', {'write'})] if self.has_service else []

    async def start_notify(self, char, callback):
        self.log.append('notify-on')
        self._callback = callback

    async def stop_notify(self, char):
        self.log.append('notify-off')
        self._callback = None

    async def write(self, char, data):
        req, cmd, params = parse_request(data)
        self.cmds.append(cmd)
        if self.silent:
            return
        reply = replies(cmd, params)
        if cmd == 'DEVICE_INFO' and not self.uts:
            reply = {k: v for k, v in reply.items() if k != 'uts'}
        if 'sid' in params and not self.accept_sid:
            reply = {'msg': 'Unauthorized request'}
        task = asyncio.get_running_loop().create_task(self._send(pieces(req, reply)))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _send(self, chunks):
        for chunk in chunks:
            await asyncio.sleep(0)
            if self._callback:
                self._callback(chunk)

    async def disconnect(self):
        self.log.append('disconnect')
        FakeLink.open_now -= 1
