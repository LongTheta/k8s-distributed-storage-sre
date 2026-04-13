"""FastAPI API service for the distributed storage demo."""

import time
from contextlib import asynccontextmanager
from typing import Annotated

import redis
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import check_db_ready, get_simulated_replication_lag_seconds, init_engine
from app.logging_conf import configure_logging, get_logger
from app.metrics import (
    DB_REPLICATION_LAG_SECONDS,
    QUEUE_DEPTH,
    REQUEST_LATENCY,
    REQUESTS_TOTAL,
)

configure_logging("api")
log = get_logger(__name__)


def get_redis() -> redis.Redis:
    s = get_settings()
    return redis.from_url(s.redis_url, decode_responses=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_engine()
    log.info("api_start", msg="API starting")
    yield
    log.info("api_stop", msg="API shutting down")


app = FastAPI(title="Distributed Storage SRE API", lifespan=lifespan)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    path = request.url.path
    if path.startswith("/metrics"):
        return response
    status = str(response.status_code)
    method = request.method
    REQUEST_LATENCY.labels(method=method, path=path, status=status).observe(elapsed)
    REQUESTS_TOTAL.labels(method=method, path=path, status=status).inc()
    return response


def get_db_session():
    from app.db import SessionLocal

    init_engine()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_db_session)]


class RecordCreate(BaseModel):
    payload: str = Field(..., min_length=1, max_length=8192)


class RecordOut(BaseModel):
    id: int
    payload: str
    created_at: str


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready(r: redis.Redis = Depends(get_redis)):
    if not check_db_ready():
        raise HTTPException(status_code=503, detail="database not ready")
    try:
        r.ping()
    except RedisError:
        raise HTTPException(status_code=503, detail="redis not ready")
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    # Refresh gauges from live sources for scrape
    try:
        DB_REPLICATION_LAG_SECONDS.set(get_simulated_replication_lag_seconds())
    except Exception:
        DB_REPLICATION_LAG_SECONDS.set(-1)
    try:
        s = get_settings()
        r = redis.from_url(s.redis_url, decode_responses=True)
        QUEUE_DEPTH.set(r.llen(s.redis_queue_key))
    except Exception:
        QUEUE_DEPTH.set(-1)
    data = generate_latest()
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)


@app.post("/api/v1/records", response_model=RecordOut, status_code=201)
def create_record(body: RecordCreate, session: SessionDep):
    row = session.execute(
        text(
            "INSERT INTO storage_records (payload) VALUES (:p) "
            "RETURNING id, payload, created_at"
        ),
        {"p": body.payload},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=500, detail="insert failed")
    s = get_settings()
    r = redis.from_url(s.redis_url, decode_responses=True)
    r.lpush(s.redis_queue_key, str(row[0]))
    return RecordOut(
        id=row[0], payload=row[1], created_at=row[2].isoformat()
    )


@app.get("/api/v1/records/{record_id}", response_model=RecordOut)
def get_record(record_id: int, session: SessionDep):
    row = session.execute(
        text(
            "SELECT id, payload, created_at FROM storage_records WHERE id = :id"
        ),
        {"id": record_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    return RecordOut(
        id=row[0], payload=row[1], created_at=row[2].isoformat()
    )


@app.get("/api/v1/stats")
def stats(session: SessionDep):
    total = session.execute(
        text("SELECT COUNT(*) FROM storage_records")
    ).scalar_one()
    lag = get_simulated_replication_lag_seconds()
    return {"records_total": int(total), "simulated_replication_lag_s": lag}
