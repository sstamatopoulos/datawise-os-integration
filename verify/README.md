# verify/ — the gates against real upstream software

The unit suite proves that a gate parses what an upstream *was recorded*
sending, with the transport mocked at one method. This harness proves the
method: that the driver, the protocol version, the authentication and the
upstream's actual answers agree with the parsing. Each gate is pointed at a
real server, seeded with values known exactly, and every value it returns is
checked, not just counted.

It is how four gates that passed every unit test were found not to work
(SNMP at all, BACnet at all, NGSI-v2 through STH-Comet, and Zabbix for
unsigned items); see `CHANGELOG.md` and `ROADMAP.md` §3.

## Running it

```bash
docker compose -f verify/compose.yml up -d --build --wait     # upstreams, seeded
docker compose -f verify/compose.yml run --rm runner          # every light gate
docker compose -f verify/compose.yml run --rm runner v_snmp_v3 v_mqtt   # some of them

# the platforms: ThingsBoard, Zabbix, Orion-LD + Mintaka, QuantumLeap
docker compose -f verify/compose.yml --profile heavy up -d --build
docker compose -f verify/compose.yml --profile heavy up seed-heavy    # waits for them, up to 15 min
docker compose -f verify/compose.yml run --rm runner --heavy     # only the platforms; --all for everything

docker compose -f verify/compose.yml --profile heavy down -v
```

The runner is the platform's own image (`datagates-airflow:local`, built from
the repository's `Dockerfile`), so the gates meet their upstreams with exactly
the drivers, under exactly the Airflow constraints, that a deployment has. It
takes each device the way the run DAG does — `discover()`, through the Orion
entity, back to the dict `fetch()` receives — and writes nothing anywhere. It
prints one line per harness gate and exits 1 if any expectation failed.

## What is covered

| Type | Against | What a pass means |
|---|---|---|
| `modbus` | pymodbus 3.8 server | unit ids, a 40001 base, int16 sign, uint32 low word first, float32, bits, input registers, coils |
| `snmp` | net-snmp 5.9 | v2c INTEGER with scale, a Counter32 above 2³¹; v3 authPriv with SHA and AES; `status:` |
| `opcua` | asyncua 1.1 server | numeric and string node ids; Float, Double, Boolean; username login; HistoryRead over a window |
| `s7` | snap7 server | DB REAL, DB DINT, a DB BOOL bit, a merker REAL |
| `bacnet` | bacpypes3 device | ReadProperty on analog input/value and a binary input (text on the wire), a -9999 sentinel dropped |
| `mqtt` | Mosquitto 2 with a login | the broker queues for the gate's persistent sessions while no run is connected; the payload's own time; wildcards; bare values |
| `sql` | PostgreSQL 16, MariaDB 11 | long and wide layouts, bind parameters, naive timestamps in Europe/Riga and in UTC |
| `influx_source` | InfluxDB 1.8 and 2.7 | InfluxQL with a login, Flux with a token, tag filters, annotated CSV |
| `prometheus` | Prometheus 3.0 | `query_range` with label filters, `{device_id}` substitution, a counter |
| `ngsi_v2` | Orion 4.0; Orion 3.12 + STH-Comet 2.10; QuantumLeap 1.0 (heavy) | current values with Fiware-Service headers; STH raw history, paged; QuantumLeap history |
| `ngsi_ld` | Orion-LD 1.5 + TRoE + Mintaka 0.7 (heavy) | the temporal API over a window; discovery by `entity_type` on Orion-LD with history from Mintaka |
| `csv_drop`, `excel_drop`, `xml_drop` | files | decimal commas, local time, forward fill, a formula's cached value, date cells, namespaces, a broken file and an Excel lock file next to good ones |
| `remote_drop` | OpenSSH (SFTP), vsftpd (FTP) | password login, listing, pattern, download, parse |
| `http_json`, `http_xml`, `http_csv` | nginx | bearer and basic auth enforced by the server, `status:` from an info call, SOAP with the SOAPAction it demands, a cp1257 export with a title block |
| `thingsboard` | ThingsBoard 4.0 (heavy) | tenant login, telemetry by key |
| `zabbix` | Zabbix 7.0 (heavy) | API token and user.login, `history.get` over a float and an unsigned item |

## What a pass does not mean

- **These are real implementations, not the pilots' devices.** A net-snmp
  agent is what many UPS cards run, and pymodbus, asyncua, snap7 and bacpypes3
  implement their protocols independently of the drivers the gates use (the
  simulators are pinned to other releases). A vendor's firmware can still do
  something none of them does; that is what `datagates fetch` against the real
  device is for, and a finding there belongs in the gate's docstring and here.
- **`obix` is not covered.** There is no open implementation of an oBIX
  server with histories to run; it needs a Niagara station.
- **`entsoe` is not covered** without an ENTSO-E API token. `open_meteo` and
  `nordpool` are not here either: they are the gates the shipped
  configuration enables, verified against the real public services
  (`ROADMAP.md` §2), and `open_meteo` runs in CI's `integration` job on every
  push.
- **BACnet is read by unicast.** Reading a device at a known address works from
  a bridged container, as here; discovery by Who-Is broadcast, and devices
  behind a BBMD, still need host or macvlan networking in a deployment.

## Adding a case

A harness gate is an entry in `gates.yaml` (the ordinary gate format, keyed
`v_...`) and an entry in `expect.yaml` under the same key: per device name and
property, any of `value`, `values`, `times`, `count`, `min`, `max`,
`increasing`, `absent`, or a `formula` of the sample's Unix time `epoch`.
`window` or `window_hours` choose what a windowed gate is asked for; `prime`
and `publish` exist for MQTT; `status:` (per device name, attribute to value,
text, or `{min: ...}`) checks what `Gate.status()` returns. Seed the upstream in `sim/seed.py` or
`seed/*.sql`, idempotently: `docker compose run` re-runs the seeder every time.
Values that are a function of their own timestamp (see `sim/seed.py`) let any
window be checked without knowing when the seed ran.
