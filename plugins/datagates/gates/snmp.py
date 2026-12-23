# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""
SNMP gate — OIDs of anything with a management agent.

The forgotten telemetry of a building: UPS units and their battery
charge, rack PDUs metering per-socket energy, generators, network-
attached power meters, chillers with a management card, and the room
sensors that ship with a monitoring agent and nothing else.

    - key: ups
      type: snmp
      schedule: "*/5 * * * *"
      options:
        version: 2c                       # 1 | 2c | 3
        community: ${SNMP_COMMUNITY}      # v1/v2c
        devices:
          - id: ups-main
            name: UPS main switchboard
            host: 10.0.10.7
            port: 161
            ref_building: urn:ngsi-ld:Building:...
            fields:
              "1.3.6.1.2.1.33.1.2.4.0":  {property: batteryLevel, unit: P1, scale: 0.01}
              "1.3.6.1.2.1.33.1.4.4.1.4.1": {property: power, unit: WTT}
              "1.3.6.1.4.1.318.1.1.1.4.2.1.0": {property: voltage, unit: VLT, scale: 0.1}

For SNMPv3 replace `community` with

        version: 3
        user: ${SNMP_USER}
        auth: {protocol: SHA, key: ${SNMP_AUTH_KEY}}
        privacy: {protocol: AES, key: ${SNMP_PRIV_KEY}}

The field key is a numeric OID, dotted, with its instance suffix (`.0`
for a scalar).

What describes the device rather than measures something goes in `status:`,
and lands as attributes of the Device entity on every run (see
core.statusmap):

        status:
          "1.3.6.1.2.1.1.3.0":      {attribute: upTimeSeconds, scale: 0.01}   # sysUpTime, in ticks
          "1.3.6.1.2.1.33.1.1.4.0": {attribute: firmwareVersion, type: text} Symbolic names are deliberately not supported: they need
the vendor's MIB files on the worker, and a MIB that is present in
testing and missing in production fails in a way that looks like a
network problem.

Two things worth knowing:

- **Values are integers with an implied scale.** SNMP has no decimals,
  so a tenth of a volt is reported as 2301. `scale: 0.1` is the rule
  rather than the exception; the MIB's DISPLAY-HINT says which.
- **Counters wrap.** A 32-bit counter of watt-hours wraps roughly every
  49 days of heavy use and reads as a huge negative delta afterwards.
  Mark such fields `cumulative: true` so the counter guard catches the
  wrap instead of writing a value no meter could have produced.

- **pysnmp below 7 cannot run next to Airflow.** Airflow's constraints pin
  pyasn1 0.6.1 or newer, which removed `pyasn1.compat.octets`, and pysnmp
  4.x and 5.x import it on the first request. Every image this project
  shipped before 1.0 installed pysnmp 5.1 and so had an SNMP gate that failed
  on its first GET; the unit tests patch `_get` and could not see it. Found
  by the verification harness against net-snmp (verify/). pysnmp 7 is
  asyncio-only, so `_get` runs one event loop per device read.

Needs the `pysnmp` extra, 7 or newer (pip install -r requirements-gates.txt).
`_get` is the one method that touches the library.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from datagates.core.fieldmap import FieldMap
from datagates.core.statusmap import StatusMap
from datagates.gates.polling import PollingGate

log = logging.getLogger(__name__)

# YAML name -> pysnmp attribute, resolved against the library only when a
# request is made, so the module imports without pysnmp installed.
AUTH_PROTOCOLS = {"MD5": "usmHMACMD5AuthProtocol", "SHA": "usmHMACSHAAuthProtocol",
                  "SHA224": "usmHMAC128SHA224AuthProtocol", "SHA256": "usmHMAC192SHA256AuthProtocol",
                  "SHA384": "usmHMAC256SHA384AuthProtocol", "SHA512": "usmHMAC384SHA512AuthProtocol"}
PRIV_PROTOCOLS = {"DES": "usmDESPrivProtocol", "3DES": "usm3DESEDEPrivProtocol",
                  "AES": "usmAesCfb128Protocol", "AES192": "usmAesCfb192Protocol",
                  "AES256": "usmAesCfb256Protocol"}


