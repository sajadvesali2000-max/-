from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "vesaworld.sqlite3")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

MAX_PLAYERS = 24
MAX_BLOCKS = 6000
WORLD_LIMIT = 70
MAX_MESSAGE_BYTES = 8192
MAX_CHAT_LENGTH = 180
BLOCK_KINDS = {"grass", "stone", "wood", "brick", "glass", "sand", "planks"}
SKINS = {
    "ocean": 0x397DA8, "forest": 0x477B50, "royal": 0x7653A6,
    "sunset": 0xC36D42, "rose": 0xB65F79, "gold": 0xB18A3D,
    "violet": 0x5367A8,
}

# SQLite is convenient for a hobby deployment. Render's free filesystem is ephemeral.
db = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=10)
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute("PRAGMA foreign_keys=ON")
db.execute("PRAGMA busy_timeout=10000")
db.execute("""
CREATE TABLE IF NOT EXISTS world_blocks (
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    z INTEGER NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY (x, y, z)
)
""")
db.commit()

db_lock = asyncio.Lock()
room_lock = asyncio.Lock()
players: dict[str, dict[str, Any]] = {}
sockets: dict[str, WebSocket] = {}

app = FastAPI(title="VESAWORLD", version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def clean_name(value: Any) -> str:
    value = str(value or "")
    value = re.sub(r"[<>\x00-\x1f\x7f]", "", value)
    return " ".join(value.split())[:18] or "دانش‌آموز"


def clean_chat(value: Any) -> str:
    value = str(value or "")
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)
    return " ".join(value.split())[:MAX_CHAT_LENGTH]


def finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def public_player(player: dict[str, Any]) -> dict[str, Any]:
    return {key: player[key] for key in ("id", "name", "skin", "color", "x", "y", "z", "yaw", "walk", "voice")}


async def send_safe(ws: WebSocket, payload: dict[str, Any]) -> bool:
    try:
        await ws.send_json(payload)
        return True
    except Exception:
        return False


async def broadcast(payload: dict[str, Any], exclude: str | None = None) -> None:
    async with room_lock:
        targets = [(pid, ws) for pid, ws in sockets.items() if pid != exclude]
    if not targets:
        return
    results = await asyncio.gather(*(send_safe(ws, payload) for _, ws in targets), return_exceptions=True)
    failed = [targets[i][0] for i, result in enumerate(results) if result is not True]
    if failed:
        async with room_lock:
            for pid in failed:
                sockets.pop(pid, None)
                players.pop(pid, None)


def origin_allowed(origin: str | None) -> bool:
    allowed = {item.strip().rstrip("/") for item in os.getenv("ALLOWED_ORIGINS", "").split(",") if item.strip()}
    # Optional: set ALLOWED_ORIGINS to your exact https://your-service.onrender.com origin.
    return not allowed or (origin is not None and origin.rstrip("/") in allowed)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), payment=()"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "connect-src 'self' ws: wss: https://cdn.jsdelivr.net; object-src 'none'; "
        "base-uri 'self'; frame-ancestors 'none'"
    )
    return response


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "app": "VESAWORLD", "version": "2.0.0"}


@app.get("/api/world")
async def world_info():
    async with db_lock:
        count = db.execute("SELECT COUNT(*) FROM world_blocks").fetchone()[0]
    async with room_lock:
        online = len(players)
    return {"name": "VESAWORLD", "online": online, "saved_blocks": count}


@app.get("/api/config")
async def game_config():
    ice_servers: list[dict[str, Any]] = [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": "stun:stun.cloudflare.com:3478"},
    ]
    turn_url = os.getenv("TURN_URL", "").strip()
    turn_user = os.getenv("TURN_USERNAME", "").strip()
    turn_password = os.getenv("TURN_CREDENTIAL", "").strip()
    if turn_url and turn_user and turn_password:
        ice_servers.append({"urls": turn_url, "username": turn_user, "credential": turn_password})
    return JSONResponse({"iceServers": ice_servers, "turnConfigured": len(ice_servers) > 2})


