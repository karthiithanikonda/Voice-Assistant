"""Commands inside the window in front. WhatsApp, the folders and the pages are pretend ones."""

import pytest

from nova import chats, names, screen, web, windows

PEOPLE = ["Shiva Kumar (IT) 3rd year", "Siva Reddy", "Mahesh", "Lakshmi", "College Friends", "Ravi Teja", "Asha (You)"]


def window(title="WhatsApp", program="whatsapp.root.exe", kind="WinUIDesktopWin32WindowClass"):
    return {"handle": 7, "title": title, "program": program, "class": kind}


@pytest.fixture
def chat(monkeypatch, did):
    """A pretend WhatsApp that is open in front."""
    state = {"open": None, "box": "", "sent": []}

    def open_chat(name):
        state["open"] = name
        return True

    def write(name, text):
        state["box"] = text
        return state["open"] == name

    def send(name, text):
        state["sent"].append((name, text))
        state["box"] = ""
        return True

    monkeypatch.setattr(windows, "front_window", window)
    monkeypatch.setattr(windows, "find_app", lambda name: ("whatsapp", "WA") if "whats" in name else ("vlc media player", "VLC") if "vlc" in name else None)
    monkeypatch.setattr(chats, "windows_of", lambda: [window()])
    monkeypatch.setattr(chats, "ready", lambda seconds=0: True)
    monkeypatch.setattr(chats, "look", lambda said: [chats.Chat(name, None) for name in PEOPLE])
    monkeypatch.setattr(chats, "current", lambda: state["open"])
    monkeypatch.setattr(chats, "waiting", lambda name: state["box"])
    for function in (open_chat, write, send):
        monkeypatch.setattr(chats, function.__name__, function)
    return state


@pytest.mark.parametrize(
    ("said", "real"),
    [("shive kumar", "Shiva Kumar"), ("sivakumar", "Shiva Kumar (IT)"), ("laxmi", "Lakshmi"), ("dipti", "Deepthi"), ("raviteja", "Ravi Teja"), ("bavani", "Bhavani"), ("data base notes", "Database_Notes")],
)
def test_names_that_sound_alike(said, real):
    assert names.score(said, real) >= 0.85


@pytest.mark.parametrize(("said", "real"), [("mahesh", "Ramesh"), ("ravi", "Rani"), ("amma", "Anna"), ("siva", "Sita"), ("hello", "Helen")])
def test_other_names_stay_apart(said, real):
    assert names.score(said, real) < 0.85


@pytest.mark.parametrize("said", ["go to sivakumar", "open Shive Kumar contact", "search shiva kumar", "open sivakumar chat", "find siva kumar in whatsapp", "open the chat with shiva kumar", "sivakumar"])
def test_a_name_in_whatsapp_opens_that_chat(brain, did, chat, said):
    brain._last = (__import__("time").monotonic(), "whatsapp")
    reply = brain.handle(brain.choose([said]))
    assert chat["open"] == PEOPLE[0], reply.say
    assert not [action for action in did if action[0] == "url"]


@pytest.mark.parametrize(
    ("said", "who", "text"),
    [
        ("send message to shiva kumar hello how are you", PEOPLE[0], "Hello how are you"), ("send a message to mahesh saying I will be late", "Mahesh", "I will be late"),
        ("send hi to laxmi", "Lakshmi", "Hi"), ("message ravi teja where are you", "Ravi Teja", "Where are you"), ("message myself buy milk", "Asha (You)", "Buy milk"), ("send hi to myself", "Asha (You)", "Hi"), ("tell mahesh that I am coming", "Mahesh", "I am coming"),
        ("send a whatsapp message to mahesh saying good morning", "Mahesh", "Good morning"),
    ],
)  # fmt: skip
def test_a_message_waits_for_a_yes(brain, chat, said, who, text):
    reply = brain.handle(brain.choose([said]))
    assert reply.kind == "confirm" and chat["sent"] == []
    assert chat["box"] == text
    assert brain.handle(brain.choose(["yes"])).say.startswith("Sent to")
    assert chat["sent"] == [(who, text)]


@pytest.mark.parametrize(
    "said", ["send message hello how are you", "send a whatsapp message saying hello how are you", "send message to him hello how are you", "type the message hello how are you", "type hello how are you", "send hello how are you", "reply hello how are you"]
)
def test_a_message_in_the_open_chat(brain, chat, said):
    chat["open"] = "Mahesh"
    assert brain.handle(brain.choose([said])).kind == "confirm"
    assert chat["box"] == "Hello how are you"
    brain.handle("no")
    assert chat["sent"] == []


def test_several_people_are_a_question(brain, chat):
    reply = brain.handle("open siva")
    assert reply.kind == "choose" and chat["open"] is None
    assert brain.handle(brain.choose(["the second one"])).ok
    assert chat["open"] in (PEOPLE[0], PEOPLE[1])
    brain.handle("open siva")
    brain.handle(brain.choose(["siva reddy"]))
    assert chat["open"] == "Siva Reddy"


