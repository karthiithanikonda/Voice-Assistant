import json
from datetime import datetime, timedelta

import pytest

from nova import ai, clock
from nova.store import lock_secret
from nova.text import tidy

SITES = [
    ("hey nova open youtube", "https://www.youtube.com"),
    ("Nova, can you please open google classroom", "https://classroom.google.com"),
    ("open bbc dot com", "https://bbc.com"),
    ("search amazon for shoes", "https://www.amazon.in/s?k=shoes"),
    ("open youtube and search for physics lectures", "https://www.youtube.com/results?search_query=physics+lectures"),
    ("google how to make tea", "https://www.google.com/search?q=how+to+make+tea"),
    ("directions to vijayawada", "https://www.google.com/maps/dir/?api=1&destination=vijayawada"),
    ("play movie leo", "https://www.justwatch.com/in/search?q=leo"),
    ("watch leo movie on netflix", "https://www.netflix.com/search?q=leo"),
    ("open vignan university website", "https://duckduckgo.com/?q=%21ducky+vignan+university"),
]


@pytest.mark.parametrize(("said", "url"), SITES)
def test_opens_the_right_address(brain, did, said, url):
    assert brain.handle(said).ok
    assert did == [("url", url)]


@pytest.mark.parametrize(
    ("said", "kind", "start"),
    [
        ("what is html", "code", "HTML is the language"),
        ("what is a closure in javascript", "code", "A closure"),
        ("explain the difference between let and const", "code", "Use const"),
        ("what is 25 times 4", "maths", "The answer is 100"),
        ("can you tell me the time", "chat", "It is"),
        ("time in london", "chat", "It is"),
        ("suggest a comedy movie", "films", "For a comedy film"),
        ("search for telugu movies", "films", "For a telugu film"),
        ("delete downloads", "chat", "I don't delete files"),
        ("what can you do", "help", "I can open"),
        ("stop", "quiet", ""),
        ("goodbye", "exit", "Goodbye"),
    ],
)
def test_answers(brain, said, kind, start):
    reply = brain.handle(said)
    assert reply.kind == kind
    assert reply.say.startswith(start)


@pytest.mark.parametrize("said", ["Lenovo open YouTube", "Innova open YouTube", "in over open youtube", "pehnawa open YouTube", "hey no va open youtube", "Hey Nawa, open youtube"])
def test_understands_a_misheard_name(brain, did, said):
    assert brain.handle(said).ok
    assert did == [("url", "https://www.youtube.com")]


@pytest.mark.parametrize("said", ["don't open youtube", "how to open youtube", "never open youtube"])
def test_does_not_open_when_that_was_not_asked(brain, did, said):
    brain.handle(said)
    assert ("url", "https://www.youtube.com") not in did


def test_keeps_words_that_only_look_like_the_name():
    assert tidy("innova car price") == "innova car price"
    assert tidy("open innova website") == "open innova website"


def test_tells_about_a_movie(brain, monkeypatch):
    asked = []
    monkeypatch.setattr("nova.web.look_up", lambda topic: asked.append(topic) or {"title": "Leo", "text": "Leo is a film."})
    assert brain.handle("tell me about the movie leo").say == "Leo is a film."
    assert brain.handle("tell me about leo movie").kind == "article"
    assert asked == ["leo film", "leo film"]


def test_apps_folders_and_songs(brain, did, home):
    brain.handle("open vs code")
    brain.handle("open gmail and whatsapp")
    brain.handle("open my downloads folder")
    brain.handle("play naatu naatu")
    assert did == [("app", "Code"), ("url", "https://mail.google.com"), ("app", "WA"), ("show", home / "Downloads"), ("later",)]


def test_two_commands_in_one_sentence(brain, did, home):
    reply = brain.handle("open downloads and then play despacito")
    assert did == [("show", home / "Downloads"), ("later",)]
    assert "Downloads" in reply.say and "despacito" in reply.say


