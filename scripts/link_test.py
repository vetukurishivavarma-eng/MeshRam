"""Foreground connection-only test. No application listeners or remote commands."""
import asyncio
import getpass
import hashlib
import json
import platform
import secrets
import shutil
import statistics
import threading
import time

import logging
from meshram import turn_config
from aiortc.rtcconfiguration import RTCIceTransportPolicy
import httpx
import psutil
from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
from cryptography.fernet import Fernet

ORIGIN = "https://meshram-private-portal-ty6z.onrender.com"
M = 1024**2


stage = "ticket or expiry"


class Stop(Exception):
    pass


def sample():
    free = psutil.virtual_memory().available
    rss = psutil.Process().memory_info().rss
    disk = shutil.disk_usage(".").free
    if free < 512*M or rss > 192*M or disk < 64*M:
        raise Stop(f"RAM free {free//M}/512 MiB required, process {rss//M}/192 MiB maximum, drive free {disk//M}/64 MiB required")
    return dict(available=free, rss=rss, disk=disk)


async def confirm():
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    def read():
        try:
            value = input("Compare by voice. Type MATCH: ")
        except EOFError:
            value = ""
        if not loop.is_closed():
            loop.call_soon_threadsafe(lambda: None if result.done() else result.set_result(value))
    threading.Thread(target=read, daemon=True).start()
    if await result != "MATCH":
        raise Stop("Identity declined")


def verify_candidates(sdp, relay):
    candidates = [line.split() for line in sdp.splitlines() if line.startswith("a=candidate:")]
    if not candidates or any(len(c)<8 or (c[7]=="relay")!=relay for c in candidates):
        raise Stop("ICE gathering failed or modes differ. Both peers must choose the same path.")


async def probe(pc, host, call, cipher, relay):
    global stage
    dc = pc.createDataChannel("link-only", negotiated=True, id=42)
    opened = asyncio.Event()
    dc.on("open", opened.set)
    pc.on("datachannel", lambda other: other.close())
    replies = asyncio.Queue(maxsize=2)
    count = 0

    @dc.on("message")
    def receive(data):
        nonlocal count
        count += 1
        if count > 10 or type(data) is not bytes or len(data) != 17:
            dc.close()
        elif data[:1] == b"?":
            dc.send(b"!"+data[1:])
        elif data[:1] == b"!" and not replies.full():
            replies.put_nowait(data)

    async def publish(binding):
        global stage
        stage = "ICE gathering (check relay credentials, port and network)"
        await pc.setLocalDescription(await (pc.createOffer() if host else pc.createAnswer()))
        desc = pc.localDescription
        verify_candidates(desc.sdp,relay)
        raw = json.dumps(["link-v1",desc.type,binding,desc.sdp]).encode()
        identity = hashlib.sha256(raw).hexdigest()
        print("Read by voice:",identity[:32],flush=True)
        await call("signal",dict(message=cipher.encrypt(raw).decode()))
        return identity

    async def accept(binding):
        global stage
        stage = "waiting for peer or expired invitation"
        while not (msg := (await call("receive"))["message"]):
            await asyncio.sleep(2)
        stage = "identity verification or expired session"
        raw = cipher.decrypt(msg.encode(), ttl=180)
        tag, kind, prior, sdp = json.loads(raw)
        if (tag,kind,prior) != ("link-v1","answer" if host else "offer",binding) or len(raw)>65536:
            raise Stop("Incorrect session")
        identity = hashlib.sha256(raw).hexdigest()
        print("Other session ID:",identity[:32],flush=True)
        verify_candidates(sdp,relay)
        await confirm()
        await call("beat")
        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp,type=kind))
        return identity

    if host:
        await accept(await publish(None))
    else:
        await publish(await accept(None))
    stage = "ICE/DTLS connection"
    await asyncio.wait_for(opened.wait(),45)
    pairs = [p for p in pc.sctp.transport.transport._connection.get_statistics() if p.selected]
    if not pairs or any((c.type=="relay")!=relay for p in pairs for c in (p.local_candidate,p.remote_candidate)):
        raise Stop("Unexpected ICE route. Stopped.")
    stage = "encrypted echo"
    times = []
    for _ in range(5):
        nonce = secrets.token_bytes(16)
        start = time.perf_counter()
        dc.send(b"?"+nonce)
        if await asyncio.wait_for(replies.get(),4) != b"!"+nonce:
            raise Stop("Invalid response")
        times.append((time.perf_counter()-start)*1000)
        await asyncio.sleep(.1)
    return round(statistics.median(times),3)


