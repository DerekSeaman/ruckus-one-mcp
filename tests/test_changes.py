"""Checks the original lookups and every tool that makes changes, on a simulated RUCKUS One.

Needs no credentials or network. Run with: uv run python tests/test_changes.py
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ruckus_one as r

LOGIN = {"R1_TENANT_ID": "t1", "R1_CLIENT_ID": "c", "R1_CLIENT_SECRET": "s"}
os.environ |= LOGIN
SWITCH, IDLE = "aa:bb:cc:00:10:00", "aa:bb:cc:00:20:00"
OLD, NEW, NEXT_LINE = "10010g_cd11_rc214", "10010h_cd5_rc10", "10020a_rc5"
PORTS = f"/venues/v1/switches/{SWITCH}/portSettings"
BACKUPS = f"/venues/v1/switches/{SWITCH}/configBackups"
UPGRADES = "/venues/v1/switchFirmwares/schedules"
real_sleep = asyncio.sleep


class Tenant:
    """Answers like RUCKUS One, applies changes, and records everything that isn't a lookup."""

    def __init__(self):
        self.sent, self.logins = [], 0
        self.login = (200, {"access_token": "x", "expires_in": 3600})
        self.answers = {}  # path: list of (status, body) to give first
        self.apply, self.activity = True, {"status": "SUCCESS"}
        self.down = None  # an exception to raise for changes
        self.network = {
            "id": "n1", "name": "Home", "type": "psk", "isEnforced": False, "description": None,
            "wlan": {"ssid": "Home", "wlanSecurity": "WPA23Mixed", "enabled": True, "vlanId": 1,
                     "passphrase": "old-secret", "saePassphrase": "old-secret",
                     "advancedCustomization": {"hideSsid": False, "clientIsolation": False}},
        }
        self.port = {
            "id": "p8", "ports": ["1/1/8"], "name": "AP", "portEnable": True, "poeEnable": True,
            "poeCapability": True, "untaggedVlan": "10", "taggedVlans": ["30", "20"],
            "portSpeed": "AUTO", "status": "not a setting", "voiceVlan": None,
        }
        self.aps = [
            {"serialNumber": "S1", "name": "Office", "venueId": "v1", "clientCount": 4,
             "status": "2_00_Operational", "lastSeenTime": "1700000000000"},
            {"serialNumber": "S2", "name": "Shed", "venueId": "v1",
             "status": "3_04_DisconnectedFromCloud"},
        ]
        self.switches = [
            {"id": SWITCH, "switchMac": SWITCH, "serialNumber": "SW1", "name": "Rack",
             "deviceStatus": "ONLINE", "venueId": "v1", "venueName": "House",
             "firmwareVersion": OLD},
            {"id": IDLE, "switchMac": IDLE, "serialNumber": "SW2", "name": "Spare",
             "deviceStatus": "OFFLINE", "venueId": "v1", "venueName": "House"},
        ]
        self.live_ports = [
            {"switchMac": SWITCH, "portIdentifier": "1/1/8", "name": "AP", "status": "Up",
             "neighborName": "Office", "poeUsed": "12.5", "lagName": "uplink", "cloudPort": True},
            {"switchMac": SWITCH, "portIdentifier": "1/1/9", "status": "Up", "poeUsed": "n/a"},
            {"switchSerial": "SW2", "switchMac": IDLE, "portIdentifier": "1/1/1",
             "status": "Down"},
        ]
        self.firmware = {
            "switchId": SWITCH, "switchName": "Rack", "model": "ICX7150-C12P", "venueId": "v1",
            "venueName": "House", "switchStatus": "ONLINE", "currentFirmware": OLD,
        }
        self.venue_firmware = {"venueId": "v1"}
        self.zone = "America/Denver"
        self.backups = [{"id": "b1", "name": "First", "createdDate": "2026-01-01",
                         "status": "SUCCESS", "config": "enable super-user-password HASH"}]
        self.diagnosis = {"response": {"response": "3 packets received"}}

    def __call__(self, request):
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content[:1] == b"{" else {}
        if path.startswith("/oauth2/"):
            self.logins += 1
            status, answer = self.login
            return (httpx2.Response(status, json=answer) if answer is not None
                    else httpx2.Response(status, text="<html>"))
        if method in ("PUT", "PATCH", "DELETE") or (method == "POST" and path in (
                BACKUPS, UPGRADES)):
            self.sent.append((method, path, body, request.headers["accept"]))
            if self.down:
                raise self.down
            return httpx2.Response(202, json=self.change(method, path, body))
        if self.answers.get(path):
            status, answer = self.answers[path].pop(0)
            return httpx2.Response(status, json=answer)
        answer = self.lookup(path)
        if answer is None:
            return httpx2.Response(404, json={"errors": [{"code": "R1-404", "message": "gone"}]})
        return httpx2.Response(200, json=answer)

    def change(self, method, path, body):
        if path.endswith("/diagnosisCommands"):
            return self.diagnosis
        if self.apply:
            if path == "/wifiNetworks/n1":
                self.network = {**body, "isEnforced": False}
            elif path == PORTS:
                self.port = body
            elif path == BACKUPS:
                self.backups.append({"id": "b2", "name": body["name"], "status": "SUCCESS",
                                     "createdDate": "2026-02-02"})
            elif path == UPGRADES and method == "PUT":
                self.firmware["switchNextSchedule"] = {
                    "timeSlot": {"startDateTime": "start", "endDateTime": "end"},
                    "supportModelGroupVersions": [
                        {"modelGroup": "ICX82", "version": "other"}, *body["versions"]],
                }
            elif path == UPGRADES and method == "DELETE":
                self.firmware.pop("switchNextSchedule", None)
        return {"requestId": "q1"}

    def lookup(self, path):
        def rows(data):
            return {"data": json.loads(json.dumps(data)), "totalCount": len(data)}

        return {
            "/venues/query": rows([{"id": "v1", "name": "House", "timezone": self.zone}]),
            "/venues/aps/query": rows(self.aps),
            "/venues/switches/query": rows(self.switches),
            "/venues/switches/switchPorts/query": rows(self.live_ports),
            "/venues/switches/clients/query": rows([
                {"clientName": "nas", "clientMac": "AA:BB:CC:00:00:09", "switchName": "Rack"}]),
            "/clients/aliases/query": {"content": [], "last": True},
            "/wifiNetworks/query": rows([{
                "id": "n1", "name": "Home", "clientCount": 9,
                "venueApGroups": [{"venueId": "v1"}]}]),
            "/wifiNetworks/n1": self.network,
            PORTS: [self.port],
            BACKUPS: self.backups,
            "/activities/q1": self.activity,
            "/switchFirmwares/versions/default": [
                {"modelGroup": "ICX71", "versions": [{"id": NEW}],
                 "specialModel": {"model": "ICX7150_C08P", "version": "10010f_rc1"}}],
            "/switchFirmwares/versions/release": [
                {"modelGroup": "ICX71", "versions": [{"id": NEW}, {"id": NEXT_LINE},
                                                     {"id": "09010a"}]}],
            "/switchFirmwares/schedules/switches/query": [dict(self.firmware)],
            "/switchFirmwares/schedules/query": [self.venue_firmware],
        }.get(path)


