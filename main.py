import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import asyncpg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from tg_parser import create_db_pool, load_env_file, run_parser_service

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"

load_env_file(BASE_DIR / ".env")

ALLOWED_ORIGINS = [
    o.strip().rstrip("/")
    for o in os.getenv("ALLOWED_ORIGINS", "*").split(",")
    if o.strip()
]
RUN_PARSER = os.getenv("RUN_PARSER", "false").lower() in ("1", "true", "yes")
VALID_STATUSES = {"active", "tracking", "archived"}


class TargetCreate(BaseModel):
    target_type: str = Field(..., min_length=1, max_length=64)
    description: Optional[str] = None
    source_channel: Optional[str] = "manual"
    status: Optional[str] = "active"
    location_name: Optional[str] = None
    location_id: Optional[int] = None
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    ttl_min: Optional[int] = Field(None, ge=1, le=1440)


def parse_geom(geom: Any) -> Any:
    if isinstance(geom, str):
        return json.loads(geom)
    return geom


def to_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.astimezone(timezone.utc).isoformat()


def format_target_row(
    row: asyncpg.Record,
    fallback_location_name: Optional[str] = None,
) -> Dict[str, Any]:
    keys = row.keys()
    loc_name = (
        row["location_name"]
        if "location_name" in keys
        else fallback_location_name
    )
    return {
        "id": row["id"],
        "target_type": row["target_type"],
        "description": row["description"],
        "source_channel": row["source_channel"],
        "location_id": row["location_id"],
        "location_name": loc_name,
        "status": row["status"],
        "seen_count": (
            int(row["seen_count"])
            if "seen_count" in keys and row["seen_count"] is not None
            else 1
        ),
        "geometry": parse_geom(row["geometry"]),
        "created_at": to_utc_iso(row["created_at"]),
        "updated_at": to_utc_iso(row["updated_at"]),
        "expires_at": to_utc_iso(row["expires_at"]) if "expires_at" in keys else None,
    }


@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.pool = await create_db_pool(min_size=1, max_size=10)
    application.state.parser_status = {
        "enabled": RUN_PARSER,
        "state": "disabled",
        "channels": [],
        "aliases": 0,
        "last_error": None,
        "last_event_at": None,
    }
    parser_task = None
    if RUN_PARSER:
        parser_task = asyncio.create_task(
            run_parser_service(application.state.pool, application.state.parser_status)
        )
    try:
        yield
    finally:
        if parser_task is not None:
            parser_task.cancel()
            await asyncio.gather(parser_task, return_exceptions=True)
        await application.state.pool.close()


app = FastAPI(title="Shield ZP Radar API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.api_route("/", methods=["GET", "HEAD"])
async def root(request: Request):
    if INDEX_FILE.is_file():
        headers = {"Cache-Control": "no-cache"}
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type="text/html; charset=utf-8",
                headers=headers,
            )
        return FileResponse(
            INDEX_FILE,
            media_type="text/html; charset=utf-8",
            headers=headers,
        )
    if request.method == "HEAD":
        return Response(status_code=200)
    return {
        "service": "Shield ZP Radar API",
        "status": "ok",
        "health": "/health",
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.api_route("/health", methods=["GET", "HEAD"])
async def health(request: Request):
    try:
        async with app.state.pool.acquire() as conn:
            loc_count = await conn.fetchval("SELECT COUNT(*) FROM locations;")
            active_count = await conn.fetchval(
                """
                SELECT COUNT(*) FROM targets
                WHERE status = 'active'
                  AND (expires_at IS NULL OR expires_at >= (NOW() AT TIME ZONE 'UTC'));
                """
            )
        if request.method == "HEAD":
            return Response(status_code=200)
        return {
            "status": "ok",
            "db": "ok",
            "locations": int(loc_count or 0),
            "active_targets": int(active_count or 0),
            "parser": app.state.parser_status,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"DB unavailable: {exc}")


@app.get("/locations", response_model=List[Dict[str, Any]])
async def get_locations():
    async with app.state.pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT id, name, region,
                   COALESCE(kind, 'place') AS kind,
                   ST_AsGeoJSON(geom)::json AS geometry
            FROM locations;
            """
        )
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "region": row["region"],
                "kind": row["kind"],
                "geometry": parse_geom(row["geometry"]),
            }
            for row in rows
        ]


@app.get("/targets", response_model=List[Dict[str, Any]])
async def get_targets(
    status: Optional[str] = None,
    include_expired: bool = Query(False),
):
    status_val = status.strip() if status and status.strip() else None
    async with app.state.pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT t.id, t.target_type, t.description, t.source_channel,
                   t.location_id, l.name AS location_name, t.status,
                   t.seen_count, t.expires_at,
                   ST_AsGeoJSON(t.geom)::json AS geometry,
                   t.created_at, t.updated_at
            FROM targets t
            LEFT JOIN locations l ON t.location_id = l.id
            WHERE ($1::text IS NULL OR t.status = $1)
              AND ($2::boolean = TRUE OR t.expires_at IS NULL OR t.expires_at >= (NOW() AT TIME ZONE 'UTC'))
            ORDER BY t.updated_at DESC, t.id DESC;
            """,
            status_val,
            include_expired,
        )
        return [format_target_row(row) for row in rows]


