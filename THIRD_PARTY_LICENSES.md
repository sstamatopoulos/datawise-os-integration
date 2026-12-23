# Third-party software and its licences

This repository is licensed under Apache-2.0 (see `LICENSE` and `NOTICE`). It
contains no third-party source code. What it depends on is installed from PyPI
or pulled as a container image when the stack is built, and each component
keeps its own licence. This file is the inventory; the licence names are those
each project declares on PyPI or in its repository, checked on 2026-12-23.
Re-check an entry when its version floor is raised.

## Python packages the platform needs

Installed by `requirements.txt` and declared in `pyproject.toml`.

| Package | Licence |
|---|---|
| influxdb-client | MIT |
| requests | Apache-2.0 |
| tenacity | Apache-2.0 |
| PyYAML | MIT |
| tzdata (Windows only) | Apache-2.0 |
| apache-airflow (the image's base, not a declared dependency) | Apache-2.0 |

## Optional gate drivers

Installed by `requirements-gates.txt` or a `pyproject.toml` extra. Each is
imported only inside the gate that uses it, unmodified.

| Package | Gate | Licence |
|---|---|---|
| pymodbus | `modbus` | BSD-3-Clause |
| BAC0 | `bacnet` | LGPL-3.0 |
| bacpypes3 (a dependency of BAC0) | `bacnet` | MIT |
| asyncua | `opcua` | LGPL-3.0-or-later |
| pysnmp | `snmp` | BSD-2-Clause |
| python-snap7 | `s7` | MIT |
| openpyxl | `excel_drop` | MIT |
| paramiko | `remote_drop` (SFTP) | LGPL-2.1 |
| paho-mqtt | `mqtt` | EPL-2.0 OR BSD-3-Clause |
| SQLAlchemy | `sql` | MIT |

No dependency is under the GPL or the AGPL. The three LGPL drivers are used as
libraries through their public interfaces and are not modified, which the LGPL
permits from code under any licence. Whoever redistributes an image that
contains them passes on their licence texts and lets a user replace them, as
the LGPL requires; a Python package installed with pip already allows that.

## Development and test tools

| Package | Licence |
|---|---|
| pytest | MIT |
| ruff | MIT |

## Services the compose stack runs

`docker-compose.yml` pulls these images; nothing here is redistributed. They
are separate programs reached over the network, so their licences do not
extend to this code, but an operator who modifies or redistributes one of them
takes on that licence's obligations.

| Image | Role | Licence |
|---|---|---|
| apache/airflow | scheduler and workers | Apache-2.0 |
| fiware/orion-ld | NGSI-LD context broker | AGPL-3.0 |
| mongo:4.4 | Orion-LD's database | SSPL-1.0 |
| influxdb:2.7 | time series | MIT |
| postgres:16 | Airflow's metadata database | PostgreSQL Licence |
| caddy:2 | TLS reverse proxy | Apache-2.0 |

The verification harness (`verify/compose.yml`) pulls further upstream
products solely to test the gates against them: Mosquitto, MariaDB,
InfluxDB 1.8, Prometheus, Orion, STH-Comet, QuantumLeap, CrateDB, Mintaka,
TimescaleDB, ThingsBoard, Zabbix, nginx, and SFTP and FTP servers. Each runs
unmodified under its own licence and none is part of a deployment.
