"""Single-instance private portal. No proxy routes, agent commands or inference."""
from . import turn_config
import hmac
import json
import os
import re
import secrets
import time
from collections import deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1]
TARGETS = json.loads((ROOT / "meshram/targets.json").read_text())
TARGETS["link"] = {"host":0,"guest":0}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
rooms = []
turn_owner = None
hits = deque()
roles = ("host", "guest")
clock = time.monotonic


def key():
    return secrets.token_urlsafe(24)


def check(condition, status=403):
    if not condition:
        raise HTTPException(status)


@app.middleware("http")
async def headers(request, call):
    response = await call(request)
    response.headers.update({"Cache-Control":"no-store", "Referrer-Policy":"no-referrer",
        "Content-Security-Policy":"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        "X-Content-Type-Options":"nosniff", "Permissions-Policy":"camera=(), microphone=(), geolocation=()"})
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "portal/index.html")


@app.get("/health")
def health():
    return {"ok":True}


@app.get("/assets/{name}")
def asset(name: str):
    check(name in ("portal.css", "portal.js"), 404)
    file = ROOT / "portal" / name
    check(file.is_file(), 404)
    return FileResponse(file)


def authorize(token, now):
    rooms[:] = [r for r in rooms if min(r["expiry"], *r["leases"].values()) > now]
    for room in rooms:
        for scope, value in room["keys"].items():
            if hmac.compare_digest(value, token):
                return room, scope
    raise HTTPException(403)


def metrics(data):
    allowed = {"available", "allocated", "rss", "peak", "disk", "mbps", "rtt", "tps", "layers", "tokens", "baseline"}
    check(set(data) <= allowed | {"phase", "os", "path", "match"}, 400)
    check(data.get("phase") in ("pairing", "connected", "loading", "ready", "paused", "failed", "blocked", "download", "stopped"), 400)
    check(data.get("os") in ("Linux","Windows","Darwin"), 400)
    check(data.get("path") in ("direct","relay"), 400)
    check(data.get("match") is None or type(data["match"]) is bool, 400)
    for k in allowed & data.keys():
        check(type(data[k]) in (float,int) and 0 <= data[k] <= 2**52, 400)
    return data


def device(data):
    cap = data.get("cap")
    check(data.get("consent") is True and type(cap) is int and (cap == 0 or 512 <= cap <= 4096), 400)
    return {"cap":cap}


@app.post("/api/{action}")
async def api(action: str, request: Request):
    now = clock()
    while hits and hits[0] < now - 60:
        hits.popleft()
    check(len(hits) < 600, 429)
    hits.append(now)
    check(request.headers.get("content-type") == "application/json")
    auth = request.headers.get("authorization","")
    check(auth.startswith("Bearer ") and 24 <= len(auth[7:]) <= 160 and auth.isascii())
    token = auth[7:]
    body = bytearray()
    async for chunk in request.stream():
        check(len(body)+len(chunk) <= 96000, 413)
        body.extend(chunk)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(400)
    check(type(data) is dict, 400)
    now = clock()
    if action == "create":
        admin = os.getenv("MESH_PORTAL_KEY","")
        check(len(admin) >= 32 and admin.isascii() and hmac.compare_digest(admin, token))
        rooms[:] = [r for r in rooms if min(r["expiry"], *r["leases"].values()) > now]
        check(len(rooms) < 6, 429)
        check(data.get("target") in tuple(TARGETS), 400)
        check(device(data)["cap"] >= TARGETS[data["target"]]["host"], 400)
        check((data["cap"] == 0) == (data["target"] == "link"),400)
        keys = {"host":key(), "join":secrets.token_urlsafe(18)}
        room = dict(keys=keys, leases={"host":now+330}, expiry=now+600, target=data["target"], host=device(data),
                    approved=False, signals={}, seen={}, samples={})
        rooms.append(room)
        return {"session":keys["host"], "invite":keys["join"]}
    room, scope = authorize(token, now)
    keys = room["keys"]
    if action == "join" and scope == "join":
        check(device(data)["cap"] >= TARGETS[room["target"]]["guest"], 400)
        check((data["cap"] == 0) == (room["target"] == "link"),400)
        room["guest"] = device(data)
        room["leases"]["guest"] = now+330
        del keys["join"]
        keys["guest"] = key()
        room["confirm"] = f"{secrets.randbelow(1000000):06}"
        return {"session":keys["guest"], "confirm":room["confirm"]}
    if action == "close" and scope in roles:
        rooms.remove(room)
        return {"closed":True}
    if action == "approve" and scope == "host":
        check("confirm" in room and not room["approved"])
        if data.get("confirm") != room.pop("confirm"):
            rooms.remove(room)
            raise HTTPException(403)
        room.update(approved=True, expiry=now+1800)
        for role in roles:
            keys["ticket-"+role] = key()
        return {"ok":True}
    if action == "view" and scope in roles:
        if data.get("active") is True:
            room["leases"][scope] = now+330
        samples = {k:v for k,v in room["samples"].items() if now-room["seen"][k] <= 15}
        return dict(approved=room["approved"], joined="guest" in room, role=scope,
                    remaining=int(room["expiry"]-now), target=room["target"], samples=samples,
                    cap=room[scope]["cap"], ticket=keys.get("ticket-"+scope))
    check(room["approved"])
    if action == "claim" and scope.startswith("ticket-"):
        role = scope[7:]
        del keys[scope]
        keys["agent-"+role] = key()
        return dict(role=role, target=room["target"], cap=room[role]["cap"], agent=keys["agent-"+role])
    check(scope.startswith("agent-"))
    role = scope[6:]
    other = "guest" if role == "host" else "host"
    if action == "turn":
        global turn_owner
        check(room["target"] == "link" and data.get("consent") is True)
        check(role not in room.get("issued",set()) and role not in room["signals"])
        try:
            config = json.loads(os.environ.get("MESH_LINK_TURN","null"))
        except (ValueError,RecursionError):
            config = None
        check(turn_config.valid(config),503)
        check(turn_owner is None or turn_owner == keys["host"],409)
        turn_owner = keys["host"]
        room.setdefault("issued",set()).add(role)
        return config
    if action == "signal":
        message = data.get("message")
        check(isinstance(message,str) and re.fullmatch("[A-Za-z0-9_=-]{80,95000}", message), 400)
        check(role not in room["signals"], 409)
        room["signals"][role] = message
        return {"ok":True}
    if action == "receive":
        result = room["signals"].get(other)
        if result:
            room["signals"][other] = None
        return {"message":result}
    if action == "beat":
        if not data:
            room["samples"].pop(role,None)
        if data:
            if room["target"] == "link":
                check(set(data) == {"phase","path","os","available","rss","disk","peak","rtt"}
                      and data["phase"] == "connected" and data["path"] == ("relay" if role in room.get("issued",set()) else "direct"),400)
            room["samples"][role] = metrics(data)
            room["seen"][role] = now
        return {"ok":True}
    raise HTTPException(403)
