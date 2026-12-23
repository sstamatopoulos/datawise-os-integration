# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""A Prometheus exporter with metrics whose values are known.

    verify_temperature_celsius{rack="A"}   21.5     a gauge
    verify_temperature_celsius{rack="B"}   99       another rack: the label filter must keep it out
    verify_energy_kwh_total{rack="A"}      rises by one every minute, from 1000 at start

Prometheus scrapes it (verify/prometheus.yml); the gate reads Prometheus,
not this.
"""
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

STARTED = time.time()


class Metrics(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the stdlib's name
        energy = 1000 + int((time.time() - STARTED) // 60)
        body = (
            "# TYPE verify_temperature_celsius gauge\n"
            'verify_temperature_celsius{rack="A"} 21.5\n'
            'verify_temperature_celsius{rack="B"} 99\n'
            "# TYPE verify_energy_kwh_total counter\n"
            f'verify_energy_kwh_total{{rack="A"}} {energy}\n'
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9100), Metrics).serve_forever()
