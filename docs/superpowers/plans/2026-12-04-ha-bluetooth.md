# The CCA page through Home Assistant's Bluetooth — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the Home Assistant app, the CCA page reaches the CCA through Home Assistant's Bluetooth, adapters and ESPHome proxies included, by way of a TigoMonitor integration from HACS. Until that integration is installed, the app says so and links to it.

**Architecture:** A custom integration (`custom_components/tigomonitor/`) runs the whole CCA session in Python on Home Assistant's Bluetooth and offers two admin-only services, `cca_scan` and `cca_request`. The daemon, started with `--ha-bluetooth` by the app's `run.sh`, calls them through the Supervisor's Core API, one blocking call per session. Without the integration it keeps #210's BlueZ path. The page shows which route is in use and, while the integration is missing, a note with the HACS link.

**Tech Stack:**
- Python 3.13+ with Home Assistant's `bluetooth` API and `bleak_retry_connector`, tested with `pytest-homeassistant-custom-component`; plain-stdlib host tests for the protocol and the session.
- The daemon: C++17, cpp-httplib 0.18.7 and nlohmann/json, which it already uses.
- The page: `app.html`, tested with node:test and Playwright.

**Spec:** `docs/superpowers/specs/2026-12-04-ha-bluetooth-design.md`

## Global Constraints

- **Wire format:** the Python protocol matches `components/tigo_monitor/tigo_cca_ble_protocol.h` byte for byte. Nothing new comes from the Tigo app or the CCA's firmware.
- **Allowlist:** `DEVICE_INFO`, `NETWORK_INFO`, `NETWORK_WIFI_SCAN`, `NETWORK_WIFI_CONNECT`, `NETWORK_WIFI_CLEAR`, `START_DISCOVERY`, `DISCOVERY_STATUS`, `DEVICE_DATA_EXPORT`. Nothing else ever reaches the CCA.
- **Services:** admin only (`async_register_admin_service`) with `supports_response=SupportsResponse.ONLY`. Both responses carry `"api": 1`.
- **Integration:** domain `tigomonitor`, name `TigoMonitor`, single instance, a config flow with no fields. Its `manifest.json` `version` equals `ha-app/config.yaml`'s `version`.
- **Discovery:** the app announces itself through the Supervisor with `{"service": "tigomonitor", "config": {}}`. No Bluetooth matcher.
- **Installed means exclusive:** when `tigomonitor.cca_request` exists, the daemon never touches BlueZ.
- **The not-installed note,** shown while `ha_integration` is `"missing"`, in this exact copy:
  "Bluetooth through Home Assistant (including ESPHome proxies) needs the TigoMonitor integration. Until it's installed, only this machine's own Bluetooth is used."
  It links to `https://my.home-assistant.io/redirect/hacs_repository/?owner=RAR&repository=tigomonitor&category=integration`.
- **Time limits:**
  - 30 s for each CCA reply.
  - The daemon's HTTP read timeout for `cca_request` is 310 s; the Supervisor's proxy allows 300 s.
  - The services list is cached for 60 s.
- **Repository rules:**
  - Any `/api/*` JSON change updates `site/screenshots/fixtures.mjs` in the same commit.
  - `cd site && npm test` passes before any `app.html` commit.
  - UI copy says "TigoMonitor", with no comparisons to the CCA.
  - No real MACs, serials or IPs anywhere. Use `04:C0:5B:12:34:56` and the mock's invented values.
  - A new `linux/scripts/*-e2e.sh` goes into a shard in `.github/workflows/pi.yml`, or CI's guard fails.
  - A new host test goes into `linux/scripts/build.sh`, or nothing runs it.
- **Commits:**
  - `git -c user.email=andrew@eiknet.com commit`, with no trailers.
  - Messages follow the shipping-tigo-changes skill: `type(scope): subject — consequence`, and a body that ends with what was verified.
- **Branch:** `feature/ha-bluetooth`. Task 9 waits until #210 is merged, then the branch is rebased on main. Never base it on #210's branch.

## Review Focus

1. **A reply with bytes that aren't UTF-8,** such as a Latin-1 SSID. The service response must still serialize, and the SSID shows U+FFFD, as on the direct path. Pinned in Task 2 (session test) and Task 6 (e2e through the mock Supervisor).
2. **Two requests at once,** say the page and an automation. The second waits for the first, and both are answered. Pinned in Task 4.
3. **The integration removed while the app runs.** The next request fails with a clear error, not a hang. Once the cache lapses, the page shows the install note again. Pinned in Task 6.
4. **Home Assistant restarting,** with the Core API refusing or answering 502. The last known state stands, and the page never says "missing" because of it. With no known state, the error is "Home Assistant isn't answering". Pinned in Task 6.
5. **A MAC in lowercase,** from the daemon's saved MAC or user input. The CCA is still found. Pinned in Task 4.

---

### Task 1: The CCA protocol in Python

**Files:**
- Create: `custom_components/tigomonitor/__init__.py` (empty for now; Task 3 fills it)
- Create: `custom_components/tigomonitor/protocol.py`
- Test: `tests/host/ha_integration_protocol_test.py`
- Modify: `linux/scripts/build.sh` (after the `ha_app_options_test.py` line)

**Interfaces:**
- Produces, in `protocol.py`, all standard library:
  - `SERVICE_UUID = "d3dadcba-e4fa-4016-ba33-8bcc671999a7"` and `SESSION_SEED = 159260`.
  - `session_key_input(uts: int) -> str` and `session_key(uts: int) -> str`, the lowercase SHA-512 hex.
  - `uri_encode(value: str) -> str`, which encodes the UTF-8 bytes.
  - `command_text(cmd: str, params: str, sid: str) -> str`.
  - `next_request_number(n: int) -> int` and `request_frame(n: int, text: str) -> bytes`.
  - `class ReplyBuffer` with `add(value: bytes) -> bool`, `complete` (property, bool) and `text() -> str`. `text()` drops the final `\0` and decodes UTF-8 with `errors="replace"`.
  - `is_unauthorized(reply: str) -> bool`.