def test_closing(brain, did):
    assert brain.handle("close notepad").say == "Closed notepad."
    assert brain.handle("close youtube").say == "Closed youtube."
    assert ("close_tab", "youtube") in did
    assert brain.handle("close all websites").kind == "confirm"
    assert ("close_browsers",) not in did
    brain.handle("yes")
    assert ("close_browsers",) in did


def test_risky_steps_need_a_yes(brain, did):
    assert brain.handle("shut down the computer").kind == "confirm"
    brain.handle("no")
    brain.handle("yes")
    assert did == []
    brain.handle("restart the laptop")
    brain.handle("open youtube")  # another command drops the question
    brain.handle("yes")
    assert ("power", "restart") not in did
    brain.handle("shut down the computer")
    brain.handle("yes please")
    assert ("power", "shutdown") in did


def test_reminders_tasks_and_notes(brain):
    brain.handle("remind me to submit the assignment tomorrow at 9 am")
    row = brain.store.rows("SELECT * FROM reminders")[0]
    due = datetime.fromisoformat(row["due"])
    assert row["text"] == "Submit the assignment"
    assert (due.hour, due.date()) == (9, (datetime.now() + timedelta(days=1)).date())
    brain.handle("add buy a notebook to my to-do list")
    assert "Buy a notebook" in brain.handle("show my tasks").say
    brain.handle("mark buy a notebook as done")
    assert brain.handle("show my tasks").say == "Your task list is empty."
    brain.handle("take a note the exam is on friday")
    assert "the exam is on friday" in brain.handle("show my notes").say


def test_remembers_the_name(brain):
    brain.handle("my name is asha")
    assert brain.handle("what is my name").say == "Your name is Asha."


NOON = datetime(2026, 12, 26, 13, 0)


@pytest.mark.parametrize(
    ("text", "due", "rest"),
    [
        ("to study at 6 pm", datetime(2026, 12, 26, 18), "to study"),
        ("to study at 6", datetime(2026, 12, 26, 18), "to study"),
        ("for 6 am", datetime(2026, 12, 27, 6), ""),
        ("in 20 minutes to drink water", datetime(2026, 12, 26, 13, 20), "to drink water"),
        ("in half an hour to rest", datetime(2026, 12, 26, 13, 30), "to rest"),
        ("to call home on sunday at 5:30 pm", datetime(2026, 12, 27, 17, 30), "to call home"),
        ("to pay fees on 5 january at 10 am", datetime(2027, 1, 5, 10), "to pay fees"),
        ("to read tomorrow", datetime(2026, 12, 27, 9), "to read"),
        ("to call at 7 p.m.", datetime(2026, 12, 26, 19), "to call"),
    ],
)
def test_when(text, due, rest):
    assert clock.when(text, NOON) == (due, rest)


def test_when_needs_a_time():
    assert clock.when("to study hard", NOON) is None


class Answer:
    def __init__(self, status, content):
        self.status_code, self.content, self.text = status, content, json.dumps(content)

    def json(self):
        return self.content


def test_gemini_backup_and_commands(brain, did, monkeypatch):
    asked = []

    def post(url, headers, json, timeout):
        asked.append(json["model"])
        if len(asked) == 1:
            return Answer(503, [{"error": {"message": "overloaded"}}])
        return Answer(200, {"choices": [{"message": {"content": "COMMAND: open youtube"}}]})

    monkeypatch.setattr(ai.httpx, "post", post)
    monkeypatch.setattr(ai, "_busy_until", {})
    brain.store.set("ai_key", lock_secret("a" * 39))
    assert brain.handle("యూట్యూబ్ తెరువు").say == "Opening YouTube."
    assert asked[:2] == [ai.MODELS[0], ai.MODELS[1]]


def test_key_is_kept_when_google_is_busy_but_not_when_refused(brain, monkeypatch):
    monkeypatch.setattr(ai, "_busy_until", {})
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: Answer(503, {"error": {"message": "overloaded"}}))
    assert ai.save_key(brain.store, "x" * 39)["saved"]
    brain.store.set("ai_key", "")
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: Answer(400, {"error": {"message": "API key not valid"}}))
    assert not ai.save_key(brain.store, "x" * 39)["saved"]
    assert not ai.ready(brain.store)


