# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""Load known series into the harness's stores, then exit.

    python seed.py influx1 influx2 orion_v2 ...     (the compose `seed` service)

Every series is hourly over the last 48 hours, and every value is a function
of its own timestamp, so the runner can check any window without knowing when
this ran:

    temperature(t) = 20 + 0.5 * ((t // 3600) % 10)      degrees Celsius
    energy(t)      = 0.25 * (t // 3600)                   kWh, a register that only rises

(t is Unix time in seconds.) verify/expect.yaml quotes the same two formulas.

Standard library only, so the simulator image needs nothing extra for it.
Each store is waited for, because `depends_on: service_healthy` only covers
the stores that have a health check.
"""
from __future__ import annotations

import base64
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

HOURS = 48


def temperature(t: int) -> float:
    return 20 + 0.5 * ((t // 3600) % 10)


def energy(t: int) -> float:
    return 0.25 * (t // 3600)


def hours() -> list[int]:
    top = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return [int((top - timedelta(hours=h)).timestamp()) for h in range(HOURS - 1, -1, -1)]


def request(method: str, url: str, body: bytes | str | dict | None = None,
            headers: dict[str, str] | None = None, ok=(200, 201, 204)) -> bytes:
    data = json.dumps(body).encode() if isinstance(body, dict) else (
        body.encode() if isinstance(body, str) else body)
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in ok:
            return exc.read()
        raise RuntimeError(f"{method} {url}: {exc.code} {exc.read()[:300]!r}") from exc


def wait_for(url: str, what: str, seconds: int = 180, headers: dict[str, str] | None = None) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            request("GET", url, headers=headers)
            return
        except Exception as exc:                                  # noqa: BLE001
            if time.monotonic() > deadline:
                raise RuntimeError(f"{what} did not answer within {seconds}s: {exc}") from exc
            time.sleep(2)


# ── InfluxDB ────────────────────────────────────────────────────────────

def influx_lines(tags: str) -> str:
    return "\n".join(f"hvac,{tags} temp_supply={temperature(t)},kwh_total={energy(t)} {t}" for t in hours())


def seed_influx1() -> None:
    auth = {"Authorization": "Basic " + base64.b64encode(b"verify:verify-password").decode()}
    wait_for("http://influxdb1:8086/ping", "InfluxDB 1.8")
    request("POST", "http://influxdb1:8086/write?db=building&precision=s", influx_lines("device=ahu1"), auth)
    # A second device in the same measurement: the tag filter must keep it out.
    request("POST", "http://influxdb1:8086/write?db=building&precision=s",
            "\n".join(f"hvac,device=ahu2 temp_supply=99,kwh_total=99 {t}" for t in hours()), auth)
    print("influx1: 48 hours of hvac for ahu1 (and a decoy ahu2)")


def seed_influx2() -> None:
    headers = {"Authorization": "Token verify-token-000000000000"}
    wait_for("http://influxdb2:8086/health", "InfluxDB 2")
    request("POST", "http://influxdb2:8086/api/v2/write?org=verify&bucket=legacy&precision=s",
            influx_lines("device=ahu1") + "\n" +
            "\n".join(f"hvac,device=ahu2 temp_supply=99,kwh_total=99 {t}" for t in hours()), headers)
    print("influx2: 48 hours of hvac for ahu1 (and a decoy ahu2)")


# ── Orion v2 and STH-Comet ──────────────────────────────────────────────

V2 = {"Fiware-Service": "verify", "Fiware-ServicePath": "/buildings"}
SUBSCRIPTION = "every change of the verify room to STH-Comet"


def seed_orion_v2() -> None:
    """Orion 4 holds the current values, Orion 3 feeds STH-Comet."""
    json_v2 = {**V2, "Content-Type": "application/json"}
    wait_for("http://orion-v2:1026/version", "Orion 4")
    request("POST", "http://orion-v2:1026/v2/entities?options=upsert", {
        "id": "Room:120", "type": "Room",
        "temperature": {"type": "Number", "value": 22.5},
        "co2": {"type": "Number", "value": 612},
    }, json_v2)

    wait_for("http://orion-v3:1026/version", "Orion 3")
    wait_for("http://sth-comet:8666/version", "STH-Comet")
    # `docker compose run runner` runs this again every time, and a second
    # subscription would make STH-Comet store every value twice.
    existing = json.loads(request("GET", "http://orion-v3:1026/v2/subscriptions", headers=V2) or b"[]")
    if not any(s.get("description") == SUBSCRIPTION for s in existing):
        request("POST", "http://orion-v3:1026/v2/subscriptions", {
            "description": SUBSCRIPTION,
            "subject": {"entities": [{"idPattern": ".*", "type": "Room"}], "condition": {"attrs": []}},
            # STH-Comet understands only the legacy (NGSI v1) format, and Orion
            # 3.x is the last release that sends it.
            "notification": {"http": {"url": "http://sth-comet:8666/notify"}, "attrsFormat": "legacy"},
        }, json_v2)
    # Four values, a second apart, each becoming an STH raw sample stamped with
    # its receive time. Resumed from the value Orion holds, not skipped because
    # the subscription exists: `compose up --wait` returns while this is still
    # sleeping between values, `compose run runner` then recreates the
    # container, and a seeder that took the subscription for "done" left
    # STH-Comet one value short -- on a fast runner only, never on a laptop.
    sequence = (21.0, 21.5, 22.0, 22.5)
    held = json.loads(request("GET", "http://orion-v3:1026/v2/entities/Room:120/attrs/temperature/value",
                              headers=V2, ok=(200, 404)) or b"null")
    done = sequence.index(held) + 1 if held in sequence else 0
    if done == len(sequence):
        print("orion_v2: already seeded")
        return
    for index, value in enumerate(sequence[done:], start=done):
        if index == 0:
            request("POST", "http://orion-v3:1026/v2/entities?options=upsert", {
                "id": "Room:120", "type": "Room", "temperature": {"type": "Number", "value": value},
            }, json_v2)
        else:
            time.sleep(1.2)
            request("PATCH", "http://orion-v3:1026/v2/entities/Room:120/attrs",
                    {"temperature": {"type": "Number", "value": value}}, json_v2)
    print("orion_v2: Room:120 current on Orion 4; 21.0 -> 22.5 through Orion 3 into STH-Comet")


# ── Excel workbooks ─────────────────────────────────────────────────────

def seed_excel() -> None:
    """Workbooks written by XlsxWriter, not by openpyxl, which the gate reads
    with: a reader should not only be shown to read its own library's output.
    They land in the `drop` volume the runner mounts."""
    import os
    from datetime import datetime as naive

    import xlsxwriter

    os.makedirs("/drop/excel", exist_ok=True)
    book = xlsxwriter.Workbook("/drop/excel/invoices_2025.xlsx")
    sheet = book.add_worksheet("Invoices")
    sheet.write_row(0, 0, ["Energy and water invoices, 2025/26"])        # a title above the header
    sheet.write_row(1, 0, ["Month", "Meter", "kWh", "m3"])
    sheet.write_row(2, 0, ["2025-11", "J0025571"])
    # A formula with its cached result, as Excel saves it; the gate reads
    # cached values (data_only), never formulas.
    sheet.write_formula(2, 2, "=800+12.4", None, 812.4)
    sheet.write_number(2, 3, 14.2)
    sheet.write_row(3, 0, ["2025-12", None, 905.1, 15.0])               # the meter only on its first row
    sheet.write_row(4, 0, ["2026-01", None, 870, 13.9])
    sheet.write_row(5, 0, ["2025-11", "J0099999", 1, 1])
    book.close()

    book = xlsxwriter.Workbook("/drop/excel/daily_2026-01.xlsx")
    book.add_worksheet("Info").write(0, 0, "exported by the energy manager")
    sheet = book.add_worksheet("Daily")
    dates = book.add_format({"num_format": "yyyy-mm-dd hh:mm"})
    sheet.write_row(0, 0, ["Date", "Water m3"])
    for row, (day, value) in enumerate([(10, 3.25), (11, 2.5)], start=1):
        sheet.write_datetime(row, 0, naive(2026, 1, day, 0, 0), dates)  # a real date cell, not text
        sheet.write_number(row, 1, value)
    book.close()

    # What Excel leaves behind while a workbook is open. It matches *.xlsx
    # and is not a workbook.
    with open("/drop/excel/~$invoices_2025.xlsx", "wb") as fh:
        fh.write(b"\x0bsomeone\x00" * 16)
    print("excel: two workbooks and a lock file in /drop/excel")


# ── the heavy profile ───────────────────────────────────────────────────
# Platforms mint their own ids (a device UUID, item ids, an API token). The
# runner cannot know them in advance, so they are written to /drop/env,
# which it loads before reading verify/gates.yaml.

def remember(**values: str) -> None:
    import os

    path = "/drop/env"
    known: dict[str, str] = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            key, _, value = line.rstrip("\n").partition("=")
            if key:
                known[key] = value
    known.update({k: str(v) for k, v in values.items()})
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(f"{k}={v}\n" for k, v in sorted(known.items()))


def seed_thingsboard() -> None:
    base = "http://thingsboard:9090"
    login = {"username": "tenant@thingsboard.org", "password": "tenant"}
    deadline = time.monotonic() + 900                      # a first start installs its schema
    while True:
        try:
            token = json.loads(request("POST", f"{base}/api/auth/login", login,
                                       {"Content-Type": "application/json"}))["token"]
            break
        except Exception as exc:                            # noqa: BLE001
            if time.monotonic() > deadline:
                raise RuntimeError(f"ThingsBoard did not accept a login: {exc}") from exc
            time.sleep(5)
    auth = {"X-Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        device = json.loads(request("GET", f"{base}/api/tenant/devices?deviceName=Verify%20meter", headers=auth))
        fresh = False
    except RuntimeError:
        device = json.loads(request("POST", f"{base}/api/device", {"name": "Verify meter", "type": "default"}, auth))
        fresh = True
    device_id = device["id"]["id"]
    if fresh:
        credentials = json.loads(request("GET", f"{base}/api/device/{device_id}/credentials", headers=auth))
        points = [{"ts": t * 1000, "values": {"Qel1__A": energy(t), "Tin": temperature(t)}} for t in hours()]
        request("POST", f"{base}/api/v1/{credentials['credentialsId']}/telemetry", json.dumps(points),
                {"Content-Type": "application/json"})
    remember(TB_DEVICE_ID=device_id)
    print(f"thingsboard: device {device_id}" + (" with 48 hours of telemetry" if fresh else " (already seeded)"))


def seed_zabbix() -> None:
    """Two trapper items, 48 hours of history pushed with their own clocks
    (history.push, new in 7.0), and an API token for the gate."""
    url = "http://zabbix-web:8080/api_jsonrpc.php"

    def call(method: str, params, auth: str | None = None):
        headers = {"Content-Type": "application/json-rpc"}
        if auth:
            headers["Authorization"] = f"Bearer {auth}"
        body = json.loads(request("POST", url, {"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
                                  headers))
        if "error" in body:
            raise RuntimeError(f"zabbix {method}: {body['error']}")
        return body["result"]

    deadline = time.monotonic() + 600
    while True:
        try:
            session = call("user.login", {"username": "Admin", "password": "zabbix"})
            break
        except Exception as exc:                            # noqa: BLE001
            if time.monotonic() > deadline:
                raise RuntimeError(f"Zabbix did not accept a login: {exc}") from exc
            time.sleep(5)

    hosts = call("host.get", {"filter": {"host": ["verify-crac1"]}, "output": ["hostid"]}, session)
    fresh = not hosts
    if fresh:
        groups = call("hostgroup.get", {"filter": {"name": ["Verify"]}}, session) or \
            [{"groupid": call("hostgroup.create", {"name": "Verify"}, session)["groupids"][0]}]
        hostid = call("host.create", {"host": "verify-crac1", "groups": [{"groupid": groups[0]["groupid"]}]},
                      session)["hostids"][0]
        call("item.create", [
            {"hostid": hostid, "name": "Supply temperature", "key_": "verify.temp", "type": 2, "value_type": 0},
            {"hostid": hostid, "name": "Energy register", "key_": "verify.energy", "type": 2, "value_type": 3},
        ], session)
    else:
        hostid = hosts[0]["hostid"]
    items = {i["key_"]: i["itemid"] for i in call("item.get", {"hostids": hostid, "output": ["itemid", "key_"]},
                                                  session)}
    if fresh:
        # An unsigned item takes integers only: the register here counts hours.
        values = ([{"itemid": items["verify.temp"], "clock": t, "ns": 0, "value": temperature(t)} for t in hours()] +
                  [{"itemid": items["verify.energy"], "clock": t, "ns": 0, "value": t // 3600} for t in hours()])
        # The server learns about new items at its next configuration-cache
        # reload. Until then history.push answers "success" overall and drops
        # every value with a per-item error, which is easy to miss: retry
        # until no value is refused.
        deadline = time.monotonic() + 180
        while True:
            answer = call("history.push", values, session)
            refused = [d for d in answer.get("data", []) if d.get("error")]
            if not refused:
                break
            if time.monotonic() > deadline:
                raise RuntimeError(f"zabbix refused the history: {refused[:2]}")
            time.sleep(5)
    tokens = call("token.get", {"filter": {"name": "verify-gate"}, "output": ["tokenid"]}, session)
    tokenid = tokens[0]["tokenid"] if tokens else \
        call("token.create", {"name": "verify-gate", "userid": "1"}, session)["tokenids"][0]
    secret = call("token.generate", [tokenid], session)[0]["token"]
    remember(ZABBIX_TOKEN=secret, ZABBIX_ITEM_TEMP=items["verify.temp"], ZABBIX_ITEM_ENERGY=items["verify.energy"])
    print(f"zabbix: items {items}" + (" with 48 hours of history" if fresh else " (already seeded)"))


def seed_ngsi_ld() -> None:
    """One entity, then 48 hourly updates with observedAt: Orion-LD writes
    each to TimescaleDB (TRoE) and Mintaka serves them back."""
    base = "http://orion-ld:1026/ngsi-ld/v1"
    wait_for(f"{base}/entities?type=AirQualityObserved", "Orion-LD", seconds=300)
    wait_for("http://mintaka:8080/health", "Mintaka", seconds=300)
    entity = "urn:ngsi-ld:AirQualityObserved:Station-7"
    try:
        request("GET", f"{base}/entities/{entity}")
        print("ngsi_ld: already seeded")
        return
    except RuntimeError:
        pass
    ts = hours()
    stamp = lambda t: datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    request("POST", f"{base}/entities", {
        "id": entity, "type": "AirQualityObserved",
        "name": {"type": "Property", "value": "Station 7"},
        "temperature": {"type": "Property", "value": temperature(ts[0]), "observedAt": stamp(ts[0])},
    }, {"Content-Type": "application/json"})
    for t in ts[1:]:
        request("POST", f"{base}/entities/{entity}/attrs", {
            "temperature": {"type": "Property", "value": temperature(t), "observedAt": stamp(t)},
        }, {"Content-Type": "application/json"})
    print("ngsi_ld: Station-7 with 48 hourly temperatures through TRoE")


def seed_quantumleap() -> None:
    """48 notifications straight into QuantumLeap, each with its TimeInstant,
    which QuantumLeap uses as the time index."""
    base = "http://quantumleap:8668"
    wait_for(f"{base}/version", "QuantumLeap", seconds=300)
    headers = {**V2, "Content-Type": "application/json"}
    try:
        request("GET", f"{base}/v2/entities/Sensor:001?limit=1", headers=V2)
        print("quantumleap: already seeded")
        return
    except RuntimeError:
        pass
    stamp = lambda t: datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
    for t in hours():
        request("POST", f"{base}/v2/notify", {"data": [{
            "id": "Sensor:001", "type": "AirQualityObserved",
            "TimeInstant": {"type": "DateTime", "value": stamp(t)},
            "temperature": {"type": "Number", "value": temperature(t)},
        }]}, headers)
    print("quantumleap: Sensor:001 with 48 hourly temperatures")


SEEDERS = {"influx1": seed_influx1, "influx2": seed_influx2, "orion_v2": seed_orion_v2, "excel": seed_excel,
           "thingsboard": seed_thingsboard, "zabbix": seed_zabbix, "ngsi_ld": seed_ngsi_ld,
           "quantumleap": seed_quantumleap}

if __name__ == "__main__":
    names = sys.argv[1:] or list(SEEDERS)
    for name in names:
        SEEDERS[name]()
    print("seeded:", ", ".join(names))
