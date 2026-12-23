# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""A Modbus/TCP device with a register map whose values are known exactly.

Two unit ids on one server, as behind a serial gateway:

unit 1, documented with a 40001 base (the manual's numbering):
    40001        int16   215          -> 21.5 with scale 0.1
    40002        int16   -50          -> -5.0: the sign must survive
    40010-40011  uint32  123456       low word first ("little" word order)
    40012-40013  float32 230.5        high word first
    40020        bits    0b1000       bit 3 set, bit 2 clear

unit 2, zero-based (base 0):
    input 0      uint16  1234         -> 12.34 with scale 0.01
    coil 5       True

The raw registers are written here by hand, the way a device's firmware
lays them out, rather than through a library encoder: the point is to
check the gate's decoding against the wire, not against the same code.
"""
import logging
import struct

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartTcpServer

logging.basicConfig(level=logging.INFO)


def registers(size, values):
    out = [0] * size
    for address, value in values.items():
        out[address] = value & 0xFFFF
    return out


float_hi, float_lo = struct.unpack(">HH", struct.pack(">f", 230.5))
unit1_holding = registers(64, {
    0: 215,
    1: -50,                              # 0xFFCE on the wire
    9: 123456 & 0xFFFF, 10: 123456 >> 16,   # little word order: low word first
    11: float_hi, 12: float_lo,
    19: 0b1000,
})
# The datastore adds 1 to every wire address (the Modicon convention of
# numbering from 1), so each block starts at 1 for wire address 0 to be the
# first value. pymodbus 3.8 removed the zero_mode switch that used to do this.
unit1 = ModbusSlaveContext(
    hr=ModbusSequentialDataBlock(1, unit1_holding),
    ir=ModbusSequentialDataBlock(1, [0] * 16),
    co=ModbusSequentialDataBlock(1, [False] * 16),
    di=ModbusSequentialDataBlock(1, [False] * 16),
)
unit2 = ModbusSlaveContext(
    hr=ModbusSequentialDataBlock(1, [0] * 16),
    ir=ModbusSequentialDataBlock(1, registers(16, {0: 1234})),
    co=ModbusSequentialDataBlock(1, [False] * 5 + [True] + [False] * 10),
    di=ModbusSequentialDataBlock(1, [False] * 16),
)

if __name__ == "__main__":
    StartTcpServer(context=ModbusServerContext(slaves={1: unit1, 2: unit2}, single=False),
                   address=("0.0.0.0", 502))