class SnmpGate(PollingGate):
    type_name = "snmp"
    speaks = "SNMP agents (UPS, PDU, generators, network-attached meters)"
    default_schedule = "*/5 * * * *"
    default_category = ("meter",)
    device_attrs = ("pollDeviceId", "snmpHost")

    def __init__(self, config):
        super().__init__(config)
        self.version = str(self.option("version", "2c")).lower()
        self.community = str(self.option("community", "public"))
        self.user = str(self.option("user", ""))
        self.auth = dict(self.option("auth") or {})
        self.privacy = dict(self.option("privacy") or {})
        self.retries = int(self.option("retries", 1))
        if self.version == "3" and not self.user:
            raise ValueError(f"{self.key}: SNMPv3 needs options.user")
        # Checked here, not at the first request: an unknown name used to map
        # to None, which pysnmp reads as "no authentication" -- a typo in the
        # YAML quietly downgraded authPriv to noAuthNoPriv.
        if self.version == "3":
            for block, table in (("auth", AUTH_PROTOCOLS), ("privacy", PRIV_PROTOCOLS)):
                given = getattr(self, block)
                name = str(given.get("protocol", "SHA" if block == "auth" else "AES")).upper()
                if given.get("key") and name not in table:
                    raise ValueError(f"{self.key}: {block}.protocol {name!r} must be one of {', '.join(table)}")
        for entry in self.specs.values():
            if not entry.get("host"):
                raise ValueError(f"{self.key}: device {entry['id']} needs a host")
        # Device attributes rather than series: battery charge, uptime, the
        # agent's firmware. A device entry's own `status:` adds to the gate's.
        shared = self.option("status") or {}
        self.status_maps = {device_id: StatusMap({**shared, **(entry.get("status") or {})}, gate_key=self.key,
                                                 taken=self.device_attrs)
                            for device_id, entry in self.specs.items()}

    def device_attributes(self, entry: dict[str, Any]) -> dict[str, Any]:
        return {"snmpHost": f"{entry['host']}:{entry.get('port', 161)}"}

    # -- upstream ----------------------------------------------------------
    def _auth_data(self, api):
        """pysnmp's authentication object for the configured version."""
        if self.version != "3":
            return api.CommunityData(self.community, mpModel=0 if self.version == "1" else 1)
        auth_key, priv_key = self.auth.get("key") or None, self.privacy.get("key") or None
        auth_name = str(self.auth.get("protocol", "SHA")).upper()
        priv_name = str(self.privacy.get("protocol", "AES")).upper()
        return api.UsmUserData(
            self.user, authKey=auth_key, privKey=priv_key,
            authProtocol=getattr(api, AUTH_PROTOCOLS[auth_name]) if auth_key else api.usmNoAuthProtocol,
            privProtocol=getattr(api, PRIV_PROTOCOLS[priv_name]) if priv_key else api.usmNoPrivProtocol)

    def _get(self, entry: dict[str, Any], oids: list[str]) -> dict[str, Any]:
        """One GET for every OID of a device: {oid: value}. An OID the agent
        does not have is left out rather than returned as a noSuchObject."""
        return asyncio.run(self._get_async(entry, oids))

    async def _get_async(self, entry: dict[str, Any], oids: list[str]) -> dict[str, Any]:
        import pysnmp.hlapi.v3arch.asyncio as api  # imported here: optional dependency

        engine = api.SnmpEngine()
        try:
            target = await api.UdpTransportTarget.create(
                (str(entry["host"]), int(entry.get("port", 161))), timeout=self.timeout, retries=self.retries)
            error_indication, error_status, _, var_binds = await api.get_cmd(
                engine, self._auth_data(api), target, api.ContextData(),
                *[api.ObjectType(api.ObjectIdentity(oid)) for oid in oids])
        finally:
            engine.close_dispatcher()
        if error_indication or error_status:
            raise ConnectionError(f"{self.key}: {entry['host']}: {error_indication or error_status.prettyPrint()}")
        return {str(name): value for name, value in var_binds
                if type(value).__name__ not in ("NoSuchObject", "NoSuchInstance", "EndOfMibView")}

    def status(self, devices: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """The `status:` OIDs of each device, as Device attributes. One GET per
        device; an agent that does not answer costs that device its status and
        nothing else, because a status refresh must never fail a run."""
        out: dict[str, dict[str, Any]] = {}
        for device in devices:
            device_id = str(device.get("pollDeviceId") or "")
            entry, status_map = self.specs.get(device_id), self.status_maps.get(device_id)
            if entry is None or not status_map:
                continue
            try:
                answered = self._get(entry, list(status_map))
            except Exception as exc:                        # noqa: BLE001 - reported, not raised
                log.warning("%s: status of %s unreadable: %s", self.key, entry["id"], exc)
                continue
            attrs = status_map.values({oid: answered.get(oid, answered.get(f".{oid}")) for oid in status_map})
            if attrs:
                out[device["urn"]] = attrs
        return out

    def read(self, device: dict[str, Any], entry: dict[str, Any], fields: FieldMap) -> dict[str, Any]:
        oids = [str(f.source) for f in fields]
        answered = self._get(entry, oids)
        out: dict[str, Any] = {}
        for oid in oids:
            raw = answered.get(oid, answered.get(f".{oid}"))
            if raw is None:
                log.warning("%s: %s did not answer %s", self.key, entry["id"], oid)
                continue
            out[oid] = float(raw) if hasattr(raw, "__int__") else str(raw)
        return out
