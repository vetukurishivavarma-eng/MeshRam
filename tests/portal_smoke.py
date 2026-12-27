"""Opt-in Linux browser and two foreground agents. Use a disposable host."""
import os
import secrets
import subprocess
import time
import httpx
import pexpect
from playwright.sync_api import sync_playwright, expect

admin = secrets.token_urlsafe(32)
url = "http://127.0.0.1:8819"
python = os.environ.get("AGENT_PYTHON","python")
server = subprocess.Popen([python,"-m","uvicorn","meshram.portal:app","--port","8819","--no-access-log"],
                          env=dict(os.environ,MESH_PORTAL_KEY=admin))
jobs = []


def agent(ticket):
    child = pexpect.spawn(python,["-u","-c",
        "import aioice.ice as ice,runpy;ice.get_host_addresses=lambda **kw:['127.0.0.1'];"
        "runpy.run_module('meshram.agent',run_name='__main__')"],encoding="utf8",timeout=30,echo=False)
    jobs.append(child)
    for prompt, answer in [("hidden",ticket),("Type TRUST","TRUST"),("Type YES","YES"),("Type GOOGLE","")]:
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
        host.select_option("#target","0.5")
        host.check("#consent")
        host.click("#submit")
        expect(host.locator("#code")).to_be_visible()
        guest.click("#join")
        guest.fill("#secret",host.input_value("#code"))
        guest.select_option("#cap","1024")
        guest.check("#consent")
        guest.click("#submit")
        expect(guest.locator("#code")).to_be_visible()
        host.fill("#pin", guest.input_value("#code"))
        host.click("#approval button")
        for page in (host, guest):
            expect(page.locator("#codeLabel")).to_have_text("Your one-use agent ticket",timeout=10000)
        with guest.expect_download(timeout=8000) as downloaded:
            guest.click("#download")
        assert downloaded.value.suggested_filename=="MeshRAM.cmd"
        from pathlib import Path
        assert Path(downloaded.value.path()).read_bytes()==Path("portal/MeshRAM.cmd").read_bytes()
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
        code=capture(a,"Pairing code: +([0-9]+)")
        fp=capture(a,"Fingerprint: +([A-F0-9-]+)")
        worker=capture(b,"fingerprint ([A-F0-9-]+)")
        b.expect("Pairing code shown")
        b.sendline(code)
        b.expect("Enter fingerprint")
        b.sendline(fp)
        a.expect("awaiting approval")
        api=httpx.Client(base_url="http://127.0.0.1:7860/api/",trust_env=False,headers={"X-MeshRAM":"1"})
        pending=api.get("state").json()["pending"][0]
        assert pending["fp"]==worker
        api.post("pending/"+pending["id"]+"/approve").raise_for_status()
        a.expect("Preflight passed")
        for page in (host, guest):
            expect(page.locator("#guest")).to_contain_text("CONNECTED",timeout=15000)
            expect(page.locator("#host")).to_contain_text("Mb/s",timeout=15000)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        print(host.inner_text("#cards"))
        guest.click("#close")
        expect(host.locator("#live")).to_be_hidden(timeout=10000)
        b.expect(pexpect.EOF,timeout=15)
        print("Revocation and both browser sessions verified. No model requested.")
finally:
    for p in jobs:
        if p.isalive():
            p.sendintr()
            p.close(force=True)
    server.terminate()
    server.wait()
