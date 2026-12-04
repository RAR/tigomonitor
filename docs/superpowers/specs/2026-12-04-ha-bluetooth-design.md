# The CCA page through Home Assistant's Bluetooth (the app)

Status: design, 2026-12-04. Not built. It follows #210 (the app gets the
host's D-Bus), which stays as the path when this integration isn't installed.

## Why

Discussion #209: a user runs the Home Assistant app on a Pi 400. The CCA
page's refresh, cloud sync and Wi-Fi scan all failed with "cannot reach the
system bus", because the app had no D-Bus. #210 fixes that. But it only
helps when the Home Assistant machine's own Bluetooth hears the CCA. A CCA
usually sits in the Tigo cabinet, often in a garage or by the inverter, out
of range of the box Home Assistant runs on.

Home Assistant already reaches far-off Bluetooth devices through ESPHome
Bluetooth proxies and extra adapters, and it picks whichever one hears a
device best. Home Assistant can't lend that to an app: other programs get
only the advertisements it hears, and no connections. A small custom
integration can use it from inside Home Assistant on the app's behalf.

## Goals

- In the app, the CCA page's Bluetooth features work through any adapter or
  ESPHome Bluetooth proxy that Home Assistant uses. That covers the Info
  refresh, Find CCA, the Wi-Fi scan, connect and clear, discovery, and cloud
  sync (the data export).
- People get the integration from HACS, from this repository.
- Until it's installed, the app says plainly that this route needs the
  integration, and links to the HACS install. This note appears on the CCA
  page, in the app's docs and store page, in the guide, in the changelog
  and in the release notes.
- With the integration installed, setup is one click: Home Assistant shows
  TigoMonitor as discovered.
- The page says which route it's using.

## Non-goals

- **No entities.** MQTT discovery already gives Home Assistant the
  monitor's sensors.
- **The `.deb` and the Docker image don't change.** Pointing them at a
  Home Assistant elsewhere would need a URL and a token in Settings. That
  could come later.
- **The ESP32 doesn't change.** It has its own radio.
- **The CCA's HTTP API (`cca_ip`) doesn't change.** When a CCA IP is set,
  the Info page still reads it as today.

## Anti-goals

- **Not a general remote for the CCA.** The service sends only the commands
  the CCA page already sends, and Home Assistant admins are the only users
  who can call it. An automation must not be able to send the CCA anything
  else.
- **The app never writes into Home Assistant's config.** No copying the
  integration into `/config` and no starting config flows. The user installs
  and adds it.
- **No second Bluetooth client competing with Home Assistant.** Once the
  integration is installed, the app doesn't use the host's BlueZ, even as a
  fallback.

## Constraints

- **One protocol in two languages.** `components/tigo_monitor/tigo_cca_ble_protocol.h`
  (94 lines) is the reference. The Python copy follows it exactly and is
  tested against the same vectors as `tests/host/cca_ble_protocol_test.cpp`.
  It's our own code, ported. Nothing new is read out of the Tigo app or the
  CCA firmware.
- **Time limits.**
  - Home Assistant's REST API waits on a service call with no limit of its
    own: it shields the call and waits for it to finish.
  - The Supervisor's proxy (`/core/api/...`) gives an app's request 300 s.
  - A slow session fits under that: two connect tries of up to 30 s, 15 s
    for the services to appear, then 30 s per reply. So the app uses one
    blocking call per session, with no start-then-poll.
- **Admin only.** The Supervisor calls Home Assistant as its own system
  user, which is in `system-admin`, so `async_register_admin_service` lets
  the app's calls through. Apps can call any Core API path except `hassio`
  ones.
- **House rules.**
  - Any `/api/*` JSON change updates `site/screenshots/fixtures.mjs` in the
    same commit, and the committed screenshots.
  - `cd site && npm test` passes before an `app.html` PR.
  - UI copy says "TigoMonitor", with no comparisons to the CCA.
  - No real MACs, serials or IPs in fixtures, tests or docs.
