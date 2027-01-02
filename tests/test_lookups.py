"""Checks the added lookups against a simulated RUCKUS One. Needs no credentials or network.

Run with: uv run python tests/test_lookups.py
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ruckus_one as r

os.environ |= {"R1_TENANT_ID": "t1", "R1_CLIENT_ID": "c", "R1_CLIENT_SECRET": "s"}
NOW = datetime.now(timezone.utc)
PHONE, MLD, TV, GONE = "AA:BB:CC:00:00:01", "AA:BB:CC:00:00:F1", "AA:BB:CC:00:00:02", "AABBCC000003"


def client(mac, host, ap, rssi, **extra):
    return {
        "macAddress": mac, "hostname": host, "ipAddress": "10.0.0." + mac[-1], "band": "5 GHz",
        "apInformation": {"name": ap, "serialNumber": "S1", "bssid": "11:22:33:44:55:66"},
        "networkInformation": {"id": "n1", "ssid": "Home", "vlan": 20},
        "signalStatus": {"rssi": rssi, "snr": 95 + rssi, "noiseFloor": -95, "health": "Good"},
        "radioStatus": {"type": "11be", "channel": 36},
        "trafficStatus": {"trafficToClient": 1000, "trafficFromClient": 500, "framesDropped": 0},
        "venueInformation": {"id": "v1", "name": "House"}, **extra,
    }


def event(number, minutes_ago, name, text, mac=PHONE, severity="Info", kind="CLIENT", **extra):
    return {
        "id": f"e{number}", "name": name, "severity": severity, "entity_type": kind,
        "event_datetime": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
        "message": json.dumps({"message_template": text, "data": {}}),
        **({"clientMac": mac} if mac else {}), **extra,
    }


ROAM = "User @@clientName connected to another AP @@apName or RF band in @@networkName"
EVENTS = [  # newest first, with the AP that RUCKUS One's second lookup gives
    (event(9, 1, "ApDisconnected", "AP @@apName lost", None, "Major", "AP"), "Office"),
    (event(8, 5, "UserUnBlockByBarringRule", "@@clientName is unblocked", TV), "Office"),
    (event(7, 6, "UserAuthFailed", "@@clientName failed to sign in", TV), "Office"),
    (event(6, 10, "UserConnectedToAnotherAP", ROAM, radio="6G"), "Office"),
    (event(5, 20, "UserConnectedToAnotherAP", ROAM, radio="5G",
           receivedSignalStrength="-80"), "Office"),
    (event(4, 21, "UserConnectedToAnotherAP", ROAM, radio="5G"), "Kitchen"),
    (event(3, 30, "MloUserConnectedToAnotherAP", ROAM, MLD, radio="5G"), "Office"),
    (event(2, 30, "UserConnectedToAnotherAP", ROAM, radio="5G"), "Office"),
    (event(1, 60, "UserConnected", "@@clientName connected to @@networkName", radio="5G"), "Den"),
]


class Tenant:
    """Answers requests the way RUCKUS One does."""

    def __init__(self):
        self.seen, self.deny, self.only_v1, self.reads = [], "", False, 0
        self.slow, self.too_slow = [], lambda request_number, end: False
        self.names_asked, self.names_slow = 0, False
        self.clients = [
            client(PHONE, "iPhone", "Office", -60, mldMacAddress=MLD, wifiCallingEnabled=True,
                   wifiCallingStatus={"carrierName": "Carrier", "qosPriority": "Voice"}),
            client(TV, "tv-hostname", "Den", -50),
        ]

    def __call__(self, request):
        path = request.url.path
        body = json.loads(request.content) if request.content[:1] == b"{" else {}
        if path.startswith("/oauth2/"):
            return httpx2.Response(200, json={"access_token": "x", "expires_in": 3600})
        self.seen.append((request.method, path))
        if self.deny and re.search(self.deny, path):
            return httpx2.Response(403, json={"message": "Forbidden"})
        if self.only_v1 and request.method == "GET" and "v1.1" in request.headers["accept"]:
            return httpx2.Response(406)
        answer = self.answer(path, body, request)
        if answer is None:
            return httpx2.Response(404, json={"message": f"no {path}"})
        return httpx2.Response(200, json=answer)

    def answer(self, path, body, request):
        def rows(data):
            return {"data": data, "totalCount": len(data), "page": 1}

        if path == "/clients/aliases/query":
            page = int(request.url.params["page"])
            assert request.headers["accept"] == "application/json"
            pages = [[{"macAddress": PHONE.lower(), "alias": "Alex-Phone"}],
                     [{"macAddress": GONE, "alias": "Old-Tablet"}]]
            return {"content": pages[page], "last": page == 1}
        if path == "/venues/aps/clients/query":
            self.reads += 1
            wanted = body.get("filters", {}).get("macAddress")
            found = json.loads(json.dumps(
                [c for c in self.clients if not wanted or c["macAddress"] in wanted]))
            for c in found:
                c["signalStatus"]["rssi"] -= self.reads
                c["trafficStatus"]["trafficToClient"] += 100 * self.reads
            return rows(found)
        if path == "/events/query":
            f = body["filters"]
            start, end = (datetime.fromisoformat(f[k]) for k in ("fromTime", "toTime"))
            self.slow.append(1)
            if self.too_slow(len(self.slow), end):
                raise httpx2.ReadTimeout("slow", request=request)
            return rows([dict(e) for e, _ in EVENTS if e["entity_type"] in f["entity_type"]
                         and start <= datetime.fromisoformat(e["event_datetime"]) <= end])
        if path == "/events/metas/query":
            self.names_asked += len(body["filters"]["id"])
            if self.names_slow:
                raise httpx2.ReadTimeout("slow", request=request)
            return rows([{"id": e["id"], "apName": ap, "networkName": "Home"}
                         for e, ap in EVENTS if e["id"] in body["filters"]["id"]])
        group = "/venues/v1/wifiNetworks/n1/apGroups/g1/settings"
        return {
            "/alarms/query": rows([{"id": "a1", "name": "ApDisconnected", "severity": "Major",
                                    "entityType": "AP", "message": "AP lost"}]),
            "/alarms/metas/query": rows([{"id": "a1", "apName": "Office"}]),
            "/venues/query": rows([{"id": "v1", "name": "House"}]),
            "/venues/aps/query": rows([{"serialNumber": "S1", "name": "Office", "venueId": "v1",
                                        "apGroupId": "g1", "status": "2_00_Operational"}]),
            "/venues/apGroups/query": rows([{"id": "g1", "name": "Upstairs", "venueId": "v1"},
                                            {"id": "g9", "name": "Other", "venueId": "v9"}]),
            "/wifiNetworks/query": rows([{"id": "n1", "name": "Home", "ssid": "Home", "vlan": 20,
                                          "venueApGroups": [{"venueId": "v1",
                                                             "isAllApGroups": False,
                                                             "apGroupIds": ["g1"]}]}]),
            "/wifiCallingServiceProfiles/query": rows([{
                "id": "w1", "name": "Calls", "qosPriority": "WIFICALLING_PRI_VOICE",
                "wifiNetworkIds": ["n1"], "epdgs": [{"domain": "epdg.example.com"}]}]),
            "/wifiCallingServiceProfiles/w1": {"id": "w1", "serviceName": "Calls",
                                               "qosPriority": "WIFICALLING_PRI_VOICE"},
            "/wifiCallingServiceProfiles/predefinedEpdgs": [{"name": "Carrier"}],
            "/venues/v1/wifiNetworks/n1/settings": {"isAllApGroups": False},
            group: {"radioTypes": ["2.4-GHz", "5-GHz"], "vlanId": 20},
            "/venues/v1/aps/S1/radioSettings": {"apRadioParams6G": {"useVenueSettings": True},
                                                "sharedSecret": "leak"},
            "/venues/v1/apGroups/g1/radioSettings": {"radioParams6G": {"method": "CHANNELFLY"}},
            "/venues/v1/apRadioSettings": {"radioParams6G": {"channelBandwidth": "160MHz"}},
            "/venues/v1/apLoadBalancingSettings": {"stickyClientSteeringEnabled": True},
            "/venues/v1/apClientAdmissionControlSettings": {"enable24G": False},
            "/venues/v1/aps/S1/stickyClientSteeringSettings": {"enabled": True},
        }.get(path)


def start():
    tenant = Tenant()
    r.r1.__init__()
    r.r1.domain = "ruckus.cloud"
    r.r1.http = httpx2.AsyncClient(transport=httpx2.MockTransport(tenant))
    return tenant


async def fails(call, text):
    try:
        await call
    except r.ToolError as e:
        assert text in str(e), e
    else:
        raise AssertionError(f"expected an error with {text!r}")


async def test_aliases():
    start()
    out = await r.list_client_aliases()
    assert [(i["alias"], i["on_wifi"]) for i in out["items"]] == [
        ("Alex-Phone", True), ("Old-Tablet", False)]
    assert (await r.list_client_aliases(search="aa-bb-cc-00-00-03"))["matched"] == 1
    assert (await r.list_clients(search="alex"))["items"][0]["name"] == "Alex-Phone"
    out = await r.list_events(search="alex-phone")
    assert out["matched"] >= 5 and out["items"][0]["alias"] == "Alex-Phone"


async def test_aliases_not_allowed():
    start().deny = "aliases"
    out = await r.list_clients()
    assert out["matched"] == 2 and "HTTP 403" in out["alias_warning"]
    assert "alias_warning" in await r.get_client_details("iPhone")
    await fails(r.list_client_aliases(), "HTTP 403")


async def test_finding_a_client():
    start()
    for name in ("Alex-Phone", "aabbcc000001", "AA-BB-CC-00-00-F1", "IPHONE", "10.0.0.1", "alex"):
        out = await r.get_client_details(name)
        assert out["connected"] and out["client"]["macAddress"] == PHONE, name
    out = await r.get_client_details("old-tablet")
    assert not out["connected"] and out["client"]["macAddress"] == "AA:BB:CC:00:00:03"
    assert not (await r.get_client_details("AA:BB:CC:00:00:99"))["connected"]
    await fails(r.get_client_details("t"), "clients match")
    await fails(r.get_client_details("nobody"), "No connected client")
    await fails(r.get_client_details(" "), "Give the client's")


async def test_details():
    start()
    out = await r.get_client_details("Alex-Phone")
    assert out["client"]["wifiCallingStatus"]["qosPriority"] == "Voice"
    assert out["client"]["apInformation"]["bssid"] and out["client"]["radioStatus"]["channel"] == 36
    latest = out["events"]["latest_other_events"]
    assert out["events"]["problem_count"] == 0 and len(latest) == 5
    assert not any("alias" in e or "hostname" in e for e in latest)
    # Only the event under the phone's other address still says which address it was
    assert [e["clientMac"] for e in latest if "clientMac" in e] == [MLD]
    assert latest[0]["apName"] == "Office" and latest[0]["time"] > latest[-1]["time"]
    out = await r.get_client_details("tv-hostname")
    assert out["events"]["problem_count"] == 1  # being unblocked is not a problem
    assert [e["name"] for e in out["events"]["latest_problems"]] == ["UserAuthFailed"]
    assert [e["name"] for e in out["events"]["latest_other_events"]] == [
        "UserUnBlockByBarringRule"]


async def test_event_repeats():
    start()
    before = EVENTS[:]
    ids = {"apMac": "11:22:33:44:55:66", "serialNumber": "S1", "ssid": "Home"}
    try:
        EVENTS[:] = [
            (event("r1", 1, "UserConnected", "x", hostname="iPhone", macAddress=PHONE, **ids),
             "Office"),
            (event("r2", 2, "UserConnected", "x", TV, hostname="tv", **ids | {"ssid": "TVs"}),
             None),
        ]
        named, unnamed = (await r.list_events())["items"]
        assert named["alias"] == "Alex-Phone" and named["apName"] == "Office"
        assert named["clientMac"] == PHONE and named["ssid"] == "Home"
        assert not {"hostname", "apMac", "serialNumber", "networkName", "macAddress"} & set(named)
        # Without an alias or AP name, the other identifiers are all there is
        assert unnamed["hostname"] == "tv" and unnamed["serialNumber"] == "S1"
        assert unnamed["apMac"] and unnamed["networkName"] == "Home" and unnamed["ssid"] == "TVs"
        full = (await r.list_events(detail="full"))["items"][0]
        assert full["hostname"] == "iPhone" and full["serialNumber"] == "S1" and full["apMac"]
        out = await r.list_events(search="11:22:33:44:55:66", limit=1)  # still searchable
        assert (out["total"], out["matched"], out["returned"]) == (2, 2, 1)
    finally:
        EVENTS[:] = before


async def test_roaming():
    start()
    out = await r.get_client_roaming("Alex-Phone")
    assert [s["step"] for s in out["steps"]] == ["connect", "roam", "roam", "roam", "band change"]
    assert (out["moves_between_aps"], out["band_changes"], out["steps_total"]) == (3, 1, 5)
    assert out["bounce_count"] == 1 and out["bounces"][0]["between"] == ["Office", "Kitchen"]
    assert out["bounces"][0]["back_after_seconds"] == 60 and out["weak_signal_steps"] == 1
    assert out["minutes_on_each_ap"] == {"Den": 30.0, "Office": 29.0, "Kitchen": 1.0}
    assert 1379 <= out["minutes_before_first_step"] <= 1381
    assert len((await r.get_client_roaming("Alex-Phone", limit=2))["steps"]) == 2
    assert (await r.get_client_roaming("old-tablet"))["steps"] == []
    await fails(r.get_client_roaming("Alex-Phone", hours=0), "hours must be")


async def test_quality():
    tenant, sleep = start(), asyncio.sleep
    r.asyncio.sleep = lambda _: sleep(0)
    try:
        out = await r.check_client_quality("Alex-Phone", samples=3)
        assert out["summary"]["rssi"] == {"lowest": -63, "highest": -61, "average": -62.0}
        assert out["summary"]["trafficToClient_change"] == 200
        assert out["summary"]["distinct_readings"] == 3 and "warning" not in out["summary"]
        # The same old reading again and again must not look like a steady signal
        for stamp in ((NOW - timedelta(minutes=5)).isoformat(),
                      str(int((NOW - timedelta(minutes=5)).timestamp() * 1000))):
            tenant.clients[0]["lastUpdatedTime"] = stamp
            out = await r.check_client_quality("Alex-Phone", samples=3)
            assert out["summary"]["distinct_readings"] == 1 and "warning" in out["summary"]
            assert 300 <= out["readings"][0]["age_seconds"] < 330
            assert 300 <= (await r.get_client_details("Alex-Phone"))["reading_age_seconds"] < 330
        tenant.clients = tenant.clients[1:]
        await fails(r.check_client_quality("Alex-Phone"), "not connected")
        await fails(r.check_client_quality("tv-hostname", 12, 30), "at most 60")
    finally:
        r.asyncio.sleep = sleep


async def test_network_settings():
    tenant = start()
    out = await r.list_wifi_calling_profiles()
    assert out["items"][0]["wifiNetworks"] == ["Home"]
    assert (await r.get_wifi_calling_profile("w1"))["serviceName"] == "Calls"
    assert (await r.list_wifi_calling_carriers())["carriers"] == [{"name": "Carrier"}]
    place = (await r.get_wifi_network_deployment("n1"))["venues"][0]
    assert place["ap_groups"][0]["name"] == "Upstairs"
    assert "6-GHz" not in place["ap_groups"][0]["settings"]["radioTypes"]
    await fails(r.get_wifi_network_deployment("nope"), "No Wi-Fi network")
    for tenant.only_v1 in (False, True):
        out = await r.get_radio_settings(serial_number="S1")
        assert out["venue_settings"]["radioParams6G"]["channelBandwidth"] == "160MHz"
        assert out["ap_settings"]["sharedSecret"] == "(hidden)"
        assert [g["name"] for g in out["ap_group_settings"]] == ["Upstairs"]
    assert "ap_settings" not in await r.get_radio_settings(venue_id="v1")
    out = await r.get_steering_settings(serial_number="S1")
    assert out["ap_sticky_client_steering"] == {"enabled": True}
    assert "HTTP 404" in out["ap_admission_control"]["error"]  # one failure leaves the rest
    await fails(r.get_radio_settings(), "Give either")
    await fails(r.get_steering_settings(venue_id="nope"), "No venue")


async def test_problems():
    start()
    out = await r.get_network_problems()
    assert out["active_alarm_count"] == 1 and out["problem_events"] == 2
    assert out["by_type"] == {"ApDisconnected": 1, "UserAuthFailed": 1}
    assert out["by_ap"] == {"Office": 2} and list(out["by_client"]) == [TV]


async def test_client_list():
    start()
    out = await r.list_clients(search="11be")  # found by a field that the summary leaves out
    assert out["matched"] == 2 and out["items"][0] == {
        "name": "Alex-Phone", "macAddress": PHONE, "ipAddress": "10.0.0.1", "apName": "Office",
        "ssid": "Home", "band": "5 GHz", "channel": 36, "rssi": -61, "snr": 35}
    full = await r.list_clients(detail="full")
    assert full["items"][0]["trafficStatus"] and full["items"][0]["hostname"] == "iPhone"
    assert 'detail="full"' in out["note"] and "note" not in full
    assert len(json.dumps(out["items"])) * 2 < len(json.dumps(full["items"]))
    out = await r.list_clients(limit=1)
    assert (out["matched"], out["returned"]) == (2, 1)


async def test_event_groups():
    tenant, before = start(), EVENTS[:]
    try:
        text = "Jamming attack is detected by AP @@apName on channel "
        EVENTS[:] = [
            *((event(f"j{i}", i, "Jam", text + "11", None, "Warning", "AP"), "Loft")
              for i in range(1, 250)),
            (event("k1", 300, "Jam", text + "1", None, "Warning", "AP"), "Den"),
            (event("k2", 301, "ApRFChannelChanged", "channel 36 to channel 149", None, "Info",
                   "AP"), "Den"),
            *before,
        ]
        out = await r.list_events(source="ap", search="jamming", group_by=["ap", "channel"])
        assert out["matched"] == 250 and out["groups"] == [  # all of them, not only the first 50
            {"ap": "Loft", "channel": "11", "count": 249},
            {"ap": "Den", "channel": "1", "count": 1}]
        assert "items" not in out and "warning" not in out and out["time_zone"]
        out = await r.list_events(group_by=["channel"], search="Den")
        assert {"channel": "(not given)", "count": 2} in out["groups"]  # one names two channels

        tenant.seen.clear()
        out = await r.list_events(group_by=["hour", "day", "hour"])
        assert sum(g["count"] for g in out["groups"]) == out["matched"] == len(EVENTS)
        assert all(re.fullmatch(r"\d\d:00", g["hour"]) for g in out["groups"])
        assert not any("metas" in path or "aliases" in path for _, path in tenant.seen)
        out = await r.list_events(group_by=["event"], limit=1)
        assert len(out["groups"]) == 1 and "smaller groups" in out["warning"]
        out = await r.list_events(source="client", group_by=["client"])
        assert out["groups"][0]["client"] == "Alex-Phone"
        tenant.too_slow = lambda number, end: end < NOW - timedelta(hours=100)
        out = await r.list_events(hours=168, group_by=["event"], limit=1)
        assert "did not answer in time" in out["warning"] and "smaller groups" in out["warning"]
    finally:
        EVENTS[:] = before


async def test_slow_events():
    tenant = start()
    assert (await r.list_events(hours=168))["total"] == len(EVENTS)
    assert len(tenant.slow) == 7  # a week is read in seven parts
    tenant.slow.clear()
    assert (await r.list_events(hours=2160))["total"] == len(EVENTS) and len(tenant.slow) == 45

    tenant = start()
    tenant.too_slow = lambda number, end: number == 1
    out = await r.list_events(hours=24)  # one late answer is asked for again
    assert out["total"] == len(EVENTS) and "warning" not in out and len(tenant.slow) == 2

    tenant = start()
    tenant.too_slow = lambda number, end: end < NOW - timedelta(hours=100)
    out = await r.list_events(hours=168)  # a part that never comes doesn't lose the rest
    assert out["total"] == len(EVENTS) and out["warning"].count(" to ") == 1
    assert "warning" in await r.get_client_roaming("Alex-Phone", hours=168)
    assert "warning" in await r.get_network_problems(hours=168)

    tenant = start()
    tenant.too_slow = lambda number, end: True
    await fails(r.list_events(hours=168), "ReadTimeout")

    tenant, query, wait = start(), r.r1.query, r.EVENTS_WAIT

    async def stuck(path, fields, filters=None):
        if path == "/events/query" and datetime.fromisoformat(filters["toTime"]) < (
            NOW - timedelta(hours=100)
        ):
            await asyncio.sleep(60)
        return await query(path, fields, filters)

    r.r1.query, r.EVENTS_WAIT = stuck, 0.5
    try:
        out = await r.list_events(hours=168)
        assert out["total"] == len(EVENTS) and out["warning"].count(" to ") == 1
    finally:
        r.r1.query, r.EVENTS_WAIT = query, wait


async def test_many_names():
    """A long search must not look up the same few names for thousands of events."""
    before = EVENTS[:]

    def many(ap_of):
        return [(event(f"m{i}", i / 10, "Jam", "Jamming at @@apName", None, "Warning", "AP",
                       serialNumber=f"S{i % 2}"), ap_of(i)) for i in range(1, 3001)]
    try:
        tenant = start()
        EVENTS[:] = many(lambda i: f"AP-{i % 2}")
        out = await r.list_events(search="ap-1", group_by=["ap"])
        assert out["groups"] == [{"ap": "AP-1", "count": 1500}] and "warning" not in out
        assert tenant.names_asked == 10  # five for each AP

        tenant = start()  # an AP that was renamed has its names looked up one by one
        EVENTS[:] = many(lambda i: "AP-0" if i % 2 == 0 else "New" if i < 100 else "Old")
        out = await r.list_events(group_by=["ap"])
        assert {g["ap"]: g["count"] for g in out["groups"]} == {
            "AP-0": 1500, "Old": 1450, "New": 50}
        assert 1500 < tenant.names_asked < 1520

        tenant = start()  # names that come too late don't lose the events
        tenant.names_slow = True
        out = await r.list_events(search="jamming", limit=1)
        assert out["matched"] == 3000 and "names of 3000 of 3000 events" in out["warning"]
        assert "warning" in await r.get_network_problems()

        query = r.r1.read
        tenant.names_slow = False

        async def stuck(method, path, *args):
            if "metas" in path:
                await asyncio.sleep(60)
            return await query(method, path, *args)

        with mock.patch.object(r.r1, "read", stuck), mock.patch.object(r, "NAMES_WAIT", 0.2):
            out = await r.list_events(search="jamming", limit=1)
            assert out["matched"] == 3000 and "Use a shorter period" in out["warning"]
            assert "warning" in await r.list_alarms()
        tenant.deny = "metas"
        await fails(r.list_events(search="jamming"), "HTTP 403")  # an error that won't pass
    finally:
        EVENTS[:] = before
    assert r.EVENTS_WAIT + r.NAMES_WAIT <= 240  # Hermes gives up after 300 seconds


async def test_only_reads():
    """The added tools are marked read-only, and nothing they can send changes anything."""
    tools = {t.name: t for t in await r.mcp.list_tools()}
    added = ["list_client_aliases", "get_client_details", "check_client_quality",
             "get_client_roaming", "list_wifi_calling_profiles", "get_wifi_calling_profile",
             "list_wifi_calling_carriers", "get_wifi_network_deployment", "get_radio_settings",
             "get_steering_settings", "get_network_problems"]
    assert all(tools[name].annotations.read_only_hint for name in added)
    assert all(m == "GET" or (m == "POST" and "query" in p.pattern) for m, p in r.READS)
    start()
    for path in ("/venues/v1/aps/S1/passwords", "/clients/aliases/AA:BB:CC:00:00:01"):
        await fails(r.r1.read("GET", path), "not on this server's list")
    await fails(r.get_wifi_calling_profile("w1/../../x"), "not on this server's list")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            asyncio.run(test())
            print("ok", name)
