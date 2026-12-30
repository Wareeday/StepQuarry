# Release status

These are implementation milestones grouped in one candidate. They are not a historical list of published versions.

| Scope | Candidate coverage |
|---|---|
| 0.1 | C++20 bounded queue, priority ordering, slot tracking and recovery decisions |
| 0.2 | SQLite journal and atomic snapshots, version check and restart |
| 0.3 | Python workflow SDK, CLI, native wheel packaging |
| 0.4 | Stable effect keys, retry, review and receipt reconciliation |
| 0.5 | Approval, deny-by-default tools, declared cost and token budgets |
| 0.6 | Offline-tested wrappers for MCP, chat, LangGraph and Pydantic AI |
| 0.7 | Replay, SSE, Prometheus and optional OpenTelemetry journal export |
| 0.8 | Local child workers, single-operator API and experimental PostgreSQL backend |
| 0.9 | Crash tests, native stress test, CI matrix and benchmark harness |
| 1.0 | Candidate only. Release gates below remain open. |

## Before stable

- Verify the complete platform matrix, PostgreSQL, container startup and shutdown, and live provider compatibility.
- Complete leak/thread sanitizer runs, fuzzing, independent security review and 72-hour soak.
- Validate migrations, disk-full and power-loss behavior, pilot deployments and compatibility policy.
- Review provenance and signing, confirm package ownership, build portable wheels and publish approved artifacts.

Distributed worker leases, remote heartbeat supervision, hostile code isolation, multi-tenant authorization and automatic billing reconciliation are outside this candidate. PostgreSQL uses one active coordinator.
