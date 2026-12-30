"""All coordinator mutations run on one asyncio loop, without awaits inside transactions."""
import asyncio
import hashlib
import json
import random
import time
import uuid
from dataclasses import asdict
from types import SimpleNamespace

from . import _core
from .api import Blocked, Budget, Call, Effect, Policy, Retryable, RuntimeConfig
from .store import Store, encode

TERMINAL = {"completed", "failed", "cancelled", "rejected"}
PAUSED = {"approval", "review"}
FRESH, SENT, DONE, WAIT, UNKNOWN = range(5)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


class Context:
    def __init__(self, runtime, key):
        self.runtime = runtime
        self.key = key
        self.active = set()

    async def parallel(self, *calls):
        # Settle sibling effects before reporting a pause or failure.
        values = await asyncio.gather(*calls, return_exceptions=True)
        for value in values:
            if isinstance(value, BaseException):
                raise value
        return values

    async def call(self, tool, *, step_id, **args):
        if not isinstance(step_id, str) or not 0 < len(step_id) <= 256:
            raise ValueError("invalid step_id")
        if step_id in self.active:
            raise ValueError("duplicate active step")
        self.active.add(step_id)
        try:
            return await self._call(tool, step_id, args)
        finally:
            self.active.remove(step_id)

    async def _call(self, tool, sid, args):
        from .worker import invoke
        rt, key = self.runtime, self.key
        args = json.loads(encode(args))
        fingerprint = digest([tool.name, tool.version, tool.effect, args])
        previous = rt.get_run(key)["steps"].get(sid, {})
        if previous.get("state") == SENT:
            await asyncio.sleep(max(0, previous.get("retry_at", 0) - time.time()))
        while True:
            async with rt.slots:
                run = rt.get_run(key)
                if run["status"] != "running":
                    raise Blocked(key)
                policy = run["policy"]
                if tool.name not in policy["allowed_tools"]:
                    raise PermissionError(tool.name)
                steps = run["steps"]
                if sid not in steps:
                    steps[sid] = dict(name=tool.name, effect=tool.effect, fingerprint=fingerprint,
                                      args=args, attempts=0, key=digest([key, sid, fingerprint]),
                                      state=WAIT if tool.name in policy["approval_required"] else FRESH)
                step = steps[sid]
                if step["fingerprint"] != fingerprint:
                    raise ValueError("workflow changed a recorded step")
                unsafe = tool.effect == Effect.NON_IDEMPOTENT
                action = _core.decide(step["state"], unsafe, step["attempts"], tool.max_attempts)
                if (action == "exhausted" and step["state"] == SENT
                        and tool.effect == Effect.IDEMPOTENT):
                    action = "review"
                if action == "reuse":
                    return step["result"]
                if action in {"review", "wait"}:
                    if action == "review":
                        step["state"] = UNKNOWN
                    rt.store.save(run, "paused_step", step=sid, reason=action)
                    raise Blocked(sid)
                if action == "exhausted":
                    raise RuntimeError("attempt limit")
                usage = run["usage"]
                for field, amount in (("tool_calls", 1), ("tokens", tool.tokens),
                                      ("cost_micros", tool.cost_micros)):
                    usage[field] += amount
                    if usage[field] > run["budget"]["max_" + field]:
                        raise OverflowError(field)
                if time.time() >= run["deadline"]:
                    raise TimeoutError("deadline")
                step["attempts"] += 1
                step.pop("retry_at", None)
                step["state"] = SENT
                info = Call(key, sid, step["key"], step["attempts"])
                rt.store.save(run, "dispatch_intent", step=sid, attempt=info.attempt)
                try:
                    async with asyncio.timeout(tool.timeout):
                        value = json.loads(encode(await invoke(tool, info, args)))
                except BaseException as exc:
                    run = rt.get_run(key)
                    step = run["steps"][sid]
                    retryable = isinstance(exc, (TimeoutError, Retryable))
                    if unsafe or (tool.effect == Effect.IDEMPOTENT and
                                  (not retryable or info.attempt >= tool.max_attempts)):
                        step["state"] = UNKNOWN
                    rt.store.save(run, "interrupted", step=sid, error=type(exc).__name__)
                    if unsafe or not retryable:
                        raise
                    if info.attempt >= tool.max_attempts:
                        raise
                    delay = random.uniform(0, min(10, 0.05 * 2**info.attempt))
                    step["retry_at"] = time.time() + delay
                    rt.store.save(run, "retry", step=sid, delay=delay)
                else:
                    run = rt.get_run(key)
                    run["steps"][sid].update(state=DONE, result=value)
                    rt.store.save(run, "committed", step=sid)
                    return value
            await asyncio.sleep(delay)


