import asyncio
from stepquarry import Effect, Policy, Runtime, tool, workflow


@tool(effect=Effect.PURE)
async def extract(ctx, record):
    return record["total_cents"]


@workflow(name="invoices")
async def invoices(ctx, records):
    totals = await ctx.parallel(*(ctx.call(extract, step_id=str(i), record=r)
                                  for i, r in enumerate(records)))
    return {"total_cents": sum(totals)}


async def main():
    async with Runtime(workflows=[invoices]) as rt:
        run = await rt.submit(invoices, input=[{"total_cents": 300}, {"total_cents": 250}],
                              policy=Policy(("extract",)))
        print(await rt.result(run.id))


if __name__ == "__main__":
    asyncio.run(main())
