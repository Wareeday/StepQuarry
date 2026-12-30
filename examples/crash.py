"""A separate file stands in for an external service without deduplication."""
import asyncio
import os
import sys
from pathlib import Path

from stepquarry import Blocked, Effect, Policy, Runtime, tool, workflow


@tool(effect=Effect.PURE)
async def read_invoice(ctx):
    print("Reading invoice", flush=True)
    return {"invoice": 42}


@tool()
async def send(ctx, invoice):
    with open("receipt.log", "a") as file:
        file.write(ctx.idempotency_key + "\n")
        file.flush()
        os.fsync(file.fileno())
    os._exit(42)  # Simulate losing the response immediately after the external write.


@workflow(name="invoice")
async def invoice(ctx, data):
    record = await ctx.call(read_invoice, step_id="read")
    return await ctx.call(send, step_id="send", **record)


async def main():
    async with Runtime(workflows=[invoice]) as rt:
        run = await rt.submit(invoice, input={}, request_id="invoice-42",
                              policy=Policy(("read_invoice", "send")))
        try:
            print(await rt.result(run.id))
        except Blocked:
            step = rt.get_run(run.id)["steps"]["send"]
            if Path("receipt.log").read_text().splitlines() != [step["key"]]:
                sys.exit("Receipt missing or ambiguous. Manual review required.")
            print("Receipt verified. Reusing the external result.")
            await rt.reconcile(run.id, "send", "receipt-check", {"sent": True})
            print(await rt.result(run.id))


if __name__ == "__main__":
    asyncio.run(main())
