import re
import shutil
import sys

import pytest
from fastapi.testclient import TestClient

from nova import coding, store, windows
from nova.server import create_app


@pytest.fixture
def client(home, did):
    with TestClient(create_app(store.Store(":memory:")), base_url="http://127.0.0.1:8020") as client:
        page = client.get("/").text
        client.headers["X-Token"] = re.search(r'nova-token" content="([^"]+)"', page)[1]
        yield client


def test_say_history_and_planner(client):
    assert client.post("/api/say", json={"text": "what is 6 times 7"}).json()["say"] == "The answer is 42."
    assert [row["role"] for row in client.get("/api/history").json()] == ["user", "nova"]
    client.post("/api/tasks", json={"text": "revise"})
    task = client.get("/api/planner").json()["tasks"][0]
    client.post(f"/api/tasks/{task['id']}/toggle")
    assert client.get("/api/planner").json()["tasks"][0]["done"] == 1
    client.delete(f"/api/tasks/{task['id']}")
    assert client.get("/api/planner").json()["tasks"] == []


def test_other_websites_cannot_give_commands(client):
    assert client.post("/api/say", json={"text": "hi"}, headers={"X-Token": "wrong"}).status_code == 401
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403
    with pytest.raises(Exception):  # noqa: B017
        with client.websocket_connect(f"/ws?token={client.headers['X-Token']}", headers={"Origin": "https://evil.example"}):
            pass


def test_settings(client):
    saved = client.put("/api/settings", json={"user_name": "Asha", "voice_rate": 1}).json()
    assert saved["user_name"] == "Asha"
    assert "ai_key" not in saved
    assert client.put("/api/settings", json={"ai_key": "x"}).status_code == 400
    assert client.put("/api/settings", json={"assistant_name": "N.*"}).status_code == 400


def test_switched_off_does_nothing(client, did):
    assert client.post("/api/say", json={"text": "disable"}).json()["ok"]
    assert client.get("/api/settings").json()["enabled"] is False
    before = len(did)
    assert not client.post("/api/say", json={"text": "open youtube"}).json()["ok"]
    assert len(did) == before
    assert client.post("/api/say", json={"text": "enable"}).json()["ok"]
    assert client.post("/api/say", json={"text": "open youtube"}).json()["ok"] and len(did) > before
    client.put("/api/settings", json={"enabled": False})
    client.post("/api/reminders", json={"text": "study in 1 minute"})
    assert client.get("/api/planner").json()["reminders"] == []


@pytest.mark.parametrize("said", ["disable", "Nova disable", "disable nova", "turn off nova", "turn yourself off", "hide the icon", "disable the voice assistant"])
def test_ways_to_switch_it_off(client, said):
    brain = client.app.state.brain
    assert brain.handle(brain.choose([said])).ok
    assert client.get("/api/settings").json()["enabled"] is False


def test_the_keys_switch_it(client):
    assert client.post("/switch").status_code == 403
    assert client.post("/switch", headers={"X-Nova": "switch", "Origin": "https://evil.example"}).status_code == 403
    assert client.post("/switch", headers={"X-Nova": "switch"}).json() == {"enabled": False}
    assert client.post("/switch", headers={"X-Nova": "switch"}).json() == {"enabled": True}


def test_page_presence(client):
    seen = []
    client.app.state.hub.listeners.append(seen.append)
    with client.websocket_connect(f"/ws?token={client.headers['X-Token']}", headers={"Origin": "http://127.0.0.1:8020", "Host": "127.0.0.1:8020"}) as socket:
        socket.send_json({"visible": False})
        client.get("/alive")
    client.get("/alive")
    assert [(event["open"], event["visible"]) for event in seen] == [(1, 1), (1, 0), (0, 0)]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_node_runs_without_access_to_files(home):
    assert coding.run_node("console.log([3,1,2].sort().join())")["output"] == "1,2,3"
    secret = home / "Documents" / "secret.txt"
    secret.write_text("private")
    blocked = coding.run_node(f"console.log(require('fs').readFileSync({str(secret)!r}, 'utf8'))")
    assert not blocked["ok"] and "private" not in blocked["output"]
    assert "Stopped" in coding.run_node("while (true) {}", seconds=1)["output"]


def test_secrets_are_not_stored_as_written():
    locked = store.lock_secret("my-key")
    assert "my-key" not in locked
    assert store.unlock_secret(locked) == "my-key"


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_windows_calls():
    assert isinstance(windows.windows(), list)
    assert windows.start_menu(refresh=True)
    assert windows.battery() is None or 0 <= windows.battery()[0] <= 100


def test_the_page_controls_the_microphone_of_the_bar(client):
    assert client.get("/api/settings").json()["ears"] is False
    assert client.post("/api/voice", json={}).status_code == 404

    class Ears:
        on = False

        def turn(self, on):
            self.on = on

    class Speaker:
        def stop(self):
            pass

    hub = client.app.state.hub
    hub.ears, hub.speaker = Ears(), Speaker()
    assert client.post("/api/voice", json={}).json() == {"on": True}
    assert client.post("/api/voice", json={"quiet": True}).json() == {"on": True}
    assert client.get("/api/settings").json()["listening"] is True
    assert client.post("/api/voice", json={"on": False}).json() == {"on": False}
