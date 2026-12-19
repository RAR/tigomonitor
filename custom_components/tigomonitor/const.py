"""Constants for the TigoMonitor integration."""

import re

DOMAIN = "tigomonitor"

# The services' response version. The app expects this number and calls any
# other one out of date, so it changes only when a response changes shape.
API = 1

# Tigo's address prefix: only the CCA advertises on it.
CCA_PREFIX = "04:C0:5B"

# Exactly the commands the CCA page sends (linux/src/http_server.cpp). The
# services refuse anything else: this is not a general remote for the CCA.
ALLOWED_COMMANDS = frozenset({
    "DEVICE_INFO",
    "NETWORK_INFO",
    "NETWORK_WIFI_SCAN",
    "NETWORK_WIFI_CONNECT",
    "NETWORK_WIFI_CLEAR",
    "START_DISCOVERY",
    "DISCOVERY_STATUS",
    "DEVICE_DATA_EXPORT",
})

SERVICE_SCAN = "cca_scan"
SERVICE_REQUEST = "cca_request"

# What each command may carry, exactly as the daemon builds it: Wi-Fi join's
# SSID and password, encoded as protocol.uri_encode does (RFC 3986
# unreserved characters, every other byte as %XX). Every other command
# carries nothing. The params go to the CCA between the cmd and a valid
# sid, so anything looser would let another command ride in them.
_ENCODED = r"(?:[A-Za-z0-9._~-]|%[0-9A-F]{2})"
COMMAND_PARAMS = {
    "NETWORK_WIFI_CONNECT": re.compile(rf"nid={_ENCODED}+ pwd={_ENCODED}*"),
}
