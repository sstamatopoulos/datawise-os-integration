# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""A BACnet/IP device (instance 1001) with points whose values are known exactly.

    analogInput:1     presentValue 21.5
    analogValue:12    presentValue 22.0
    analogInput:7     presentValue -9999      the out-of-service sentinel
    binaryInput:3     presentValue active     text on the wire, 1.0 after the gate

Needs a fixed address on the harness network, given as the only argument
(e.g. 172.30.0.20/24): BACnet/IP binds to an interface, not to a hostname.
"""
import asyncio
import sys

from bacpypes3.app import Application
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.local.analog import AnalogInputObject, AnalogValueObject
from bacpypes3.local.binary import BinaryInputObject


async def main(address: str) -> None:
    args = SimpleArgumentParser().parse_args(
        ["--address", address, "--instance", "1001", "--name", "verify-device"])
    app = Application.from_args(args)
    app.add_object(AnalogInputObject(objectIdentifier=("analogInput", 1), objectName="SupplyTemp",
                                     presentValue=21.5, units="degreesCelsius"))
    app.add_object(AnalogValueObject(objectIdentifier=("analogValue", 12), objectName="Setpoint",
                                     presentValue=22.0, units="degreesCelsius"))
    app.add_object(AnalogInputObject(objectIdentifier=("analogInput", 7), objectName="CO2",
                                     presentValue=-9999.0, units="partsPerMillion"))
    app.add_object(BinaryInputObject(objectIdentifier=("binaryInput", 3), objectName="Occupied",
                                     presentValue="active"))
    print(f"bacnet: device 1001 on {address}", flush=True)
    await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