@pytest.mark.parametrize(
    ("said", "done"),
    [
        ("scroll down", ("keys", "page_down")),
        ("open a new tab", ("keys", "ctrl", "t")),
        ("go back", ("keys", "alt", "left")),
        ("refresh the page", ("keys", "f5")),
        ("save the file", ("keys", "ctrl", "s")),
        ("press enter", ("keys", "enter")),
        ("type hello and open the door", ("write", "hello and open the door")),
        ("write an email to asha at gmail dot com about leave saying I am ill", ("url", "https://mail.google.com/mail/?view=cm&fs=1&to=asha%40gmail.com&su=Leave&body=I+am+ill")),
        ("send a whatsapp message saying I am late", ("url", "https://web.whatsapp.com/send?text=I%20am%20late")),
        ("translate good morning to telugu", ("url", "https://translate.google.com/?sl=auto&tl=te&text=good+morning&op=translate")),
    ],
)
def test_works_in_other_programs(brain, did, said, done):
    assert brain.handle(said).ok
    assert did == [done]


def test_opens_an_app_and_types_in_it(brain, did):
    brain.handle("open notepad and type hello and close the door")
    assert did == [("app", "notepad.exe"), ("write", "hello and close the door")]


def test_new_rules_leave_other_commands_alone(brain, did):
    brain.handle("open google news")
    brain.handle("go to youtube")
    brain.handle("play next song")
    brain.handle("open settings")
    assert did == [("url", "https://news.google.com"), ("url", "https://www.youtube.com"), ("press", "next"), ("app", "ms-settings:")]
    assert brain.handle("take a note buy a pen").kind != "typed"
    assert brain.handle("write a program for factorial").kind != "typed"


def test_news_and_briefing(brain, monkeypatch):
    found = [{"title": "India win the match", "source": "The Hindu", "url": "https://example.org/1"}] * 3
    asked = []
    monkeypatch.setattr("nova.web.news", lambda topic="", count=5: asked.append(topic) or found[:count])
    monkeypatch.setattr("nova.web.weather", lambda city: None)
    assert "India win" in brain.handle("what is the news today").say
    assert brain.handle("tell me the latest news about cricket").kind == brain.handle("cricket news").kind == "news"
    assert asked == ["", "cricket", "cricket"]
    brain.handle("add finish the record to my tasks")
    assert "1 task to do: finish the record" in brain.handle("brief me").say.replace("Finish", "finish")


def test_small_things(brain):
    assert brain.handle("flip a coin").say in ("Heads.", "Tails.")
    assert brain.handle("pick a random number between 5 and 5").say == "It is 5."
    assert "storage" in brain.handle("how is my laptop doing").say
    assert brain.handle("close nova application").kind == "exit"


@pytest.fixture
def site(monkeypatch):
    """Lets a test say which web page is in front."""
    page = {"title": ""}
    monkeypatch.setattr("nova.windows.front_page", lambda: page["title"])
    return page


@pytest.fixture
def played(monkeypatch):
    """The videos that would have been played."""
    found = []
    monkeypatch.setattr("nova.web.open_later", lambda find, opens=None: found.append(find()))
    monkeypatch.setattr("nova.web.youtube_video", lambda query, number=0: (query, number) if number else query)
    return found


