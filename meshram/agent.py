"""Local foreground agent for a single web room."""
import asyncio
import getpass
import hashlib
import json
import os
import platform
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import psutil
from cryptography.fernet import Fernet, InvalidToken

from . import invite, peer, policy, runtime, gguf, scheduler
from .__main__ import run_coordinator, run_worker

MiB = 2**20
targets = json.loads(Path(__file__).with_name("targets.json").read_text())
CACHE = Path.home() / "MeshRAM-Alpha" / "models"


def local():
    vm = psutil.virtual_memory()
    return dict(os=platform.system(), available=vm.available, total=vm.total,
                disk=shutil.disk_usage(CACHE).free)


def suitable(s, need, disk):
    return (s.get("os") in ("Windows", "Linux") and s.get("total", 0) >= 4*2**30
            and s.get("disk",0) >= disk + 512*MiB
            and s.get("available",0) >= need + policy.host_reserve(s["total"]))


def preflight(coord, target, downloading):
    if not suitable(local(), target["host"]*MiB, target["size"] if downloading else 0):
        return "Host needs more available RAM or storage"
    if len(coord.live) != 1:
        return "Waiting for one approved worker"
    n = next(iter(coord.live.values()))
    st = n.status or {}
    memory = st.get("memory", {})
    need = target["guest"]*MiB
    if st.get("paused") or memory.get("contribution_cap",0) < need:
        return "Worker paused or budget too small"
    if not suitable(dict(os=st.get("system"),disk=st.get("disk",0),
                         available=memory.get("available",0),total=memory.get("total",0)),
                    need, target["size"]):
        return "Worker needs more available RAM or storage"
    if not n.net or not n.rtts:
        return "Waiting for network measurement"
    if n.net["mbit_s"] < 1 or min(n.rtts) > 1000 or target["size"]*8 > n.net["mbit_s"]*1e6*720:
        return "Link too slow for target. Try a smaller model."
    return None


class Link:
    def __init__(self, client, url, key):
        self.client, self.url, self.cipher = client, invite.endpoint(url), Fernet(key.encode())
        self.peak = 0
        self.app = None
        self.path = None
        self.phase = None

    async def call(self, action, data=None):
        async with self.client.stream("POST", self.url+"/api/"+action,
                headers={"Authorization":"Bearer "+self.token}, json=data or {}) as r:
            if r.status_code != 200:
                raise ConnectionError("Room unavailable or revoked")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf.extend(chunk)
                if len(buf) > 100000:
                    raise ValueError("Invalid portal response")
            return json.loads(buf)

    async def publish(self, data):
        await self.call("signal", {"message":self.cipher.encrypt(data).decode()})

    async def receive(self):
        async with asyncio.timeout(300):
            while True:
                data = (await self.call("receive"))["message"]
                if data:
                    return self.cipher.decrypt(data.encode(), ttl=300)
                await asyncio.sleep(2)

    def sample(self):
        if self.app is None or not self.path:
            return {}
        a = self.app
        value = local()
        value.pop("total")
        value.update(path=self.path, phase="pairing", rss=0, allocated=0)
        if self.role == "guest":
            st = a.status()
            value.update(rss=st["memory"]["in_use"],allocated=st["memory"]["allocated"],
                         phase="paused" if st["paused"] else "connected" if a.connected else "pairing")
        else:
            if len(a.live)==1:
                n = next(iter(a.live.values()))
                value["phase"] = self.phase or "connected"
                if n.net:
                    value["mbps"] = n.net["mbit_s"]
                if n.rtts:
                    value["rtt"] = round(sum(n.rtts)/len(n.rtts),1)
            d = a.deployment
            if d:
                if d.state in ("loading","ready","failed","stopped"):
                    value["phase"] = d.state
                if d.proc and d.proc.poll() is None:
                    try:
                        value["rss"] = psutil.Process(d.proc.pid).memory_info().rss
                    except psutil.Error:
                        pass
                    value["allocated"] = (d.plan.get("host_bytes",0)+192*MiB if not d.native
                                          else d.model["size_bytes"]+192*MiB)
                    value["layers"] = sum(p["end"]-p["start"] for p in d.parts)
                if not d.native and d.last_run and d.last_run.get("gen_tps") is not None:
                    value.update(tps=d.last_run["gen_tps"],tokens=d.last_run["gen_tokens"])
            results = (a.bench_job or {}).get("results",[])
            if results and results[0].get("gen_tps") is not None:
                value["baseline"] = results[0]["gen_tps"]
                for result in results[1:]:
                    if result.get("gen_tps") is not None:
                        value.update(match=result["matches_first"],tps=result["gen_tps"],tokens=result["gen_tokens"])
        if value["phase"] == "pairing":
            return {}
        self.peak = max(self.peak,value["rss"])
        value["peak"] = self.peak
        return value

    async def watch(self):
        while True:
            await self.call("beat", self.sample())
            await asyncio.sleep(4)


