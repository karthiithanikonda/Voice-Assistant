import pytest

from nova import files
from nova.store import Store


def names(folder):
    return sorted(str(path.relative_to(folder)).replace("\\", "/") for path in folder.rglob("*") if path.is_file())


def test_arrange_and_undo_lose_nothing(home, brain):
    folder = home / "Downloads"
    before = names(folder)
    assert brain.handle("arrange downloads").kind == "confirm"
    assert names(folder) == before  # nothing moves before the yes
    brain.handle("yes")
    assert names(folder) == ["Documents/essay.docx", "Images/photo.jpg", "Music/song.mp3", "PDFs/notes.pdf", "app.lnk", "half.crdownload"]
    brain.handle("undo")
    assert names(folder) == before
    assert not (folder / "Images").exists()


def test_never_overwrites(home):
    store, folder = Store(":memory:"), home / "Downloads"
    (folder / "Images").mkdir()
    (folder / "Images" / "photo.jpg").write_text("older")
    files.arrange(store, files.plan(folder))
    assert (folder / "Images" / "photo.jpg").read_text() == "older"
    assert (folder / "Images" / "photo (2).jpg").read_text() == "photo.jpg"


def test_stays_in_the_user_folder(home, tmp_path_factory):
    with pytest.raises(files.FileProblem):
        files.listing(tmp_path_factory.mktemp("elsewhere"))
    with pytest.raises(files.FileProblem):
        files.plan(home)


def test_leaves_projects_alone(home):
    project = home / "Documents" / "site"
    project.mkdir()
    (project / "package.json").write_text("{}")
    with pytest.raises(files.FileProblem):
        files.plan(project)


def test_finds_files_folders_and_movies(home, brain, did):
    (home / "Videos" / "Interstellar 2014.mp4").write_text("x")
    (home / "Documents" / "Physics Project").mkdir()
    assert "Interstellar 2014" in brain.handle("play movie interstellar").say
    assert did[-1] == ("show", home / "Videos" / "Interstellar 2014.mp4")
    brain.handle("open my physics project folder")
    assert did[-1] == ("show", home / "Documents" / "Physics Project")
    assert brain.handle("find file essay").data["paths"][0].endswith("essay.docx")


def test_creates_folders(home, brain):
    brain.handle("create a folder called Maths Notes in documents")
    assert (home / "Documents" / "Maths Notes").is_dir()
    assert not brain.handle("create a folder called ../..").ok
