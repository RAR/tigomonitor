#!/usr/bin/env python3
"""A stand-in for the Supervisor's Core API, with the TigoMonitor integration
in it, for linux/scripts/cca-ha-e2e.sh.

    python3 mock_supervisor.py PORT

Serves what tigomonitord --ha-bluetooth asks for: GET /core/api/services,
GET /core/api/config/config_entries/flow_handlers, POST /discovery (logged
as "discovery"), and POST
/core/api/services/tigomonitor/{cca_scan,cca_request}?return_response,
wrapped as Home Assistant's REST API wraps a service's response. cca_request
runs the integration's own session code (custom_components/tigomonitor/
session.py) over a fake link to the mock CCA (fake_link.py), so the replies
are the bytes a CCA would send. Anything without "Authorization: Bearer
test-token" gets 401.

Test controls: POST /test/mode {"mode": ...}, GET /test/log (requests seen).
  ready     the integration is installed and answers (api 1)
  outdated  installed, but answers api 2
  gone      still listed, but its services answer 400, as when it was
            removed after the daemon last looked
  installed installed from HACS but not set up: among the config flows
            (flow_handlers), but no services yet
  missing   not installed: not listed, and 400
  down      Home Assistant restarting: every Core path answers 502
Everything here is invented; nothing belongs to a real installation.
"""
import asyncio
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'custom_components', 'tigomonitor'))
from fake_link import FakeLink  # noqa: E402
from mock_cca import CCA_MAC  # noqa: E402
from session import run_session  # noqa: E402

SOURCE = 'proxy-garage'
state = {'mode': 'ready', 'log': [], 'request_number': 0}


def services():
    listed = [{'domain': 'homeassistant', 'services': {'restart': {}}}]
    if state['mode'] in ('ready', 'outdated', 'gone'):
        listed.append({'domain': 'tigomonitor', 'services': {'cca_scan': {}, 'cca_request': {}}})
    return listed


def flow_handlers():
    return ['tigomonitor'] if state['mode'] in ('installed', 'ready', 'outdated', 'gone') else ['example_service']


def scan():
    return {'api': 2 if state['mode'] == 'outdated' else 1, 'scanners': 1,
            'devices': [{'mac': CCA_MAC, 'name': 'Tigo CCA', 'rssi': -61, 'source': SOURCE, 'age_s': 2}]}


def request(body):
    cmds = [(c['cmd'], c.get('params', '')) for c in body['commands']]
    state['log'] += [c for c, _ in cmds]
    r = asyncio.run(run_session(FakeLink().connect, cmds, request_number=state['request_number']))
    state['request_number'] = r.request_number
    return {'api': 2 if state['mode'] == 'outdated' else 1, 'mac': body.get('mac') or CCA_MAC, 'source': SOURCE,
            'device_info': r.device_info, 'replies': r.replies, 'error': r.error}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'{}')

    def core(self):
        if self.headers.get('Authorization') != 'Bearer test-token':
            state['log'].append('401')
            self.send(401, {'message': 'Unauthorized'})
            return False
        if state['mode'] == 'down':
            self.send(502, {'message': 'Bad Gateway'})
            return False
        return True

    def do_GET(self):
        if self.path == '/test/log':
            return self.send(200, state['log'])
        if self.path == '/core/api/services' and self.core():
            return self.send(200, services())
        if self.path.startswith('/core/api/config/config_entries/flow_handlers') and self.core():
            # As Home Assistant answers it: its type filter knows only the
            # generated list's keys, "helper" and "integration"; any other
            # (such as "service") is a KeyError, so a 500.
            _, _, query = self.path.partition('?')
            if query and query not in ('type=helper', 'type=integration'):
                self.send_response(500)
                self.send_header('Content-Type', 'text/plain')
                self.end_headers()
                self.wfile.write(b'500 Internal Server Error')
                return None
            return self.send(200, flow_handlers())
        if not self.path.startswith('/core/api/'):
            self.send(404, {})

    def do_POST(self):
        if self.path == '/test/mode':
            state['mode'] = self.body()['mode']
            return self.send(200, {'mode': state['mode']})
        if self.path == '/discovery':
            if self.headers.get('Authorization') != 'Bearer test-token':
                state['log'].append('401')
                return self.send(401, {})
            body = self.body()
            state['log'].append('discovery' if body == {'service': 'tigomonitor', 'config': {}} else 'bad discovery')
            return self.send(200, {'result': 'ok', 'data': {'uuid': '0' * 32}})
        path, _, query = self.path.partition('?')
        if not path.startswith('/core/api/') or not self.core():
            return None if path.startswith('/core/api/') else self.send(404, {})
        service = path[len('/core/api/services/'):] if path.startswith('/core/api/services/') else ''
        if service not in ('tigomonitor/cca_scan', 'tigomonitor/cca_request') or state['mode'] in ('gone', 'missing'):
            # As Home Assistant answers a service it hasn't got: aiohttp's
            # plain HTTPBadRequest, no JSON message.
            self.send_response(400)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'400: Bad Request')
            return None
        if query != 'return_response':
            return self.send(400, {'message': 'Service call requires responses but caller did not ask for '
                                              'responses. Add ?return_response to query parameters.'})
        body = self.body()
        response = scan() if service.endswith('cca_scan') else request(body)
        self.send(200, {'changed_states': [], 'service_response': response})


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()
