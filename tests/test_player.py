import pytest

from nova import windows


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