- [ ] **Step 1: Write the failing test.** It uses the same vectors as `tests/host/cca_ble_protocol_test.cpp`, in that file's style: `expect()`, exit 1 on any failure, `sys.path` pointed at `custom_components/tigomonitor`, and `protocol.py` imported directly, without the package.

```python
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
r2 = ReplyBuffer(); r2.add(bytes([1, 0, 0]) + b'{"s":"Caf\xe9"}\0')
expect("Latin-1 byte replaced", r2.text(), '{"s":"Caf�"}')
expect("key input", session_key_input(1700000123), "1700159383")
expect("no 32-bit wrap", session_key_input(4294967295), "4295126555")
expect("key", session_key(1700000123), hashlib.sha512(b"1700159383").hexdigest())
expect("unauthorized", is_unauthorized('{"msg":"Unauthorized request"}'), True)
expect("ok", is_unauthorized('{"msg":"ok"}'), False)
```

- [ ] **Step 2: Run it.** `python3 -I tests/host/ha_integration_protocol_test.py`. Expected: it fails with `ModuleNotFoundError: No module named 'protocol'`.
- [ ] **Step 3: Write `protocol.py` from the header,** one function per header function. Add a module docstring naming the header as the reference.
- [ ] **Step 4: Run it again.** Expected: every line `ok`, then `ha_integration_protocol_test: all passed`.
- [ ] **Step 5: Add the test to `linux/scripts/build.sh`** (`python3 -I tests/host/ha_integration_protocol_test.py`). Run `docker run --rm -v "$PWD":/src -w /src tigod-dev linux/scripts/build.sh`. Expected: it ends green.
- [ ] **Step 6: Commit.** `feat(ha-integration): the CCA's Bluetooth protocol in Python — the same frames, key and replies as the shared header`.

### Task 2: The session, and a mock CCA without D-Bus

**Files:**
- Create: `linux/tools/mock_cca.py`. Move `UUID`, `CCA_MAC`, `UTS`, `SID` and `replies()` here out of `mock_bluez.py`, and add `parse_request` and `pieces`.
- Create: `linux/tools/fake_link.py`. `FakeLink` lives here, and only here: Task 4's pytest and Task 6's mock Supervisor import it too.
- Modify: `linux/tools/mock_bluez.py`. Import those from `mock_cca`; behaviour is unchanged. It runs as a script from `linux/tools`, so a sibling import works.
- Create: `custom_components/tigomonitor/session.py`
- Test: `tests/host/ha_integration_session_test.py`
- Modify: `linux/scripts/build.sh`

**Interfaces:**
- Consumes, from Task 1: `protocol.*`.
- Produces, in `mock_cca.py`:
  - `parse_request(raw: bytes) -> tuple[int, str, dict[str, str]]`, returning the request number, the cmd and the unquoted params.
  - `pieces(req: int, reply) -> list[bytes]`. This is the reply JSON, with `LATIN1_SSID` replaced by `b"Caf\xe9"` and a trailing `\0`, in 20-byte pieces, each prefixed with `bytes([req, 0, 0])`. It's what `mock_bluez.WriteValue` sends today, as `pieces(req, replies(cmd, params))`.
- Produces, in `fake_link.py`: `FakeLink(*, uts=True, accept_sid=True, silent=False, has_service=True)`, a `GattLink` that answers each write with `mock_cca.pieces(req, reply)`. The reply is `replies(cmd, params)`, with `uts` dropped when `uts=False`, and every sid answered `Unauthorized request` when `accept_sid=False`. It sends one piece per `asyncio.sleep(0)`, or nothing at all when `silent`.
  - It records `log`, a list of `"notify-on"`, `"notify-off"` and `"disconnect"`, and `cmds`, a list of the cmds it got.
  - The class attributes `open_now` and `max_open` count links that are connected at once.
- Produces, in `session.py`, standard library only:
  - `class GattLink(typing.Protocol)` with:
    - `characteristics() -> list[tuple[object, set[str]]]`: the characteristics of the service with `SERVICE_UUID`, each with its property names, or `[]` if there's no such service.
    - `async start_notify(char, callback: Callable[[bytes], None])` and `async stop_notify(char)`.
    - `async write(char, data: bytes)`, which writes with response.
    - `async disconnect()`.
  - `@dataclass SessionResult` with `device_info: str | None`, `replies: dict[str, str]`, `error: str | None` and `request_number: int`.
  - `async run_session(connect: Callable[[], Awaitable[GattLink]], commands: list[tuple[str, str]], *, request_number: int = 0, reply_timeout: float = 30.0) -> SessionResult`.
- **Error strings** (exact, the same as `linux/src/cca_ble.cpp`):
  - `"the CCA's Tigo service did not appear"`
  - `"the CCA did not answer within 30 s"`. The number is `reply_timeout` formatted with `:g`.
  - `"the CCA's DEVICE_INFO had no uts, so no session key"`
  - `"the CCA rejected the session key for {cmd}"`
  - `"write to the CCA failed: {e}"`
  - A connect failure: `"could not connect to the CCA: {e}"`.

- [ ] **Step 1: Write the failing test,** with `linux/tools` and `custom_components/tigomonitor` on `sys.path`, and `FakeLink` from `fake_link.py`. Cases:

