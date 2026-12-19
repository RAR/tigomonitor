// Host test for linux/src/cca_ha.h: the daemon's side of the TigoMonitor
// integration's services, as Home Assistant's REST API carries them.
//
//   g++ -std=c++17 -Wall -Wextra -I linux/src tests/host/cca_ha_test.cpp -o /tmp/cca_ha_test && /tmp/cca_ha_test
//
// The addresses and names here are made up.

#include "cca_ha.h"

#include <cstdio>

using namespace tigod::cca_ha;

static int failures = 0;
#define CHECK(cond)                                                 \
  do {                                                              \
    if (!(cond)) {                                                  \
      std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      failures++;                                                   \
    }                                                               \
  } while (0)

static void test_services() {
  std::puts("the integration is there when Home Assistant lists tigomonitor.cca_request");
  CHECK(has_request_service(
      R"([{"domain":"light","services":{}},{"domain":"tigomonitor","services":{"cca_scan":{},"cca_request":{}}}])"));
  CHECK(!has_request_service(R"([{"domain":"tigomonitor","services":{"cca_scan":{}}}])"));
  CHECK(!has_request_service(R"([{"domain":"light","services":{"cca_request":{}}}])"));
  CHECK(!has_request_service("not json"));
  CHECK(!has_request_service(R"({"domain":"tigomonitor"})"));
}

static void test_request_body() {
  std::puts("a request names the commands, and the CCA only when there is one");
  CHECK(request_body("", {{"NETWORK_INFO", ""}}) == R"({"commands":[{"cmd":"NETWORK_INFO","params":""}]})");
  auto j = nlohmann::json::parse(request_body("04:C0:5B:12:34:56", {{"X", "a=b"}, {"Y", ""}}));
  CHECK(j["mac"] == "04:C0:5B:12:34:56");
  CHECK(j["commands"].size() == 2 && j["commands"][0]["params"] == "a=b");
}

static void test_reply() {
  std::puts("a reply is read from Home Assistant's service_response");
  auto r = parse_reply(
      R"({"changed_states":[],"service_response":{"api":1,"mac":"04:C0:5B:12:34:56","source":"proxy-garage","device_info":"{\"uts\":1}","replies":{"NETWORK_INFO":"{}"},"error":null}})");
  CHECK(r.ok && r.api == 1 && r.mac == "04:C0:5B:12:34:56" && r.source == "proxy-garage");
  CHECK(r.device_info == "{\"uts\":1}" && r.replies.at("NETWORK_INFO") == "{}" && r.error.empty());
  auto failed = parse_reply(R"({"service_response":{"api":1,"mac":"","source":"","device_info":null,"replies":{},"error":"no Tigo CCA found"}})");
  CHECK(failed.ok && failed.device_info.empty() && failed.error == "no Tigo CCA found");
  CHECK(!parse_reply(R"({"changed_states":[]})").ok);
  CHECK(!parse_reply("<html>502</html>").ok);
  CHECK(parse_reply(R"({"service_response":{"api":2}})").api == 2);
}

static void test_scan() {
  std::puts("a scan lists the CCAs heard, with what heard them");
  int api = 0, scanners = 0;
  std::vector<Seen> seen;
  CHECK(parse_scan(
      R"({"service_response":{"api":1,"scanners":2,"devices":[{"mac":"04:C0:5B:12:34:56","name":"","rssi":-61,"source":"hci0","age_s":3}]}})",
      api, scanners, seen));
  CHECK(api == 1 && scanners == 2 && seen.size() == 1);
  CHECK(seen[0].mac == "04:C0:5B:12:34:56" && seen[0].rssi == -61 && seen[0].source == "hci0" && seen[0].age_s == 3);
  CHECK(!parse_scan("nope", api, scanners, seen));
}

static void test_wrong_types() {
  std::puts("a field of the wrong type is read as missing, never thrown on the worker thread");
  auto r = parse_reply(R"({"service_response":{"api":"1","mac":7,"replies":{"A":1},"error":false}})");
  CHECK(r.ok && r.api == 0 && r.mac.empty() && r.replies.empty() && r.error.empty());
  int api = 9, scanners = 9;
  std::vector<Seen> seen;
  CHECK(parse_scan(R"({"service_response":{"api":1.5,"scanners":"2","devices":[{"mac":"04:C0:5B:12:34:56","rssi":"-61","age_s":null}]}})",
                   api, scanners, seen));
  CHECK(api == 0 && scanners == 0 && seen.size() == 1 && seen[0].rssi == 0 && seen[0].age_s == 0);
}

int main() {
  test_wrong_types();
  test_services();
  test_request_body();
  test_reply();
  test_scan();
  std::printf(failures ? "\n%d FAILED\n" : "\nall passed\n", failures);
  return failures ? 1 : 0;
}