- **Releases.** Each release now bumps the integration's
  `manifest.json` version along with the app's `config.yaml` version and
  `build.yaml` tags, and a host test checks they agree.

## Approaches

1. **The host's BlueZ, directly (#210).** No install, but only the Home
   Assistant machine's own radio, and it shares the adapter with Home
   Assistant outside its control. Kept as the fallback when the integration
   isn't installed.
2. **A thin GATT relay.** The integration only connects, writes and passes
   notifications on, over Home Assistant's websocket API, and the protocol
   stays in C++. But the daemon has no websocket client: cpp-httplib 0.18.7
   has none, so this adds a library. It also spreads one CCA session over
   many round trips that the app has to sequence through the Supervisor.
3. **The whole session in the integration, called as one service (chosen).**
   The app sends a list of commands and gets the replies back in a single
   REST call. This needs a Python copy of the 94-line protocol and of the
   session flow (about 110 lines of `cca_ble.cpp`). In return there's no new
   C++ library, one call per session, and Home Assistant handles connection
   slots and retries.
4. **The ESPHome native API, straight to a proxy.** Rejected:
   - it bypasses Home Assistant;
   - it needs each proxy's encryption key;
   - a proxy streams advertisements to one subscribed client at a time, and
     Home Assistant is that client.

How people get it:

- **HACS (chosen by the owner).**
- **The app copying the integration into `/config`.** Rejected as overreach
  into the user's config.

## Decisions made with the owner

- Approach 3, and both routes: through Home Assistant when the integration
  is installed, otherwise #210's direct path.
- Distribution through HACS, from this repository.
- The not-installed note, with its link, everywhere a user would otherwise
  just see Bluetooth fail (listed under Goals).

## My calls (correct any)

- **Commands are on an allowlist:** `DEVICE_INFO`, `NETWORK_INFO`,
  `NETWORK_WIFI_SCAN`, `NETWORK_WIFI_CONNECT`, `NETWORK_WIFI_CLEAR`,
  `START_DISCOVERY`, `DISCOVERY_STATUS` and `DEVICE_DATA_EXPORT`. These are
  exactly what `http_server.cpp` sends today. A new command on the CCA page
  needs a new integration release.
- **Installed means exclusive.** When the integration's services exist, the
  app uses only them. A failure is reported as it is, with no retry over
  BlueZ.
- **Discovery through the Supervisor**, not a Bluetooth matcher. We don't
  know what the CCA's advertisement carries apart from its 04:C0:5B address
  prefix, and Home Assistant's matchers can't match on an address. The app
  announces itself, so a discovered card appears soon after the integration
  is installed. It announces only once Home Assistant lists the integration
  among its installed ones (`/api/config/config_entries/flow_handlers`).
  Announced without it, Home Assistant logs "Cannot find integration" every
  time the Supervisor passes the offer on. (Changed in the final review; the
  first build posted from `run.sh` on every start.)
- **The services are versioned.** Both responses carry `"api": 1`. The app
  treats any other number as "update the TigoMonitor integration", with the
  same link.
- **The integration's version is the release's.** So HACS offers an update
  at every release, even one that doesn't change the integration, just as
  the app does.
- **One session at a time** in the integration, behind an `asyncio.Lock`.
  The CCA takes only one connection, and the app sends one session at a
  time anyway.
- **The integration's domain is `tigomonitor` and its name is TigoMonitor.**
  It's single-instance, with a config flow that has no fields.

## The design

### The integration (`custom_components/tigomonitor/`)

Files: `manifest.json`, `__init__.py`, `config_flow.py`, `services.yaml`,
`strings.json` with `translations/en.json`, and two plain-Python modules,
`protocol.py` and `session.py`. Neither imports anything outside Python's
standard library at module level: no Home Assistant and no bleak. That way
the dev container's host tests can run them. `hacs.json` goes at the repository root,
next to the app's `repository.yaml`.

