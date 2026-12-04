"""Constants for the TigoMonitor integration."""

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
