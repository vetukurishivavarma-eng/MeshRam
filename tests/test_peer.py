"""Loopback only. Run in an isolated machine with default MeshRAM ports free."""
import json
import os
import secrets
import subprocess
import sys
import time

import httpx
import pytest

pytest.importorskip("aiortc")
from meshram.peer import approve, digest, Bridge


def test_consent():
    data = json.dumps(dict(type="answer", created=time.time(), reply_to="abc", sdp="")).encode()
    approve(data, digest(data), "answer", "abc")
    for fp, role, reply in [("wrong", "answer", "abc"), (digest(data), "offer", "abc"),
                             (digest(data), "answer", "old")]:
        with pytest.raises(ValueError):
            approve(data, fp, role, reply)
    old = data.replace(str(json.loads(data)["created"]).encode(), b"0")
    with pytest.raises(ValueError):
        approve(old, digest(old), "answer", "abc")
    b = Bridge(None, False, 100)
    b.count(80, False)
    with pytest.raises(ConnectionError):
        b.count(21, True)
    assert b.done.is_set()


def wait(fn, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            result = fn()
            if result:
                return result
        except (OSError, httpx.TransportError):
            pass
        time.sleep(.2)
    raise AssertionError(str(fn))


@pytest.mark.skipif(not os.getenv("MESH_TEST_PEER"), reason="requires exclusive use of default ports")
@pytest.mark.parametrize("relay", [False, True])
def test_cli(tmp_path, relay):
    jobs = []
    def spawn(name, args, peer=False):
        # Only substitute interface discovery, or suppress host candidates for TURN.
        prefix = ["-m", "meshram"]
        if peer and not relay:
            addresses = ["127.0.0.1"]
            prefix = ["-c", f"import logging; logging.basicConfig(level=logging.WARNING); import aioice.ice as ice; ice.get_host_addresses=lambda **kw:{addresses!r}; "
                      "from meshram.__main__ import main; main()"]
        with (tmp_path / (name + ".log")).open("w") as log:
            job = subprocess.Popen([sys.executable, "-u", *prefix, *map(str, args)], stdin=subprocess.PIPE,
                                   stdout=log, stderr=subprocess.STDOUT, text=True)
        jobs.append(job)
        return job

    def send(job, value):
        job.stdin.write(value + "\n")
        job.stdin.flush()

    try:
        ice = []
        if relay:
            key = secrets.token_hex(16)
            config = tmp_path / "ice"
            config.write_text(json.dumps([dict(urls="turn:127.0.0.1:3479", username="test", credential=key)]))
            config.chmod(0o600)
            ice = ["--ice", config, "--relay-only"]
            jobs.append(subprocess.Popen(["turnserver", "-n", "--no-cli", "--no-tls", "--no-dtls",
                "--no-tcp", "--allow-loopback-peers", "-l", "127.0.0.1", "-L", "127.0.0.1", "-p", "3479",
                "-a", "-u", "test:" + key, "-r", "localhost", "--total-quota=4", "--no-stdout-log",
                "--log-file=" + str(tmp_path / "turn.log"), "--pidfile=" + str(tmp_path / "turn.pid")],
                cwd=tmp_path, stdout=subprocess.DEVNULL))
            time.sleep(1)
            assert jobs[-1].poll() is None
        spawn("coord", ["coordinator", "--private", "--no-contribute", "--data", tmp_path/"c"])
        api = httpx.Client(base_url="http://127.0.0.1:7860/api/", headers={"X-MeshRAM":"1"}, trust_env=False)
        def state():
            return api.get("state").json()
        initial = wait(state)
        offer, answer = tmp_path/"offer", tmp_path/"answer"
        left = spawn("left", ["peer","coordinator","--out",offer,"--incoming",answer,*ice], True)
        right = spawn("right", ["peer","worker","--out",answer,"--incoming",offer,*ice], True)
        send(right, digest(wait(offer.read_bytes)))
        send(left, digest(wait(answer.read_bytes)))
        for name in ("left", "right"):
            wait(lambda: ("Connected relay" if relay else "Connected direct") in (tmp_path/(name+".log")).read_text())
        worker = spawn("worker", ["worker","--private","--data",tmp_path/"w","--code",initial["pairing_code"]])
        send(worker, initial["fingerprint"])
        pending = wait(lambda: state()["pending"])[0]
        assert pending["fp"] in (tmp_path/"worker.log").read_text()
        api.post("pending/"+pending["id"]+"/approve").raise_for_status()
        wait(lambda: state()["nodes"][0]["net"])
        if os.getenv("MESH_TEST_CHAT") and not relay:
            model = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
            api.post("deploy",json=dict(model=model,ctx=512)).raise_for_status()
            wait(lambda: (state()["deployment"] or {}).get("state") == "ready", 360)
            for _ in range(2):
                r = api.post("chat",json=dict(messages=[dict(role="user",content="Say hello")],max_tokens=6),timeout=90)
                assert '"delta"' in r.text
            deployed = state()["deployment"]
            assert deployed["last_run"]["net_tx"] < deployed["parts"][0]["load_bytes"] // 10
            print(deployed)
        api.post("nodes/"+pending["node_id"]+"/revoke").raise_for_status()
        wait(lambda: not state()["nodes"])
        left.terminate()
        wait(lambda: right.poll() is not None, 65)
    finally:
        for job in reversed(jobs):
            if job.poll() is None:
                job.terminate()
        for job in jobs:
            try:
                job.wait(5)
            except subprocess.TimeoutExpired:
                job.kill()
                job.wait()
