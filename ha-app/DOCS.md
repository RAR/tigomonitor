# TigoMonitor

TigoMonitor shows each Tigo optimizer's power, voltage and temperature,
decoded from the RS485 bus between the Tigo TAP and the CCA, and sends them to
Home Assistant over MQTT. This app is TigoMonitor's Raspberry Pi build, run
by Home Assistant.

## Connect it to the bus

Open TigoMonitor from the sidebar, then choose under **Settings → Bus**:

- **Network bridge (TCP):** a small ESP32 at the Tigo cabinet that passes the
  bus along over Wi-Fi. Enter its address, such as `10.0.0.46:6638`. The
  [Config Builder](https://tigomonitor.overwattlabs.com/config-builder/?build=bridge)
  writes the bridge's config, and
  [Network bridge](https://tigomonitor.overwattlabs.com/guides/network-bridge/)
  covers the boards and the wiring.
- **A USB RS485 adapter** plugged into this machine, wired to the TAP's A, B
  and ground. Choose it by its `/dev/serial/by-id/` name, which stays the
  same across reboots.

## MQTT

If the Mosquitto broker app is installed, TigoMonitor uses it from its first
start, and the panels appear in Home Assistant through MQTT discovery. It's
set once; change it under **Settings → MQTT**.

## Signing in

Home Assistant signs you in before it shows the page, so TigoMonitor doesn't
ask again, and changes to the bus need no web password here. To open the web UI outside Home Assistant, give port 8080 a host
port under this app's **Network** settings, and set a password under
**Settings → Web UI**: that port answers anyone on your network.

Leave HTTPS off under **Settings → Web UI**. Home Assistant reaches the app
over plain HTTP, and does HTTPS itself.

## Configuration

The app's **Configuration** tab has two switches, both off at first. Each
takes effect when the app restarts.

- **Dangerous options** shows Dangerous options under **Settings → Bus**,
  when TigoMonitor runs the bus: each TAP's radio profile, channel, network
  key and report period, and re-sorting the optimizers. A wrong choice there
  can cost reports until it's set back. This switch decides, whatever the
  app's settings.json says.
- **Debug logging** puts more detail in the app's **Log** tab, for tracking
  down a problem.

At each start the **Log** tab says what the switches gave, as
`Configuration: dangerous options on, debug logging off`. While TigoMonitor
only listens to the bus, that line is where to see the first switch took:
the page shows Dangerous options only while it runs the bus.

## The CCA page over Bluetooth

The CCA page reaches the CCA over Bluetooth in one of two ways, and says
which:

- **Through Home Assistant's Bluetooth**, with the TigoMonitor integration:
  whichever adapter or ESPHome Bluetooth proxy hears the CCA best, so the CCA
  can be anywhere a proxy reaches. **This won't work until the integration
  is installed.** [Install it from HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=RAR&repository=tigomonitor&category=integration), restart Home Assistant, then
  add TigoMonitor from its card under **Settings → Devices & services**, or
  with **Add integration** if no card appears.
- **This machine's own Bluetooth**, without the integration. The CCA has to
  be in range of the Home Assistant machine.

**Joining the CCA to Wi-Fi through the integration stores the Wi-Fi password
in Home Assistant.** The password goes to Home Assistant in a service call,
and Home Assistant's recorder keeps service calls with their data. So the
password sits readable in its database for 10 days (the default
`purge_keep_days`), and in any backup that includes the database. To keep it
out, join the CCA to Wi-Fi with the Tigo app, or stop the recorder keeping
service calls, in `configuration.yaml`:

```yaml
recorder:
  exclude:
    event_types:
      - call_service
```

Neither has been tried against a CCA yet. With CCA firmware older than
4.0.4, the Info page can read the CCA's HTTP API instead: enter its address
under **Settings → General → CCA IP address**.

## More

The full guide, including running the bus in the CCA's place:
https://tigomonitor.overwattlabs.com/guides/raspberry-pi/
