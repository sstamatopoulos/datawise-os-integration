# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""An S7 PLC (ISO-on-TCP, port 102) with a data block and merker area known exactly.

    DB10.DBD0    REAL   55.5
    DB10.DBD4    REAL   42.25
    DB10.DBD8    DINT   987654      (read as uint32)
    DB10.DBX12.0 BOOL   True
    MD0          REAL   3.5         (merker area)

S7 is big-endian throughout, which is the one thing about it that is simple.
"""
import logging
import struct
import time

import snap7
from snap7.type import SrvArea

logging.basicConfig(level=logging.INFO)

db10 = bytearray(16)
db10[0:4] = struct.pack(">f", 55.5)
db10[4:8] = struct.pack(">f", 42.25)
db10[8:12] = struct.pack(">I", 987654)
db10[12] = 0b0000_0001
merker = bytearray(16)
merker[0:4] = struct.pack(">f", 3.5)

if __name__ == "__main__":
    server = snap7.server.Server()
    server.register_area(SrvArea.DB, 10, db10)
    server.register_area(SrvArea.MK, 0, merker)
    server.start(tcp_port=102)
    print("s7: serving DB10 and MK on 102", flush=True)
    while True:
        time.sleep(3600)
