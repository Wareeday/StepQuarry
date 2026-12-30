"""Time native queue operations separately from end-to-end synchronous persistence."""
import argparse
import asyncio
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path
from stepquarry import Policy, Runtime, RuntimeConfig, Effect, tool, workflow, _core


@tool(effect=Effect.PURE)
async def noop(ctx, value):
    return value


@workflow(name="bench")
async def job(ctx, data):
    return await ctx.call(noop, step_id="noop", value=data)


async def main(n):
    queue = _core.create(1, 1)
    start = time.perf_counter()
    for i in range(1, 100001):
        _core.operate(queue, 0, i)
        if _core.operate(queue, 1) != i:
            raise RuntimeError("out of order")
        _core.operate(queue, 2, i)
    rate = 100000 / (time.perf_counter()-start)
    timings = []
    with tempfile.TemporaryDirectory() as tmp:
        async with Runtime(RuntimeConfig(str(Path(tmp)/"bench.db"))) as rt:
            for i in range(n+5):
                start = time.perf_counter()
                run = await rt.submit(job, input=i, policy=Policy(("noop",)))
                if await rt.result(run.id) != i:
                    raise RuntimeError("unexpected result")
                if i >= 5:
                    timings.append((time.perf_counter()-start)*1000)
    print(json.dumps(dict(system=platform.system(), architecture=platform.machine(),
                          python=platform.python_version(), samples=n,
                          queue_cycles_per_second=round(rate),
                          durable_run_ms={f"p{p}": round(statistics.quantiles(
                              timings, n=100, method="inclusive")[p-1], 3)
                                          for p in [50, 95, 99]}), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=100)
    asyncio.run(main(parser.parse_args().n))
