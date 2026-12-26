import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from nova import files, web, windows
from nova.brain import Brain
from nova.store import Store


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A pretend user folder, so that no test touches real files."""
    monkeypatch.setenv("NOVA_HOME", str(tmp_path))
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"):
        (tmp_path / name).mkdir()
    for name in ("photo.jpg", "notes.pdf", "essay.docx", "song.mp3", "app.lnk", "half.crdownload"):
        (tmp_path / "Downloads" / name).write_text(name)
    return tmp_path


@pytest.fixture
def did(monkeypatch):
    """Records what would have been opened, closed or pressed."""
    actions = []

    def record(kind, result=True):
        return lambda *values, **named: (actions.append((kind, *values)), result)[1]

    monkeypatch.setattr(web, "open_url", record("url"))
    monkeypatch.setattr(web, "open_later", lambda find, opens=None: actions.append(("later",)))
    monkeypatch.setattr(web, "look_up", record("look_up", None))
    monkeypatch.setattr(files, "show", record("show"))
    monkeypatch.setattr(windows, "open_app", record("app"))
    monkeypatch.setattr(windows, "start_menu", lambda refresh=False: {"visual studio code": "Code", "whatsapp": "WA", "google chrome": "Chrome", "vlc media player": "VLC"})
    monkeypatch.setattr(windows, "press", record("press"))
    monkeypatch.setattr(windows, "keys", record("keys", "Notes"))
    monkeypatch.setattr(windows, "write", record("write", "Notes"))
    monkeypatch.setattr(windows, "open_whatsapp", lambda address: False)
    monkeypatch.setattr(windows, "wait_for_app", lambda name, before: 1)
    monkeypatch.setattr(windows, "close_front_tab", lambda: actions.append(("close_front_tab",)) or True)
    monkeypatch.setattr(windows, "keep_in_front", lambda app, handle: handle)
    monkeypatch.setattr(windows, "bring_forward", lambda handle: True)
    monkeypatch.setattr(windows, "closable", lambda: [{"title": "a"}, {"title": "b"}])
    monkeypatch.setattr(windows, "close_all", lambda: actions.append(("close_all",)))
    monkeypatch.setattr(windows, "close_browsers", lambda: actions.append(("close_browsers",)) or 1)
    monkeypatch.setattr(windows, "close_window", lambda handle: False)
    monkeypatch.setattr(windows, "close_folder", lambda name: name in ("Documents", "Downloads") and actions.append(("close_folder", name)) is None)
    monkeypatch.setattr(windows, "explorer_folder", lambda: None)
    monkeypatch.setattr(windows, "front_page", lambda: "")
    monkeypatch.setattr(windows, "find_tab", lambda name: False)
    monkeypatch.setattr(windows, "go_to", lambda url: actions.append(("url", url)) or True)
    monkeypatch.setattr(windows, "power", record("power"))
    monkeypatch.setattr(windows, "close_tab", record("close_tab"))
    monkeypatch.setattr(windows, "close_app", lambda name: (actions.append(("close_app", name)), int(name == "notepad"))[1])
    monkeypatch.setattr(windows, "browser_windows", lambda: [{"handle": 1, "title": "x"}])
    monkeypatch.setattr(windows, "close_browsers", record("close_browsers"))
    return actions


@pytest.fixture
def brain(home, did):
    return Brain(Store(":memory:"))