def start():
    tenant = Tenant()
    r.r1.__init__()
    r.r1.domain = "ruckus.cloud"
    r.r1.http = httpx2.AsyncClient(transport=httpx2.MockTransport(tenant))
    return tenant


def no_waiting():
    """Skip the pauses between requests."""
    return mock.patch.object(asyncio, "sleep", lambda _: real_sleep(0))


async def fails(call, text):
    try:
        await call
    except r.ToolError as e:
        assert text in str(e), e
    else:
        raise AssertionError(f"expected an error with {text!r}")


async def test_sign_in():
    tenant = start()
    await asyncio.gather(r.list_venues(), r.list_aps(), r.list_switches())
    assert tenant.logins == 1  # shared by requests made at the same time
    r.r1.expires = 0
    await r.list_venues()
    assert tenant.logins == 2
    tenant.answers["/venues/query"] = [(401, {})]
    assert (await r.list_venues())["total"] == 1 and tenant.logins == 3

    tenant = start()
    tenant.login = (401, {"error": "invalid_client"})
    await fails(r.list_venues(), "rejected the sign-in (HTTP 401)")
    await fails(r.list_venues(), "rejected the sign-in earlier")
    assert tenant.logins == 1  # never keeps trying a rejected key

    tenant = start()
    tenant.login = (503, None)
    await fails(r.list_venues(), "could not sign in just now")
    tenant.login = (200, None)
    await fails(r.list_venues(), "rejected the sign-in (HTTP 200)")

    start()
    with mock.patch.dict(os.environ, R1_CLIENT_SECRET=" "):
        await fails(r.list_venues(), "must all be set")
    with mock.patch.dict(os.environ, R1_TENANT_ID="t1/../x"):
        await fails(r.list_venues(), "must be only the ID")
    r.r1.__init__()
    with mock.patch.dict(os.environ, R1_REGION="mars"):
        await fails(r.list_venues(), "na, eu or asia")
    with mock.patch.dict(os.environ, R1_REGION=" EU "), mock.patch.object(
        httpx2.AsyncClient, "request", side_effect=httpx2.ConnectError("no")
    ) as request:
        await fails(r.list_venues(), "No answer from RUCKUS One (ConnectError)")
    assert request.call_args.args[1] == "https://eu.ruckus.cloud/oauth2/token/t1"
    await r.r1.http.aclose()