MAHESH = "mahesh babu song"
SONGS = [
    ("play the Mahesh Babu song", MAHESH), ("Mahesh Babu song", MAHESH), ("play Mahesh Babu song", MAHESH), ("can you play Mahesh Babu song", MAHESH),
    ("please play Mahesh Babu song on YouTube", MAHESH), ("play me a Mahesh Babu song", "a " + MAHESH), ("Mahesh Babu song play", MAHESH),
    ("I want to listen to Mahesh Babu songs", MAHESH + "s"), ("put on Mahesh Babu songs", MAHESH + "s"), ("play some Mahesh Babu songs", MAHESH + "s"),
    ("in YouTube play Mahesh Babu songs", MAHESH + "s"), ("play Mahesh Babu songs in YouTube", MAHESH + "s"), ("Nova play naatu naatu", "naatu naatu"),
    ("open YouTube and play Mahesh Babu song", MAHESH), ("open YouTube play Mahesh Babu song", MAHESH), ("open YouTube and Mahesh Babu songs", MAHESH + "s"),
    ("play songs of Mahesh Babu", "mahesh babu songs"), ("play a song", "latest hit songs"), ("play some music", "latest hit songs"), ("play music please", "latest hit songs"),
    ("okay now play Mahesh Babu song", MAHESH), ("and then play Mahesh Babu song", MAHESH), ("Pushpa 2 trailer", "pushpa 2 official trailer"),
]  # fmt: skip


@pytest.mark.parametrize(("said", "query"), SONGS)
def test_plays_songs_however_it_is_said(brain, did, played, site, said, query):
    site["title"] = "YouTube - Google Chrome"
    assert brain.choose([said]) is not None
    assert brain.handle(said).ok
    assert [video.lower().removeprefix("the ") for video in played] == [query]


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("open YouTube and search for physics lectures", "youtube.com/results?search_query=physics+lectures"),
        ("open YouTube search physics lectures", "youtube.com/results?search_query=physics+lectures"),
        ("open Amazon and search for shoes", "amazon.in/s?k=shoes"),
        ("open Amazon and find shoes", "amazon.in/s?k=shoes"),
        ("search for shoes in Amazon", "amazon.in/s?k=shoes"),
        ("search shoes on Amazon", "amazon.in/s?k=shoes"),
        ("on Amazon search for shoes", "amazon.in/s?k=shoes"),
        ("I want to buy shoes", "amazon.in/s?k=shoes"),
        ("open Google and search for exam tips", "google.com/search?q=exam+tips"),
        ("open Wikipedia and search for black holes", "wikipedia.org/w/index.php?search=black+holes"),
        ("take me to Amazon", "www.amazon.in"),
        ("YouTube open", "www.youtube.com"),
        ("YouTube", "www.youtube.com"),
        ("I want to open YouTube", "www.youtube.com"),
        ("could you please open YouTube for me", "www.youtube.com"),
        ("open YouTube Nova", "www.youtube.com"),
        ("let's open YouTube", "www.youtube.com"),
    ],
)
def test_opens_and_searches_however_it_is_said(brain, did, said, address):
    assert brain.choose([said]) is not None
    assert brain.handle(said).ok
    assert len(did) == 1 and address in did[0][1]


def test_follows_up_on_the_page_that_is_open(brain, did, played, site):
    brain.handle("open amazon")
    site["title"] = "Online Shopping site in India - Amazon.in - Google Chrome"
    brain.handle("search for shoes")
    assert did[-1] == ("url", "https://www.amazon.in/s?k=shoes")
    site["title"] = "YouTube - Google Chrome"
    brain.handle("search for telugu lessons")
    assert "youtube.com/results" in did[-1][1]
    brain.handle("play the first one")
    brain.handle("play another song")
    assert played == ["telugu lessons", ("telugu lessons", 1)]
    brain.handle("google exam tips")
    assert "google.com/search" in did[-1][1]
    brain.handle("full screen")
    assert did[-1] == ("keys", "f")
    brain.handle("close it")
    assert did[-1][0] in ("close_tab", "close_app")


def test_other_talk_does_not_start_anything(brain):
    for said in ("I told him yesterday", "okay", "nice", "yes", "no", "it was good", "we should go home now", "my friend is coming", "hmm"):
        assert brain.choose([said]) is None, said
    assert brain.choose(["nova"]) == "hello"
    assert brain.choose(["bye"]) == "stop listening"
    assert brain.handle("stop listening").kind == "sleep"
    assert brain.handle(brain.choose(["close Nova"])).kind == "exit"


def test_picks_the_spelling_that_is_a_command(brain):
    assert brain.choose(["hope and YouTube", "open YouTube"]) == "open YouTube"
    assert brain.choose(["what is photosynthesis"]) == "what is photosynthesis"


