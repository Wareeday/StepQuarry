"""Interactive, offline tool approval with a fixed operation identity."""
import asyncio
from stepquarry import Blocked, Policy, Runtime, tool, workflow


@tool()
async def publish(ctx, message):
    print(message)
    return {"published": True}


@workflow(name="announcement")
async def announce(ctx, data):
    return await ctx.call(publish, step_id="publish", message=data)


async def main():
    async with Runtime(workflows=[announce]) as rt:
        run = await rt.submit(announce, input="Hello from StepQuarry",
                              policy=Policy(["publish"], ["publish"]))
        try:
            print(await rt.result(run.id))
        except Blocked:
            step = rt.get_run(run.id)["steps"]["publish"]
            print(step["name"], step["args"])
            if input("Approve? [y/N] ").strip().lower() == "y":
                await rt.approve(run.id, "publish", "local")
                print(await rt.result(run.id))
            else:
                await rt.reject(run.id, "publish", "local")


if __name__ == "__main__":
    asyncio.run(main())
