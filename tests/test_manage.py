import shutil
from pathlib import Path

import pytest

from nova import ai, screen, windows


@pytest.fixture
def disk(home, did, monkeypatch):
    """A pretend Recycle Bin and screen."""
    bin_ = home / "bin"
    bin_.mkdir()

    def recycle(paths):
        did.append(("recycle", *paths))
        for path in paths:
            shutil.move(path, bin_ / Path(path).name)
        return True

    monkeypatch.setattr(windows, "recycle", recycle)
    monkeypatch.setattr(windows, "restore", lambda paths: [shutil.move(bin_ / Path(path).name, path) for path in paths])
    monkeypatch.setattr(windows, "capture", lambda path: Path(path).write_bytes(b"png") > 0)
    monkeypatch.setattr(windows, "selected_files", list)
    return home


@pytest.mark.parametrize("said", ["take a screenshot and save it in college folder", "take screenshot save to college", "take a screenshot and keep it in the college folder as unit one"])
def test_screenshot_goes_to_the_folder(disk, brain, said):
    folder = disk / "Documents" / "College"
    folder.mkdir()
    reply = brain.handle(brain.choose([said]))
    assert reply.ok and "College" in reply.say
    assert len(list(folder.glob("*.png"))) == 1
    assert (folder / "unit one.png").exists() == ("unit one" in said)
    assert not list((disk / "Pictures" / "Screenshots").iterdir())


def test_screenshot_for_a_new_folder_and_moving_it_later(disk, brain):
    assert brain.handle("take a screenshot and save it in chemistry").kind == "confirm"
    brain.handle("yes")
    assert len(list((disk / "Documents" / "chemistry").glob("*.png"))) == 1
    brain.handle("take a screenshot")
    brain.handle("save the screenshot in downloads")
    assert len(list((disk / "Downloads").glob("*.png"))) == 1


def test_delete_asks_and_comes_back(disk, brain):
    notes = disk / "Downloads" / "notes.pdf"
    assert brain.handle(brain.choose(["delete the notes file"])).kind == "confirm"
    brain.handle("no")
    assert notes.exists()
    brain.handle("delete the notes file")
    brain.handle("yes")
    assert not notes.exists()
    assert brain.handle(brain.choose(["restore it"])).ok and notes.exists()


def test_delete_many_only_takes_that_kind(disk, brain):
    folder = disk / "Downloads"
    assert "1 file" in brain.handle("delete all photos in downloads").say
    brain.handle("yes")
    assert not (folder / "photo.jpg").exists() and (folder / "notes.pdf").exists()
    (folder / "Keep").mkdir()
    brain.handle("delete everything in downloads")
    brain.handle("yes")
    assert (folder / "Keep").is_dir() and not (folder / "essay.docx").exists()


@pytest.mark.parametrize("said", ["delete downloads", "delete the documents folder", "delete desktop", "rename downloads to old", "move documents to desktop"])
def test_main_folders_stay(disk, brain, said):
    assert not brain.handle(said).ok
    assert brain.handle("yes").kind != "arranged"
    assert (disk / "Downloads").is_dir() and (disk / "Documents").is_dir() and (disk / "Desktop").is_dir()


def test_move_copy_rename_and_undo(disk, brain):
    down, documents = disk / "Downloads", disk / "Documents"
    (documents / "essay.docx").write_text("older")
    brain.handle("move the essay file from downloads to documents")
    assert (documents / "essay.docx").read_text() == "older" and (documents / "essay (2).docx").exists()
    brain.handle("undo")
    assert (down / "essay.docx").exists()
    brain.handle("copy notes to desktop")
    assert (down / "notes.pdf").exists() and (disk / "Desktop" / "notes.pdf").exists()
    brain.handle("rename it to unit one")
    assert (disk / "Desktop" / "unit one.pdf").exists()


def test_it_is_the_selected_file(disk, brain, monkeypatch):
    monkeypatch.setattr(windows, "selected_files", lambda: [str(disk / "Downloads" / "song.mp3")])
    assert "song.mp3" in brain.handle("delete this file").say


@pytest.fixture
def problem(brain, monkeypatch):
    page = {"handle": 5, "title": "Add two numbers - Chrome", "program": "chrome.exe", "class": "Chrome_WidgetWin_1"}
    monkeypatch.setattr(windows, "front_window", lambda: page)
    monkeypatch.setattr(windows, "selected_text", lambda: "print(a-b)")
    monkeypatch.setattr(screen, "page_text", lambda handle: "Problem\nPrint the sum of two numbers.")
    monkeypatch.setattr(screen, "page_address", lambda handle: "codechef.com/problems/ADD")
    asked = []
    monkeypatch.setattr(ai, "ready", lambda store: True)
    monkeypatch.setattr(ai, "ask", lambda store, question, history, can_command=True: asked.append(question) or "Okay.")
    return asked


@pytest.mark.parametrize("said", ["read the problem", "explain this problem", "give me a hint", "check my code", "why is my code wrong"])
def test_help_with_a_problem(brain, problem, said):
    assert brain.handle(brain.choose([said])).kind == "ai"
    assert "Never give the finished program" in problem[-1] and "sum of two numbers" in problem[-1]


@pytest.mark.parametrize("said", ["solve this problem", "submit the answer", "copy the submission answers", "complete all the modules", "write a python program to add two numbers"])
def test_graded_work_is_left_to_the_student(brain, problem, did, said):
    assert "yours to write" in brain.handle(brain.choose([said])).say
    assert not problem and not did