```python
r = run(["NETWORK_INFO"])  # helper: asyncio.run(run_session(lambda: link, [(c, "") for c in cmds]))
expect("device info", json.loads(r.device_info)["serial"], "00000000TEST")
expect("network info", json.loads(r.replies["NETWORK_INFO"])["eth"]["ip"], "192.0.2.10")
expect("Latin-1 SSID", json.loads(r.replies["NETWORK_INFO"])["wlan"]["ssid"], "Caf�")
expect("no error", r.error, None)
expect("cmds in order", link.cmds, ["DEVICE_INFO", "NETWORK_INFO"])
expect("notify off and disconnected", (link.log[-2:]), ["notify-off", "disconnect"])
expect("request numbers carry on", run(["NETWORK_INFO"], request_number=r.request_number).request_number, r.request_number + 2)
# a FakeLink whose DEVICE_INFO reply lacks uts
expect("no uts", run_no_uts().error, "the CCA's DEVICE_INFO had no uts, so no session key")
# a FakeLink that answers the sid with Unauthorized
expect("bad key", run_bad_sid(["NETWORK_INFO"]).error, "the CCA rejected the session key for NETWORK_INFO")
# a FakeLink that never answers, reply_timeout=0.2
r = run_silent(["NETWORK_INFO"])
expect("timeout", r.error, "the CCA did not answer within 0.2 s")
expect("disconnected anyway", link.log[-1], "disconnect")
# a FakeLink whose characteristics() is []
expect("no service", run_no_service().error, "the CCA's Tigo service did not appear")
# connect raises OSError("busy")
expect("connect failed", run_connect_fails().error, "could not connect to the CCA: busy")
```

- [ ] **Step 2: Run it.** `python3 -I tests/host/ha_integration_session_test.py`. Expected: it fails on importing `mock_cca` or `session`.
- [ ] **Step 3: Create `mock_cca.py` and `fake_link.py`, and slim `mock_bluez.py` down to import from `mock_cca`.** Then run `docker run --rm -v "$PWD":/src -w /src tigod-dev sh -c 'linux/scripts/build.sh && linux/scripts/cca-e2e.sh'`. Expected: cca-e2e passes unchanged, which shows the move kept the mock the same.
- [ ] **Step 4: Write `session.py`.**
  - It pairs a `notify` or `indicate` characteristic with a `write` one.
  - Each reply waits on an `asyncio.Event` that the callback sets when `ReplyBuffer.complete`.
  - `uts` is taken as an int or a string of digits.
  - It stops notifications and disconnects in a `finally`, swallowing their errors.
  - On an error, the replies that arrived before it are kept.
- [ ] **Step 5: Run the test.** Expected: `all passed`.
- [ ] **Step 6: Add the test to `build.sh` and run the build.** Expected: green.
- [ ] **Step 7: Commit** (with `fake_link.py`). `feat(ha-integration): run a CCA session over any GATT link — what cca_ble.cpp does over BlueZ; the mock CCA moves out of the D-Bus mock so both can use it`.

### Task 3: The integration's skeleton, its config flow and CI

**Files:**
- Create in `custom_components/tigomonitor/`: `manifest.json`, `const.py`, `config_flow.py`, `strings.json` and `translations/en.json`.
- Modify: `custom_components/tigomonitor/__init__.py`
- Create: `hacs.json` (repository root)
- Create: `tests/ha_integration/conftest.py`, `tests/ha_integration/test_config_flow.py` and `requirements_test.txt` (repository root, one line: `pytest-homeassistant-custom-component`)
- Create: `.github/workflows/ha-integration.yml`
- Modify: `tests/host/ha_app_test.py`

**Interfaces:**
- Produces, in `const.py`:
  - `DOMAIN = "tigomonitor"` and `API = 1`.
  - `CCA_PREFIX = "04:C0:5B"`.
  - `ALLOWED_COMMANDS: frozenset[str]`, the eight commands in Global Constraints.
  - `SERVICE_SCAN = "cca_scan"` and `SERVICE_REQUEST = "cca_request"`.
- Produces, in `__init__.py`: `async_setup_entry(hass, entry) -> bool` and `async_unload_entry(hass, entry) -> bool`. In this task they only return True; Task 4 makes them register and remove the services.
- **`manifest.json`:**
  - `domain` and `name` as above.
  - `codeowners: ["@RAR"]` and `config_flow: true`.
  - `dependencies: ["bluetooth_adapters"]`.
  - `documentation: "https://tigomonitor.overwattlabs.com/guides/raspberry-pi/#the-tigomonitor-integration"`.
  - `issue_tracker: "https://github.com/RAR/tigomonitor/issues"`.
  - `integration_type: "service"`, `iot_class: "local_polling"` and `requirements: []`.
  - `version: "2.5.2"`, the current release.
- **`hacs.json`:** `{"name": "TigoMonitor", "homeassistant": "2025.1.0"}`. Use the oldest version that `pytest-homeassistant-custom-component` passes on, if 2025.1.0 doesn't.

- [ ] **Step 1: Write the failing tests.**
  - `test_config_flow.py`, with the `enable_custom_integrations` fixture applied to every test:

```python
async def test_user_step_creates_the_one_entry(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "TigoMonitor"

async def test_the_apps_discovery_offers_setup(hass):
    info = HassioServiceInfo(config={"addon": "TigoMonitor"}, name="TigoMonitor", slug="x_tigomonitor", uuid="0" * 32)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "hassio"}, data=info)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hassio_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY

async def test_a_second_one_aborts(hass):
    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN).add_to_hass(hass)
    for source, data in (("user", None), ("hassio", INFO)):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": source}, data=data)
        assert result["type"] is FlowResultType.ABORT and result["reason"] in ("already_configured", "single_instance_allowed")

async def test_setup_and_unload(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN); entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)
```

  - In `ha_app_test.py`: `manifest.json`'s `version` equals `config.yaml`'s `version`, and its `domain` is `tigomonitor`. Read it with `json` from the standard library.
- [ ] **Step 2: Run them.**
  - First `python3 -m venv build/ha-venv && build/ha-venv/bin/pip install -r requirements_test.txt`, then `build/ha-venv/bin/pytest tests/ha_integration -q`. Expected: the flow tests fail, because there's no config flow.
  - `python3 -I tests/host/ha_app_test.py`. Expected: FAIL on the manifest version.
