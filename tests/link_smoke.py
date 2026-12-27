"""Opt-in Linux browser and two foreground agents. Use a disposable host."""
import os
import secrets
import subprocess
import time
import httpx
import pexpect
from playwright.sync_api import sync_playwright, expect

import json
relay = os.environ.get("TEST_LOCAL_TURN")=="1"
admin = secrets.token_urlsafe(32)
url = "http://127.0.0.1:8819"
python = os.environ.get("AGENT_PYTHON","python")
env=dict(os.environ,MESH_PORTAL_KEY=admin)
env.pop("MESH_LINK_TURN",None)
fixture=""
if relay:
    from tempfile import TemporaryDirectory
    import atexit
    tmp=TemporaryDirectory()
    password=secrets.token_hex(16)
    turn=subprocess.Popen(["turnserver","-n","--no-cli","--no-tls","--no-dtls","--allow-loopback-peers",
        "-l","127.0.0.1","-L","127.0.0.1","-p","3479","-a","-u","testuser:"+password,
        "-r","localhost","--total-quota=4","--no-stdout-log","--log-file="+tmp.name+"/turn.log",
        "--pidfile="+tmp.name+"/turn.pid"],cwd=tmp.name,stdout=subprocess.DEVNULL)
    atexit.register(turn.terminate)
    time.sleep(1)
    assert turn.poll() is None
    test_url="turn:127.0.0.1:3479?transport=tcp"
    fixture=f"from meshram import turn_config;turn_config.URLS={{{test_url!r}}};"
    env["MESH_LINK_TURN"]=json.dumps(dict(urls=test_url,username="testuser",credential=password,expires_at=int(time.time())+600))
server = subprocess.Popen([python,"-c",fixture+"import uvicorn;uvicorn.run('meshram.portal:app',port=8819,access_log=False)"],env=env)
jobs = []


def agent(ticket):
    child = pexpect.spawn(python,["-u","-c",fixture+
        "import aioice.ice as ice,runpy;ice.get_host_addresses=lambda **kw:['127.0.0.1'];"
        "from scripts import link_test as link;link.ORIGIN='http://127.0.0.1:8819';link.start()"],encoding="utf8",timeout=30,echo=False)
    jobs.append(child)
    for prompt, answer in [("hidden",ticket),("Type GOOGLE","TURN" if relay else "LOCAL")]:
        child.expect(prompt)
        child.sendline(answer)
    return child


def capture(child,pattern):
    child.expect(pattern)
    return child.match.group(1)


try:
    with sync_playwright() as pw:
        options = {"executable_path":os.environ["CHROME"]} if "CHROME" in os.environ else {}
        browser = pw.chromium.launch(**options)
        host = browser.new_page()
        guest = browser.new_page(viewport={"width":390,"height":844})
        for page in (host,guest):
            page.goto(url)
            page.wait_for_selector("#secret")
        host.fill("#secret",admin)
        host.select_option("#target","link")
        host.check("#consent")
        host.click("#submit")
        expect(host.locator("#code")).to_be_visible()
        guest.click("#join")
        guest.fill("#secret",host.input_value("#code"))
        guest.select_option("#cap","0")
        guest.check("#consent")
        guest.click("#submit")
        expect(guest.locator("#code")).to_be_visible()
        host.fill("#pin", guest.input_value("#code"))
        host.click("#approval button")
        for page in (host, guest):
            expect(page.locator("#codeLabel")).to_have_text("Your one-use agent ticket",timeout=10000)
        import hashlib
        from pathlib import Path
        digest=hashlib.sha256(Path("portal/MeshRAM-Link-Global.cmd").read_bytes()).hexdigest()
        expect(guest.locator("#digest")).to_contain_text(digest)
        assert httpx.get(url+"/assets/MeshRAM.cmd",trust_env=False).status_code==404
        a=agent(host.input_value("#code"))
        aid=capture(a,"voice: ([a-f0-9]{32})")
        b=agent(guest.input_value("#code"))
        assert capture(b,"Other session ID: ([a-f0-9]{32})")==aid
        b.expect("Type MATCH")
        b.sendline("MATCH")
        bid=capture(b,"voice: ([a-f0-9]{32})")
        assert capture(a,"Other session ID: ([a-f0-9]{32})")==bid
        a.expect("Type MATCH")
        a.sendline("MATCH")
        for child in (a,b):
            result=capture(child,r"(CONNECTION ONLY .*? MiB)")
            assert ("relay" if relay else "direct") in result
            print(result)
        for page in (host,guest):
            for selector in ("#host","#guest"):
                expect(page.locator(selector)).to_contain_text("CONNECTED",timeout=15000)
                expect(page.locator(selector)).to_contain_text("Latency")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        guest.click("#close")
        reasons=[child.expect(["revoked","ICE disconnected"],timeout=10) for child in (a,b)]
        assert 0 in reasons
        for child in (a,b):
            child.expect(pexpect.EOF,timeout=10)
        expect(host.locator("#live")).to_be_hidden(timeout=10000)
        print("Revocation and both browser sessions verified. No model requested.")
finally:
    for p in jobs:
        if p.isalive():
            p.sendintr()
            p.close(force=True)
    server.terminate()
    server.wait()
    if relay:
        turn.terminate()
        turn.wait()
