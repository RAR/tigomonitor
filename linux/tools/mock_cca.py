"""A made-up Tigo CCA's side of the Bluetooth protocol, with nothing about
how the bytes travel: mock_bluez.py serves it over a stand-in BlueZ,
fake_link.py over a stand-in GATT link for the TigoMonitor integration.

Requests are [reqNum] "cmd=X[ params]" '\\0'; replies go back as
notifications, each with a 3-byte header and the body split into 20-byte
pieces ending with '\\0'. Protected commands need sid = SHA-512 hex of
(uts + 159260), as on a real CCA. Everything here is invented; nothing
belongs to a real installation.
"""
import hashlib
import json
from urllib.parse import unquote

UUID = 'd3dadcba-e4fa-4016-ba33-8bcc671999a7'
CCA_MAC = '04:C0:5B:12:34:56'
UTS = 1700000123
SID = hashlib.sha512(str(UTS + 159260).encode()).hexdigest()


def replies(cmd, params):
    if cmd == 'DEVICE_INFO':
        return {'uts': UTS, 'serial': '00000000TEST', 'sw_version': '4.0.5-test',
                'status': [{'name': 'Cloud Connection', 'status': 0}, {'name': 'Discovery: 6/6', 'status': 0}]}
    if params.get('sid') != SID:
        return {'msg': 'Unauthorized request'}
    if cmd == 'NETWORK_INFO':
        # LATIN1_SSID goes out as raw Latin-1 (pieces()): SSIDs are bytes, not UTF-8.
        return {'eth': {'state': 'up', 'ip': '192.0.2.10'}, 'wlan': {'state': 'down', 'ssid': 'LATIN1_SSID'}}
    if cmd in ('START_DISCOVERY', 'DEVICE_DATA_EXPORT', 'NETWORK_WIFI_CLEAR'):
        return {'code': 0}
    if cmd == 'DISCOVERY_STATUS':
        return {'running': False, 'found': 6, 'expected': 6}
    if cmd == 'NETWORK_WIFI_SCAN':
        return [{'ssid': 'ExampleNet', 'rssi': -55}]
    if cmd == 'NETWORK_WIFI_CONNECT':
        return {'code': 0, 'nid': params.get('nid'), 'pwd_len': len(params.get('pwd', ''))}
    return {'msg': 'Unknown command'}


def parse_request(raw):
    """One written request: (request number, cmd, params unquoted)."""
    raw = bytes(raw)
    assert raw[-1] == 0, raw
    req, text = raw[0], raw[1:-1].decode()
    fields = dict(f.split('=', 1) for f in text.split(' '))
    cmd = fields.pop('cmd')
    return req, cmd, {k: unquote(v) for k, v in fields.items()}


def pieces(req, reply):
    """The notifications that carry one reply."""
    body = json.dumps(reply).encode().replace(b'LATIN1_SSID', b'Caf\xe9') + b'\0'
    return [bytes([req, 0, 0]) + body[i:i + 20] for i in range(0, len(body), 20)]
