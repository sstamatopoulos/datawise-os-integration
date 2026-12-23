# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

# The protocol simulators of the verification harness: one image, one
# script per protocol, chosen by the compose service's command.
#
# Pinned, and deliberately not to the versions the platform's image installs:
# a simulator is the fixed point the gates' drivers are tested against, so it
# must not move when they do, and a gate that only works when both ends run
# the same library release has not been shown to work against anything else.
FROM python:3.12-slim

RUN pip install --no-cache-dir \
      "pymodbus==3.8.6" \
      "asyncua==1.1.5" \
      "python-snap7==3.2.0" \
      "bacpypes3==0.0.108" \
      "XlsxWriter==3.2.0"

COPY *.py /sim/
WORKDIR /sim
ENV PYTHONUNBUFFERED=1
