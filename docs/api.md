# Operator service

Install with `python -m pip install ".[server]"`. Set SQ_TOKEN to a randomly generated secret of at least 32 ASCII characters. Start the demo with `uvicorn examples.service:app --host 127.0.0.1` or `docker compose up --build`. Use a single worker. To serve your own workflows call create_app from stepquarry.server with a registry mapping public names to (workflow, policy, budget), token and RuntimeConfig.

```sh
curl -H "Authorization: Bearer $SQ_TOKEN" -H 'Content-Type: application/json' \
  -d '{"workflow":"invoices","request_id":"demo","input":[{"total_cents":550}]}' \
  http://127.0.0.1:8000/v1/runs
```

All routes require the bearer credential. The operator can read and modify all runs. Keep behind TLS, request limits and access controls. Never expose directly to untrusted callers.

| Route | Contract |
|---|---|
| POST /v1/runs | JSON as above. Returns 202 and id. Repeated matching requests return the original id. |
| GET /v1/runs/{id} | Snapshot including policy, usage, steps, status and optional result |
| GET /v1/runs/{id}/events | after is exclusive. limit defaults to 200, capped at 1000. follow=true opens SSE until pause or completion. |
| POST /v1/runs/{id}/cancel | Request cooperative cancellation |
| POST /v1/runs/{id}/resume | Requeue an eligible pause after decisions |
| GET /v1/approvals | Run IDs awaiting approval |
| POST /v1/approvals/{id}/decision | JSON with step string and approve boolean |
| POST /v1/effects/{id}/reconcile | JSON with step string and verified result object |
| GET /metrics | Prometheus run counts by state |
| GET /healthz and /readyz | Process and database probes |

Responses include 401 for invalid credentials, 404 for missing keys, 409 for conflicting state and 422 for validation errors. The id in every path is the run ID. Never send credentials inside run payloads.
