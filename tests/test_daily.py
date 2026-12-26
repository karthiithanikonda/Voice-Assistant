"""Everyday sentences and what they must start. Nothing is really opened."""

import pytest


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("turn on bluetooth", "ms-settings:bluetooth"), ("turn off the wifi", "ms-settings:network-wifi"), ("turn on dark mode", "ms-settings:colors"),
        ("book movie tickets", "bookmyshow"), ("book a train ticket", "irctc"), ("order a pizza", "swiggy"), ("i want to book a flight to delhi", "flights"),
        ("open recycle bin", "RecycleBin"), ("open file explorer", "explorer.exe"), ("open c drive", "C:"), ("start a stopwatch", "ms-clock"),
        ("youtube open cheyyi", "youtube.com"), ("100 dollars in rupees", "google.com/search"), ("what is the cricket score", "google.com/search"),
        ("how to say thank you in telugu", "translate.google"), ("write a program to add two numbers in python", "google.com/search"),
        ("open google maps and search for hyderabad", "maps"), ("undo", "'z'"), ("close this tab", "close_front_tab"), ("write a leave letter to the principal for fever", "because of fever"),
    ],
)  # fmt: skip
def test_everyday_requests(brain, did, said, expected):
    assert (chosen := brain.choose([said]))
    reply = brain.handle(chosen)
    assert reply.ok, reply.say
    assert expected in str(did)


@pytest.mark.parametrize("said", ["tell me a story", "motivate me", "quiz me", "make a study plan", "is my laptop charging", "what day is tomorrow", "how much time is left on the timer", "speak slowly"])
def test_answers_by_itself(brain, did, said, monkeypatch):
    monkeypatch.setattr("nova.windows.battery", lambda: (80, True))
    assert brain.handle(brain.choose([said])).ok
    assert not did


def test_quiz_and_name(brain):
    assert brain.choose(["answer"]) is None
    brain.handle("quiz me")
    assert brain.handle(brain.choose(["answer"])).say.startswith("The answer is")
    brain.handle("change your name to jarvis")
    assert brain.choose(["jarvis open youtube"]) == "open youtube"


def test_sleep_asks_first(brain):
    assert brain.handle("put the laptop to sleep").kind == "confirm"


def test_talk_between_people_opens_nothing(brain, did):
    brain.handle("what are you doing tomorrow")
    assert not [one for one in did if one[0] == "url"]


@pytest.mark.parametrize(
    ("said", "done"),
    [
        ("close every window", "close_all"), ("close all windows", "close_all"), ("close every windows or tabs", "close_all"), ("close everything", "close_all"),
        ("close all the apps in my system", "close_all"), ("close all open windows and tabs", "close_all"), ("close every tab", "close_browsers"), ("close all tabs", "close_browsers"),
        ("close all the websites", "close_browsers"), ("close this window", None),
    ],
)  # fmt: skip
def test_closes_everything_only_after_a_yes(brain, did, monkeypatch, said, done):
    monkeypatch.setattr("nova.windows.close_front_window", lambda: "Paint")
    reply = brain.handle(brain.choose([said]))
    assert not did
    if done:
        assert reply.kind == "confirm"
        brain.handle("yes")
        assert did == [(done,)]
    else:
        assert reply.say == "Closed Paint."