- [ ] **Step 3: Write the files.**
  - `config_flow.py`: `async_step_user`, plus `async_step_hassio` leading to `async_step_hassio_confirm`. Both set the unique ID to `DOMAIN` and abort if it's already configured.
  - `strings.json`: the `hassio_confirm` description reads "Set up TigoMonitor, so the TigoMonitor app can reach the CCA through Home Assistant's Bluetooth?"
- [ ] **Step 4: Write `ha-integration.yml`.** It runs on pushes and PRs that touch `custom_components/**`, `tests/ha_integration/**`, `hacs.json` or the workflow itself. It has three jobs:
  - `home-assistant/actions/hassfest@master`;
  - `hacs/action@main` with `category: integration` and `ignore: brands`;
  - Python 3.13 with `pip install -r requirements_test.txt` and `pytest tests/ha_integration`.

  If HACS's check fails only because of GitHub repository settings, such as the description or topics, add that check to `ignore` and note it for the owner. Don't change the repository's settings.
- [ ] **Step 5: Run the tests again.** Expected: pytest green, and `ha_app_test.py` all ok.
- [ ] **Step 6: Commit.** `feat(ha-integration): the TigoMonitor integration's skeleton — a one-entry config flow the app's discovery offers, HACS metadata and its CI`.
- [ ] **Step 7: Push the branch.** The `ha-integration` workflow must be green on hassfest, HACS and pytest. Fix anything hassfest reports in `manifest.json`.

### Task 4: The two services

**Files:**
- Create: `custom_components/tigomonitor/services.py`, `custom_components/tigomonitor/link.py` and `custom_components/tigomonitor/services.yaml`
- Modify: `custom_components/tigomonitor/__init__.py`
- Test: `tests/ha_integration/test_services.py`

**Interfaces:**
- Consumes: Task 2's `run_session`, `GattLink` and `SessionResult`, and Task 3's constants.
- Produces, in `link.py`:
  - `class BleakGattLink`, which implements `GattLink` over `BleakClientWithServiceCache`.
  - `async connect_cca(hass, mac: str) -> BleakGattLink`. It raises `CcaNotHeard` when `bluetooth.async_ble_device_from_address(hass, mac, connectable=True)` is `None`. Otherwise it calls `establish_connection(BleakClientWithServiceCache, device, "TigoMonitor CCA")`.
  - `source_of(hass, mac) -> str`: the `source` of `bluetooth.async_last_service_info(hass, mac, connectable=True)`, or `""`.
- Produces, in `services.py`:
  - `async_register_services(hass)` and `async_unregister_services(hass)`.
  - `scan_response(hass) -> dict`, shaped `{"api": 1, "scanners": int, "devices": [{"mac", "name", "rssi", "source", "age_s"}]}`. `age_s` is `int(time.monotonic() - info.time)`.
  - `async request_response(hass, mac: str | None, commands: list[dict]) -> dict`, shaped `{"api": 1, "mac", "source", "device_info", "replies", "error"}`.
  - The service schemas:
    - `cca_scan`: `{}`.
    - `cca_request`: `{vol.Optional("mac"): str, vol.Required("commands"): [{vol.Required("cmd"): str, vol.Optional("params", default=""): str}]}`.
- **Exact behaviour:**
  - The MAC is upper-cased.
  - With no MAC, the strongest device in `scan_response` is used. If there is none, `error` is `"no Tigo CCA found over Bluetooth; is it within range?"`.
  - With `scanners == 0`, `error` is `"Home Assistant has no Bluetooth adapter or proxy that can connect"`.
  - `CcaNotHeard` gives the C++ "not advertising" text, copied from `cca_ble.cpp`'s `session_`.
  - A cmd off the allowlist raises `ServiceValidationError(f"{cmd} is not a command TigoMonitor sends")` before anything connects.
  - Sessions go one at a time, behind an `asyncio.Lock` kept in `hass.data[DOMAIN]`. That's also where the request number carries over.
  - `async_setup_entry` registers the services and `async_unload_entry` removes them.

- [ ] **Step 1: Write the failing tests.**
  - Use the `enable_bluetooth` fixture if `pytest-homeassistant-custom-component` provides it. Otherwise patch `homeassistant.components.bluetooth` at the call sites in `services.py` and `link.py`.
  - `conftest.py` puts `linux/tools` on `sys.path`, and a `fake_link` fixture patches `services.connect_cca` with an `AsyncMock` that returns a `FakeLink()`.

```python
async def test_scan_lists_only_cca_addresses(hass, setup_entry, discovered):  # discovered: one 04:C0:5B:12:34:56 at -60 via "proxy-garage", one AA:BB:CC:00:11:22
    r = await hass.services.async_call(DOMAIN, "cca_scan", {}, blocking=True, return_response=True)
    assert r["api"] == 1 and [d["mac"] for d in r["devices"]] == ["04:C0:5B:12:34:56"]
    assert r["devices"][0]["source"] == "proxy-garage"

async def test_request_runs_a_session(hass, setup_entry, discovered, fake_link):
    r = await call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]})
    assert r["mac"] == "04:C0:5B:12:34:56" and r["error"] is None
    assert json.loads(r["replies"]["NETWORK_INFO"])["eth"]["ip"] == "192.0.2.10"

async def test_lowercase_mac_is_found(hass, setup_entry, discovered, fake_link):   # Review Focus 5
    r = await call_request(hass, {"mac": "04:c0:5b:12:34:56", "commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["mac"] == "04:C0:5B:12:34:56" and r["error"] is None

async def test_off_list_command_refused_before_connecting(hass, setup_entry, fake_link):
    with pytest.raises(ServiceValidationError):
        await call_request(hass, {"commands": [{"cmd": "FACTORY_RESET"}]})
    connect.assert_not_awaited()   # the fixture's AsyncMock

async def test_admins_only(hass, setup_entry, hass_read_only_user):
    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "cca_scan", {}, blocking=True, return_response=True,
                                       context=Context(user_id=hass_read_only_user.id))

async def test_two_at_once_take_turns(hass, setup_entry, discovered, fake_link):   # Review Focus 2
    a, b = await asyncio.gather(call_request(hass, {"commands": [{"cmd": "NETWORK_INFO"}]}),
                                call_request(hass, {"commands": [{"cmd": "NETWORK_WIFI_SCAN"}]}))
    assert a["error"] is None and b["error"] is None
    assert fake_link.max_open == 1

async def test_no_scanner(hass, setup_entry, no_scanners):
    assert (await call_request(hass, {"commands": [{"cmd": "DEVICE_INFO"}]}))["error"] == \
        "Home Assistant has no Bluetooth adapter or proxy that can connect"

async def test_not_heard(hass, setup_entry, discovered_other_only):
    r = await call_request(hass, {"mac": "04:C0:5B:12:34:56", "commands": [{"cmd": "DEVICE_INFO"}]})
    assert r["error"].startswith("the CCA is not advertising over Bluetooth")

async def test_unload_removes_services(hass, setup_entry):
    await hass.config_entries.async_unload(setup_entry.entry_id)
    assert not hass.services.has_service(DOMAIN, "cca_request")
```

