# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""An OPC UA server with present values and a historian, both known exactly.

Namespace urn:datagates:verify (index 2):

    ns=2;i=1002                    Float    7.25     present value only
    ns=2;s=Chiller1.Power          Double   42.0     present value only
    ns=2;s=Chiller1.Running        Boolean  True     present value only
    ns=2;s=Chiller1.ReturnTemp     Double   history: one value per hour for the
                                            last 48 hours, value = 10 + 0.5 * n
                                            where n is hours since the epoch mod 20

The history is written straight into the server's history storage with past
source timestamps, which is what a historian holding years of data looks like
to a client. A value derived from the timestamp lets the runner check any
window without knowing when this server started.

Anonymous access, plus a user `verify` / `verify-password` for the
credentialed path.
"""
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from asyncua import Server, ua
from asyncua.server.user_managers import UserManager
from asyncua.server.users import User, UserRole

logging.basicConfig(level=logging.WARNING)


def history_value(stamp: datetime) -> float:
    return 10.0 + 0.5 * ((int(stamp.timestamp()) // 3600) % 20)


class Users(UserManager):
    def get_user(self, iserver, username=None, password=None, certificate=None):
        if username is None:
            return User(role=UserRole.User)
        if username == "verify" and password == "verify-password":
            return User(role=UserRole.User, name=username)
        return None


async def main():
    server = Server(user_manager=Users())
    await server.init()
    server.set_endpoint("opc.tcp://0.0.0.0:4840/")
    server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
    server.set_security_IDs(["Anonymous", "Username"])
    idx = await server.register_namespace("urn:datagates:verify")
    chiller = await server.nodes.objects.add_object(idx, "Chiller1")
    await chiller.add_variable(ua.NodeId(1002, idx), "SupplyTemp", ua.Variant(7.25, ua.VariantType.Float))
    await chiller.add_variable(ua.NodeId("Chiller1.Power", idx), "Power", 42.0)
    await chiller.add_variable(ua.NodeId("Chiller1.Running", idx), "Running", True)
    # Its present value follows the same rule: historizing records the value
    # the node holds when it starts, as a real historian does, stamped now.
    returned = await chiller.add_variable(ua.NodeId("Chiller1.ReturnTemp", idx), "ReturnTemp",
                                          history_value(datetime.now(UTC)))

    async with server:
        await server.historize_node_data_change(returned, period=None, count=0)
        storage = server.iserver.history_manager.storage
        top = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        for hours_ago in range(48, 0, -1):
            stamp = top - timedelta(hours=hours_ago)
            await storage.save_node_value(returned.nodeid, ua.DataValue(
                ua.Variant(history_value(stamp), ua.VariantType.Double),
                SourceTimestamp=stamp, ServerTimestamp=stamp))
        print("opcua: serving on 4840 with 48 hours of history", flush=True)
        while True:
            await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
