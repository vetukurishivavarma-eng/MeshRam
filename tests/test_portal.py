import secrets
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from meshram import portal
from meshram.worker import Worker


@pytest.fixture
def service(monkeypatch):
    admin = secrets.token_urlsafe(32)
    monkeypatch.setenv("MESH_PORTAL_KEY", admin)
    portal.rooms.clear()
    portal.hits.clear()
    with TestClient(portal.app) as client:
        def request(action, token=admin, **data):
            return client.post("/api/"+action,json=data,headers={"Authorization":"Bearer "+token})
        yield request
    portal.rooms.clear()
    portal.hits.clear()


def pair(post):
    host=post("create",cap=2048,consent=True,target="q4").json()
    assert post("download",host["session"]).status_code==403
    assert post("join",host["invite"],consent=True,cap=1024).status_code==400
    guest=post("join",host["invite"],consent=True,cap=3072).json()
    assert post("join",host["invite"],consent=True,cap=3072).status_code==403
    assert post("approve",guest["session"],confirm=guest["confirm"]).status_code==403
    assert post("approve",host["session"],confirm=guest["confirm"]).is_success
    tokens=[]
    for browser in [host,guest]:
        ticket=post("view",browser["session"]).json()["ticket"]
        tokens.append(post("claim",ticket).json()["agent"])
        assert post("claim",ticket).status_code==403
    return host["session"],guest["session"],*tokens


def test_room_isolation_and_revocation(service):
    host,guest,a,b=pair(service)
    h2,g2,c,d=pair(service)
    message="a"*150
    assert service("signal",a,message=message).is_success
    assert service("receive",d).json()["message"] is None
    assert service("receive",b).json()["message"]==message
    assert service("receive",b).json()["message"] is None
    assert service("signal",a,message=message).status_code==409
    assert service("view",b).status_code==403
    assert service("beat",guest).status_code==403
    assert service("beat",a,phase="ready",os="Linux",path="direct",prompt="private").status_code==400
    sample=dict(phase="ready",os="Linux",path="direct",rss=123)
    assert service("beat",a,**sample).is_success
    assert service("view",guest).json()["samples"]=={"host":sample}
    assert service("view",g2).json()["samples"]=={}
    assert service("close",a).status_code==403
    assert service("close",guest).is_success
    assert service("view",host).status_code==403
    assert service("beat",a).status_code==403
    assert service("view",h2).is_success


def test_auth_expiry_consent(service,monkeypatch):
    assert service("create","x"*32,cap=2048,consent=True,target="q4").status_code==403
    assert service("create",cap=2048,consent=False,target="q4").status_code==400
    assert service("create",cap=1024,consent=True,target="q4").status_code==400
    host,guest,a,b=pair(service)
    service("beat",a,phase="loading",os="Linux",path="direct",rss=1)
    now=portal.clock()
    monkeypatch.setattr(portal,"clock",lambda:now+16)
    assert service("view",guest).json()["samples"]=={}
    monkeypatch.setattr(portal,"clock",lambda:now+3601)
    assert service("view",host).status_code==403
    assert service("beat",b).status_code==403
    portal.hits.extend([portal.clock()]*600)
    assert service("create").status_code==429


def test_preflight(monkeypatch):
    agent=pytest.importorskip("meshram.agent")
    g=2**30
    local=dict(total=8*g,available=6*g,disk=6*g,os="Windows")
    monkeypatch.setattr(agent,"local",lambda:local)
    worker=dict(system="Windows",disk=6*g,memory=dict(total=8*g,available=6*g,contribution_cap=3*g))
    n=SimpleNamespace(status=worker,net={"mbit_s":50},rtts=[20])
    c=SimpleNamespace(live={"test":n})
    def check():
        return agent.preflight(c,agent.targets["q4"],True)
    assert check() is None
    n.net["mbit_s"]=1
    assert "slow" in check()
    n.net["mbit_s"]=50
    worker["memory"]["available"]=3*g
    assert "Worker" in check()
    worker["memory"]["available"]=6*g
    local["disk"]=g
    assert "Host" in check()