@app.websocket("/ws")
async def game_socket(ws: WebSocket, name: str = "دانش‌آموز", skin: str = "ocean"):
    if not origin_allowed(ws.headers.get("origin")):
        await ws.close(code=1008, reason="Origin not allowed")
        return
    async with room_lock:
        if len(players) >= MAX_PLAYERS:
            await ws.close(code=1013, reason="Room is full")
            return

    await ws.accept()
    pid = uuid.uuid4().hex
    skin = skin if skin in SKINS else "ocean"
    now = time.monotonic()
    player: dict[str, Any] = {
        "id": pid, "name": clean_name(name), "skin": skin, "color": SKINS[skin],
        "x": 0.0, "y": 0.0, "z": 8.0, "yaw": 0.0, "walk": False, "voice": False,
        "last_state": now, "last_chat": 0.0, "last_build": 0.0, "last_message": 0.0,
    }
    async with room_lock:
        existing = [public_player(item) for item in players.values()]
        players[pid] = player
        sockets[pid] = ws
    async with db_lock:
        rows = db.execute("SELECT x,y,z,kind FROM world_blocks ORDER BY y,x,z LIMIT ?", (MAX_BLOCKS,)).fetchall()
    await send_safe(ws, {
        "type": "welcome", "id": pid, "players": existing, "maxPlayers": MAX_PLAYERS,
        "blocks": [{"x": r[0], "y": r[1], "z": r[2], "kind": r[3]} for r in rows],
    })
    await broadcast({"type": "player_joined", "player": public_player(player)}, exclude=pid)

    try:
        while True:
            raw = await ws.receive_text()
            if len(raw.encode("utf-8", errors="ignore")) > MAX_MESSAGE_BYTES:
                await ws.close(code=1009, reason="Message too large")
                break
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            current = time.monotonic()
            if current - player["last_message"] < 0.025:
                continue
            player["last_message"] = current
            kind = data.get("type")

            if kind == "state":
                x, y, z, yaw = (finite_number(data.get(key)) for key in ("x", "y", "z", "yaw"))
                if None in (x, y, z, yaw):
                    continue
                if abs(x) > WORLD_LIMIT or abs(z) > WORLD_LIMIT or not 0 <= y <= 18:
                    continue
                elapsed = max(0.05, min(current - player["last_state"], 1.5))
                horizontal = math.hypot(x - player["x"], z - player["z"])
                vertical = abs(y - player["y"])
                if horizontal > 13.0 * elapsed + 0.9 or vertical > 12.0 * elapsed + 0.9:
                    continue
                player.update({
                    "x": x, "y": y, "z": z,
                    "yaw": ((yaw + math.pi) % (2 * math.pi)) - math.pi,
                    "walk": bool(data.get("walk")), "last_state": current,
                })
                await broadcast({
                    "type": "state", "id": pid, "x": x, "y": y, "z": z,
                    "yaw": player["yaw"], "walk": player["walk"],
                }, exclude=pid)

            elif kind == "chat":
                if current - player["last_chat"] < 0.8:
                    continue
                player["last_chat"] = current
                message = clean_chat(data.get("text"))
                if message:
                    await broadcast({"type": "chat", "id": pid, "name": player["name"], "text": message})

            elif kind in {"block_place", "block_remove"}:
                if current - player["last_build"] < 0.12:
                    continue
                player["last_build"] = current
                if kind == "block_place":
                    block = data.get("block")
                    if not isinstance(block, dict):
                        continue
                    try:
                        bx, by, bz = int(block.get("x")), int(block.get("y")), int(block.get("z"))
                    except (TypeError, ValueError, OverflowError):
                        continue
                    block_kind = block.get("kind")
                    if block_kind not in BLOCK_KINDS or not (-WORLD_LIMIT <= bx <= WORLD_LIMIT) or not (0 <= by <= 24) or not (-WORLD_LIMIT <= bz <= WORLD_LIMIT):
                        continue
                    distance = math.sqrt((player["x"]-bx)**2 + (player["y"]+1-(by+0.5))**2 + (player["z"]-bz)**2)
                    if distance > 7.0 or (abs(player["x"]-bx) < 0.8 and abs(player["z"]-bz) < 0.8 and by < player["y"]+2.0):
                        continue
                    async with db_lock:
                        count = db.execute("SELECT COUNT(*) FROM world_blocks").fetchone()[0]
                        if count >= MAX_BLOCKS:
                            continue
                        cur = db.execute("INSERT OR IGNORE INTO world_blocks(x,y,z,kind) VALUES(?,?,?,?)", (bx,by,bz,block_kind))
                        db.commit()
                        inserted = cur.rowcount > 0
                    if inserted:
                        await broadcast({"type": "block_place", "block": {"x": bx, "y": by, "z": bz, "kind": block_kind}})
                else:
                    try:
                        bx, by, bz = int(data.get("x")), int(data.get("y")), int(data.get("z"))
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if not (-WORLD_LIMIT <= bx <= WORLD_LIMIT) or not (0 <= by <= 24) or not (-WORLD_LIMIT <= bz <= WORLD_LIMIT):
                        continue
                    distance = math.sqrt((player["x"]-bx)**2 + (player["y"]+1-(by+0.5))**2 + (player["z"]-bz)**2)
                    if distance > 7.0:
                        continue
                    async with db_lock:
                        cur = db.execute("DELETE FROM world_blocks WHERE x=? AND y=? AND z=?", (bx,by,bz))
                        db.commit()
                        removed = cur.rowcount > 0
                    if removed:
                        await broadcast({"type": "block_remove", "x": bx, "y": by, "z": bz})

            elif kind == "voice_state":
                player["voice"] = bool(data.get("enabled"))
                await broadcast({"type": "voice_state", "id": pid, "enabled": player["voice"]}, exclude=pid)

            elif kind == "signal":
                target, signal = data.get("to"), data.get("signal")
                if not isinstance(target, str) or not isinstance(signal, dict):
                    continue
                if not set(signal).issubset({"description", "candidate"}):
                    continue
                if len(json.dumps(signal, separators=(",", ":"), ensure_ascii=False)) > 12000:
                    continue
                async with room_lock:
                    target_socket = sockets.get(target)
                if target_socket is not None and target != pid:
                    await send_safe(target_socket, {"type": "signal", "from": pid, "signal": signal})

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        print(f"WebSocket session closed ({pid}): {type(exc).__name__}")
    finally:
        async with room_lock:
            sockets.pop(pid, None)
            players.pop(pid, None)
        await broadcast({"type": "player_left", "id": pid})
