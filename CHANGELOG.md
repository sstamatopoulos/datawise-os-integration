# Changelog

Notable changes per release. Dates are ISO. The project follows
[semantic versioning](https://semver.org) loosely: the gate contract
(`Gate`, `DeviceSpec`, `Sample`, the `gates.yaml` keys) and the data model are
what "public" means here, and a breaking change to either gets a major bump
and a migration note.

## 1.0.0 — 2026-12-23

### Added

- **Licensing made complete.** Apache-2.0 is confirmed as the licence. A
  `NOTICE` file names the copyright holder and the EU funding (Horizon
  Europe grant agreement No 101147855), every source file carries an SPDX
  header, `THIRD_PARTY_LICENSES.md` inventories the dependencies and the
  services the stack runs, and the README states licence, copyright and
  funding.

- **`verify/`: every gate against real upstream software.** A compose file of
  real servers seeded with known values — net-snmp, Mosquitto, PostgreSQL,
  MariaDB, InfluxDB 1.8 and 2, Prometheus, Orion 3 and 4, STH-Comet, an SFTP
  and an FTP server, nginx, and protocol servers for Modbus, OPC UA, S7 and
  BACnet; with `--profile heavy`, ThingsBoard, Zabbix, Orion-LD with TRoE and
  Mintaka, and QuantumLeap — and a runner in the platform's own image that
  checks every value each gate returns: 32 harness gates over 20 types.
  With `open_meteo` and `nordpool`, which run against their live services,
  22 of the 24 types have now worked against a real upstream; `obix` (needs a
  Niagara station) and `entsoe` (needs a token) have not. The light profile runs in CI on every push (`upstreams`), the
  heavy one weekly (`upstreams-heavy.yml`). See `verify/README.md`.
- **`status:` for `snmp` and `http_json`**: battery, signal, uptime or
  firmware read into attributes of the Device entity on every run, which no
  gate did before. Names the platform writes itself (`location`,
  `controlledProperty`, ...) are refused when the gate is built
  (`core/statusmap.py`, `docs/gates.md#status`).
- `temporal_url` for `ngsi_ld`: Orion-LD has no temporal API of its own, so on
  FIWARE's stack entities (Orion-LD, for `entity_type` discovery) and history
  (Mintaka) are two services. Scorpio and Stellio keep using `url` alone.
- `sth_page_size` for `ngsi_v2`, SNMPv3 SHA-2 and AES-192/256, `retries` for
  `snmp`.

### Changed

- **Airflow 3.3.2** (from 3.0.6), on Python 3.12. The image runs SQLAlchemy
  2.0 (the `sql` gate's tests run on 1.4 and 2.0) and paramiko 5.0. Verified by
  migrating the 2026-09-22 stack's metadata database in place and running all
  three enabled gates, the stateless backfill included, with
  `verify_platform.py` reporting 57 ok and 0 failures.
- **The Airflow version is written once**, in the Dockerfile's `FROM` line. The
  constraints file is derived from the image's own `AIRFLOW_VERSION` and
  interpreter, and CI's `dags-load` job reads the version from the same line.
  Dependabot's bump to 3.3.2 changed `FROM` alone and would have installed
  3.0.6's pins, for Python 3.12, into a 3.3.2 image that defaults to 3.13.
- The compose image is tagged `datagates-airflow:local` instead of carrying a
  version number that nothing kept in step.
- Gate drivers: `pysnmp>=7.1` (was `<6`), `BAC0>=2024.9` (the asyncio
  releases), and `python-snap7>=3.0`, which is pure Python and so is now
  installed with the others instead of being left out for want of a native
  library.

### Fixed

Four gates that passed every unit test did not work against a real upstream.
The unit tests mock each gate's transport at one method; `verify/` is what
exercised that method.

- **`snmp` failed on its first request in every image shipped so far.** The
  image installed pysnmp 5.1, which imports `pyasn1.compat.octets`; Airflow's
  constraints pin a pyasn1 that no longer has it (0.6.1 under Airflow 3.0.6,
  0.6.4 under 3.3.2). The gate now uses pysnmp 7's asyncio API. An unknown
  SNMPv3 protocol name used to map to "none", which pysnmp reads as no
  authentication; it is now refused when the gate is built.
- **`bacnet` stored nothing.** Every BAC0 since 2024.9 is asyncio, so `read()`
  returned an un-awaited coroutine for every point, and BAC0's threads then
  kept the task process alive after it finished. The gate opens BAC0 as an
  async context manager per read, which also closes it.
- **`ngsi_v2` could not read STH-Comet.** It asked for `hLimit=10000`, and
  STH-Comet answers 400 to anything above its `maxPageSize` (100 by default).
  It now pages by `hOffset`.
- **`zabbix` dropped every unsigned item on a device that also had a float
  one.** It asked for float history and fell back to unsigned only when that
  came back empty. It now reads each item's `value_type` with `item.get` once
  and queries each history type on its own.
- **`verify_platform.py --gate X` judged other gates' summaries.** It matched a
  gate's summaries by `dataProvider` or `source`, which two gates on the same
  upstream share: with `weather_observed` paused, `--gate weather_forecast`
  failed a healthy gate on the other's eight idle summaries. Summaries are now
  found by id, `summary_measurement_urn(device, property)`, and a summary that
  should exist but does not counts as never written.
- `tzdata` on Windows. There is no system time-zone database there, so
  `zoneinfo` could not resolve even `UTC`, and 49 tests and every zoned
  timestamp in the CLI failed on a Windows checkout.

## 0.2.1 — 2026-09-23

### Fixed

- **The Docker image could not be built from v0.2.0.** `requirements.txt` pinned
  `influxdb-client==1.50.0` while Airflow 3.0.6's constraints file pins 1.49.0,
  and pip refuses the contradiction rather than choosing: *"The user requested
  influxdb-client==1.50.0 / The user requested (constraint)
  influxdb-client==1.49.0"*. Only the image applies those constraints, so only
  the `integration` CI job could see it — every other check passed the
  dependency bump that introduced it. `requirements.txt` states floors now:
  inside the image the constraints file decides, outside it pip resolves freely.
  Nothing else changed. **Use this release rather than v0.2.0.**

## 0.2.0 — 2026-09-23

The release that turns three gate types into a catalogue, with the emphasis on
the systems already installed on a site.

### Added

- **Nineteen new gate types**, 24 in total:
  - field protocols with no history of their own: `modbus`, `bacnet`, `opcua`
    (with optional server-historian reads), `s7`, `snmp`;
  - files however they arrive: `excel_drop`, `xml_drop`, `remote_drop` over
    SFTP/FTPS/FTP;
  - web and messaging: `http_xml` (including SOAP), `http_csv`, `obix`
    (Tridium Niagara), `zabbix`, `mqtt`;
  - other stores: `sql` (SQL Server, Oracle, MySQL, PostgreSQL, ODBC
    historians), `influx_source` (InfluxDB 1.x and 2.x), `prometheus`,
    `ngsi_ld`, `ngsi_v2` (Orion v2 with QuantumLeap or STH-Comet);
  - markets: `entsoe`.
- **A working, disabled example of every gate type** in `config/gates.yaml`,
  enforced by a test: the catalogue cannot drift from the code.
- **Shared machinery** so gates stay short and behave alike: `core/fieldmap.py`
  (the `fields:` block, with `scale`, `offset`, `invalid:` sentinels and
  ranges), `core/httpclient.py` (retry policy, `Retry-After`, request pacing, the
  `auth:` block), `core/timeparse.py`, `core/binary.py` (register and byte
  decoding, word order), `core/xmlrows.py`, `core/cadence.py`, and the
  `PollingGate` and `FileDropGate` base classes.
- **`max_attempts` and `min_interval_s` as gate-level YAML keys**, applied by
  the framework rather than by each gate (ROADMAP M2).
- **`scripts/verify_platform.py`**: checks a live deployment the way a
  consumer would — connectivity, model, the Orion→InfluxDB bridge, freshness
  against each gate's cadence, and the `q=` filters (ROADMAP M1).
- **`scripts/mqtt_spool.py`**: the always-on subscriber for `mqtt` gates in
  spool mode, handing files over by rename so a message is stored exactly once.
- **`docs/legacy-systems.md`**: a survey checklist, a table from products
  (Desigo, Metasys, Niagara, Wonderware, Kamstrup, SolarEdge, ChirpStack, …)
  to gates, the local-protocol-versus-cloud-API trade-off, an integration
  playbook and the rules for working on somebody's OT network.
- **`requirements-gates.txt` and per-gate extras** in `pyproject.toml`; the
  image installs the drivers by default (`INSTALL_GATE_EXTRAS=0` to skip).
- **Packaging**: `pip install -e .` exposes the `datagates` package, so gate
  types can be developed in their own repository.
- CI: Python 3.12 and 3.13, a packaging job, a job that installs every optional
  driver, and a DAG-build job that covers the disabled examples too.

- **A controlled property vocabulary** (`plugins/datagates/core/vocab.py`,
  `docs/properties.md`): every `controlledProperty` a gate may emit, with its
  unit, its kind (instant / delta / register / state), how a consumer may
  aggregate it, and a mapping towards SAREF and QUDT for RDF export. The
  counter guard derives its cumulative set from it instead of keeping a copy,
  and `tests/test_vocab.py` fails if a gate, the documentation or the consumer
  client drifts from it.

### Changed

- `csv_drop` and `http_json` now use the shared field map, timestamp parser and
  HTTP client. Existing configurations keep working; `csv_drop` additionally
  accepts `encoding`, `header`, `skip_rows`, `quotechar`, `recursive` and
  `max_file_age_days`, and `http_json` accepts `auth`, `body` and `paginate`.
- A file a drop gate cannot read is logged and skipped instead of failing the
  run — a corrupt upload must not cost the directory's other files.
- `docs/gates.md` rewritten around the catalogue, the shared blocks and the
  three kinds of gate.
- **Property names corrected in the examples**: `humidity` is
  `relativeHumidity`, `gasIndex` is `gasVolume`, and the `xml_drop` example no
  longer labels a meter register `energyConsumption` while marking it
  `cumulative: true` — it emits `energy`, which is what a register is. Only
  example configuration was affected; renaming a property in a live deployment
  mints a new summary id and orphans the old series.

### Fixed

- The CI check for the DAG bag counted instances of `airflow.models.DAG`,
  which in Airflow 3 no decorated DAG is: `@dag` produces an `airflow.sdk`
  DAG, so the check reported an empty bag while every DAG had been built. It
  now parses the folder with `DagBag`, as the scheduler does, and reports
  import errors with their file.

- **The cursor backfill lost the reading on every window boundary.** A gate's
  `fetch` returns `(a, b]` and the backwards walk filtered `observed < cursor`,
  so the boundary sample was kept by no window: the exclusive lower bound of the
  earlier one, the discarded cursor of the later one. Measured on a 241-reading
  series: 233 stored before, 240 after, the absentee being one the counter guard
  correctly refused. The rule now lives in `core/windows.py` with a test.
  **Ported production code has the same hole**, so a platform sharing this
  factory should re-backfill.
- **The `sql` gate was silent when no tag matched.** In `long` layout the keys of
  `columns` are the values of `property_column`; a device whose tag is not mapped
  produced nothing, looking exactly like an upstream with no data. It now logs
  the tags it saw and the ones it knows.
- **`datagates check` died on other gates.** The CLI constructed every entry in
  the config, so one disabled example with unset secrets broke it — in the
  shipped configuration. It builds only what was asked for, and `list` reports
  what cannot be built.
- **The run DAG found no devices for any gate registering its own entity
  type.** `get_all_devices` filtered on `type=Device`, so `open_meteo`
  (`WeatherForecastLocation`) and `entsoe` (`MarketPriceFeed`) mapped over zero
  devices, wrote nothing and reported success — the two gates enabled by
  default ingested nothing at all. The query now keys on `dataGate` alone.
- **The image upgraded SQLAlchemy past what Airflow supports**, leaving an
  image that built cleanly and whose Airflow could not import. Extras install
  under Airflow's constraints now, and the build asserts the import.
- **Orion-LD crash-looped against an authenticated MongoDB**, and **Caddy
  restart-looped on an empty `email` argument**. Both are compose fixes with
  the reasoning recorded in `ROADMAP.md` §3.
- **A module named `http.py` under `plugins/` shadowed the standard library**
  once Airflow's plugin scanner imported it by basename, which broke DAG
  parsing with no import error to show. Renamed to `httpclient.py`, and
  `plugins/.airflowignore` keeps the scanner out.
- `scripts/verify_platform.py` counted forecast points with a past-only Flux
  range and probed `type=Device`, so it under-reported points and warned on a
  healthy deployment.

### Notes

- Verified in CI: the suite on Python 3.12 and 3.13, `pip install .`, every
  optional driver installing, and **the DAG factory under a real Airflow
  3.0.6** — 68 DAGs from all 25 catalogue entries.
- **Verified on a live stack** (2026-09-22): ten services up, the weather
  cycle end to end — 48 forecast points and 1249 backfilled ERA5 points per
  property — and `verify_platform.py` with no failures. Output in `README.md`.
- Still unverified: the proxy from outside, the counter guard / `status()` /
  cursor-backfill paths, and every gate that needs credentials or hardware.
  See §2 of `ROADMAP.md`.

## 0.1.0 — unreleased

The initial extraction from the DATAWiSE project's private integration
platform: the generic core (Orion-LD registry, InfluxDB writer, summary model,
counter guard), the gate contract and YAML loader, the three DAG templates,
five gate types (`open_meteo`, `nordpool`, `csv_drop`, `http_json`,
`thingsboard`), the secured compose stack behind Caddy, the consumer client,
and the data-model documentation.