def test_local_ceiling(tmp_path):
    w=Worker(str(tmp_path))
    w.portal_cap=1
    with pytest.raises(ValueError):
        w.set_policy(w.policy | {"max_ram_gb":2,"max_cpu_pct":50})


def test_idle_agents_cannot_extend_room(service,monkeypatch):
    host,guest,a,b=pair(service)
    assert service("download",host).status_code==403
    now=portal.clock()
    monkeypatch.setattr(portal,"clock",lambda:now+250)
    assert service("view",host,active=True).is_success
    assert service("view",guest,active=False).is_success
    assert service("beat",b).is_success
    monkeypatch.setattr(portal,"clock",lambda:now+331)
    assert service("beat",a).status_code==403


def test_connection_only_isolation(service):
    assert service("create",cap=0,consent=True,target="0.5").status_code==400
    assert service("create",cap=1024,consent=True,target="link").status_code==400
    host=service("create",cap=0,consent=True,target="link").json()
    assert service("join",host["invite"],cap=1024,consent=True).status_code==400
    guest=service("join",host["invite"],cap=0,consent=True).json()
    assert service("view",guest["session"]).json()["ticket"] is None
    service("approve",host["session"],confirm=guest["confirm"])
    ticket=service("view",guest["session"]).json()["ticket"]
    token=service("claim",ticket).json()["agent"]
    assert service("claim",ticket).status_code==403
    assert service("beat",token,phase="ready",os="Windows",path="direct",tps=10).status_code==400
    service("close",host["session"])
    assert service("beat",token).status_code==403


def test_link_pressure(monkeypatch):
    from scripts import link_test as link
    monkeypatch.setattr(link.psutil,"virtual_memory",lambda:SimpleNamespace(available=511*link.M))
    with pytest.raises(link.Stop,match="511/512"):
        link.sample()


@pytest.mark.parametrize("region",["standard","global"])
def test_turn_authorization(service,monkeypatch,region):
    import json
    import time
    monkeypatch.setattr(portal,"turn_owner",None)
    now=int(time.time())
    config=dict(urls=f"turns:{region}.relay.metered.ca:443?transport=tcp",
                username=secrets.token_hex(12),credential=secrets.token_hex(16),expires_at=now+600)
    def set_config(**kwargs):
        monkeypatch.setenv("MESH_LINK_TURN",json.dumps(config|kwargs))
    set_config()
    _,_,a,b=pair(service)
    assert service("turn",a,consent=True).status_code==403

    def create():
        h=service("create",cap=0,consent=True,target="link").json()
        g=service("join",h["invite"],cap=0,consent=True).json()
        assert service("approve",h["session"],confirm=g["confirm"]).is_success
        agents=[]
        for role in (h,g):
            assert service("turn",role["session"],consent=True).status_code==403
            view=service("view",role["session"])
            assert config["credential"] not in view.text
            t=view.json()["ticket"]
            assert service("turn",t,consent=True).status_code==403
            agents.append(service("claim",t).json()["agent"])
        return h["session"],*agents
    h,a,b=create()
    assert service("turn",a).status_code==403
    for bad in (dict(urls="turn:localhost:443"),dict(expires_at=now+30),dict(expires_at=now+9999),
                dict(credential=""),dict(apiKey="extra")):
        set_config(**bad)
        assert service("turn",a,consent=True).status_code==503
    set_config()
    for token in (a,b):
        assert service("turn",token,consent=True).json()==config
        assert service("turn",token,consent=True).status_code==403
    service("close",h)
    assert service("beat",a).status_code==403
    _,other,_=create()
    assert service("turn",other,consent=True).status_code==409


def test_metered_exact_urls():
    from meshram.turn_config import URLS
    assert len(URLS)==12
    for url in URLS:
        assert url.replace("standard.","global.") in URLS
        assert url.replace("global.","standard.") in URLS
        assert url.replace(".ca:",".ca.invalid:") not in URLS
        assert url+"#extra" not in URLS