async def model(link, target):
    while link.app is None:
        await asyncio.sleep(.25)
    c = link.app
    previous = ""
    dest = CACHE / target["url"].split("/")[-1]
    while True:
        reason = preflight(c,target,not dest.exists())
        if not reason:
            break
        if previous != reason:
            print(reason,flush=True)
            previous = reason
        link.phase = "blocked"
        await asyncio.sleep(2)
    link.phase = "connected"
    print("Preflight passed on both devices.",flush=True)
    if not dest.exists():
        if await asyncio.to_thread(input, f"Type DOWNLOAD for {dest.name} ({target['size']/1e9:.2f} GB): ") != "DOWNLOAD":
            raise ValueError("Download declined")
        reason = preflight(c,target,True)
        if reason:
            raise ValueError(reason)
        link.phase = "download"
        part = dest.with_suffix(".part")
        try:
            async with httpx.AsyncClient(follow_redirects=True,timeout=60,trust_env=False) as client:
                # Some distribution caches only serve the canonical branch URL.
                # The immutable size and SHA256 checks are mandatory on both paths.
                url = target["url"]
                probe = await client.head(url)
                if probe.status_code in (403,404,503):
                    url = url.rsplit("/",2)[0]+"/main/"+dest.name
                async with client.stream("GET",url) as r:
                    r.raise_for_status()
                    size = 0
                    sha = hashlib.sha256()
                    with part.open("xb") as f:
                        async for chunk in r.aiter_bytes(1024*1024):
                            if not c.live:
                                raise ValueError("Worker disconnected")
                            size += len(chunk)
                            if size > target["size"]:
                                raise ValueError("Unexpected model size")
                            sha.update(chunk)
                            f.write(chunk)
                    if size != target["size"] or sha.hexdigest()!=target["sha"]:
                        raise ValueError("Model verification failed")
                    part.replace(dest)
        except FileExistsError:
            raise ValueError("Already downloading or stale partial model")
        except BaseException:
            part.unlink(missing_ok=True)
            raise
    def verify():
        with dest.open("rb") as f:
            return hashlib.file_digest(f,"sha256").hexdigest()==target["sha"]
    if not await asyncio.to_thread(verify):
        raise ValueError("Invalid cached GGUF")
    m = gguf.read(str(dest))
    plan = scheduler.plan(m,c.budgets(),ctx=512)
    if not plan["ok"] or preflight(c,target,False):
        raise ValueError("Current resources cannot hold the model")
    c.portal_file = dest.name
    c.models_dir = str(CACHE)
    link.phase = "connected"
    print("Verified. Refresh http://127.0.0.1:7860 and choose context 512.",flush=True)
    await asyncio.Future()


async def run(ticket):
    os.umask(0o077)
    CACHE.mkdir(parents=True,exist_ok=True)
    url,token,key = ticket.split("|")
    print("Portal",invite.endpoint(url))
    if input("Check this is your trusted portal. Type TRUST: ") != "TRUST":
        return
    async with httpx.AsyncClient(timeout=10,trust_env=False) as client:
        link = Link(client,url,key)
        link.token = token
        claim = await link.call("claim")
        link.role = claim["role"]
        link.token = claim["agent"]
        target = targets[claim["target"]]
        host = link.role == "host"
        cap = claim["cap"]
        if type(cap) is not int or not target[link.role] <= cap <= 4096:
            raise ValueError("Insufficient or invalid RAM limit")
        cached = host and (CACHE / target["url"].split("/")[-1]).is_file()
        if not suitable(local(),target[link.role]*MiB, 0 if cached else target["size"]):
            raise ValueError("Insufficient RAM or storage, or unsupported OS")
        print(link.role, target["url"].split("/")[-1], "RAM budget",cap,"MiB. Link limit",
              target["traffic"],"MiB plus overhead. Shares OS family, memory, storage and numeric metrics.")
        if input("Trusted devices only. Type YES to participate: ")!="YES":
            return
        ice = Path.home()/"MeshRAM-Alpha"/"ice.json"
        stun = None
        if not ice.is_file() and input("Use Google STUN (sees your IP)? Type GOOGLE or Enter for local only: ")=="GOOGLE":
            stun = "stun:stun.l.google.com:19302"
        ready = asyncio.Event()
        opts = SimpleNamespace(role="coordinator" if host else "worker",ice=str(ice) if ice.is_file() else None,
                               relay_only=False,stun=stun,minutes=60,limit_mib=target["traffic"])
        with tempfile.TemporaryDirectory(prefix="mesh-") as directory:
            a = SimpleNamespace(data=directory, private=True, name=None, port=7861, no_contribute=True,
                coordinator="127.0.0.1:17861",code=None,ui_port=7860 if host else 7870,
                max_ram_gb=cap/1024,max_cpu=50,max_temp=None,tunnel_port=None if host else 50053,
                allow_gpu=False,only_idle=False,only_charging=False,portal=link,target=target)
            async def serve():
                await ready.wait()
                await (run_coordinator if host else run_worker)(a)
            jobs=[asyncio.create_task(coro) for coro in (link.watch(),peer.run(opts,link,ready),serve())]
            if host:
                jobs.append(asyncio.create_task(model(link,target)))
            try:
                done,_ = await asyncio.wait(jobs,return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in jobs:
                    task.cancel()
                await asyncio.gather(*jobs,return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(run(getpass.getpass("Paste your private agent ticket (hidden): ").strip()))
    except KeyboardInterrupt:
        pass
    except (ValueError,KeyError,InvalidToken,OSError,httpx.HTTPError,RuntimeError,EOFError) as exc:
        raise SystemExit(str(exc) if isinstance(exc,(ValueError,ConnectionError)) else "Agent stopped. Check ticket, resources and network.") from None