class Runtime:
    def __init__(self, config=RuntimeConfig(), *, workflows=()):
        self.config = config
        self.queue = _core.create(config.max_pending_tasks, config.max_workers)
        self.slots = asyncio.Semaphore(config.max_workers)
        self.workflows = {}
        self.pending = {}
        self.tasks = {}
        self.number = 0
        self.closed = False
        for fn in workflows:
            self.register(fn)
        self.store = Store(config.storage)

    def register(self, fn):
        if self.workflows.setdefault(fn.identity, fn) is not fn:
            raise ValueError("workflow version already registered")
        return fn

    async def __aenter__(self):
        await self.recover()
        return self

    async def __aexit__(self, *_):
        await self.shutdown()

    def get_run(self, key):
        return self.store.get(key)

    def replay(self, key, after=0, limit=200):
        return self.store.events(key, after, limit)

    async def submit(self, fn, *, input, policy=Policy(), budget=Budget(),
                     request_id=None, priority=0):
        if self.closed:
            raise RuntimeError("closed")
        self.register(fn)
        if type(priority) is not int or abs(priority) > 1000000:
            raise ValueError("invalid priority")
        key = request_id if request_id is not None else uuid.uuid4().hex
        if not isinstance(key, str) or not 0 < len(key) <= 128:
            raise ValueError("invalid request id")
        spec = dict(workflow=list(fn.identity), input=input, policy=asdict(policy),
                    budget=asdict(budget), priority=priority)
        signature = digest(spec)
        try:
            existing = self.get_run(key)
        except KeyError:
            if len(self.pending) >= self.config.max_pending_tasks:
                raise OverflowError("queue full")
            run = dict(**spec, id=key, signature=signature, seq=0, steps={}, status="queued",
                       deadline=time.time()+budget.max_duration_seconds,
                       usage=dict(tool_calls=0, tokens=0, cost_micros=0))
            self.store.save(run, "submitted")
            self._schedule(run)
        else:
            if existing["signature"] != signature:
                raise ValueError("request id conflict")
        return SimpleNamespace(id=key)

    def _schedule(self, run):
        self.number += 1
        _core.operate(self.queue, 0, self.number, run["priority"])
        self.pending[self.number] = run["id"]
        self._pump()

    def _pump(self):
        while not self.closed and (number := _core.operate(self.queue, 1)):
            key = self.pending.pop(number)
            if self.get_run(key)["status"] in TERMINAL:
                _core.operate(self.queue, 2, number)
                continue
            task = asyncio.create_task(self._execute(key))
            self.tasks[key] = task
            task.add_done_callback(lambda t, n=number, k=key: self._finished(t, n, k))

    def _finished(self, task, number, key):
        self.tasks.pop(key, None)
        _core.operate(self.queue, 2, number)
        if not task.cancelled() and task.exception():
            asyncio.get_running_loop().call_exception_handler(
                dict(message="coordinator failure", exception=task.exception()))
        self._pump()

    async def _execute(self, key):
        run = self.get_run(key)
        run["status"] = "running"
        self.store.save(run, "started")
        error = None
        try:
            async with asyncio.timeout(max(0, run["deadline"] - time.time())):
                fn = self.workflows[tuple(run["workflow"])]
                value = await fn(Context(self, key), run["input"])
                encode(value)
        except (Exception, asyncio.CancelledError) as exc:
            error = type(exc).__name__
        run = self.get_run(key)
        states = [s["state"] for s in run["steps"].values()]
        for step in run["steps"].values():
            if step["state"] == SENT and step["effect"] == Effect.NON_IDEMPOTENT:
                step["state"] = UNKNOWN
        if any(step["state"] == UNKNOWN for step in run["steps"].values()):
            status = "review"
        elif error == "CancelledError":
            status = "cancelled"
        elif WAIT in states:
            status = "approval"
        elif error:
            status = "failed"
        else:
            status = "completed"
            run["result"] = value
        run.update(status=status, error=error)
        try:
            self.store.save(run, status)
        except ValueError:
            run.pop("result", None)
            run.update(status="failed", error="SnapshotTooLarge")
            self.store.save(run, "failed")

    async def recover(self):
        for key in self.store.ids("queued", "running"):
            run = self.get_run(key)
            if key in self.tasks or key in self.pending.values():
                continue
            if tuple(run["workflow"]) not in self.workflows:
                continue
            for s in run["steps"].values():
                if s["state"] == SENT and s["effect"] == Effect.NON_IDEMPOTENT:
                    s["state"] = UNKNOWN
            if any(s["state"] == UNKNOWN for s in run["steps"].values()):
                run["status"] = "review"
                self.store.save(run, "recovery_review")
            else:
                while len(self.pending) >= self.config.max_pending_tasks:
                    await asyncio.sleep(.01)
                self._schedule(run)

    async def result(self, key):
        while True:
            run = self.get_run(key)
            if run["status"] == "completed":
                return run["result"]
            if run["status"] in PAUSED:
                raise Blocked(run["status"])
            if run["status"] in TERMINAL:
                raise RuntimeError(run.get("error") or run["status"])
            if key not in self.tasks and key not in self.pending.values():
                raise RuntimeError("run has no worker, register its workflow and recover")
            if task := self.tasks.get(key):
                await asyncio.wait([task])
            else:
                await asyncio.sleep(.01)

    async def stream(self, key, after=0):
        while True:
            run = self.get_run(key)
            for entry in self.replay(key, after):
                after = entry["seq"]
                yield entry
            if after >= run["seq"] and run["status"] in TERMINAL | PAUSED:
                return
            await asyncio.sleep(.05)

    async def cancel(self, key):
        run = self.get_run(key)
        if run["status"] in TERMINAL or run["status"] == "review":
            raise ValueError("cannot cancel")
        if run["status"] == "running" and key not in self.tasks:
            raise ValueError("recover this run before cancellation")
        if key in self.tasks and run["status"] == "running":
            self.tasks[key].cancel()
            return
        run["status"] = "cancelled"
        self.store.save(run, "cancelled")
        if key in self.tasks:
            self.tasks[key].cancel()

    async def resume(self, key):
        run = self.get_run(key)
        if key in self.tasks and self.tasks[key].done():
            await asyncio.sleep(0)
            run = self.get_run(key)
        if run["status"] not in PAUSED or key in self.tasks:
            raise ValueError("not paused")
        if any(s["state"] in (UNKNOWN, WAIT) for s in run["steps"].values()):
            raise Blocked(key)
        if tuple(run["workflow"]) not in self.workflows:
            raise ValueError("missing workflow version")
        if self.closed or len(self.pending) >= self.config.max_pending_tasks:
            raise OverflowError("queue unavailable")
        run["status"] = "queued"
        self.store.save(run, "resumed")
        self._schedule(run)

    async def _decision(self, key, sid, actor, expected, action, value=None):
        run = self.get_run(key)
        step = run["steps"][sid]
        if not actor or run["status"] not in PAUSED or step["state"] != expected:
            raise ValueError("invalid decision")
        if action == "reject":
            if run["status"] == "review":
                raise ValueError("resolve unknown effects first")
            run["status"] = "rejected"
        elif action == "approve":
            step["state"] = FRESH
        else:
            step.update(state=DONE, result=value)
        states = {s["state"] for s in run["steps"].values()}
        if action != "reject" and UNKNOWN not in states:
            run["status"] = "approval" if WAIT in states else run["status"]
        self.store.save(run, action, step=sid, actor=actor)
        if action != "reject" and not states.intersection({WAIT, UNKNOWN}):
            await self.resume(key)

    async def approve(self, key, step, actor):
        await self._decision(key, step, actor, WAIT, "approve")

    async def reject(self, key, step, actor):
        await self._decision(key, step, actor, WAIT, "reject")

    async def reconcile(self, key, step, actor, result):
        await self._decision(key, step, actor, UNKNOWN, "reconcile", result)

    async def shutdown(self):
        if self.closed:
            return
        self.closed = True
        _core.operate(self.queue, 3)
        await asyncio.gather(*list(self.tasks.values()), return_exceptions=True)
        await asyncio.sleep(0)
        self.store.close()
