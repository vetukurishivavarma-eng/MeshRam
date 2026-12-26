"""Single-process rendezvous. Only opaque one-time messages, no inference traffic."""
import asyncio
import hmac
import os
import secrets
import time
from collections import deque

from fastapi import FastAPI, HTTPException, Request

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
rooms = {}
hits = deque()
TTL = 300
MAX = 96000


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/v1/{action}")
async def exchange(action: str, request: Request):
    now = time.monotonic()
    while hits and hits[0] <= now - 60:
        hits.popleft()
    if len(hits) >= 600:
        raise HTTPException(429)
    hits.append(now)
    if request.headers.get("origin") or request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(403)
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not 32 <= len(auth[7:]) <= 200 or not auth.isascii():
        raise HTTPException(403)
    token = auth[7:]
    body = bytearray()
    async with asyncio.timeout(10):
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX:
                raise HTTPException(413)
            body.extend(chunk)
    if not body.isascii():
        raise HTTPException(400)
    now = time.monotonic()
    for key, room in list(rooms.items()):
        if room["until"] <= now:
            del rooms[key]
    if action == "create":
        key = os.environ.get("MESH_ROOM_KEY", "")
        if len(key) < 32 or not hmac.compare_digest(token.encode(), key.encode()):
            raise HTTPException(403)
        if len(rooms) >= 12:
            raise HTTPException(429)
        if not body:
            raise HTTPException(400)
        guest, owner = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        rooms[guest] = dict(owner=owner, until=now + TTL, offer=bytes(body), answer=None)
        return dict(guest=guest, owner=owner)
    if action == "poll":
        for key, room in rooms.items():
            if hmac.compare_digest(room["owner"], token):
                answer = room["answer"]
                if answer:
                    del rooms[key]
                return {"answer": answer}
    room = rooms.get(token)
    if room and action == "join" and room["offer"]:
        ticket = secrets.token_urlsafe(32)
        offer, room["offer"] = room["offer"], None
        room["ticket"] = ticket
        return dict(offer=offer, ticket=ticket)
    if action == "answer" and body:
        for room in rooms.values():
            if hmac.compare_digest(room.get("ticket", ""), token):
                del room["ticket"]
                room["answer"] = bytes(body)
                return {"ok": True}
    raise HTTPException(404, "Invalid, used or expired invitation")
