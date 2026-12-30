import os
import unittest

from examples.quickstart import invoices
from stepquarry import Policy, Runtime, RuntimeConfig


@unittest.skipUnless(os.getenv("SQ_TEST_DB"), "set SQ_TEST_DB to a disposable Postgres database")
class PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart(self):
        config = RuntimeConfig(os.environ["SQ_TEST_DB"])
        async with Runtime(config) as rt:
            run = await rt.submit(invoices, input=[{"total_cents": 42}], policy=Policy(["extract"]))
            self.assertEqual(await rt.result(run.id), {"total_cents": 42})
        async with Runtime(config) as rt:
            self.assertEqual(rt.replay(run.id)[-1]["status"], "completed")