async def test_answers():
    tenant = start()
    with no_waiting():
        tenant.answers["/venues/query"] = [(429, {})] * 3
        assert (await r.list_venues())["total"] == 1  # asks again when it is told to slow down
        tenant.answers["/venues/query"] = [(429, {})] * 4
        await fails(r.list_venues(), "HTTP 429")
        tenant.answers["/venues/query"] = [(500, {"error": "broken"})]
        await fails(r.list_venues(), "HTTP 500: broken")
    tenant.answers["/venues/query"] = [(403, {"message": "Forbidden"})]
    await fails(r.list_venues(), "Forbidden. The application token's scope")
    tenant.answers["/venues/query"] = [(200, [])]
    await fails(r.list_venues(), "not in the expected format")
    tenant.answers["/events/query"] = [(200, {"data": []})]
    await fails(r.list_events(hours=1), "did not run this search")
    tenant.answers["/switchFirmwares/schedules/switches/query"] = [(200, {})]
    await fails(r.list_switch_firmware(), "not in the expected format")
    await fails(r.list_events(hours=0), "more than 0")

    full = {"data": [{"id": "v", "name": "x"}] * r.PAGE_SIZE}
    tenant.answers["/venues/query"] = [(200, full), (200, {"data": [{"id": "last"}]})]
    assert (await r.list_venues())["total"] == r.PAGE_SIZE + 1
    tenant.answers["/venues/query"] = [(200, full)] * r.MAX_PAGES
    assert "counts are partial" in (await r.list_venues(limit=1))["warning"]