- [ ] **Step 2: Run them.** `build/ha-venv/bin/pytest tests/ha_integration -q`. Expected: the service tests fail with `ServiceNotFound`.
- [ ] **Step 3: Write `link.py`, `services.py`, `services.yaml` and the `__init__.py` wiring.** `services.yaml` describes `mac` with a text selector and `commands` with an object selector.
- [ ] **Step 4: Run them again.** Expected: all green, Task 3's tests included.
- [ ] **Step 5: Commit.** `feat(ha-integration): cca_scan and cca_request — the CCA through any adapter or proxy Home Assistant has, admins only, limited to the page's commands`.
- [ ] **Step 6: Push.** Expected: the `ha-integration` workflow is green.

### Task 5: The daemon's side of the services, as pure functions

**Files:**
- Create: `linux/src/cca_ha.h` (header-only; nlohmann/json and the standard library)
- Test: `tests/host/cca_ha_test.cpp`
- Modify: `linux/scripts/build.sh` (same pattern as `heard_taps_test`, with `-I linux/src`)

**Interfaces:**
- Produces, in `namespace tigod::cca_ha`:
  - `constexpr int API = 1;`.
  - `bool has_request_service(const std::string &services_json)`: the body of `GET /services`. It's true when an entry has `"domain": "tigomonitor"` and a `"services"` object with a `cca_request` key.
  - `std::string request_body(const std::string &mac, const std::vector<std::pair<std::string, std::string>> &cmds)`: `{"commands":[{"cmd","params"}...]}`, plus `"mac"` only if it isn't empty.
  - `struct Reply { bool ok = false; int api = 0; std::string mac, source, device_info, error; std::map<std::string, std::string> replies; }`.
  - `Reply parse_reply(const std::string &body)`. It reads `body["service_response"]`; `ok` is false for any other shape. A null `device_info` or `error` becomes `""`.
  - `struct Seen { std::string mac, name, source; int rssi = 0; int64_t age_s = 0; }`.
  - `bool parse_scan(const std::string &body, int &api, int &scanners, std::vector<Seen> &out)`.

- [ ] **Step 1: Write the failing test,** in the `CHECK` style of `cca_ble_protocol_test.cpp`:

```cpp
CHECK(has_request_service(R"([{"domain":"light","services":{}},{"domain":"tigomonitor","services":{"cca_scan":{},"cca_request":{}}}])"));
CHECK(!has_request_service(R"([{"domain":"tigomonitor","services":{"cca_scan":{}}}])"));
CHECK(!has_request_service("not json"));
CHECK(request_body("", {{"NETWORK_INFO", ""}}) == R"({"commands":[{"cmd":"NETWORK_INFO","params":""}]})");
CHECK(nlohmann::json::parse(request_body("04:C0:5B:12:34:56", {{"X", "a=b"}}))["mac"] == "04:C0:5B:12:34:56");
auto r = parse_reply(R"({"changed_states":[],"service_response":{"api":1,"mac":"04:C0:5B:12:34:56","source":"proxy-garage","device_info":"{\"uts\":1}","replies":{"NETWORK_INFO":"{}"},"error":null}})");
CHECK(r.ok && r.api == 1 && r.source == "proxy-garage" && r.replies.at("NETWORK_INFO") == "{}" && r.error.empty());
CHECK(!parse_reply(R"({"changed_states":[]})").ok);
CHECK(parse_reply(R"({"service_response":{"api":2}})").api == 2);
int api = 0, scanners = 0; std::vector<Seen> seen;
CHECK(parse_scan(R"({"service_response":{"api":1,"scanners":2,"devices":[{"mac":"04:C0:5B:12:34:56","name":"","rssi":-61,"source":"hci0","age_s":3}]}})", api, scanners, seen));
CHECK(api == 1 && scanners == 2 && seen.size() == 1 && seen[0].rssi == -61 && seen[0].source == "hci0");
```

- [ ] **Step 2: Run `linux/scripts/build.sh` in the dev container.** Expected: it fails to compile, because there's no `cca_ha.h`.
- [ ] **Step 3: Write `cca_ha.h`.** Parse with `json::parse(body, nullptr, false)` so a bad body is `ok=false`, never an exception.
- [ ] **Step 4: Run the build.** Expected: `cca_ha_test` passes and the build is green.
- [ ] **Step 5: Commit.** `feat(pi): read and write the TigoMonitor integration's service calls — pure functions, tested on the host`.

### Task 6: The daemon takes the Home Assistant route

