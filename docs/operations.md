# Operations and guarantees

## Ownership and persistence

Use one Runtime per database on one asyncio loop. A local file lock or PostgreSQL session advisory lock rejects a second coordinator. Use a dedicated local filesystem for SQLite and a dedicated database for PostgreSQL. Avoid session multiplexing, network filesystems, hard-linked paths and overlapping restore operations. The optional postgres extra accepts a PostgreSQL URI in RuntimeConfig.storage. Keep connection strings in a secret manager.

SQLite runs in WAL mode with synchronous FULL. Each transition updates the JSON snapshot and appends its journal event in one transaction. SQL work runs synchronously on the coordinator. Database latency directly affects throughput. Schema version 1 initializes on startup and refuses unknown versions. Keep aggregate JSON snapshots below 4 MiB including the final result and metadata. Store large bytes via stepquarry.artifacts.Artifacts(root).put(data) and read with get(key). Back up that directory separately.

At startup pass workflows=[...] to Runtime. Only queued and running runs with registered name/version pairs are recovered. Register old versions until their runs finish. A graceful shutdown drains active runs and leaves queued runs for restart. A failed coordinator or storage error requires investigation before resumption.

## External effects

| Tool class | Interrupted execution |
|---|---|
| PURE | Recompute within the attempt limit |
| READ_ONLY | Reissue within limits, accounting for possible charges |
| IDEMPOTENT | Reuse the same key while attempts remain, then review ambiguous results |
| NON_IDEMPOTENT (default) | Hold an unconfirmed write for review |

Declare effect classes on trusted tools. Retryable exceptions and timeouts trigger bounded jittered retries where permitted. Forward stable keys to services with an adequate retention window. A sent marker means dispatch was authorized, even if the process died before network I/O. Check the downstream receipt independently. Use reconcile(run_id, step_id, actor, result) only for a confirmed success. If the outcome remains unknown leave the record pending. If absence is confirmed, investigate and arrange a controlled replacement. Reconciliation can continue the workflow and dispatch subsequent tools. There is no general exactly-once guarantee.

Reusing a request_id with changed input, policy or workflow is rejected. Use JSON string keys and deterministic step IDs. A step fingerprint includes name, version, effect type and arguments. Version all behavioral changes. Replaying the journal never calls a model. Recovering execution re-enters the workflow, so keep branching deterministic and avoid detached tasks.

## Limits and failures

Use ctx.parallel to settle sibling calls. Bound fan-out in the application. max_workers bounds active runs and concurrently awaited tools. max_pending_tasks limits waiting runs. The deadline includes approval time. Budgets charge declared amounts for every attempt. Verify limits in the model client too. Timeouts cancel cooperative async code. Synchronous thread work may continue after timeout. For process=True define an importable top-level decorated function and run the application as a module. Timeouts terminate the direct child. Child processes share host privileges and may leave descendants or external requests running.

## Recovery exercise

1. Restrict access to the database directory and set a restrictive umask before launch.
2. Run stepquarry check, then stepquarry backup backup.db. Use a new destination.
3. Validate with stepquarry --db backup.db check. Archive SQLite snapshots with their matching artifacts.
4. Stop the coordinator. Restore to a fresh path and verify pending effects against the external system before enabling writes. A stale snapshot can miss later commits.
5. Review status with stepquarry list, stepquarry show RUN_ID and stepquarry replay RUN_ID. Protect output as sensitive data.

For PostgreSQL use the database operator's consistent snapshot and recovery procedure. Monitor review counts, disk usage, queue saturation and timeouts. No automatic journal pruning is enabled. For OpenTelemetry configure your tracer provider in the host and call stepquarry.telemetry.export_page(runtime, key, after). Save the returned cursor to avoid duplicate exports.
