import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from stepquarry import Blocked, Effect, Policy, Runtime, RuntimeConfig, tool, workflow
from stepquarry.adapters import langgraph_tool, mcp_tool, model_tool, pydantic_ai_tool
from stepquarry.artifacts import Artifacts


class Extras(unittest.IsolatedAsyncioTestCase):
    async def test_artifacts(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Artifacts(folder)
            key = store.put(b"sample")
            self.assertEqual(store.get(key), b"sample")
            with self.assertRaises(ValueError):
                store.get("../outside")
            Path(folder, key).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                store.get(key)

    async def test_adapters_offline(self):
        class Fake:
            async def ainvoke(self, state, config):
                return state

            async def run(self, prompt):
                return SimpleNamespace(output=prompt)

            async def call_tool(self, name, arguments):
                return SimpleNamespace(isError=False, model_dump=lambda mode: arguments)

            async def create(self, **kwargs):
                msg = SimpleNamespace(content="ok")
                return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        fake = Fake()
        fake.chat = SimpleNamespace(completions=fake)
        chat = model_tool(fake, "local", max_tokens=5, input_token_bound=10, cost_micros=20)

        @workflow(name="adapters")
        async def job(ctx, _):
            return await ctx.parallel(
                ctx.call(langgraph_tool(fake), step_id="graph", state={"x": 1}),
                ctx.call(pydantic_ai_tool(fake), step_id="ai", prompt="hello"),
                ctx.call(mcp_tool(fake, "echo"), step_id="mcp", value=4),
                ctx.call(chat, step_id="model", messages=[]))

        async with Runtime(RuntimeConfig(":memory:")) as rt:
            run = await rt.submit(job, input={}, policy=Policy(["langgraph", "pydantic_ai",
                                                               "echo", "chat"]))
            self.assertEqual(await rt.result(run.id), [{"x": 1}, "hello", {"value": 4}, "ok"])

    async def test_parallel_approval(self):
        @tool(effect=Effect.PURE)
        async def echo(ctx, x):
            return x

        @workflow(name="two")
        async def job(ctx, _):
            return await ctx.parallel(*(ctx.call(echo, step_id=str(i), x=i) for i in range(2)))

        async with Runtime(RuntimeConfig(":memory:")) as rt:
            key = (await rt.submit(job, input={}, policy=Policy(["echo"], ["echo"]))).id
            with self.assertRaises(Blocked):
                await rt.result(key)
            await rt.approve(key, "0", "operator")
            self.assertEqual(rt.get_run(key)["status"], "approval")
            await rt.approve(key, "1", "operator")
            self.assertEqual(await rt.result(key), [0, 1])

    async def test_timeout(self):
        @tool(timeout=.01)
        async def slow(ctx):
            await asyncio.sleep(5)

        @workflow(name="slow")
        async def job(ctx, _):
            return await ctx.call(slow, step_id="s")

        async with Runtime(RuntimeConfig(":memory:")) as rt:
            key = (await rt.submit(job, input={}, policy=Policy(["slow"]))).id
            with self.assertRaises(Blocked):
                await rt.result(key)
            self.assertEqual(rt.get_run(key)["status"], "review")

    async def test_timed_out_idempotent_write(self):
        @tool(effect=Effect.IDEMPOTENT)
        async def send(ctx):
            raise TimeoutError()

        @workflow(name="retry_limit")
        async def job(ctx, _):
            return await ctx.call(send, step_id="send")

        async with Runtime(RuntimeConfig(":memory:")) as rt:
            key = (await rt.submit(job, input={}, policy=Policy(["send"]))).id
            with self.assertRaises(Blocked):
                await rt.result(key)
            await rt.reconcile(key, "send", "operator", {"receipt": 42})
            self.assertEqual(await rt.result(key), {"receipt": 42})

    async def test_pending_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            config = RuntimeConfig(str(Path(folder)/"pending.db"), max_workers=1)
            start = asyncio.Event()

            @workflow(name="delayed")
            async def job(ctx, value):
                await start.wait()
                return value

            async with Runtime(config) as rt:
                first = await rt.submit(job, input=1)
                second = await rt.submit(job, input=2)
                start.set()
            async with Runtime(config, workflows=[job]) as rt:
                self.assertEqual(await rt.result(first.id), 1)
                self.assertEqual(await rt.result(second.id), 2)
