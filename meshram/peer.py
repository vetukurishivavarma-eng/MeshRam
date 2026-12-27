"""One ephemeral WebRTC session, two fixed TLS endpoints. Manual private signaling."""
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

from aiortc.rtcconfiguration import RTCIceTransportPolicy
from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription

LOCAL = "127.0.0.1"
CHUNK = 16384
WINDOW = 32


def digest(data):
    return hashlib.sha256(data).hexdigest()


def approve(data, expected, role, reply_to):
    if len(data) > 65536 or digest(data) != expected:
        raise ValueError("session fingerprint mismatch")
    msg = json.loads(data)
    if msg["type"] != role or msg["reply_to"] != reply_to or abs(time.time() - msg["created"]) > 300:
        raise ValueError("wrong or stale invitation")
    return RTCSessionDescription(sdp=msg["sdp"], type=role)


class Bridge:
    def __init__(self, pc, offer, limit):
        self.pc, self.offer, self.limit = pc, offer, limit
        self.tx = self.rx = 0
        self.tasks = set()
        self.done = asyncio.Event()
        self.ready = asyncio.Event()
        self.label = "node" if offer else "tunnel"

    def count(self, size, sent):
        if self.tx + self.rx + size > self.limit:
            self.done.set()
            raise ConnectionError("session byte limit")
        if sent:
            self.tx += size
        else:
            self.rx += size

    def remote(self, channel):
        if channel.label != self.label or len(self.tasks) >= 12:
            channel.close()
            return
        self.start(channel, None)

    def local(self, reader, writer):
        if len(self.tasks) >= 12 or self.pc.connectionState != "connected":
            writer.close()
            return
        label = "tunnel" if self.offer else "node"
        self.start(self.pc.createDataChannel(label), (reader, writer))

    def start(self, channel, streams):
        queue = asyncio.Queue(WINDOW + 1)
        credit = asyncio.BoundedSemaphore(WINDOW)
        opened = asyncio.Event()
        channel.on("open", opened.set)

        @channel.on("message")
        def receive(data):
            try:
                if data == "ack":
                    credit.release()
                elif isinstance(data, bytes) and 0 < len(data) <= CHUNK:
                    self.count(len(data), False)
                    queue.put_nowait(data)
                else:
                    channel.close()
            except (ValueError, asyncio.QueueFull, ConnectionError):
                channel.close()

        async def splice():
            writer = streams[1] if streams else None
            try:
                if streams:
                    await asyncio.wait_for(opened.wait(), 15)
                    reader = streams[0]
                else:
                    reader, writer = await asyncio.open_connection(LOCAL, 7861 if self.offer else 50053)

                async def upstream():
                    while True:
                        await credit.acquire()
                        data = await reader.read(CHUNK)
                        if not data:
                            while channel.bufferedAmount:
                                await asyncio.sleep(.01)
                            return
                        self.count(len(data), True)
                        channel.send(data)

                async def downstream():
                    while True:
                        writer.write(await queue.get())
                        await writer.drain()
                        channel.send("ack")

                pair = [asyncio.create_task(fn()) for fn in (upstream, downstream)]
                try:
                    await asyncio.wait(pair, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in pair:
                        task.cancel()
                    await asyncio.gather(*pair, return_exceptions=True)
            except (OSError, TimeoutError):
                pass
            finally:
                if writer:
                    writer.close()
                channel.close()

        task = asyncio.create_task(splice())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        channel.on("close", task.cancel)


async def run(a, signal=None, ready=None):
    servers = []
    if getattr(a, "stun", None):
        servers.append(RTCIceServer(urls=a.stun))
    if a.ice:
        path = Path(a.ice)
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise ValueError("use chmod 600 on ICE configuration")
        for item in json.loads(path.read_text()):
            if not item["urls"].startswith(("stun:", "turn:", "turns:")):
                raise ValueError("invalid ICE URL")
            if item["urls"].startswith("turn") and not (item.get("username") and item.get("credential")):
                raise ValueError("TURN requires authentication")
            servers.append(RTCIceServer(**item))
    if a.relay_only and not any(s.urls.startswith("turn") for s in servers):
        raise ValueError("--relay-only requires an authenticated TURN server")
    policy = RTCIceTransportPolicy.RELAY if a.relay_only else RTCIceTransportPolicy.ALL
    pc = RTCPeerConnection(RTCConfiguration(iceServers=servers, iceTransportPolicy=policy))
    offer = a.role == "coordinator"
    bridge = Bridge(pc, offer, a.limit_mib * 2**20)
    pc.on("datachannel", bridge.remote)

    @pc.on("connectionstatechange")
    def changed():
        if pc.connectionState in ("failed", "closed", "disconnected"):
            bridge.done.set()
            bridge.ready.set()
        elif pc.connectionState == "connected":
            bridge.ready.set()

    async def publish(reply_to):
        await pc.setLocalDescription(await (pc.createOffer() if offer else pc.createAnswer()))
        desc = pc.localDescription
        if "a=candidate:" not in desc.sdp:
            raise RuntimeError("no ICE candidates")
        data = json.dumps(dict(type=desc.type, sdp=desc.sdp, created=time.time(), reply_to=reply_to)).encode()
        if signal:
            print("Read this session ID to your friend by voice:", digest(data)[:32], flush=True)
            await signal.publish(data)
        else:
            with open(a.out, "xb", opener=lambda p, f: os.open(p, f, 0o600)) as f:
                f.write(data)
            print("My session SHA256", digest(data), flush=True)
        return digest(data)

    async def accept(reply_to):
        if signal:
            data = await signal.receive()
            expected = digest(data)
            print("Other session ID:", expected[:32], flush=True)
            if await asyncio.to_thread(input, "Does this match the ID read by your friend? Type MATCH: ") != "MATCH":
                raise ValueError("Session rejected")
        else:
            expected = await asyncio.to_thread(input, "Confirm trusted peer by entering their independently verified SHA256: ")
            with open(a.incoming, "rb") as f:
                data = f.read(65537)
        desc = approve(data, expected.strip().lower(), "answer" if offer else "offer", reply_to)
        await pc.setRemoteDescription(desc)
        return digest(data)

    try:
        pc.createDataChannel("bootstrap", negotiated=True, id=42)
        if offer:
            await accept(await publish(None))
        else:
            await publish(await accept(None))
        await asyncio.wait_for(bridge.ready.wait(), 60)
        if bridge.done.is_set():
            raise ConnectionError("ICE/DTLS failed")
        # Pinned aiortc/aioice expose selected pairs only via internal diagnostics.
        pairs = [p for p in pc.sctp.transport.transport._connection.get_statistics() if p.selected]
        if not pairs:
            raise ConnectionError("no selected ICE pair")
        path = "relay" if any("relay" in (p.local_candidate.type, p.remote_candidate.type) for p in pairs) else "direct"
        async with await asyncio.start_server(bridge.local, LOCAL, 50052 if offer else 17861):
            print("Connected", path, flush=True)
            if signal is not None:
                signal.path = path
            if ready:
                ready.set()
            async with asyncio.timeout(a.minutes * 60):
                while not bridge.done.is_set():
                    try:
                        await asyncio.wait_for(bridge.done.wait(), 10)
                    except TimeoutError:
                        print("Payload bytes sent", bridge.tx, "received", bridge.rx, flush=True)
    finally:
        for task in list(bridge.tasks):
            task.cancel()
        await asyncio.gather(*bridge.tasks, return_exceptions=True)
        await pc.close()
        print("Final payload bytes sent", bridge.tx, "received", bridge.rx)