async def test_lookups():
    tenant = start()
    venue = (await r.list_venues(search="hou"))["items"][0]
    assert venue["timeZone"] == "America/Denver"
    out = await r.list_aps(status="offline")
    assert [a["name"] for a in out["items"]] == ["Shed"] and out["total"] == 2
    assert out["items"][0]["venueName"] == "House" and len(out["status_counts"]) == 2
    assert (await r.get_ap("s1"))["lastSeenTime"].startswith("2023-11-1")
    await fails(r.get_ap("S9"), "No AP has serial number")
    assert [s["name"] for s in (await r.list_switches(status="online"))["items"]] == ["Rack"]
    assert (await r.get_switch(SWITCH.upper()))["name"] == "Rack"
    await fails(r.get_switch("x"), "No switch has id")
    assert (await r.list_switch_ports())["total"] == 3
    assert (await r.list_switch_ports(SWITCH, search="office"))["matched"] == 1
    assert [p["portIdentifier"] for p in (await r.list_switch_ports(IDLE))["items"]] == ["1/1/1"]
    assert (await r.get_switch_port(SWITCH, " 1/1/8 "))["untaggedVlan"] == "10"
    await fails(r.get_switch_port(SWITCH, "1/1/99"), "Found 0 ports")
    assert (await r.list_clients("switch"))["items"] == [
        {"name": "nas", "macAddress": "AA:BB:CC:00:00:09", "switchName": "Rack"}]
    assert (await r.list_clients("switch", detail="full"))["items"][0]["clientName"] == "nas"
    assert (await r.list_wifi_networks())["items"][0]["venues"] == ["House"]

    network = await r.get_wifi_network("n1")
    assert network["wlan"]["passphrase"] == network["wlan"]["saePassphrase"] == "(hidden)"
    backups = await r.list_switch_backups(SWITCH)
    assert backups["backups"][0]["name"] == "First" and "HASH" not in str(backups)

    row = (await r.list_switch_firmware())["items"][0]
    assert row["recommendedFirmware"] == NEW and row["updateAvailable"] is True
    assert row["otherVersions"] == [NEXT_LINE, "09010a"]
    tenant.firmware["model"] = "ICX7150-C08P"
    assert (await r.list_switch_firmware())["items"][0]["recommendedFirmware"] == "10010f_rc1"
    assert not tenant.sent


def test_versions():
    order = ["09010a", OLD, "10010h_cd5", "10010h06_rc1", NEXT_LINE]
    assert sorted(set(order), key=r.version_key) == order
    assert r.version_key("SPR10010h05_rc202.bin") == r.version_key("10010h_cd5_rc10")
    assert r.newer("unknown", OLD) is None and r.newer(NEW, OLD) is True
    assert r.model_group("icx8200-24") == "ICX82" and r.model_group("ICX7550") == "ICX7X"


async def test_ap_tests():
    tenant = start()
    assert (await r.ping_from_ap("S1", " 192.0.2.1 "))["output"] == "3 packets received"
    path = "/venues/v1/aps/S1/diagnosisCommands"
    assert tenant.sent[-1][:3] == ("PATCH", path, {"type": "PING", "targetHost": "192.0.2.1"})
    tenant.diagnosis = {"requestId": "q1"}
    with no_waiting():
        out = await r.traceroute_from_ap("S1", "Example.com")
    assert tenant.sent[-1][2] == {"type": "TRACE_ROUTE", "targetHost": "example.com"}
    assert out["request_status"] == "SUCCESS" and "no output" in out["result"]
    count = len(tenant.sent)
    for bad in ("example.com; reboot", "$(reboot)", "-c1", "localhost", "fe80::1%eth0;x", ""):
        await fails(r.ping_from_ap("S1", bad), "must be an IP address")
    await fails(r.ping_from_ap("S2", "192.0.2.1"), "can't run this test")
    assert len(tenant.sent) == count


