#pragma once

// The daemon's side of the TigoMonitor integration's services, which run CCA
// sessions over Home Assistant's Bluetooth (custom_components/tigomonitor).
// The Home Assistant app calls them through the Supervisor's Core API; these
// are the pure parts, tested on the host (tests/host/cca_ha_test.cpp):
// whether the integration is there, the request's body, and the replies,
// which Home Assistant's REST API wraps in "service_response".

#include <nlohmann/json.hpp>

#include <cstdint>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace tigod {
namespace cca_ha {

// The services' response version this daemon reads (the integration's API).
constexpr int API = 1;

// From GET /api/services: does Home Assistant have tigomonitor.cca_request?
inline bool has_request_service(const std::string &services_json) {
  auto j = nlohmann::json::parse(services_json, nullptr, false);
  if (!j.is_array()) return false;
  for (const auto &d : j)
    if (d.is_object() && d.value("domain", "") == "tigomonitor" && d.contains("services") &&
        d["services"].is_object() && d["services"].contains("cca_request"))
      return true;
  return false;
}

// cca_request's body: the commands, each with its encoded params, and the
// CCA's address when there is one (without, the integration takes the
// loudest it hears).
inline std::string request_body(const std::string &mac,
                                const std::vector<std::pair<std::string, std::string>> &cmds) {
  nlohmann::json commands = nlohmann::json::array();
  for (const auto &c : cmds) commands.push_back({{"cmd", c.first}, {"params", c.second}});
  nlohmann::json body = {{"commands", commands}};
  if (!mac.empty()) body["mac"] = mac;
  return body.dump();
}

inline std::string str_or_empty(const nlohmann::json &j, const char *key) {
  return j.contains(key) && j[key].is_string() ? j[key].get<std::string>() : "";
}

struct Reply {
  bool ok = false;  // false: not a service response at all
  int api = 0;
  std::string mac, source, device_info, error;
  std::map<std::string, std::string> replies;
};

inline Reply parse_reply(const std::string &body) {
  Reply r;
  auto j = nlohmann::json::parse(body, nullptr, false);
  if (!j.is_object() || !j.contains("service_response") || !j["service_response"].is_object()) return r;
  const auto &s = j["service_response"];
  r.ok = true;
  r.api = s.value("api", 0);
  r.mac = str_or_empty(s, "mac");
  r.source = str_or_empty(s, "source");
  r.device_info = str_or_empty(s, "device_info");
  r.error = str_or_empty(s, "error");
  if (s.contains("replies") && s["replies"].is_object())
    for (auto it = s["replies"].begin(); it != s["replies"].end(); ++it)
      if (it.value().is_string()) r.replies[it.key()] = it.value().get<std::string>();
  return r;
}

struct Seen {
  std::string mac, name, source;
  int rssi = 0;
  int64_t age_s = 0;
};

// cca_scan's reply. False if it isn't one.
inline bool parse_scan(const std::string &body, int &api, int &scanners, std::vector<Seen> &out) {
  auto j = nlohmann::json::parse(body, nullptr, false);
  if (!j.is_object() || !j.contains("service_response") || !j["service_response"].is_object()) return false;
  const auto &s = j["service_response"];
  api = s.value("api", 0);
  scanners = s.value("scanners", 0);
  out.clear();
  if (s.contains("devices") && s["devices"].is_array())
    for (const auto &d : s["devices"]) {
      if (!d.is_object()) continue;
      Seen seen;
      seen.mac = str_or_empty(d, "mac");
      seen.name = str_or_empty(d, "name");
      seen.source = str_or_empty(d, "source");
      seen.rssi = d.value("rssi", 0);
      seen.age_s = d.value("age_s", int64_t{0});
      if (!seen.mac.empty()) out.push_back(seen);
    }
  return true;
}

}  // namespace cca_ha
}  // namespace tigod