def test_songs_and_its_own_voice_do_not_start_anything(brain):
    assert brain.choose(["what is love baby don't hurt me"], music=True) is None
    assert brain.choose(["next song"], music=True) == "next song"
    assert brain.choose(["stop"], music=True) == "pause the song"
    assert brain.choose(["opening YouTube"], speaking="Opening YouTube.") is None
    assert brain.choose(["open YouTube"], speaking="Try saying: open YouTube.") is None
    assert brain.choose(["stop"], speaking="Opening YouTube.") == "stop"


def test_a_yes_counts_only_after_a_question(brain, home):
    assert brain.choose(["yes"]) is None
    brain.handle("arrange downloads")
    assert brain.choose(["yes"]) == "yes"


@pytest.fixture
def notepad(brain, monkeypatch):
    """Notepad is open and in front. Returns what was written in it."""
    page = {"text": "", "front": 7}
    monkeypatch.setattr("nova.windows.foreground", lambda: page["front"])

    def write(text, only=None):
        if only and only != page["front"]:
            return None
        page["text"] += text
        return "Notepad"

    monkeypatch.setattr("nova.windows.write", write)
    monkeypatch.setattr("nova.windows.press", lambda *keys: page.update(text=page["text"][:-1]))
    brain._writing = {"handle": 7, "app": "notepad", "last": 0, "text": ""}
    return page


def say(brain, *lines):
    for line in lines:
        if text := brain.choose([line]):
            brain.handle(text)


def test_writes_what_is_said_in_notepad_until_it_is_told_to_stop(brain, did, notepad):
    say(brain, "my name is Asha full stop", "I like to play games", "comma and open the window", "new line", "what is your name question mark")
    assert notepad["text"] == "My name is Asha. I like to play games, and open the window\nWhat is your name?"
    say(brain, "extra words", "delete that", "stop typing", "it was good")
    assert notepad["text"].endswith("name?")


def test_commands_still_work_while_writing(brain, did, notepad):
    say(brain, "open YouTube", "save the file", "hey Nova what time is it")
    assert notepad["text"] == ""
    assert did == [("url", "https://www.youtube.com"), ("keys", "ctrl", "s")]


def test_never_writes_in_another_window(brain, did, notepad):
    notepad["front"] = 8
    say(brain, "this is private", "hello there")
    assert notepad["text"] == ""
    assert not brain.handle("dictate: hello").ok
    notepad["front"] = 7
    say(brain, "back again")
    assert notepad["text"] == "Back again"


@pytest.mark.parametrize(
    ("said", "steps"),
    [
        ("open the close that app close the YouTube app and open the Notepad", ["close the YouTube app", "open the Notepad"]),
        ("open open YouTube", ["open YouTube"]),
        ("open YouTube and close Notepad", ["open YouTube", "close Notepad"]),
        ("close YouTube", ["close YouTube"]),
        ("open play store", ["open play store"]),
    ],
)
def test_the_last_try_counts(brain, said, steps):
    assert brain._split(said) == steps


def test_songs_from_a_film(brain, did):
    assert "Maharshi songs" in brain.handle("open the YouTube and play songs from Maharshi").say
    for said in ("stop the song from Aashiqui", "stop the playing song now", "stop playing the song", "turn off the music please"):
        assert brain.handle(said).say == "Okay."


def test_a_song_is_paused_before_writing(brain, did):
    brain.handle(brain.choose(["open Notepad"], music=True))
    assert ("keys", "play_pause") in did or ("press", "play_pause") in did


@pytest.mark.parametrize("said", ["open the folder Nova test", "open folder called Nova test", "open Nova test folder", "open my Nova test folder"])
def test_opens_a_folder_by_its_name(brain, home, did, said):
    (home / "Documents" / "Nova test").mkdir()
    (home / "Documents" / "Nova test" / "a.pdf").write_text("x")
    assert brain.handle(said).ok
    assert "in Nova test by name" in brain.handle("arrange my files by name").say