async def test_request_limits():
    """The last line of defense: what may leave this server whatever a tool asks for."""
    tenant = start()
    ap = "/venues/v1/aps/S1"
    for method, path, body, why in (
        ("PATCH", f"{ap}/systemCommands", {"type": "FACTORY_RESET"}, "only AP command"),
        ("PATCH", f"{ap}/systemCommands", {**r.REBOOT, "x": 1}, "only AP command"),
        ("POST", UPGRADES, {"versions": []}, "exactly one switch"),
        ("PUT", UPGRADES, {"switchIds": ["a", "b"]}, "exactly one switch"),
        ("DELETE", UPGRADES, {"switchIds": []}, "exactly one switch"),
        ("DELETE", "/wifiNetworks/n1", None, "not on this server's list"),
        ("POST", "/wifiNetworks", {}, "not on this server's list"),
        ("PUT", "/wifiNetworks/n1/../n2", {}, "not on this server's list"),
        ("DELETE", BACKUPS, None, "not on this server's list"),
    ):
        await fails(r.r1.write(method, path, body), why)
    await fails(r.r1.request(r.TESTS, "PATCH", f"{ap}/diagnosisCommands", {"type": "BLINK_LED"}),
                "only AP tests")
    assert not tenant.sent


async def test_annotations():
    """Clients ask the user before running a tool unless it is marked read-only."""
    tools = {t.name: t.annotations for t in await r.mcp.list_tools()}
    changing = {"reboot_ap", "update_wifi_network", "set_switch_port", "back_up_switch",
                "upgrade_switch_firmware", "cancel_switch_upgrade"}
    assert {name for name, a in tools.items() if not a.read_only_hint} == changing
    assert all(tools[name].destructive_hint for name in changing)
    readme = (Path(r.__file__).parent / "README.md")
    if readme.exists():  # the container image has no README
        table = [line for line in readme.read_text().splitlines() if line.startswith("| `")]
        listed = {n: "**Change:**" in line for line in table
                  for n in re.findall(r"`(\w+)`", line.split("|")[1]) if not n.startswith("R1_")}
        assert listed == {name: name in changing for name in tools}


async def test_reboot():
    tenant = start()
    out = await r.reboot_ap("S1")
    assert "PREVIEW ONLY" in out["result"] and out["target"]["clientCount"] == 4
    await fails(r.reboot_ap("S2", confirm=True), "can't be rebooted")
    assert not tenant.sent
    assert "accepted the reboot" in (await r.reboot_ap("S1", confirm=True))["result"]
    assert [s[:3] for s in tenant.sent] == [
        ("PATCH", "/venues/v1/aps/S1/systemCommands", {"type": "REBOOT"})]
    tenant.down = httpx2.ReadTimeout("slow")
    await fails(r.reboot_ap("S1", confirm=True), "may or may not have been made")
    assert len(tenant.sent) == 2  # a change is never sent again by itself


async def test_wifi_change():
    tenant = start()
    new = {"name": "Home 2", "ssid": "Casa", "description": "x", "enabled": False, "vlan": 30,
           "passphrase": "new-secret", "hide_ssid": True, "client_isolation": True,
           "max_clients_per_radio": 50}
    out = await r.update_wifi_network("n1", **new)
    assert "PREVIEW ONLY" in out["result"] and not tenant.sent
    assert out["target"]["venues"] == ["House"] and len(out["warnings"]) == 5
    assert out["changes"]["wlan.vlanId"] == {"from": 1, "to": 30}
    assert out["changes"]["wlan.passphrase"] == {"to": "(new passphrase)"}
    with no_waiting():
        out = await r.update_wifi_network("n1", **new, confirm=True)
    assert "now shows the new settings" in out["result"] and "secret" not in str(out)
    (method, path, body, media), = tenant.sent
    assert (method, path, media) == ("PUT", "/wifiNetworks/n1", r.V1)
    assert body["wlan"]["passphrase"] == body["wlan"]["saePassphrase"] == "new-secret"
    assert body["id"] == "n1" and body["type"] == "psk" and "isEnforced" not in body

    # A small change must send back everything else as it was
    tenant = start()
    with no_waiting():
        await r.update_wifi_network("n1", vlan=40, confirm=True)
    assert tenant.sent[0][2]["wlan"] == {
        "ssid": "Home", "wlanSecurity": "WPA23Mixed", "enabled": True, "vlanId": 40,
        "passphrase": "old-secret", "saePassphrase": "old-secret",
        "advancedCustomization": {"hideSsid": False, "clientIsolation": False}}
    assert "Nothing to change" in (await r.update_wifi_network("n1", vlan=40, confirm=True))[
        "result"]
    assert len(tenant.sent) == 1