@app.post("/targets", status_code=201)
async def create_target(payload: TargetCreate):
    if (payload.lat is None) != (payload.lon is None):
        raise HTTPException(
            status_code=400,
            detail="Нужно передать обе координаты: и lat, и lon",
        )

    final_status = (payload.status or "active").strip().lower()
    if final_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Недопустимый status. Разрешены: {', '.join(sorted(VALID_STATUSES))}",
        )

    async with app.state.pool.acquire() as connection:
        try:
            resolved_location_id: Optional[int] = payload.location_id
            resolved_location_name: Optional[str] = (
                payload.location_name.strip() if payload.location_name else None
            )

            if payload.lat is not None and payload.lon is not None:
                lat = payload.lat
                lon = payload.lon
            elif payload.location_id is not None:
                loc_row = await connection.fetchrow(
                    """
                    SELECT id, name,
                           ST_X(geom::geometry) AS lon,
                           ST_Y(geom::geometry) AS lat
                    FROM locations
                    WHERE id = $1;
                    """,
                    payload.location_id,
                )
                if not loc_row:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Локация с id={payload.location_id} не найдена в таблице locations",
                    )
                resolved_location_id = loc_row["id"]
                resolved_location_name = loc_row["name"]
                lon = loc_row["lon"]
                lat = loc_row["lat"]
            elif resolved_location_name:
                loc_row = await connection.fetchrow(
                    """
                    SELECT id, name,
                           ST_X(geom::geometry) AS lon,
                           ST_Y(geom::geometry) AS lat
                    FROM locations
                    WHERE LOWER(TRIM(name)) = LOWER(TRIM($1))
                       OR name ILIKE '%' || $1 || '%'
                    ORDER BY (LOWER(TRIM(name)) = LOWER(TRIM($1))) DESC, LENGTH(name) ASC
                    LIMIT 1;
                    """,
                    resolved_location_name,
                )
                if not loc_row:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Локация '{resolved_location_name}' не найдена в таблице locations",
                    )
                resolved_location_id = loc_row["id"]
                resolved_location_name = loc_row["name"]
                lon = loc_row["lon"]
                lat = loc_row["lat"]
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Укажи location_name, location_id или пару lat и lon",
                )

            if payload.ttl_min is not None:
                row = await connection.fetchrow(
                    """
                    INSERT INTO targets (
                        target_type, description, source_channel, location_id,
                        geom, status, created_at, updated_at, seen_count, expires_at
                    )
                    VALUES (
                        $1, $2, $3, $4,
                        ST_SetSRID(ST_MakePoint($5, $6), 4326),
                        $7, (NOW() AT TIME ZONE 'UTC'), (NOW() AT TIME ZONE 'UTC'),
                        1, (NOW() AT TIME ZONE 'UTC') + make_interval(mins => $8)
                    )
                    RETURNING id, target_type, description, source_channel, location_id,
                              status, seen_count, expires_at,
                              ST_AsGeoJSON(geom)::json AS geometry,
                              created_at, updated_at;
                    """,
                    payload.target_type.strip(),
                    payload.description.strip() if payload.description else "",
                    payload.source_channel.strip() if payload.source_channel else "manual",
                    resolved_location_id,
                    lon,
                    lat,
                    final_status,
                    payload.ttl_min,
                )
            else:
                row = await connection.fetchrow(
                    """
                    INSERT INTO targets (
                        target_type, description, source_channel, location_id,
                        geom, status, created_at, updated_at, seen_count
                    )
                    VALUES (
                        $1, $2, $3, $4,
                        ST_SetSRID(ST_MakePoint($5, $6), 4326),
                        $7, (NOW() AT TIME ZONE 'UTC'), (NOW() AT TIME ZONE 'UTC'), 1
                    )
                    RETURNING id, target_type, description, source_channel, location_id,
                              status, seen_count, expires_at,
                              ST_AsGeoJSON(geom)::json AS geometry,
                              created_at, updated_at;
                    """,
                    payload.target_type.strip(),
                    payload.description.strip() if payload.description else "",
                    payload.source_channel.strip() if payload.source_channel else "manual",
                    resolved_location_id,
                    lon,
                    lat,
                    final_status,
                )
        except asyncpg.PostgresError as exc:
            raise HTTPException(status_code=400, detail=f"Ошибка БД: {exc}")

        return format_target_row(row, fallback_location_name=resolved_location_name)


@app.delete("/targets/expired")
async def clear_expired_targets():
    async with app.state.pool.acquire() as connection:
        result = await connection.execute(
            """
            DELETE FROM targets
            WHERE expires_at IS NOT NULL
              AND expires_at < (NOW() AT TIME ZONE 'UTC');
            """
        )
        return {"status": "cleaned", "result": result}


@app.delete("/targets/{target_id}")
async def delete_target(target_id: int):
    async with app.state.pool.acquire() as connection:
        result = await connection.execute("DELETE FROM targets WHERE id = $1;", target_id)
        if result == "DELETE 0":
            raise HTTPException(status_code=404, detail="Цель не найдена")
        return {"deleted_id": target_id}


@app.delete("/targets")
async def clear_targets():
    async with app.state.pool.acquire() as connection:
        result = await connection.execute("DELETE FROM targets;")
        return {"status": "cleared", "result": result}