- **`manifest.json`:**
  - `domain` is `tigomonitor`, `name` is TigoMonitor.
  - `dependencies: ["bluetooth"]`, `config_flow: true`.
  - `version` is the release version.
  - `documentation` points at the guide's app section.
  - `iot_class` and `integration_type` are the builder's choice; see Left to
    the builder.
- **`config_flow.py`:**
  - A `user` step that creates the single entry.
  - A `hassio` step that takes the app's discovery (`HassioServiceInfo`),
    shows "Set up TigoMonitor?" and creates the same entry. If an entry
    already exists, the flow aborts with `already_configured`.
- **`__init__.py`:** `async_setup_entry` registers the two services with
  `async_register_admin_service` and `supports_response=SupportsResponse.ONLY`.
  `async_unload_entry` removes them.
- **`protocol.py`:** a line-for-line port of the header:
  - `SERVICE_UUID` and `SESSION_SEED`;
  - `session_key(uts)`, the SHA-512 hex of `str(uts + SESSION_SEED)` via
    `hashlib`;
  - `uri_encode`, `command_text`, `next_request_number`, `request_frame`;
  - the reply's reassembly: body from byte 3, complete at a `\0`, and
    notifications under 4 bytes ignored;
  - `is_unauthorized`.
- **`session.py`:** `run_session(client_factory, address, commands)`
  mirrors `CcaBle::session_`:
  1. Connect.
  2. Find the service by UUID. Its characteristic with `notify` or
     `indicate` carries the replies, and the one with `write` takes the
     requests.
  3. Start notifications.
  4. `DEVICE_INFO`, then take `uts` as a number or a string of digits. A
     missing `uts` is an error: "the CCA's DEVICE_INFO had no uts, so no
     session key".
  5. Each command with its `sid`. An unauthorized reply stops the session:
     "the CCA rejected the session key for X".
  6. Stop notifications and disconnect, always.

  Writes are with response, as the firmware sends them. Each reply waits up
  to 30 s. Request numbers carry on between sessions, as in C++. The client
  is passed in, so tests drive it with a fake.
- **`tigomonitor.cca_scan`** takes no fields. It returns:
  ```json
  {"api": 1, "scanners": 3,
   "devices": [{"mac": "...", "name": "...", "rssi": -71, "source": "<adapter or proxy name>", "age_s": 4}]}
  ```
  The devices are `bluetooth.async_discovered_service_info(hass, connectable=True)`
  whose address starts with `04:C0:5B`. `scanners` is
  `async_scanner_count(hass, connectable=True)`. No scan is started, because
  Home Assistant is always listening.
- **`tigomonitor.cca_request`** takes:
  - `mac`: optional. Without it, the CCA with the strongest signal in
    `cca_scan` is used.
  - `commands`: a list of `{cmd, params}`. Every `cmd` must be on the
    allowlist; `params` comes already encoded, as the daemon builds it
    today, and is held to exactly that: `nid=… pwd=…` (encoded, `nid`
    not empty) for `NETWORK_WIFI_CONNECT`, nothing for the rest. The params
    reach the CCA ahead of a valid `sid`, so anything looser would let
    another command ride in them.

  It returns:
  ```json
  {"api": 1, "mac": "...", "source": "<what connected>", "device_info": "<raw JSON text>",
   "replies": {"NETWORK_INFO": "<raw JSON text>"}, "error": null}
  ```
  - If `error` is set, `replies` holds whatever arrived before it.
  - It connects with `bleak_retry_connector.establish_connection`, using
    `BleakClientWithServiceCache` and the `BLEDevice` from
    `async_ble_device_from_address(hass, mac, connectable=True)`.
  - If that `BLEDevice` is `None`, the error is today's "not advertising"
    text, which already explains that the CCA goes quiet while the Tigo app
    or an ESP32 is connected to it.
  - With `scanners == 0`, the error is "Home Assistant has no Bluetooth
    adapter or proxy that can connect".
  - A command off the allowlist is refused as a `ServiceValidationError`
    before anything connects.

