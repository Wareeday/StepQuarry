"""Optional single-operator HTTP interface. Workflows and policies come from the host."""
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from .api import Blocked, RuntimeConfig
from .runtime import Runtime
from .store import encode


class Submission(BaseModel):
    workflow: str
    input: dict | list
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")


class Decision(BaseModel):
    step: str
    approve: bool


class Receipt(BaseModel):
    step: str
    result: dict


def create_app(registry, token, config=RuntimeConfig()):
    if not token or len(token) < 32 or not token.isascii():
        raise ValueError("configure a strong ASCII bearer token")

    async def auth(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(401, "unauthorized")

    @asynccontextmanager
    async def lifespan(app):
        async with Runtime(config, workflows=[entry[0] for entry in registry.values()]) as runtime:
            app.state.rt = runtime
            yield

    app = FastAPI(lifespan=lifespan, dependencies=[Depends(auth)], docs_url=None,
                  redoc_url=None, openapi_url=None)

    async def invalid(request: Request, exc: Exception):
        return JSONResponse({"error": type(exc).__name__},
                            status_code=404 if isinstance(exc, KeyError) else 409)

    for error in (ValueError, KeyError, Blocked, OverflowError):
        app.add_exception_handler(error, invalid)

    @app.get("/healthz")
    async def health():
        return {"ok": True}

    @app.get("/readyz")
    async def ready():
        app.state.rt.store.sql("SELECT 1")
        return {"ready": True}

    @app.post("/v1/runs", status_code=202)
    async def submit(body: Submission):
        fn, policy, budget = registry[body.workflow]
        run = await app.state.rt.submit(fn, input=body.input, policy=policy, budget=budget,
                                        request_id=body.request_id)
        return {"id": run.id}

    @app.get("/v1/runs/{key}")
    async def get(key: str):
        return app.state.rt.get_run(key)

    @app.get("/v1/runs/{key}/events")
    async def events(key: str, after: int = 0, limit: int = 200, follow: bool = False):
        rt = app.state.rt
        rt.get_run(key)
        if not follow:
            return rt.replay(key, after, limit)

        async def stream():
            async for entry in rt.stream(key, after):
                yield f"data: {encode(entry)}\n\n"
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/v1/runs/{key}/cancel")
    async def cancel(key: str):
        await app.state.rt.cancel(key)
        return {"requested": True}

    @app.post("/v1/runs/{key}/resume")
    async def resume(key: str):
        await app.state.rt.resume(key)
        return {"resumed": True}

    @app.get("/v1/approvals")
    async def approvals():
        return app.state.rt.store.ids("approval")

    @app.post("/v1/approvals/{key}/decision")
    async def decision(key: str, body: Decision):
        rt = app.state.rt
        await (rt.approve if body.approve else rt.reject)(key, body.step, "operator")
        return {"recorded": True}

    @app.post("/v1/effects/{key}/reconcile")
    async def reconcile(key: str, body: Receipt):
        await app.state.rt.reconcile(key, body.step, "operator", body.result)
        return {"recorded": True}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics():
        counts = app.state.rt.store.sql("SELECT status,count(*) FROM sq_runs GROUP BY status")
        return "".join(f'stepquarry_runs{{status="{s}"}} {n}\n' for s, n in counts)

    return app
