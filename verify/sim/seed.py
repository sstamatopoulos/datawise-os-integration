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
    if any(s.get("description") == SUBSCRIPTION for s in existing):
        print("orion_v2: already seeded")
        return
    request("POST", "http://orion-v3:1026/v2/subscriptions", {
        "description": SUBSCRIPTION,
        "subject": {"entities": [{"idPattern": ".*", "type": "Room"}], "condition": {"attrs": []}},
        # STH-Comet understands only the legacy (NGSI v1) format, and Orion
        # 3.x is the last release that sends it.
        "notification": {"http": {"url": "http://sth-comet:8666/notify"}, "attrsFormat": "legacy"},
    }, json_v2)
    request("POST", "http://orion-v3:1026/v2/entities?options=upsert", {
        "id": "Room:120", "type": "Room", "temperature": {"type": "Number", "value": 21.0},
    }, json_v2)
    # Three more values, a second apart, each becoming an STH raw sample
    # stamped with its receive time.
    for value in (21.5, 22.0, 22.5):
        time.sleep(1.2)
        request("PATCH", "http://orion-v3:1026/v2/entities/Room:120/attrs",
                {"temperature": {"type": "Number", "value": value}}, json_v2)
    print("orion_v2: Room:120 current on Orion 4; 21.0 -> 22.5 through Orion 3 into STH-Comet")


SEEDERS = {"influx1": seed_influx1, "influx2": seed_influx2, "orion_v2": seed_orion_v2}

if __name__ == "__main__":
    names = sys.argv[1:] or list(SEEDERS)
    for name in names:
        SEEDERS[name]()
    print("seeded:", ", ".join(names))