### The app

- **`ha-app/config.yaml`:** `homeassistant_api: true` and
  `discovery: [tigomonitor]`, alongside #210's `host_dbus: true`.
- **`run.sh`:**
  - Passes `--ha-bluetooth` when the daemon's `--help` lists it and
    `SUPERVISOR_TOKEN` is set. This is the same pattern as
    `--trust-ingress`.
  - The token stays in the environment and never goes on a command line.
- **The offer:** the daemon posts `{"service": "tigomonitor", "config": {}}`
  to `http://supervisor/discovery`, once a run, when the services are missing
  but the flow handlers list `tigomonitor`. It checks every 60 s while idle
  too, so the card appears without anyone opening the CCA page.
- **The daemon, `--ha-bluetooth`:**
  - `CcaBle` keeps its job queue, cache and results. What changes is how a
    job runs:
    - With the flag, it first asks
      `GET http://supervisor/core/api/services`, cached for 60 s, whether
      `tigomonitor.cca_request` exists.
    - If it does, a refresh or command becomes one
      `POST http://supervisor/core/api/services/tigomonitor/cca_request?return_response`
      with an httplib client, a 310 s read timeout and the bearer token.
      The replies are stored exactly as `session_` stores them now.
    - The `mac` in the response becomes `active_mac` and is saved, as
      `session_` saves the nearest CCA today. Later requests then name it.
    - A scan job becomes `cca_scan`, which fills `hits`. `ScanHit` gains a
      `source` field.
    - On this route, the view's `adapter` means the integration answered and
      reported at least one scanner. So `cca_unavailable` still refuses
      requests with a reason when no scanner can connect.
    - If the Core API doesn't answer, for example while Home Assistant
      restarts, the last known answer stands. If there has never been one,
      the error is "Home Assistant isn't answering". It is never "missing":
      a restart mustn't make the page tell someone to install what they
      already have.
    - If the service doesn't exist, it's the BlueZ path, unchanged.
  - An `api` that isn't 1 is an error that names the integration.
- **`/api/cca` and `/api/cca/ble-scan`** gain two fields:
  - `route`: `"home_assistant"`, `"bluetooth"` or `"http"`.
  - `ha_integration`: `"ready"`, `"missing"`, `"outdated"` or absent.
    Only the app sends it, so the ESP32 and the `.deb` stay unchanged.

  Scan devices also gain `source`. These are shape changes, so
  `fixtures.mjs` changes with them.

### The page, docs and notes

- **The CCA page (`app.html`, shared):**
  - While `ha_integration` is `"missing"`, a line under the page title:
    ```
    Bluetooth through Home Assistant (including ESPHome proxies) needs the
    TigoMonitor integration. Until it's installed, only this machine's own
    Bluetooth is used.   [Install from HACS ↗]
    ```
  - If a Bluetooth request then fails, its error carries the same link.
  - `"outdated"` says to update the integration, with the same link.
  - The connection line says "through Home Assistant (proxy name)" or
    "this machine's Bluetooth".
  - The link is
    `https://my.home-assistant.io/redirect/hacs_repository/?owner=RAR&repository=tigomonitor&category=integration`.
  - The ESP32 never sends `ha_integration`, so it never shows the line.
- **`ha-app/DOCS.md` and `ha-app/README.md`:** a short "CCA over Bluetooth"
  section. It covers the two routes, says the Home Assistant route won't
  work until the integration is installed, gives the same HACS button, and
  lists the three steps: download in HACS, restart Home Assistant, add
  TigoMonitor from the discovered card.
- **Raspberry Pi guide, app section:** #210's bullet becomes those two
  routes, with the steps and the button. A short new subsection, "The
  TigoMonitor integration", covers HACS's custom repository step for people
  without the button.
