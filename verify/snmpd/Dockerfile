# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

# net-snmp's agent, the one most UPS and PDU management cards are built on.
# A real agent rather than a recorded walk: the gate has to cope with what an
# agent actually answers (types, missing instances, v3 authentication).
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends snmpd \
 && rm -rf /var/lib/apt/lists/*
COPY snmpd.conf /etc/snmp/snmpd.conf
EXPOSE 161/udp
# -f foreground, -Lo log to stdout, -C only this config file
CMD ["/usr/sbin/snmpd", "-f", "-Lo", "-C", "-c", "/etc/snmp/snmpd.conf", "udp:161"]
