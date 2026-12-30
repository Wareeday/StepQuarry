import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stepquarry import (Blocked, Budget, Effect, Policy, Retryable, Runtime,
                        RuntimeConfig, tool, workflow, _core)


@tool(effect=Effect.PURE, process=True)
def worker(ctx, value):
    return [os.getpid(), value]


@workflow(name="worker")
async def separate(ctx, data):
    return await ctx.call(worker, step_id="worker", value=data)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = RuntimeConfig(str(Path(self.tmp.name) / "runs.db"))
        self.rt = Runtime(self.cfg)
        self.addAsyncCleanup(self.rt.shutdown)
        self.calls = []

        @tool(effect=Effect.IDEMPOTENT, max_attempts=3, cost_micros=10, tokens=5)
        async def write(ctx, value):
            self.calls.append(ctx)
            if value == "retry" and ctx.attempt == 1:
                raise Retryable()
            return value

        @workflow(name="write")
        async def job(ctx, data):
            return await ctx.call(write, step_id="first", value=data)
        self.job = job
        self.allow = Policy(["write"])
        self.ask = Policy(["write"], ["write"])

    async def submit(self, value=42, policy=None, **options):
        return (await self.rt.submit(self.job, input=value, policy=policy or self.allow,
                                     **options)).id

    async def test_deduplication(self):
        key = await self.submit(request_id="same")
        self.assertEqual(key, await self.submit(request_id="same"))
        self.assertEqual(await self.rt.result(key), 42)
        with self.assertRaises(ValueError):
            await self.submit(43, request_id="same")
        self.assertEqual(len(self.calls), 1)

    async def test_default_deny(self):
        key = await self.submit(policy=Policy())
        with self.assertRaisesRegex(RuntimeError, "PermissionError"):
            await self.rt.result(key)
        self.assertFalse(self.calls)

    async def test_retry(self):
        key = await self.submit("retry")
        self.assertEqual(await self.rt.result(key), "retry")
        a, b = self.calls
        self.assertEqual(a.idempotency_key, b.idempotency_key)
        self.assertEqual(self.rt.get_run(key)["usage"]["tokens"], 10)

    async def test_budget(self):
        for budget in (Budget(max_tokens=4), Budget(max_cost_micros=9), Budget(max_tool_calls=0)):
            with self.assertRaisesRegex(RuntimeError, "OverflowError"):
                await self.rt.result(await self.submit(budget=budget))
        self.assertFalse(self.calls)

    async def test_approve_after_restart(self):
        key = await self.submit(policy=self.ask)
        with self.assertRaises(Blocked):
            await self.rt.result(key)
        self.assertFalse(self.calls)
        await self.rt.shutdown()
        async with Runtime(self.cfg, workflows=[self.job]) as rt:
            await rt.approve(key, "first", "auditor")
            self.assertEqual(await rt.result(key), 42)
            with self.assertRaises(ValueError):
                await rt.approve(key, "first", "auditor")

    async def test_reject(self):
        key = await self.submit(policy=self.ask)
        with self.assertRaises(Blocked):
            await self.rt.result(key)
        await self.rt.reject(key, "first", "auditor")
        self.assertEqual(self.rt.get_run(key)["status"], "rejected")
        self.assertFalse(self.calls)

    async def test_stream(self):
        key = await self.submit()
        events = [e async for e in self.rt.stream(key)]
        self.assertEqual(events, self.rt.replay(key))
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events)+1)))
        self.assertEqual(events[-1]["event"], "completed")
        self.assertEqual(len(self.calls), 1)

    async def test_process(self):
        run = await self.rt.submit(separate, input=11, policy=Policy(["worker"]))
        pid, n = await self.rt.result(run.id)
        self.assertNotEqual(pid, os.getpid())
        self.assertEqual(n, 11)

    async def test_uncertain(self):
        @tool(max_attempts=5)
        async def unsafe(ctx):
            self.calls.append(ctx)
            raise Retryable()

        @workflow(name="unsafe")
        async def job(ctx, data):
            return await ctx.call(unsafe, step_id="send")

        run = await self.rt.submit(job, input={}, policy=Policy(["unsafe"]))
        with self.assertRaises(Blocked):
            await self.rt.result(run.id)
        self.assertEqual(self.rt.get_run(run.id)["status"], "review")
        await self.rt.reconcile(run.id, "send", "audit", {"ok": True})
        self.assertEqual(await self.rt.result(run.id), {"ok": True})
        self.assertEqual(len(self.calls), 1)

    async def test_parallel(self):
        @tool(effect=Effect.PURE)
        async def double(ctx, n):
            await asyncio.sleep(.001)
            return 2*n

        @workflow(name="parallel")
        async def job(ctx, data):
            return await ctx.parallel(*(ctx.call(double, step_id=str(n), n=n) for n in data))

        run = await self.rt.submit(job, input=list(range(24)), policy=Policy(["double"]))
        self.assertEqual(await self.rt.result(run.id), list(range(0, 48, 2)))

    async def test_cancel(self):
        key = await self.submit()
        await self.rt.cancel(key)
        await asyncio.sleep(.02)
        self.assertEqual(self.rt.get_run(key)["status"], "cancelled")
        self.assertFalse(self.calls)

    async def test_single_writer(self):
        with self.assertRaises(RuntimeError):
            Runtime(self.cfg)

    async def test_rollback(self):
        with self.assertRaises(ValueError):
            with self.rt.store.transaction():
                self.rt.store.sql("DELETE FROM sq_version")
                raise ValueError()
        self.assertEqual(self.rt.store.sql("SELECT version FROM sq_version").fetchone(), (1,))

    async def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            Policy("write")

    async def test_limits(self):
        queue = _core.create(1, 1)
        _core.operate(queue, 0, 1)
        with self.assertRaises(RuntimeError):
            _core.operate(queue, 0, 2)
        self.assertEqual(_core.operate(queue, 1), 1)
        _core.operate(queue, 0, 2)
        self.assertEqual(_core.operate(queue, 1), 0)
        _core.operate(queue, 2, 1)
        self.assertEqual(_core.operate(queue, 1), 2)


class CrashTests(unittest.TestCase):
    def test_process_death(self):
        with tempfile.TemporaryDirectory() as directory:
            cmd = [sys.executable, str(Path("examples/crash.py").resolve())]
            first = subprocess.run(cmd, cwd=directory, capture_output=True, timeout=15)
            self.assertEqual(first.returncode, 42, first.stderr)
            for _ in range(2):
                run = subprocess.run(cmd, cwd=directory, capture_output=True, timeout=15)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn(b"Reading invoice", run.stdout)
            self.assertEqual(len(Path(directory, "receipt.log").read_text().splitlines()), 1)
            subprocess.run([sys.executable, "-m", "stepquarry.cli", "check"], cwd=directory,
                           check=True)