async def run(ticket, choice):
    global stage
    origin, token, key = ticket.split("|")
    if origin != ORIGIN:
        raise Stop("Wrong portal")
    cipher = Fernet(key.encode())
    async with httpx.AsyncClient(timeout=6,trust_env=False) as client:
        async def call(action, body=None):
            async with client.stream("POST",origin+"/api/"+action,json=body or {},
                                     headers={"Authorization":"Bearer "+token}) as r:
                if r.status_code != 200:
                    if action=="turn" and r.status_code in (409,503):
                        raise Stop("TURN unavailable, expired or assigned to another room.")
                    raise Stop("Room rejected, expired or revoked")
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf)>100000:
                        raise Stop("Invalid portal response")
                return json.loads(buf)
        claim = await call("claim")
        if claim["target"] != "link" or claim["role"] not in ("host","guest"):
            raise Stop("Use a fresh Link Test room")
        token = claim["agent"]
        relay = choice=="TURN"
        route = "relay" if relay else "direct"
        servers = [RTCIceServer(urls="stun:stun.l.google.com:19302")] if choice=="GOOGLE" else []
        policy = RTCIceTransportPolicy.ALL
        if relay:
            stage = "TURN authorization"
            cfg = await call("turn",{"consent":True})
            if not turn_config.valid(cfg):
                raise Stop("Unexpected or expired TURN configuration. Check clock.")
            servers = [RTCIceServer(urls=cfg["urls"],username=cfg["username"],credential=cfg["credential"])]
            policy = RTCIceTransportPolicy.RELAY
        pc = RTCPeerConnection(RTCConfiguration(iceServers=servers,iceTransportPolicy=policy))
        task = asyncio.create_task(probe(pc,claim["role"]=="host",call,cipher,relay))
        peak = 0
        finish = None
        try:
            while True:
                stats = sample()
                peak = max(peak,stats["rss"])
                if pc.connectionState in ("failed","closed","disconnected"):
                    raise Stop("ICE disconnected")
                if task.done():
                    rtt = task.result()
                    await call("beat",dict(stats,peak=peak,phase="connected",os=platform.system(),path=route,rtt=rtt))
                    if finish is None:
                        print(f"CONNECTION ONLY | {route} | 5 echoes | median RTT {rtt} ms | process peak sampled {peak/M:.1f} MiB",flush=True)
                        finish = time.monotonic()+25
                    if time.monotonic() >= finish:
                        await call("beat")
                        break
                else:
                    await call("beat")
                await asyncio.sleep(2)
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            await pc.close()


async def main(ticket, choice):
    async with asyncio.timeout(180):
        await run(ticket,choice)


def start():
    logging.disable(logging.CRITICAL)
    try:
        sample()
        ticket = getpass.getpass("Private Link Test ticket (hidden): ").strip()
        print("Your peer will see network addresses and device metrics. GOOGLE shares your IP with Google STUN for NAT discovery. LOCAL skips STUN.")
        print("TURN consents to Metered relaying encrypted test packets and seeing your address. Both choose TURN. No direct fallback.")
        choice = input("Type GOOGLE, LOCAL or TURN to connect: ")
        if choice in ("GOOGLE","LOCAL","TURN"):
            asyncio.run(main(ticket,choice))
    except Stop as e:
        raise SystemExit(str(e)) from None
    except (Exception,KeyboardInterrupt):
        raise SystemExit(f"Stopped during {stage}. Check time and network.") from None


if __name__ == "__main__":
    start()
