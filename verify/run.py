# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""
verify/run.py — every harness gate against its real upstream, checked value by value.

    docker compose -f verify/compose.yml up -d --build
    docker compose -f verify/compose.yml run --rm runner              # every gate
    docker compose -f verify/compose.yml run --rm runner v_modbus     # some of them

Runs inside the platform's own image, so the gates meet their upstreams with
exactly the drivers, under exactly the constraints, that production has. Each
device goes the way the run DAG takes it -- discover() to a DeviceSpec, through
the Orion entity, back to the flat dict fetch() receives -- which is the same
path `datagates fetch` uses, so what passes here is what the DAG will see.
Nothing is written anywhere.

The unit suite proves a gate parses what an upstream *was recorded* sending,
with the transport mocked at one method. This proves the method: that the
driver, the protocol version, the authentication and the upstream's actual
answers agree with the parsing. It found that the BACnet gate called a BAC0
coroutine synchronously and stored nothing, which no recorded payload could
have shown.

Exit status 0 when every expectation held, 1 otherwise.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from datagates.core.entities import device_doc, device_entity
from datagates.core.timeparse import parse_stamp
from datagates.gates.registry import _ENV, load_config, resolve_type

HERE = Path(__file__).resolve().parent
TOLERANCE = 1e-6

# What the harness does not cover, and why. Printed with every report, so a
# green run is never mistaken for "every gate is proven".
NOT_COVERED = {
    "obix": "needs a Niagara station; no open implementation of oBIX histories exists to run here",
    "entsoe": "needs an ENTSO-E token; set ENTSOE_TOKEN and enable v_entsoe to include it",
}


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=TOLERANCE)


def check_property(prop: str, samples: list, rule: dict[str, Any]) -> list[str]:
    """Problems with one property's samples; an empty list means it held."""
    values = [s.value for s in samples]
    if rule.get("absent"):
        return [f"{prop}: expected nothing (a sentinel), got {values}"] if samples else []
    if not samples:
        return [f"{prop}: nothing came back"]
    problems = []
    if "value" in rule:
        if len(values) != 1:
            problems.append(f"{prop}: expected one sample, got {len(values)}")
        elif not _close(values[0], float(rule["value"])):
            problems.append(f"{prop}: expected {rule['value']}, got {values[0]}")
    if "values" in rule:
        wanted = sorted(float(v) for v in rule["values"])
        got = sorted(values)
        if len(got) != len(wanted) or not all(_close(a, b) for a, b in zip(got, wanted, strict=True)):
            problems.append(f"{prop}: expected the values {wanted}, got {got}")
    if "times" in rule:
        got_times = sorted(s.observed_at for s in samples)
        if got_times != sorted(rule["times"]):
            problems.append(f"{prop}: expected the times {sorted(rule['times'])}, got {got_times}")
    if rule.get("increasing"):
        ordered = [s.value for s in sorted(samples, key=lambda s: s.observed_at)]
        if any(b < a for a, b in zip(ordered, ordered[1:], strict=False)):
            problems.append(f"{prop}: a register that must only rise went down: {ordered}")
    if "count" in rule:
        low, high = rule["count"]
        if not low <= len(values) <= high:
            problems.append(f"{prop}: expected {low}..{high} samples, got {len(values)}")
    if "min" in rule and min(values) < float(rule["min"]) - TOLERANCE:
        problems.append(f"{prop}: {min(values)} is below the minimum {rule['min']}")
    if "max" in rule and max(values) > float(rule["max"]) + TOLERANCE:
        problems.append(f"{prop}: {max(values)} is above the maximum {rule['max']}")
    if "formula" in rule:
        wrong = []
        for sample in samples:
            epoch = parse_stamp(sample.observed_at).timestamp()
            wanted = eval(rule["formula"], {"__builtins__": {}}, {"epoch": int(epoch)})  # noqa: S307 - our own file
            if not _close(sample.value, wanted):
                wrong.append(f"{sample.observed_at}={sample.value} (expected {wanted})")
        if wrong:
            problems.append(f"{prop}: {len(wrong)} of {len(samples)} samples wrong, e.g. {wrong[:3]}")
    return problems


def check_status(got: dict[str, dict[str, Any]], docs: list[dict[str, Any]],
                 wanted: dict[str, dict[str, Any]]) -> list[str]:
    """Gate.status() against `status:` in expect.yaml: per device name, per
    attribute, a number, a text, or {min: ...} for a live value."""
    problems = []
    urn_of = {d["name"]: d["urn"] for d in docs}
    for name, attrs in wanted.items():
        have = got.get(urn_of.get(name, ""), {})
        for attribute, rule in attrs.items():
            value = have.get(attribute)
            if value is None:
                problems.append(f"{name}: status attribute {attribute} did not come back (got {sorted(have)})")
            elif isinstance(rule, dict):
                if "min" in rule and not (isinstance(value, int | float) and value >= float(rule["min"])):
                    problems.append(f"{name}: status {attribute}={value!r}, expected at least {rule['min']}")
            elif isinstance(rule, str):
                if value != rule:
                    problems.append(f"{name}: status {attribute}={value!r}, expected {rule!r}")
            elif not (isinstance(value, int | float) and _close(float(value), float(rule))):
                problems.append(f"{name}: status {attribute}={value!r}, expected {rule}")
    return problems