async def test_wifi_refusals():
    tenant = start()
    for bad, why in (
        ({}, "at least one setting"), ({"name": "x"}, "2 to 32"), ({"ssid": " Home"}, "2 to 32"),
        ({"description": "x" * 257}, "256"), ({"vlan": 0}, "1 to 4094"),
        ({"vlan": 4095}, "1 to 4094"), ({"passphrase": "short"}, "8 to 63"),
        ({"passphrase": "abc$(reboot)"}, "8 to 63"), ({"max_clients_per_radio": 513}, "1 to 512"),
    ):
        await fails(r.update_wifi_network("n1", **bad, confirm=True), why)
    # Sending back a missing or masked password would erase the real one
    for stored in (None, "", "********"):
        tenant.network["wlan"]["saePassphrase"] = stored
        await fails(r.update_wifi_network("n1", vlan=5, confirm=True), "could erase it")
    tenant.network |= {"type": "open", "wlan": {"ssid": "Guest", "wlanSecurity": "Open"}}
    await fails(r.update_wifi_network("n1", passphrase="new-secret", confirm=True),
                "does not use a shared")
    tenant.network["isEnforced"] = True
    await fails(r.update_wifi_network("n1", vlan=5, confirm=True), "enforced by a template")
    tenant.network = {"id": "n1"}
    await fails(r.update_wifi_network("n1", vlan=5, confirm=True), "did not include")
    assert not tenant.sent


async def test_change_outcomes():
    tenant = start()
    tenant.apply = False
    with no_waiting():
        out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert "does not show all of it" in out["result"]
        assert out["not_applied"] == ["wlan.vlanId"]
        tenant.activity = {"status": "FAIL", "steps": [{"error": "bad VLAN"}, {}]}
        out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert "reported a problem" in out["result"] and out["error"] == "bad VLAN"

        tenant.activity = {"status": "INPROGRESS"}
        with mock.patch.object(r, "ACTIVITY_WAIT", 0.05):
            out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert out["request_status"] == "INPROGRESS"
        tenant.activity = None  # answers 404
        with mock.patch.object(r, "ACTIVITY_APPEARS", 0):
            out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert out["request_status"] == "UNKNOWN" and "error" not in out

        tenant.activity = {"status": "SUCCESS"}
        reads = [(200, tenant.network), (403, {})]
        tenant.answers["/wifiNetworks/n1"] = reads
        out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert "reading it back failed" in out["result"]
        changed = json.loads(json.dumps(tenant.network))
        changed["wlan"] |= {"vlanId": 5, "enabled": False}
        tenant.answers["/wifiNetworks/n1"] = [(200, tenant.network), (200, changed)]
        out = await r.update_wifi_network("n1", vlan=5, confirm=True)
        assert list(out["other_settings_that_changed"]) == ["wlan.enabled"]