- **`CHANGELOG.md` [Unreleased] Added, `ha-app/CHANGELOG.md` at the release
  and the release notes:** each says the integration is needed and links to
  it.
- **The reply to #209:** once it ships, with the owner's go-ahead.

## The hardware test (owner's go-ahead; it's the owner's Home Assistant)

The owner installs the integration from the branch through HACS. The setup
is the owner's HA OS on the Pi 5, with the backup CCA on the bench. The
backup CCA stays off the roof bus. Then:

1. Check that the discovered card appears and adds the entry.
2. Through the Pi 5's own adapter: refresh, Wi-Fi scan and discovery status
   from the CCA page.
3. Through an ESPHome proxy, with the Pi 5's adapter out of range or turned
   off: the same three, plus the data export. This is where the long-write
   question gets answered (see Risks).
4. Uninstall the integration: the page falls back to the direct path and
   shows the note with its link.
5. With the Tigo app connected to the CCA: the "not advertising" error.

Only on the owner's say-so: `START_DISCOVERY`, `NETWORK_WIFI_CONNECT` and
`NETWORK_WIFI_CLEAR`.

## Testing

- **`tests/host/ha_integration_protocol_test.py`** is plain Python, run by
  `linux/scripts/build.sh`. It checks the Python protocol against the C++
  test's vectors: frames, encoding, session key and reassembly.
- **`tests/host/ha_integration_session_test.py`** drives `run_session` with
  a fake client. The fake reuses the CCA replies in
  `linux/tools/mock_bluez.py`'s `replies()`. That function moves into a
  module that doesn't import dbus, which both files then import. The test
  covers:
  - a full refresh;
  - a reply split over several notifications;
  - a missing `uts`;
  - an unauthorized reply;
  - a reply that times out;
  - disconnect always runs.
- **`.github/workflows/ha-integration.yml`** is a new, fourth workflow. It
  runs hassfest, HACS's validation action, and pytest with
  `pytest-homeassistant-custom-component`. It tests the services (allowlist,
  admin only, response shape, `api`), the config flow (`user`, `hassio`,
  single instance) and setup and unload.
- **Daemon:** `cca-e2e.sh` gains a run with `--ha-bluetooth` against a mock
  Supervisor (a small Python HTTP server). It covers:
  - service missing, so the BlueZ path is used;
  - service present, so a refresh and a Wi-Fi scan go through it;
  - `api: 2`, so the outdated error;
  - the new `/api/cca` fields.
- **`tests/host/ha_app_test.py`:** the app config has `homeassistant_api`
  and `discovery`, and `manifest.json`'s version matches `config.yaml`.
- **Site:** `npm test`, and the screenshots after the fixture change.

## Risks to check on hardware

- **Long writes through a proxy.** Some CCA requests are longer than one
  packet. BlueZ turns them into a long write, and ESP-IDF's Bluedroid client
  does the same for a write with response, but nobody has checked it through
  an ESPHome proxy and Home Assistant's bleak backend. If it fails, the
  integration needs to request a larger MTU or split the write itself. It
  must never change what goes to the CCA.
- **Proxy connection slots.** An ESPHome proxy has 3 by default. A busy one
  refuses, and the error should say so.
- **Supervisor discovery for a custom integration:** whether the card
  appears after HACS install plus restart, or needs the app restarted.
- **The Supervisor dropping repeated discovery posts:** whether it dedupes
  one from each app start, or the integration's `already_configured` abort
  has to cover them.

## Left to the builder

- The exact `iot_class` and `integration_type` that hassfest accepts for
  an integration with no entities.
- The minimum Home Assistant version in `hacs.json`.
- How the daemon's HA client is split from `cca_ble.cpp`, either a
  `cca_ha.cpp` or a strategy inside `CcaBle`, as long as the queue and
  cache stay single.
- The wording of the error texts, and of the docs beyond the note above.
- Whether `services.yaml` hides `commands` behind an advanced selector.
- An integration icon, if Home Assistant takes one from a custom
  integration.
