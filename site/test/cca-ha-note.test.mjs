// site/test/cca-ha-note.test.mjs
// In the Home Assistant app, the CCA page reaches the CCA through Home
// Assistant's Bluetooth only with the TigoMonitor integration installed.
// Until it is, the page says so and links to it in HACS; an out-of-date one
// gets a note to update it. Nowhere else (the ESP32, the .deb) is it shown.
// In the real app.html, in Chromium, against the fixtures.
import { test, before, after, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { routes, piRoutes } from '../screenshots/fixtures.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(resolve(HERE, '../../components/tigo_server/web/app.html'), 'utf8')
  .replaceAll('__TIGO_API_TOKEN__', '');
const HACS = 'https://my.home-assistant.io/redirect/hacs_repository/?owner=RAR&repository=tigomonitor&category=integration';

let server, port, browser;
before(async () => {
  server = createServer((_q, res) => { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); res.end(html); })
    .listen(0, '127.0.0.1');
  await new Promise((r) => server.once('listening', r));
  port = server.address().port;
  browser = await chromium.launch({ args: ['--no-sandbox', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
});
after(async () => { await browser.close(); server.close(); });
afterEach(async () => { await Promise.all(browser.contexts().map((c) => c.close())); });

async function openCca(cca, { pi = true, scan } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.route('**/api/**', (route) => {
    const p = new URL(route.request().url()).pathname.replace(/^.*(\/api\/)/, '$1');
    let body = (pi ? piRoutes[p] : undefined) ?? routes[p];
    if (p === '/api/status') body = { ...routes[p], ...(pi ? { platform: 'linux' } : {}) };
    if (p === '/api/cca') body = cca;
    if (p === '/api/cca/ble-scan' && scan) body = scan;
    return body === undefined ? route.fulfill({ status: 404, body: 'no' })
      : route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  const page = await ctx.newPage();
  await page.goto(`http://127.0.0.1:${port}/#cca`);
  // The page has applied /api/cca once its device info is no longer loading.
  await page.waitForFunction(() => !/Loading CCA device/.test(document.getElementById('cca-device-info').textContent), null, { timeout: 5000 });
  return page;
}

const STATES = [
  ['missing', true, /needs the TigoMonitor integration\. Until it's installed, only this machine's own Bluetooth is used\./],
  ['outdated', true, /doesn't match this app's version\. Update it in HACS\./],
  ['ready', false, null],
  ['unknown', false, null],
  [undefined, false, null],
];
for (const [state, shown, text] of STATES) {
  test(`the CCA page's integration note: ${state ?? 'not in the app'}`, async () => {
    const page = await openCca({
      ...routes['/api/cca'], route: state === 'ready' ? 'home_assistant' : 'bluetooth',
      ...(state ? { ha_integration: state } : {}),
    });
    assert.equal(await page.isVisible('#cca-ha-note'), shown);
    if (shown) {
      assert.match(await page.textContent('#cca-ha-note'), text);
      assert.equal(await page.getAttribute('#cca-ha-note a', 'href'), HACS);
      assert.equal(await page.getAttribute('#cca-ha-note a', 'target'), '_blank');
    }
  });
}

test('an ESP32 never shows it', async () => {
  const page = await openCca(routes['/api/cca'], { pi: false });
  assert.equal(await page.isVisible('#cca-ha-note'), false);
});

test('a Bluetooth error while the integration is missing links to it', async () => {
  const page = await openCca({
    ...routes['/api/cca'], route: 'bluetooth', ha_integration: 'missing',
    device_info: JSON.stringify({ error: 'the CCA is not advertising over Bluetooth' }),
  });
  assert.equal(await page.getAttribute('#cca-device-info a', 'href'), HACS);
});

test('the connection line names the route', async () => {
  const line = 'BLE 04:C0:5B:12:34:56 through Home Assistant (proxy-garage)';
  const page = await openCca({ ...routes['/api/cca'], route: 'home_assistant', ha_integration: 'ready', cca_ip: line });
  assert.equal(await page.textContent('#cca-ip'), line);
});

test('a scanned CCA says what heard it', async () => {
  const page = await openCca({ ...routes['/api/cca'], route: 'home_assistant', ha_integration: 'ready' }, {
    scan: { active_mac: '', yaml_mac: '', saved: false,
      devices: [{ mac: '04:C0:5B:12:34:56', rssi: -61, name: 'Tigo CCA', age_s: 2, source: 'proxy-garage' }] },
  });
  await page.waitForFunction(() => /via proxy-garage/.test(document.getElementById('cca-ble-list').textContent), null, { timeout: 5000 });
});