async def test_port_change():
    tenant = start()
    out = await r.set_switch_port(SWITCH, "1/1/8", untagged_vlan=40, tagged_vlans=[20, 30, 20],
                                  poe_enabled=False, speed="ONE_G_FULL", enabled=False, name="")
    assert "PREVIEW ONLY" in out["result"] and not tenant.sent
    assert set(out["changes"]) == {"name", "portEnable", "poeEnable", "untaggedVlan", "portSpeed"}
    text = " ".join(out["warnings"])
    assert all(w in text for w in ("link to RUCKUS One", "LAG uplink", "port is in use"))
    with no_waiting():
        out = await r.set_switch_port(SWITCH, "1/1/8", untagged_vlan=40, confirm=True)
    assert "now shows the new settings" in out["result"]
    (method, path, body, _), = tenant.sent
    assert (method, path) == ("PUT", PORTS) and "status" not in body and "voiceVlan" not in body
    assert body["untaggedVlan"] == "40" and body["taggedVlans"] == ["30", "20"]
    assert body["id"] == "p8" and body["ports"] == ["1/1/8"] and body["poeEnable"] is True

    tenant = start()
    for bad, why in (
        ({}, "at least one setting"), ({"untagged_vlan": 4095}, "1 to 4094"),
        ({"tagged_vlans": [0]}, "1 to 4094"), ({"untagged_vlan": 20}, "both tagged and untagged"),
    ):
        await fails(r.set_switch_port(SWITCH, "1/1/8", **bad, confirm=True), why)
    tenant.port["poeCapability"] = False
    await fails(r.set_switch_port(SWITCH, "1/1/8", poe_enabled=True), "does not support PoE")
    tenant.switches[0]["deviceStatus"] = "OFFLINE"
    out = await r.set_switch_port(SWITCH, "1/1/8", untagged_vlan=0)
    assert "OFFLINE" in out["warnings"][-1] and out["changes"]["untaggedVlan"]["to"] is None
    tenant.port["ports"] = ["1/1/8", "1/1/9"]
    await fails(r.set_switch_port(SWITCH, "1/1/8", name="x"), "several ports at once")
    assert not tenant.sent


async def test_backup():
    tenant = start()
    out = await r.back_up_switch(SWITCH)
    assert "PREVIEW ONLY" in out["result"] and re.fullmatch(r"Backup-\d{8}-\d{6}",
                                                            out["backup_name"])
    await fails(r.back_up_switch(SWITCH, "First", confirm=True), "already has a backup")
    await fails(r.back_up_switch(SWITCH, "a/b", confirm=True), "2 to 64 letters")
    await fails(r.back_up_switch(IDLE, confirm=True), "can't be backed up")
    assert not tenant.sent
    with no_waiting():
        out = await r.back_up_switch(SWITCH, "Second", confirm=True)
        assert out["result"] == "Backed up." and out["backup"]["id"] == "b2"
        assert tenant.sent[0][:3] == ("POST", BACKUPS, {"name": "Second"})
        tenant.apply, tenant.activity = False, {"status": "FAIL", "error": "busy"}
        out = await r.back_up_switch(SWITCH, "Third", confirm=True)
    assert "not confirmed yet" in out["result"] and out["error"] == "busy"


async def test_upgrade_now():
    tenant = start()
    out = await r.upgrade_switch_firmware(SWITCH)
    assert "PREVIEW ONLY" in out["result"] and not tenant.sent
    assert (out["from"], out["to"], out["when"]) == (OLD, NEW, "now") and out["recommended"]
    assert len(out["ports_in_use"]) == 2 and "Office (port 1/1/8)" in " ".join(out["warnings"])
    assert "a device" not in " ".join(out["warnings"])  # port 1/1/9 gives no readable power use
    out = await r.upgrade_switch_firmware(SWITCH, version=NEXT_LINE)
    assert "another release line" in str(out["warnings"]) and not out["recommended"]
    with no_waiting():
        out = await r.upgrade_switch_firmware(SWITCH, confirm=True)
        assert "accepted the upgrade" in out["result"]
        assert tenant.sent == [("POST", UPGRADES, {
            "switchIds": [SWITCH], "versions": [{"modelGroup": "ICX71", "version": NEW}],
        }, r.V1_1)]
        tenant.activity = {"status": "FAIL", "error": "no space"}
        out = await r.upgrade_switch_firmware(SWITCH, confirm=True)
    assert "reported a problem" in out["result"] and out["error"] == "no space"