**Files:**
- Modify: `linux/src/cca_ble.h` and `linux/src/cca_ble.cpp`
- Modify: `linux/src/main.cpp` (the flag, usage text, and the `CcaBle` setup at line 559)
- Modify: `linux/src/http_server.cpp` (`/api/cca` and `scan_json`, about lines 750-795)
- Create: `linux/tools/mock_supervisor.py`
- Create: `linux/scripts/cca-ha-e2e.sh`
- Modify: `.github/workflows/pi.yml`. Add `cca-ha` to the shard "the rest".
- Modify: `site/screenshots/fixtures.mjs`. Add `route: 'bluetooth'` to `'/api/cca'`, in this same commit.

**Interfaces:**
- Consumes: Task 5's `cca_ha::*`.
- Produces, on `CcaBle`:
  - `void use_home_assistant(std::string api_base, std::string token)`, called before `start()`.
  - `View` gains:
    - `std::string route`: `"bluetooth"` or `"home_assistant"`.
    - `std::string ha_integration`: `""` when not configured, else `"unknown"`, `"ready"`, `"missing"` or `"outdated"`. `"unknown"` means Home Assistant hasn't answered yet.
    - `std::string source`.
  - `ScanHit` gains `std::string source`.
- **Flag:** `--ha-bluetooth`. The API base is `http://supervisor/core/api`, unless the environment sets `TIGOD_HA_API`, a test hook like `TIGOD_DBUS_ADDRESS`. The 60 s cache can be shortened with `TIGOD_HA_CACHE_S`, another test hook. The token is the environment's `SUPERVISOR_TOKEN`. With the flag but no token, log `cca: --ha-bluetooth without SUPERVISOR_TOKEN; using this machine's Bluetooth` and carry on unconfigured.
- **The worker:**
  - **Probing:** with Home Assistant configured, each job first refreshes the integration's state, at most every 60 s, with `GET {base}/services`:
    - 200 sets `"ready"` or `"missing"`;
    - a refused connection or a non-200 leaves the state as it was.
    - While the state is `"unknown"`, nothing is cached, so every job probes again. A job then fails with `v_.error = "Home Assistant isn't answering"` and doesn't try BlueZ: whether the integration is there isn't known yet.
  - **When `"ready"`:**
    - SCAN calls `cca_scan`, which fills `hits` with their sources.
    - REFRESH and COMMAND call `cca_request` with the saved or active MAC and the same command list `do_job_` builds today.
    - The replies go through `store_()`.
    - The response's `mac` becomes `active_mac` and is saved, as `session_` saves it today.
    - The response's `error` goes where BlueZ's `err` goes now.
    - An `api` other than 1 sets `"outdated"` and the error `"the TigoMonitor integration in Home Assistant is a different version from this app; update it in HACS"`.
    - A 400 that answers `cca_request` means the service has gone. That resets the cache, so the next job probes again. Review Focus 3.
    - A PROBE job calls `cca_scan` too. That's the one `cca_unavailable` queues, and `run_()` runs it on start once the state is `"ready"`.
    - On this route, `v_.adapter` is true when the last `cca_scan` reported `scanners > 0` or the last request succeeded. So the page's first request isn't refused for want of a scan.
    - When `cca_request`'s 400 says the service has gone, the error is `"the TigoMonitor integration is no longer in Home Assistant"`.
  - **When `"missing"` or unconfigured:** today's BlueZ path, unchanged.
  - **Start:** `run_()` probes Home Assistant before it touches BlueZ. When `"ready"`, it never opens the D-Bus connection.
- **The HTTP client:** `httplib::Client` built from the base's scheme and host, with paths under its path, `Authorization: Bearer <token>`, a 310 s read timeout for `cca_request` and a 10 s one for the rest. `POST {base}/services/tigomonitor/cca_request?return_response` and `.../cca_scan?return_response`.
- **`/api/cca` gains:**
  - `"route"`: `"http"` when `cca_ip` is set, otherwise `v.route`.
  - `"ha_integration"`, only when configured.
  - `cca_ip`'s text on the Home Assistant route: `"BLE <mac> through Home Assistant (<source>)"`, with `(<source>)` left out when it's empty, and `"BLE (nearest CCA) …"` when there's no MAC. When configured but on BlueZ: `"BLE <mac> · this machine's Bluetooth"`. Otherwise unchanged, so `cca-e2e.sh` keeps passing.
  - `scan_json` devices gain `"source"`.
- **`mock_supervisor.py PORT`:**
  - It serves `/core/api/services` and the two service paths, and answers 401 unless `Authorization: Bearer test-token`.
  - It answers `cca_request` by running Task 2's `run_session` against `fake_link.FakeLink()`, wrapping the result in Home Assistant's `{"changed_states": [], "service_response": {...}}`.
  - `POST /test/mode {"mode": "ready"|"missing"|"outdated"|"down"}`. In `down`, every Core path answers 502.
  - `GET /test/log` lists the cmds received.

- [ ] **Step 1: Write the failing e2e `cca-ha-e2e.sh`,** in the style of `cca-e2e.sh`.
  - The daemon runs with `--ha-bluetooth` and the environment `TIGOD_HA_API=http://127.0.0.1:18791/core/api SUPERVISOR_TOKEN=test-token TIGOD_HA_CACHE_S=1`, on port 18090, with no D-Bus.
  - The mock answers `cca_request` with `mac` `04:C0:5B:12:34:56` and `source` `proxy-garage`, and `cca_scan` with that one device from that source.
  - **Part A** starts the mock in `ready` and then the daemon:

