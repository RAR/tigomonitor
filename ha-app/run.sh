#!/bin/sh
# Starts tigomonitord as a Home Assistant app: state in /data, the web UI on
# 8080 for Home Assistant's ingress, and, once, Home Assistant's MQTT broker.
set -eu
state=/data
settings=$state/settings.json
offered=$state/.ha-mqtt-offered

# The broker from the MQTT app, if there is one and no broker is set yet.
# Offered once: someone who clears it later doesn't get it back on restart.
if [ ! -e "$offered" ] && [ -n "${SUPERVISOR_TOKEN:-}" ]; then
  answer=$(curl -fsS --max-time 10 -H "Authorization: Bearer $SUPERVISOR_TOKEN" http://supervisor/services/mqtt 2>/dev/null || true)
  if [ -n "$answer" ] && [ "$(printf '%s' "$answer" | jq -r '.result // empty')" = ok ]; then
    current=""
    [ -f "$settings" ] && current=$(jq -r '.mqtt.host // ""' "$settings" 2>/dev/null || echo "")
    if [ -z "$current" ]; then
      broker=$(printf '%s' "$answer" | jq '.data | {host, port, username, password}')
      tmp=$state/settings.json.new
      { [ -f "$settings" ] && cat "$settings" || echo '{}'; } | jq --argjson m "$broker" '.mqtt = ((.mqtt // {}) + $m)' > "$tmp"
      mv "$tmp" "$settings"
      echo "MQTT: using Home Assistant's broker at $(printf '%s' "$broker" | jq -r '.host'):$(printf '%s' "$broker" | jq -r '.port')"
    fi
    touch "$offered"
  fi
fi

set -- --state-dir "$state" --port 8080
# What this build of the daemon takes: run.sh can be newer than the image
# it's built on, when someone rebuilds the app between releases.
help=$(/usr/bin/tigomonitord --help 2>&1 || true)
# Home Assistant signs users in before its ingress proxy passes them on.
# Builds older than the flag ask for the password instead, if one is set.
if printf '%s' "$help" | grep -q -- --trust-ingress; then
  set -- "$@" --trust-ingress 172.30.32.2
fi
# The app's Configuration tab, which Home Assistant writes to options.json.
# Passed as flags, never written into settings.json: the daemon takes a
# start without settings.json as a new install. Dangerous options as set
# there, on or off, over settings.json's; a daemon without the flag would
# refuse to start, so it gets settings.json's.
options=$state/options.json
option() { [ -f "$options" ] && [ "$(jq -r --arg k "$1" '.[$k] // false' "$options" 2>/dev/null)" = true ]; }
danger="as settings.json has them"
if [ -f "$options" ] && printf '%s' "$help" | grep -q -- --dangerous-options; then
  if option dangerous_options; then
    set -- "$@" --dangerous-options on
    danger=on
  else
    set -- "$@" --dangerous-options off
    danger=off
  fi
fi
debug=off
if option debug_logging; then
  set -- "$@" --verbose
  debug=on
fi
# In the Log tab: the page shows Dangerous options only while TigoMonitor
# runs the bus, so this is where a listening app shows the switch took.
echo "Configuration: dangerous options $danger, debug logging $debug"
# The CCA page through Home Assistant's Bluetooth, proxies included, once
# the TigoMonitor integration is installed from HACS. The daemon reads the
# token from SUPERVISOR_TOKEN, never from its command line. Each start
# offers the integration's setup; Home Assistant shows it as discovered
# once the integration is installed, and drops it once it's set up.
if [ -n "${SUPERVISOR_TOKEN:-}" ]; then
  if printf '%s' "$help" | grep -q -- --ha-bluetooth; then
    set -- "$@" --ha-bluetooth
  fi
  if curl -fsS --max-time 10 -X POST -H "Authorization: Bearer $SUPERVISOR_TOKEN" \
      -H 'Content-Type: application/json' -d '{"service":"tigomonitor","config":{}}' \
      http://supervisor/discovery >/dev/null 2>&1; then
    echo "Home Assistant: offered the TigoMonitor integration's setup"
  else
    echo "Home Assistant: couldn't offer the TigoMonitor integration's setup; add it under Devices & services"
  fi
fi
exec /usr/bin/tigomonitord "$@"