async def test_upgrade_refusals():
    tenant = start()
    await fails(r.upgrade_switch_firmware("x"), "No switch has id")
    await fails(r.upgrade_switch_firmware(SWITCH, date="2030-01-01"), "both date and time_slot")
    await fails(r.upgrade_switch_firmware(SWITCH, "10099z", confirm=True), "does not offer")
    await fails(r.upgrade_switch_firmware(SWITCH, "09010a", confirm=True), "only upgrades")
    tenant.venue_firmware["manualOverride"] = True
    await fails(r.upgrade_switch_firmware(SWITCH, confirm=True), "turned off for this venue")
    for state, why in (
        ({"switchStatus": "OFFLINE"}, "must be ONLINE"),
        ({"currentFirmware": "custom"}, "Can't tell whether"),
    ):
        tenant = start()
        tenant.firmware |= state
        await fails(r.upgrade_switch_firmware(SWITCH, confirm=True), why)
    tenant = start()
    tenant.firmware |= {"connectedViaIpv6": True, "currentFirmware": "09010a"}
    tenant.answers["/switchFirmwares/versions/default"] = [
        (200, [{"modelGroup": "ICX71", "versions": [{"id": OLD}]}])]
    await fails(r.upgrade_switch_firmware(SWITCH, confirm=True), "over IPv6")
    tenant.firmware["currentFirmware"] = NEW
    assert "Nothing to upgrade" in (await r.upgrade_switch_firmware(SWITCH, confirm=True))[
        "result"]
    assert not tenant.sent


async def test_upgrade_later():
    tenant = start()
    day = f"{datetime.now().astimezone() + timedelta(days=7):%Y-%m-%d}"
    when = {"date": day, "time_slot": "02:00-04:00"}
    await fails(r.upgrade_switch_firmware(SWITCH, date="31/1/2030", time_slot="02:00-04:00"),
                "must look like")
    await fails(r.upgrade_switch_firmware(SWITCH, date="2020-01-01", time_slot="02:00-04:00"),
                "already started")
    out = await r.upgrade_switch_firmware(SWITCH, **when)
    assert out["when"] == f"{day} 02:00-04:00 (America/Denver)" and not tenant.sent
    with no_waiting():
        out = await r.upgrade_switch_firmware(SWITCH, **when, confirm=True)
    assert out["result"] == "Scheduled." and out["planned"] == {
        "start": "start", "end": "end", "version": NEW, "set_for": "this switch"}
    assert tenant.sent == [("PUT", UPGRADES, {
        "switchIds": [SWITCH], "versions": [{"modelGroup": "ICX71", "version": NEW}],
        "date": day, "time": "02:00-04:00", "preDownload": False}, r.V1_1)]
    assert "already planned" in str((await r.upgrade_switch_firmware(SWITCH))["warnings"])

    out = await r.cancel_switch_upgrade(SWITCH)
    assert "PREVIEW ONLY" in out["result"] and len(tenant.sent) == 1
    with no_waiting():
        assert (await r.cancel_switch_upgrade(SWITCH, confirm=True))["result"] == "Cancelled."
    assert tenant.sent[1][:3] == ("DELETE", UPGRADES, {"switchIds": [SWITCH]})
    assert "Nothing to cancel" in (await r.cancel_switch_upgrade(SWITCH, confirm=True))["result"]
    assert len(tenant.sent) == 2

    tenant.apply = False
    with no_waiting():
        out = await r.upgrade_switch_firmware(SWITCH, **when, confirm=True)
        assert "does not show it yet" in out["result"]
        tenant.firmware["venueNextSchedule"] = {"version": NEW}
        tenant.activity = {"status": "FAIL", "error": "too late"}
        out = await r.cancel_switch_upgrade(SWITCH, confirm=True)
    assert "still shows a planned upgrade" in out["result"] and out["error"] == "too late"
    assert out["planned"]["set_for"] == "the whole venue"
    tenant = start()
    tenant.zone = "Nowhere/Land"
    await fails(r.upgrade_switch_firmware(SWITCH, **when, confirm=True), "time zone")
    assert not tenant.sent


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            done = test()
            if asyncio.iscoroutine(done):
                asyncio.run(done)
            print("ok", name)
