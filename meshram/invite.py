"""Private invitation launcher. The owner chooses the endpoint locally."""
import asyncio
import getpass
import os
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

import httpx
from cryptography.fernet import Fernet, InvalidToken

from . import peer
from .__main__ import run_coordinator, run_worker


def endpoint(value):
    if value and not re.fullmatch(r"(?:https://[a-zA-Z0-9.-]+|http://127\.0\.0\.1)(?::[0-9]{1,5})?", value):
        raise ValueError("Use a trusted HTTPS origin or leave blank.")
    return value


class Invitation:
    def __init__(self, host, url, client):
        self.host, self.url, self.client = host, endpoint(url), client
        self.key = Fernet.generate_key() if host else None

    async def request(self, action, token, data=b""):
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
        async with self.client.stream("POST", self.url + "/v1/" + action, headers=headers, content=data) as r:
            if r.status_code != 200:
                raise ValueError(f"Room request refused ({r.status_code}). Check the key or create a fresh room.")
            result = bytearray()
            async for chunk in r.aiter_bytes():
                result.extend(chunk)
                if len(result) > 100000:
                    raise ValueError("Room response too large")
            import json
            return json.loads(result)

    async def publish(self, data):
        message = Fernet(self.key).encrypt(data)
        if self.url:
            if self.host:
                token = await asyncio.to_thread(getpass.getpass, "Private room creation key: ")
                result = await self.request("create", token, message)
                self.owner = result["owner"]
                message = result["guest"].encode()
            else:
                await self.request("answer", self.ticket, message)
                return
        if self.host:
            print("Private invitation:", "MR2." + self.key.decode() + "." + message.decode(), flush=True)
        else:
            print("Private reply:", message.decode(), flush=True)

    async def receive(self):
        if not self.host:
            invite = (await asyncio.to_thread(input, "Paste private invitation: ")).strip()
            if len(invite) > 97000 or not invite.startswith("MR2."):
                raise ValueError("Invalid invitation")
            _, key, message = invite.split(".")
            self.key = key.encode()
            cipher = Fernet(self.key)
            if self.url:
                if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", message):
                    raise ValueError("Select the same connection method as the host.")
                result = await self.request("join", message)
                self.ticket, message = result["ticket"], result["offer"]
        elif self.url:
            cipher = Fernet(self.key)
            async with asyncio.timeout(300):
                while True:
                    message = (await self.request("poll", self.owner))["answer"]
                    if message:
                        break
                    await asyncio.sleep(2)
        else:
            cipher = Fernet(self.key)
            message = (await asyncio.to_thread(input, "Paste private reply: ")).strip()
        if len(message) > 96000:
            raise ValueError("Invalid invitation")
        return cipher.decrypt(message.encode(), ttl=300)


async def run(host, ram, url, stun):
    os.umask(0o077)
    role = "coordinator" if host else "worker"
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        signal = Invitation(host, url, client)
        with tempfile.TemporaryDirectory(prefix="meshram-room-") as directory:
            options = SimpleNamespace(data=directory, private=True, name=None, port=7861,
                no_contribute=True, coordinator="127.0.0.1:17861", code=None,
                ui_port=7860 if host else 7870, max_ram_gb=ram, max_cpu=50,
                max_temp=None, tunnel_port=None if host else 50053, allow_gpu=False,
                only_idle=False, only_charging=False)
            ready = asyncio.Event()
            args = SimpleNamespace(role=role, ice="ice.json" if Path("ice.json").is_file() else None,
                stun=stun, relay_only=False, minutes=60, limit_mib=1024)
            link = asyncio.create_task(peer.run(args, signal, ready))
            started = asyncio.create_task(ready.wait())
            tasks = [link, started]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if link.done():
                    return await link
                app = asyncio.create_task((run_coordinator if host else run_worker)(options))
                tasks.append(app)
                done, _ = await asyncio.wait([app, link], return_when=asyncio.FIRST_COMPLETED)
                for job in done:
                    job.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)


def launch(host):
    try:
        ram = 2 if host else float(input("Worker RAM budget in GiB [1, range 0.5 to 4]: ") or 1)
        if not .5 <= ram <= 4:
            raise ValueError("Choose 0.5 to 4 GiB")
        url = endpoint(input("Trusted room server HTTPS origin [Enter for private copy/paste]: ").strip().rstrip("/"))
        stun = None
        if not Path("ice.json").is_file():
            print("For different homes, type GOOGLE to use Google's STUN service (it sees your IP).")
            addr = input("Trusted STUN hostname:port, GOOGLE or Enter for host candidates only: ").strip()
            if addr == "GOOGLE":
                addr = "stun.l.google.com:19302"
            if addr:
                if not re.fullmatch(r"[a-zA-Z0-9.-]+:[0-9]{1,5}", addr):
                    raise ValueError("Invalid STUN address")
                stun = "stun:" + addr
        print("Trusted devices only. Peers learn network addresses. Up to 1 GiB traffic plus overhead.")
        if input("Start a 60 minute session? Type YES: ") != "YES":
            return
        asyncio.run(run(host, ram, url, stun))
    except KeyboardInterrupt:
        print("Stopped.")
    except (InvalidToken, ValueError, KeyError, OSError, RuntimeError, httpx.HTTPError, EOFError) as exc:
        raise SystemExit(str(exc) if isinstance(exc, (ValueError, RuntimeError)) else
                         "Session failed. Check network, invitation expiry and server settings.") from None
