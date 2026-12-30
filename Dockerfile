FROM python:3.12-bookworm AS builder
WORKDIR /build
COPY . .
RUN pip wheel --wheel-dir=/wheels ".[server]"

FROM python:3.12-slim-bookworm
COPY --from=builder /wheels /wheels
RUN pip install --no-index --find-links=/wheels "stepquarry[server]" --pre && rm -rf /wheels && useradd --uid 10001 -m runner && mkdir /data && chown runner /data
WORKDIR /app
COPY examples /app/examples
ENV SQ_DB=/data/stepquarry.db PYTHONDONTWRITEBYTECODE=1
USER runner
CMD ["uvicorn","examples.service:app","--host","0.0.0.0","--port","8000"]