def test_the_message_can_come_next(brain, chat):
    assert brain.handle("send a message to mahesh").kind == "ask"
    assert brain.handle(brain.choose(["I will call you in the evening"])).kind == "confirm"
    assert chat["box"] == "I will call you in the evening"
    brain.handle("no")
    brain.handle("send a message to mahesh")
    assert brain.handle("the project is ready today").kind == "confirm"  # typed
    assert chat["box"] == "The project is ready today" and "project" not in str(brain.store.recent(20))
    brain.handle("no")
    brain.handle("send a message to mahesh")
    assert brain.handle("no").kind != "confirm"


def test_unknown_people_do_not_open_google(brain, did, chat):
    assert not brain.handle("open venkatesh").ok
    assert not did


def test_other_commands_still_work_in_whatsapp(brain, did, chat):
    for said, expected in [("open youtube", "youtube.com"), ("open vlc", "VLC"), ("search google for cats", "google.com/search"), ("open downloads", "Downloads"), ("scroll down", "page_down")]:
        brain.handle(brain.choose([said]))
        assert expected in str(did[-1]), said


def test_messages_are_not_kept(brain, chat):
    brain.handle("send message to mahesh my secret is blue")
    brain.handle("yes")
    assert "secret" not in str(brain.store.recent(20)) and "Mahesh" not in str(brain.store.recent(20))


@pytest.fixture
def folder(monkeypatch, did, home):
    place = home / "Documents" / "College"
    (place / "Deepfake_Detection").mkdir(parents=True)
    for name in ("DBMS Unit 2 notes.pdf", "Passport scan.pdf", "resume_final.docx", "deepfake report.docx", "Deep Fake slides.pptx", "budget.xlsx"):
        (place / name).write_text(name)
    monkeypatch.setattr(windows, "front_window", lambda: window("College - File Explorer", "explorer.exe", "CabinetWClass"))
    monkeypatch.setattr(windows, "explorer_folder", lambda: str(place))
    monkeypatch.setattr(windows, "explorer_go", lambda path: did.append(("go", path)) or True)
    return place


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("open the resume", "resume_final"), ("open dbms notes", "DBMS Unit 2"), ("search the folder of my passport details", "Passport scan"), ("show the passport details in the folder explorer file explorer", "Passport scan"),
        ("open deep fake detection", "Deepfake_Detection"), ("open budget file", "budget.xlsx"), ("find passport", "Passport scan"), ("go to document section", "Documents"), ("open file explorer and go to document section", "Documents"),
        ("open file explorer in the document section go", "Documents"), ("go to gallery", "e88865ea"),
    ],
)  # fmt: skip
def test_names_in_the_open_folder(brain, did, folder, said, expected):
    reply = brain.handle(brain.choose([said]))
    assert reply.ok, reply.say
    assert expected in str(did[-1])
    assert not [action for action in did if action[0] == "url"]


@pytest.mark.parametrize("said", ["arrange the all the files related to the deep fake detection in into a one folder", "put all files about deepfake in one folder"])
def test_files_about_one_thing(brain, folder, said):
    reply = brain.handle(said)
    assert reply.kind == "confirm", reply.say
    assert (folder / "deepfake report.docx").exists()
    brain.handle("yes")
    assert (folder / "Deepfake_Detection" / "Deep Fake slides.pptx").exists() and (folder / "budget.xlsx").exists()
    brain.handle("undo")
    assert (folder / "deepfake report.docx").exists()


class Pressed:
    def __init__(self, name, pressed, kind=screen.LINK):
        self.name, self.kind, self.shown, self.id = name, kind, True, ""
        self.press = lambda: pressed.append(name) or True


def test_links_and_buttons_by_name(brain, did, monkeypatch):
    pressed = []
    monkeypatch.setattr(windows, "front_window", lambda: window("College portal - Google Chrome", "chrome.exe", "Chrome_WidgetWin_1"))
    monkeypatch.setattr(screen, "controls", lambda handle, *kinds, **more: [Pressed("Exam Results 2025", pressed), Pressed("Pay fees", pressed), Pressed("Submit form", pressed)])
    assert brain.handle("open exam results").ok and pressed == ["Exam Results 2025"]
    assert brain.handle("click on submit form").kind == "confirm" and len(pressed) == 1
    assert not brain.handle("click on pay fees").ok  # only the student pays
    assert len(pressed) == 1
    assert not brain.handle("click on timetable").ok


def test_after_a_search_play_means_the_same_thing(brain, did, monkeypatch):
    monkeypatch.setattr(windows, "front_page", lambda: "Doraemon - YouTube")
    brain.handle("search doraemon")
    brain.handle("play the new episode in English or Telugu any language")
    assert brain._played[0].lower().startswith("doraemon new episode")


@pytest.mark.parametrize(
    ("address", "site"),
    [("flipkart.com", "flipkart"), ("google.com/search?q=flipkart", "google"), ("https://www.google.com/maps/@17", "google maps"), ("music.youtube.com", "youtube music"), ("en.wikipedia.org/wiki/ISRO", "wikipedia"), ("w3schools.com/python", None)],
)
def test_the_address_says_which_website_it_is(address, site):
    assert web.site_at(address) == site