```python
expect('refresh queued', get('/api/cca/refresh')[1]['status'], 'ok')
info = wait(lambda: (lambda c: c if c['network_info'] != '{}' else None)(get('/api/cca')[1]))
expect('through HA', (info['route'], info['ha_integration']), ('home_assistant', 'ready'))
expect('device info', json.loads(info['device_info'])['serial'], '00000000TEST')
expect('Latin-1 SSID through HA', json.loads(info['network_info'])['wlan']['ssid'], 'Caf\ufffd')   # Review Focus 1
expect('connection line', info['cca_ip'], 'BLE 04:C0:5B:12:34:56 through Home Assistant (proxy-garage)')
post('/api/cca/network/poll?cmd=NETWORK_WIFI_SCAN')
expect('wifi scan', result('NETWORK_WIFI_SCAN'), [{'rssi': -55, 'ssid': 'ExampleNet'}])
get('/api/cca/ble-scan?rescan=1')
expect('scan source', wait(lambda: get('/api/cca/ble-scan')[1]['devices'])[0]['source'], 'proxy-garage')
expect('BlueZ never opened', 'system bus' in open(f'{out}/daemon.log').read(), False)
expect('the token was sent', '401' in mock_log(), False)
mode('down'); time.sleep(2); get('/api/cca/refresh'); time.sleep(2)            # Review Focus 4
expect('a restart keeps ready', get('/api/cca')[1]['ha_integration'], 'ready')
mode('missing')                                                                  # Review Focus 3
post('/api/cca/data-export')
expect('removed: a clear error', result('DEVICE_DATA_EXPORT'), {'msg': 'the TigoMonitor integration is no longer in Home Assistant'})
expect('then missing', wait(lambda: get('/api/cca')[1]['ha_integration'] == 'missing', 10), True)
expect('and the direct route', get('/api/cca')[1]['route'], 'bluetooth')
```

  - **Part B** restarts both with the mock in `down`:

```python
c = get('/api/cca')[1]
expect('Home Assistant down at start: not "missing"', c['ha_integration'], 'unknown')        # Review Focus 4
expect('and says why', json.loads(c['device_info']).get('error'), "Home Assistant isn't answering")
mode('outdated'); get('/api/cca/refresh')
expect('outdated', wait(lambda: get('/api/cca')[1]['ha_integration'] == 'outdated'), True)
```

  In `missing` mode, the mock answers `cca_request` with 400 `{"message": "Service tigomonitor.cca_request not found."}`, as Home Assistant does for a missing service.
- [ ] **Step 2: Run it.** `docker run --rm -v "$PWD":/src -w /src tigod-dev sh -c 'linux/scripts/build.sh && linux/scripts/cca-ha-e2e.sh'`. Expected: it fails at the first `expect`, because the daemon doesn't know `--ha-bluetooth` and exits on usage.
- [ ] **Step 3: Write the daemon changes and the mock,** as specified above.
- [ ] **Step 4: Run `cca-ha-e2e.sh`, then `cca-e2e.sh`.** Expected: both pass, which shows the BlueZ path and its text are unchanged.
- [ ] **Step 5: Add `cca-ha` to `pi.yml` and update `fixtures.mjs`.** Then `cd site && npm test`. Expected: green.
- [ ] **Step 6: Commit,** with the fixture in the same commit. `feat(pi): reach the CCA through the TigoMonitor integration when Home Assistant has it — --ha-bluetooth, the route on /api/cca, never BlueZ alongside`.

### Task 7: The note and the route on the CCA page

**Files:**
- Modify: `components/tigo_server/web/app.html`. Add the markup after the CCA view's `topbar`, at about line 2462, and the code in `applyCcaData` and `ccaBleRender`.
- Test: `site/test/cca-ha-note.test.mjs`

**Interfaces:**
- Consumes: `/api/cca`'s `ha_integration`, `route` and `cca_ip`, and `ble-scan`'s `devices[].source`, all from Task 6.
- Produces: `<div class="tools-card" id="cca-ha-note" hidden>` and `const HACS_INTEGRATION_URL = 'https://my.home-assistant.io/redirect/hacs_repository/?owner=RAR&repository=tigomonitor&category=integration'`.
- **Copy:**
  - Missing: the exact note in Global Constraints, then a link `Install from HACS ↗` (`target="_blank" rel="noopener"`).
  - Outdated: "The TigoMonitor integration in Home Assistant doesn't match this app's version. Update it in HACS." with the link `Open in HACS ↗`.
  - While missing, if `device_info` holds an error, the error line ends with ` · ` and the same link, `Install the TigoMonitor integration ↗`.
  - Scan rows show ` · via <source>` after the dBm when `source` is set.

- [ ] **Step 1: Write the failing test,** in the harness of `dashboard-first-load.test.mjs`, with `/api/status` platform `linux` and `/api/cca` overridden per case. Open `#cca`:

```js
for (const [state, shown, text] of [['missing', true, /needs the TigoMonitor integration/], ['outdated', true, /doesn't match this app's version/], ['ready', false, null], ['unknown', false, null], [undefined, false, null]]) {
  test(`the CCA page's integration note: ${state ?? 'not in the app'}`, async () => {
    const page = await openCca({ ...routes['/api/cca'], route: state === 'ready' ? 'home_assistant' : 'bluetooth', ...(state ? { ha_integration: state } : {}) });
    assert.equal(await page.isVisible('#cca-ha-note'), shown);
    if (shown) {
      assert.match(await page.textContent('#cca-ha-note'), text);
      assert.equal(await page.getAttribute('#cca-ha-note a', 'href'), HACS);
    }
  });
}
test('an ESP32 never shows it', async () => { /* routes as-is, platform esp32 → hidden */ });
test('a Bluetooth error while missing links to the integration', async () => {
  const page = await openCca({ ...routes['/api/cca'], ha_integration: 'missing', device_info: JSON.stringify({ error: 'the CCA is not advertising over Bluetooth' }) });
  assert.equal(await page.getAttribute('#cca-device-info a', 'href'), HACS);
});
```

- [ ] **Step 2: Run it.** `cd site && node --test test/cca-ha-note.test.mjs`. Expected: FAIL, because there's no `#cca-ha-note`.
- [ ] **Step 3: Write the markup and code.** Use the page's existing `cloudEsc` for `source`, and `hidden` for showing and hiding.
- [ ] **Step 4: Run `cd site && npm test`.** Expected: all green, including `no-pi-in-copy` and `error-words`.
- [ ] **Step 5: Run `cd site && npm run screenshots`.** Open any changed PNG. Commit it if it changed, or `git checkout docs/images` if nothing in it is ours.
- [ ] **Step 6: Commit.** `feat(web): the CCA page says when Bluetooth goes through Home Assistant, and links to the integration until it's installed`.

