# StepQuarry

[![CI](https://github.com/Wareeday/StepQuarry/actions/workflows/ci.yml/badge.svg)](https://github.com/Wareeday/StepQuarry/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

**What happens if an agent sends a request and crashes before recording the response?**
StepQuarry records an intent before dispatch. On restart it reuses completed results, gives repeatable operations a stable key and holds uncertain writes for review.

The 1.0.0rc1 candidate targets trusted, single-coordinator Python applications. A C++20 scheduler limits concurrent runs and orders pending work by priority. SQLite is the default. PostgreSQL is experimental.

[Recovery contract](docs/operations.md) · [HTTP API](docs/api.md) · [Contributing](CONTRIBUTING.md) · [Release gates](ROADMAP.md)

## Try it locally

Use CPython 3.11–3.13 with Python development headers and a C++20 compiler. The base install uses the Python standard library at runtime.

```sh
git clone https://github.com/Wareeday/StepQuarry.git
cd StepQuarry
python -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m examples.quickstart
stepquarry list
```

On Windows use `.venv\Scripts\Activate.ps1` in PowerShell. The quickstart adds two invoice totals and returns 550 cents. No model credentials are needed.

## Reproduce a crash

Use a fresh directory or checkout for the first trial. Run each command separately.

```sh
python -m examples.crash
python -m examples.crash
stepquarry replay invoice-42
stepquarry check
```

The first invocation intentionally exits with code 42 after a simulated service writes a receipt. The second verifies the receipt, reconciles the pending write and finishes. Inspect `receipt.log` for the single recorded operation. No payment service is involved.

## Add a tool

```python
import asyncio
from stepquarry import Effect, Policy, Runtime, tool, workflow

@tool(effect=Effect.PURE)
async def total(call, items):
    return sum(items)

@workflow(name="batch", version="1")
async def batch(ctx, data):
    return await ctx.call(total, step_id="total", items=data)

async def main():
    async with Runtime(workflows=[batch]) as rt:
        run = await rt.submit(batch, input=[11, 31], policy=Policy(["total"]))
        print(await rt.result(run.id))

asyncio.run(main())
```

Use `ctx.parallel` for independent calls. Give each logical operation a distinct, deterministic step ID. External clients that support deduplication should receive `call.idempotency_key`. Require approval with `Policy(["send"], ["send"])`. Try `python -m examples.approval` to see the decision flow.

## Execution model

```mermaid
flowchart TD
  App[Python workflow] --> Q[C++20 bounded priority queue]
  Q --> R[Async coordinator]
  R --> P{Policy and budget}
  P -->|Review| A[Operator decision]
  A --> R
  P -->|Allowed| J[(Snapshot and event journal)]
  J --> D{C++ recovery decision}
  D -->|Reuse| R
  D -->|Uncertain| A
  D -->|Dispatch| T[Trusted tool or child process]
  T -->|Commit result| J
```

- The runtime re-enters Python workflows from the beginning. Put external operations inside registered tools.
- The journal supports ordered replay and live streaming. Replay only reads records.
- Explicit budgets reserve declared maximum tokens and microdollars per attempt. Real provider usage depends on the client.
- The SDK includes adapters for MCP, LangGraph, Pydantic AI and asynchronous chat clients. Tests exercise adapters with offline doubles.
- The optional service provides authenticated run management, event streams and Prometheus metrics.

## Validate changes

```sh
python -m pip install ".[server,test]"
python -m unittest discover -v
python benchmarks/run.py
cmake -S . -B build/native
cmake --build build/native
ctest --test-dir build/native -C Debug --output-on-failure
```

See [local benchmark data](benchmarks/local.json) and [methodology](benchmarks/README.md). The native test also runs directly with a C++20 compiler. Contributions to recovery tests and real provider integrations are especially welcome.
