"""Run trusted functions inline or in a disposable Python interpreter."""
import asyncio
import importlib
import inspect
import json
import sys
from dataclasses import asdict

from .api import Call, Retryable, Tool
from .store import encode


async def local(fn, call, args):
    if inspect.iscoroutinefunction(fn):
        return await fn(call, **args)
    return await asyncio.to_thread(fn, call, **args)


async def invoke(tool, call, args):
    if not tool.process:
        return await local(tool.fn, call, args)
    fn = tool.fn
    if fn.__module__ == "__main__" or fn.__qualname__ != fn.__name__:
        raise ValueError("process tools must be importable module functions")
    payload = encode([fn.__module__, fn.__name__, asdict(call), args]).encode()
    child = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "stepquarry.worker", stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        data, _ = await child.communicate(payload)
    finally:
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
            await child.wait()
    if child.returncode == 75:
        raise Retryable("worker requested retry")
    if child.returncode:
        raise RuntimeError("worker exited unexpectedly")
    return json.loads(data)


if __name__ == "__main__":
    module, name, call, args = json.load(sys.stdin)
    output, sys.stdout = sys.stdout, sys.stderr
    entry = getattr(importlib.import_module(module), name)
    if not isinstance(entry, Tool) or not entry.process:
        raise ValueError("unregistered process tool")
    try:
        output.write(encode(asyncio.run(local(entry.fn, Call(**call), args))))
    except Retryable:
        sys.exit(75)
