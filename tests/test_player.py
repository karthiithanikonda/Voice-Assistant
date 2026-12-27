from types import SimpleNamespace

import pytest

from nova import screen, windows


@pytest.fixture
def video(monkeypatch):
    monkeypatch.setattr(windows, "front_page", lambda: "Song - YouTube - Google Chrome")


@pytest.mark.parametrize(
    ("said", "keys"),
    [
        ("skip 30 seconds", [("l",)] * 3), ("go back 15 seconds", [("j",), ("left",)]), ("forward the video", [("l",)]), ("skip the video by 1 minute", [("l",)] * 6),
        ("next video", [("shift", "n")]), ("play the next video", [("shift", "n")]), ("previous video", [("alt", "left")]), ("increase the video speed", [("shift", "period")]),
        ("play at 1.5 speed", [("shift", "comma")] * 8 + [("shift", "period")] * 5), ("replay the video", [("0",)]), ("mute the video", [("m",)]),
    ],
)  # fmt: skip
def test_video_keys(brain, did, video, said, keys):
    assert brain.handle(brain.choose([said])).ok
    assert [action[1:] for action in did if action[0] == "keys"] == keys


def test_play_and_pause_work_everywhere(brain, did):
    for said in ("pause the video", "play the video", "stop the movie"):
        brain.handle(brain.choose([said]))
        assert did[-1] == ("press", "play_pause")
    brain.handle("next video")
    assert did[-1] == ("press", "next")


@pytest.mark.parametrize(("button", "said", "presses"), [("Pause (k)", "play the video", 0), ("Play (k)", "play the video", 1), ("Pause (k)", "pause the video", 1), ("Play (k)", "pause", 0), ("Pause (k)", "resume", 0)])
def test_play_never_pauses(brain, did, video, monkeypatch, button, said, presses):
    monkeypatch.setattr(screen, "controls", lambda handle, *kinds, **more: [SimpleNamespace(name=button)])
    brain.handle(brain.choose([said]))
    assert did.count(("press", "play_pause")) == presses


def test_no_video_is_said_plainly(brain, did):
    for said in ("skip 30 seconds", "replay the video", "play at 2x speed", "skip the ad", "mute the video"):
        reply = brain.handle(brain.choose([said]))
        assert not reply.ok and "don't see a video" in reply.say
    assert not [action for action in did if action[0] == "keys"]


def test_tabs_and_windows(brain, did, video, monkeypatch):
    brain.handle("open 3 new tabs")
    assert [action for action in did if action[0] == "keys"] == [("keys", "ctrl", "t")] * 3
    brain.handle("open youtube, flipkart and github")
    assert [action[1] for action in did if action[0] == "url"] == ["https://www.youtube.com", "https://www.flipkart.com", "https://github.com"]
    shown = []
    monkeypatch.setattr(windows, "show_window", lambda name, how: shown.append((name, how)) or "Chrome")
    for said in ("minimise chrome", "restore chrome", "maximise the chrome window"):
        assert brain.handle(brain.choose([said])).ok
    assert shown == [("chrome", 6), ("chrome", 9), ("chrome", 3)]
    brain.handle("minimise the window")
    assert len(shown) == 3


@pytest.mark.parametrize("said", ["ask chatgpt what is recursion", "open chatgpt and ask what is recursion", "search what is recursion in chatgpt"])
def test_chatgpt_gets_the_question(brain, did, said):
    brain.handle(brain.choose([said]))
    assert did[-1] == ("url", "https://chatgpt.com/?q=what+is+recursion")


def test_doubts_are_answered(brain, did):
    assert "function" in brain.handle(brain.choose(["i have a doubt what is recursion"])).show.lower() or did
    brain.handle(brain.choose(["search google and tell me who invented python"]))
    assert any(action[0] == "url" and "invented+python" in action[1] for action in did)
    assert "question" in brain.handle(brain.choose(["i have a doubt"])).say


def test_go_to_a_tab_by_its_name(brain, did, monkeypatch):
    looked = []
    monkeypatch.setattr(windows, "find_tab", lambda name: looked.append(name) or name != "biology")
    for said, name in (("go to the chatgpt tab", "chatgpt"), ("switch to the youtube tab", "youtube"), ("open my flipkart tab", "flipkart")):
        assert brain.handle(said).ok
        assert looked[-1] == name
    assert not brain.handle("go to the biology tab").ok
    assert not did
    brain.handle("open a new tab")
    brain.handle("go to the next tab")
    assert [action[0] for action in did] == ["keys", "keys"]
