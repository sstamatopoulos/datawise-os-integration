# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""
datagates.core.statusmap — the `status:` block: upstream values that describe
a Device rather than measure something.

Battery charge, radio signal, firmware version, an agent's uptime: they belong
on the Device entity, where an operator looks, not in a time series. A gate
that can read them implements `Gate.status()`, and the run DAG's
`refresh_status` task appends what it returns to each Device with POST /attrs.

    status:
      "1.3.6.1.2.1.33.1.2.4.0": {attribute: batteryLevel, scale: 0.01}
      "1.3.6.1.2.1.1.3.0":      {attribute: upTimeSeconds, scale: 0.01}
      rssi: rssi                                   # shorthand: just the name
      fw:   {attribute: firmwareVersion, type: text}   # "3.1" stays "3.1", not 3.1

The key is whatever the gate reads by (an OID, a dotted JSON path); the value
names the Device attribute, with an optional `scale` and `offset` for numbers.
A value that is not a number passes through as text; `type: text` keeps one
that looks like a number as text too.

Names the platform already writes on a Device are refused when the gate is
built, not discovered after a status run has overwritten `controlledProperty`
or put a battery percentage in `location`.
"""
from __future__ import annotations

from typing import Any

# What entities.device_entity, the influx pointer and the run and backfill
# DAGs write on a Device. A status attribute with one of these names would
# overwrite the platform's own bookkeeping.
RESERVED = frozenset({
    "id", "type", "@context", "name", "category", "controlledProperty", "dataProvider", "source",
    "dataGate", "refBuilding", "location", "influxBucket", "lastIngestedAt", "lastReadingAt",
    "backfillCursorAt", "backfillDoneAt", "backfillEmptyStreak",
})


class StatusMap:
    def __init__(self, spec: dict[str, Any] | None, *, gate_key: str = "", taken: tuple[str, ...] = ()) -> None:
        self.entries: dict[str, tuple[str, float, float, bool]] = {}
        for source, rule in (spec or {}).items():
            rule = {"attribute": rule} if isinstance(rule, str) else dict(rule or {})
            attribute = str(rule.get("attribute") or "")
            if not attribute:
                raise ValueError(f"{gate_key}: status entry {source!r} needs an attribute name")
            if attribute in RESERVED or attribute in taken:
                raise ValueError(f"{gate_key}: status attribute {attribute!r} is written by the platform itself; "
                                 "choose another name")
            self.entries[str(source)] = (attribute, float(rule.get("scale", 1)), float(rule.get("offset", 0)),
                                         str(rule.get("type", "")).lower() == "text")

    def __bool__(self) -> bool:
        return bool(self.entries)

    def __iter__(self):
        return iter(self.entries)

    def values(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Device attributes from the raw values the gate read, keyed by
        source. Absent and empty sources are left out."""
        out: dict[str, Any] = {}
        for source, (attribute, scale, offset, text) in self.entries.items():
            value = raw.get(source)
            if value is None or value == "":
                continue
            if text:
                out[attribute] = str(value)
                continue
            if isinstance(value, bool):
                out[attribute] = value
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                out[attribute] = str(value)
                continue
            out[attribute] = number * scale + offset
        return out
