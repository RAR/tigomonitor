#!/bin/sh
# The CCA page through Home Assistant's Bluetooth: tigomonitord with
# --ha-bluetooth against a mock Supervisor (linux/tools/mock_supervisor.py)
# whose TigoMonitor integration runs the real session code
# (custom_components/tigomonitor/session.py) over a fake link to the mock
# CCA. No D-Bus here: on the Home Assistant route the daemon mustn't need it.
# Run from the repo root inside the dev container, after build.sh.
set -eu
out=build/cca-ha-e2e
mkdir -p "$out"
rm -f "$out"/*.json "$out"/history.db*
python3 linux/tools/mock_supervisor.py 18791 > "$out/mock.log" 2>&1 &
mock=$!
daemon=""
start_daemon() {
  rm -f "$out"/*.json "$out"/history.db*
  TIGOD_HA_API=http://127.0.0.1:18791/core/api SUPERVISOR_TOKEN=test-token TIGOD_HA_CACHE_S=1 \
    build/linux/tigomonitord --state-dir "$out" --port 18090 --serial /dev/nonexistent \
    --web-dir components/tigo_server/web --ha-bluetooth 2> "$out/daemon.log" &
  daemon=$!
  sleep 1.5
}
stop_daemon() { [ -n "$daemon" ] && kill $daemon 2>/dev/null && wait $daemon 2>/dev/null || true; daemon=""; }
cleanup() { stop_daemon; kill $mock 2>/dev/null || true; }
set_mode() {
  python3 -c "import sys, urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:18791/test/mode', data=('{\"mode\": \"' + sys.argv[1] + '\"}').encode(), method='POST'))" "$1"
}
trap cleanup EXIT
sleep 1

py() {
  OUT="$out" python3 - "$@" <<'PY'
import json, os, sys, time, urllib.request as u

B, M = 'http://127.0.0.1:18090', 'http://127.0.0.1:18791'
out = os.environ['OUT']
fail = 0

def get(path):
    try:
        return 200, json.load(u.urlopen(B + path))
    except u.HTTPError as e:
        return e.code, json.load(e)

def post(path, body=None):
    r = u.Request(B + path, data=json.dumps(body or {}).encode(),
                  headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return 200, json.load(u.urlopen(r))
    except u.HTTPError as e:
        return e.code, json.load(e)

def mode(m):
    u.urlopen(u.Request(M + '/test/mode', data=json.dumps({'mode': m}).encode(), method='POST'))

def mock_log():
    return json.load(u.urlopen(M + '/test/log'))

def expect(what, got, want):
    global fail
    ok = got == want
    fail |= not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {what}: {got!r}" + ('' if ok else f", want {want!r}"))

def wait(fn, secs=20):
    end = time.time() + secs
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.3)
    return None

def result(cmd):
    return wait(lambda: get('/api/cca/network?cmd=' + cmd)[1]['result'])

part = sys.argv[1]
if part == 'A':
    c = wait(lambda: (lambda c: c if c.get('ha_integration') == 'ready' else None)(get('/api/cca')[1]))
    expect('the integration found', c and (c['ha_integration'], c['route']), ('ready', 'home_assistant'))
    expect('refresh queued', get('/api/cca/refresh')[1]['status'], 'ok')
    info = wait(lambda: (lambda c: c if c['network_info'] != '{}' else None)(get('/api/cca')[1])) or {}
    expect('through Home Assistant', (info.get('route'), info.get('ha_integration')), ('home_assistant', 'ready'))
    expect('device info', json.loads(info.get('device_info', '{}')).get('serial'), '00000000TEST')
    expect('Latin-1 SSID through Home Assistant', json.loads(info.get('network_info', '{}'))['wlan']['ssid'], 'Caf�')
    expect('connection line', info.get('cca_ip'), 'BLE 04:C0:5B:12:34:56 through Home Assistant (proxy-garage)')
    post('/api/cca/network/poll?cmd=NETWORK_WIFI_SCAN')
    expect('wifi scan', result('NETWORK_WIFI_SCAN'), [{'ssid': 'ExampleNet', 'rssi': -55}])
    post('/api/cca/network/wifi-connect', {'nid': 'My Net & co', 'pwd': 'p w%'})
    expect('wifi join, params encoded', result('NETWORK_WIFI_CONNECT'), {'code': 0, 'nid': 'My Net & co', 'pwd_len': 4})
    get('/api/cca/ble-scan?rescan=1')
    devs = wait(lambda: get('/api/cca/ble-scan')[1].get('devices')) or [{}]
    expect('scan source', devs[0].get('source'), 'proxy-garage')
    log = open(f'{out}/daemon.log').read()
    expect('BlueZ never opened', 'system bus' in log, False)
    expect('the token was sent', '401' in mock_log(), False)
    mode('down'); time.sleep(1.5); get('/api/cca/refresh'); time.sleep(1.5)
    expect('Home Assistant restarting keeps ready', get('/api/cca')[1]['ha_integration'], 'ready')
    mode('gone')
    post('/api/cca/data-export')
    expect('removed: a clear error', result('DEVICE_DATA_EXPORT'),
           {'msg': 'the TigoMonitor integration is no longer in Home Assistant'})
    mode('missing'); time.sleep(1.2); get('/api/cca/ble-scan')
    expect('then missing', bool(wait(lambda: get('/api/cca')[1]['ha_integration'] == 'missing', 10)), True)
    expect('and the direct route', get('/api/cca')[1]['route'], 'bluetooth')
    expect('which says so', get('/api/cca')[1]['cca_ip'].endswith("this machine's Bluetooth"), True)
    # The setup is offered only once Home Assistant has the integration
    # installed (not yet set up), once, and with nobody on the page.
    expect('not offered while not installed', mock_log().count('discovery'), 0)
    mode('installed')
    expect('offered once installed', bool(wait(lambda: mock_log().count('discovery') == 1, 8)), True)
    time.sleep(3)
    expect('and only once', mock_log().count('discovery'), 1)
else:
    c = get('/api/cca')[1]
    expect('Home Assistant down at start: not "missing"', c.get('ha_integration'), 'unknown')
    expect('and says why', json.loads(c['device_info']).get('error'), "Home Assistant isn't answering")
    # Once it answers, the page says so with nobody clicking anything.
    mode('ready')
    c = wait(lambda: (lambda c: c if c.get('ha_integration') == 'ready' else None)(get('/api/cca')[1])) or {}
    up = wait(lambda: 'error' not in json.loads(get('/api/cca')[1]['device_info']), 5)
    expect('Home Assistant up: the error goes on its own', (c.get('ha_integration'), bool(up)), ('ready', True))
    mode('outdated'); get('/api/cca/refresh')
    expect('outdated', bool(wait(lambda: get('/api/cca')[1]['ha_integration'] == 'outdated', 10)), True)
    get('/api/cca/refresh')
    st = wait(lambda: (lambda d: d if 'different version' in d.get('error', '') else None)(
        json.loads(get('/api/cca')[1]['device_info'])), 10)
    expect('the error says update it', bool(st), True)
    # Updated in HACS: the page, polling as it does, finds the new version
    # without a click.
    mode('ready')
    back = wait(lambda: get('/api/cca')[1]['ha_integration'] == 'ready', 10)
    expect('updated: ready again on its own', bool(back), True)
sys.exit(1 if fail else 0)
PY
}

set_mode ready
start_daemon
py A
stop_daemon
set_mode down
start_daemon
py B
echo "cca-ha e2e passed"
