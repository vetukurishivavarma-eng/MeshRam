import secrets
import pytest
from fastapi.testclient import TestClient

from meshram import rooms


@pytest.fixture
def service(monkeypatch):
    key = secrets.token_urlsafe(32)
    monkeypatch.setenv("MESH_ROOM_KEY", key)
    rooms.rooms.clear()
    rooms.hits.clear()
    with TestClient(rooms.app) as client:
        def post(action, token=key, data=b""):
            return client.post("/v1/" + action, content=data,
                headers={"Content-Type":"application/octet-stream", "Authorization":"Bearer " + token})
        yield post
    rooms.rooms.clear()
    rooms.hits.clear()


def test_single_use(service):
    assert service("create", "x"*32, b"offer").status_code == 403
    pair = service("create", data=b"offer").json()
    guest, owner = pair["guest"], pair["owner"]
    assert service("poll", guest).status_code == 404
    assert service("join", owner).status_code == 404
    assert service("poll", owner).json()["answer"] is None
    invite = service("join", guest).json()
    assert invite["offer"] == "offer"
    assert service("join", guest).status_code == 404
    assert service("answer", guest, b"bad").status_code == 404
    assert service("answer", invite["ticket"], b"reply").is_success
    assert service("answer", invite["ticket"], b"replay").status_code == 404
    assert service("poll", owner).json()["answer"] == "reply"
    assert service("poll", owner).status_code == 404


def test_expiry_and_limits(service):
    assert service("create", data=b"x" * 96001).status_code == 413
    pair = service("create", data=b"x").json()
    rooms.rooms[pair["guest"]]["until"] = 0
    assert service("join", pair["guest"]).status_code == 404
    for _ in range(12):
        assert service("create", data=b"x").is_success
    assert service("create", data=b"x").status_code == 429