def publish(gate, messages: list[dict[str, Any]]) -> None:
    """Send MQTT messages as some other client would, while the gate is not
    connected. QoS 1, so the broker queues them for the gate's sessions."""
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="verify-publisher")
    client.username_pw_set(gate.username, gate.password)
    client.connect(gate.host, gate.port)
    client.loop_start()
    try:
        for message in messages:
            payload = message["payload"]
            body = json.dumps(payload) if isinstance(payload, dict | list) else str(payload)
            client.publish(message["topic"], body, qos=1).wait_for_publish(timeout=10)
    finally:
        client.loop_stop()
        client.disconnect()


def run_gate(config, expectation: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    result: dict[str, Any] = {"key": config.key, "type": config.type,
                              "covers": expectation.get("covers", ""), "problems": [], "samples": 0}
    try:
        gate = resolve_type(config.type)(config)
        docs = [device_doc(device_entity(spec, gate), gate) for spec in gate.discover()]
        now = datetime.now(UTC)
        if gate.rolling:
            start = end = now
        elif expectation.get("window"):
            start, end = (parse_stamp(s) for s in expectation["window"])
        else:
            end = now
            start = end - timedelta(hours=float(expectation.get("window_hours", 24)))
        if expectation.get("prime"):
            for doc in docs:
                gate.fetch(doc, start, end)          # creates the upstream's state; result discarded
        if expectation.get("publish"):
            publish(gate, expectation["publish"])
        wanted = expectation.get("devices") or {}
        for name in sorted(set(wanted) - {d["name"] for d in docs}):
            result["problems"].append(f"device {name!r} was not discovered")
        for doc in docs:
            rules = wanted.get(doc["name"])
            if rules is None:
                result["problems"].append(f"device {doc['name']!r} has no expectation")
                continue
            samples = gate.fetch(doc, start, end)
            result["samples"] += len(samples)
            by_property: dict[str, list] = {}
            for sample in samples:
                by_property.setdefault(sample.controlled_property, []).append(sample)
            for prop, rule in rules.items():
                result["problems"] += [f"{doc['name']}: {p}" for p in
                                       check_property(prop, by_property.get(prop, []), rule or {})]
            for prop in sorted(set(by_property) - set(rules)):
                result["problems"].append(f"{doc['name']}: {prop} came back but is not expected")
        if expectation.get("status"):
            result["problems"] += check_status(gate.status(docs), docs, expectation["status"])
    except Exception as exc:                                    # noqa: BLE001 - reported, not raised
        result["problems"].append(f"{type(exc).__name__}: {exc}")
        result["traceback"] = traceback.format_exc()
    result["seconds"] = round(time.monotonic() - started, 1)
    result["ok"] = not result["problems"]
    return result


def load_minted_ids(path: Path = Path("/opt/verify-drop/env")) -> None:
    """Ids the heavy platforms minted when seeded (a ThingsBoard device, Zabbix
    items and token), for verify/gates.yaml's ${VAR}s. Absent without them."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key:
                os.environ.setdefault(key, value)


def expand_keys(value: Any) -> Any:
    """${VAR} in mapping *keys* as well. The platform's loader expands values
    only, which is right for a deployment; the harness needs it for Zabbix,
    whose field keys are item ids that exist only once the seeder made them."""
    if isinstance(value, dict):
        return {_ENV.sub(lambda m: os.environ.get(m.group(1), ""), str(k)): expand_keys(v)
                for k, v in value.items()}
    if isinstance(value, list):
        return [expand_keys(v) for v in value]
    return value


def main(argv: list[str]) -> int:
    # default: the light gates; --heavy: only the platforms' gates (their
    # profile is up, the light upstreams may not be); --all: both.
    heavy, everything = "--heavy" in argv, "--all" in argv
    argv = [a for a in argv if a not in ("--heavy", "--all")]
    load_minted_ids()
    expect = yaml.safe_load((HERE / "expect.yaml").read_text(encoding="utf-8")) or {}
    configs = [c for c in load_config(HERE / "gates.yaml") if c.enabled]
    for config in configs:
        config.options = expand_keys(config.options)
    if argv:
        unknown = set(argv) - {c.key for c in configs}
        if unknown:
            print(f"no such harness gate: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        configs = [c for c in configs if c.key in argv]
    elif not everything:
        # The heavy platforms are only up with `--profile heavy`.
        configs = [c for c in configs if ("heavy" in c.tags) == heavy]
    missing = [c.key for c in configs if c.key not in expect]
    if missing:
        print(f"harness gates without an expectation in expect.yaml: {', '.join(missing)}", file=sys.stderr)
        return 2

    results = []
    for config in configs:
        result = run_gate(config, expect[config.key])
        results.append(result)
        mark = "  ok  " if result["ok"] else " FAIL "
        print(f"[{mark}] {config.key:<20} {config.type:<14} {result['samples']:>4} samples "
              f"{result['seconds']:>5}s  {result['covers']}", flush=True)
        for problem in result["problems"]:
            print(f"           - {problem}", flush=True)
        if "traceback" in result:
            print("           " + result["traceback"].replace("\n", "\n           "), flush=True)

    failed = [r for r in results if not r["ok"]]
    types = sorted({r["type"] for r in results if r["ok"]})
    print(f"\n{len(results) - len(failed)} of {len(results)} harness gates passed; "
          f"gate types proven against a real upstream here: {', '.join(types) or 'none'}")
    print("not covered by this harness:")
    for name, why in NOT_COVERED.items():
        print(f"  {name:<14} {why}")
    report = Path(sys.argv[0]).resolve().parent / "report.json"
    try:
        report.write_text(json.dumps(results, indent=2), encoding="utf-8")
    except OSError:
        pass                          # the verify directory is mounted read-only in CI
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