### Task 8: The app asks for the Core API and announces itself

**Files:**
- Modify: `ha-app/config.yaml`. After #210's `host_dbus: true`, or after `uart: true` if #210 isn't merged yet, add `homeassistant_api: true` and `discovery:\n  - tigomonitor`, each with a one-line comment.
- Modify: `ha-app/run.sh`, before the `exec`.
- Modify: `tests/host/ha_app_test.py` and `tests/host/ha_app_options_test.py`

**Interfaces:**
- **run.sh:**
  - When `SUPERVISOR_TOKEN` is set and the daemon's `--help` lists `--ha-bluetooth`, it appends `--ha-bluetooth`.
  - With the token, it posts the discovery once per start:
    `curl -fsS --max-time 10 -X POST -H "Authorization: Bearer $SUPERVISOR_TOKEN" -H 'Content-Type: application/json' -d '{"service":"tigomonitor","config":{}}' http://supervisor/discovery`
    and logs either `Home Assistant: offered the TigoMonitor integration's setup` or `Home Assistant: couldn't offer the TigoMonitor integration's setup; add it under Devices & services`. A failure never stops the start.

- [ ] **Step 1: Write the failing tests.**
  - `ha_app_test.py`: `homeassistant_api: true` is set, and `discovery` lists `tigomonitor`.
  - `ha_app_options_test.py`: `run()` gains `token=None` and `help_text`. With a token, it sets `SUPERVISOR_TOKEN` and puts a stub `curl` first on `PATH`. The stub records its arguments to `$tmp/curl.log`, exits 0 with no output for `/discovery`, and exits 22 for anything else, so the MQTT offer is skipped.

```python
NEW_HELP_HA = NEW_HELP + "  --ha-bluetooth\n"
args, _, _ = run({}, NEW_HELP_HA, token="t")
expect("the Home Assistant route with a token", flag(args, "--ha-bluetooth"), True)
expect("the discovery offered", curl_calls()[-1][-1], "http://supervisor/discovery")
expect("as tigomonitor", '"service":"tigomonitor"' in " ".join(curl_calls()[-1]), True)
args, _, _ = run({}, NEW_HELP_HA)
expect("no token, no Home Assistant route", flag(args, "--ha-bluetooth"), None)
args, _, _ = run({}, NEW_HELP, token="t")
expect("an older daemon isn't given it", flag(args, "--ha-bluetooth"), None)
```

- [ ] **Step 2: Run both.** `python3 -I tests/host/ha_app_test.py; python3 -I tests/host/ha_app_options_test.py`. Expected: FAIL on the new checks.
- [ ] **Step 3: Edit `config.yaml` and `run.sh`.**
- [ ] **Step 4: Run both again,** then the dev-container build. Expected: green.
- [ ] **Step 5: Commit.** `feat(ha-app): let the app call Home Assistant and offer the TigoMonitor integration's setup — the CCA page's route through proxies`.

### Task 9: Docs and notes (after #210 is merged)

**Files:**
- Rebase: `git fetch && git rebase origin/main`, once #210 is on main.
- Modify: `ha-app/DOCS.md` and `ha-app/README.md`. Each gets a "CCA over Bluetooth" section.
- Modify: `site/src/content/docs/guides/raspberry-pi.mdx`. The app section's #210 bullet becomes the two routes, and a new `### The TigoMonitor integration` subsection gets the anchor `#the-tigomonitor-integration` that `manifest.json` points at.
- Modify: `CHANGELOG.md`, with an [Unreleased] Added entry.
- Modify: `CLAUDE.md`. Release step 3 adds `custom_components/tigomonitor/manifest.json`'s `version`, and Component Structure adds a line for `custom_components/tigomonitor/`.

**Content (every place):**
- **The routes:** through Home Assistant's Bluetooth, adapters and ESPHome proxies included, with the integration; or this machine's own Bluetooth, without it.
- **The requirement:** in so many words, "it won't work until the integration is installed", and the HACS link from Global Constraints.
- **The steps:** download TigoMonitor in HACS, restart Home Assistant, then add TigoMonitor from the discovered card, or from Devices & services if it doesn't appear.
- **The guide only:** the custom-repository steps for people without the button. In HACS, ⋮ → Custom repositories, `https://github.com/RAR/tigomonitor`, type Integration.
- **The CHANGELOG entry:** a bold lede ("**In the Home Assistant app, the CCA page can reach the CCA through Home Assistant's Bluetooth, ESPHome proxies included.**"), the requirement and the link, and "Not yet tried against a CCA."

- [ ] **Step 1: Rebase,** and re-run `linux/scripts/build.sh` and `cd site && npm test`. Expected: green.
- [ ] **Step 2: Make the edits.** Follow the writing-tigo-docs skill: no new admonitions, and the guide's links must pass `starlight-links-validator`.
- [ ] **Step 3: Run `cd site && npm run build`.** Expected: the build passes, links included. Decide on any PNG changes.
- [ ] **Step 4: Run a check.** `grep -rn "hacs_repository/?owner=RAR&repository=tigomonitor&category=integration" ha-app/DOCS.md ha-app/README.md site/src/content/docs/guides/raspberry-pi.mdx CHANGELOG.md components/tigo_server/web/app.html`. Expected: a hit in every file.
- [ ] **Step 5: Commit.** `docs(ha-app): the TigoMonitor integration — what it adds, that the route needs it, and where to get it`.
- [ ] **Step 6: Open the PR against main.** In the PR body:
  - The owner's hardware test from the spec (steps 1-5) is still to do.
  - The ESPHome-proxy long write is the open risk.
  - The `ha-app/CHANGELOG.md` entry and the reply to #209 come at release.
