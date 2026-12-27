"""Open, find and arrange folders. Files are only ever moved here, and every move can be undone."""

import ctypes
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import names
from .store import Store, now

GROUPS = {
    "Images": "jpg jpeg png gif bmp webp svg heic tif tiff ico psd raw",
    "Videos": "mp4 mkv avi mov wmv flv webm m4v 3gp mpg mpeg ts",
    "Music": "mp3 wav flac aac ogg m4a wma opus",
    "PDFs": "pdf",
    "Documents": "doc docx odt rtf txt md epub tex wps",
    "Spreadsheets": "xls xlsx csv tsv ods",
    "Presentations": "ppt pptx odp key",
    "Archives": "zip rar 7z tar gz tgz bz2 xz",
    "Programs": "exe msi apk iso bat cmd",
    "Code": "py ipynb js mjs ts jsx tsx html css json java c cpp h cs php rb go rs sql sh xml yaml yml",
}
TYPE_OF = {"." + ending: group for group, endings in GROUPS.items() for ending in endings.split()}
# First words that many files share although they have nothing to do with each other.
COMMON = set("img image images dsc vid video whatsapp screenshot screen document doc scan file new copy final untitled the and photo picture download".split())
VIDEO = {ending for ending, group in TYPE_OF.items() if group == "Videos"}
# Shortcuts, half-finished downloads and system files stay where they are.
SKIP = {".lnk", ".url", ".ini", ".tmp", ".crdownload", ".part", ".partial", ".download", ".sys"}
# Opening these would run a program, so the folder is shown instead.
RUNS = set(".exe .msi .bat .cmd .com .ps1 .vbs .vbe .js .jse .wsf .wsh .scr .pif .hta .cpl .jar .reg .msc .lnk .url .py .pyw .apk .iso".split())
IGNORED_FOLDERS = {"appdata", "node_modules", "__pycache__", "venv", "env", "site-packages", "$recycle.bin"}
KNOWN = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B", "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
}  # fmt: skip
ALIASES = {
    "download": "downloads", "document": "documents", "my documents": "documents", "picture": "pictures", "photos": "pictures",
    "images": "pictures", "video": "videos", "movies": "videos", "songs": "music", "home screen": "desktop", "desk top": "desktop",
}  # fmt: skip


class FileProblem(Exception):
    """Something the student should hear about a file or folder."""


def home() -> Path:
    return Path(os.getenv("NOVA_HOME") or Path.home())


def known(name: str) -> Path | None:
    """The real place of a standard folder, even when OneDrive has moved it."""
    name = re.sub(r"^(?:my|the) |\s+(?:folder|directory)$", "", name.lower().strip(" ."))
    name = ALIASES.get(name, name)
    if name in ("home", "user"):
        return home()
    if name not in KNOWN:
        return None
    if sys.platform == "win32" and not os.getenv("NOVA_HOME"):
        path = ctypes.c_wchar_p()
        folder = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(KNOWN[name]).bytes_le)
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(path)) == 0:
            result = Path(path.value)
            ctypes.windll.ole32.CoTaskMemFree(path)
            return result
    return home() / name.title()


def allowed(path: str | Path) -> Path:
    """Only folders that belong to the student may be read or changed."""
    full = Path(path).expanduser().resolve()
    roots = [home().resolve(), *(place.resolve() for name in KNOWN if (place := known(name)))]
    inside = [full.relative_to(root).parts for root in roots if full == root or root in full.parents]
    if not inside or any(part.lower() in ("appdata", ".ssh", ".gnupg") for parts in inside for part in parts):
        raise FileProblem("I can only work with folders in your own user folder.")
    return full


def standard(path: Path) -> bool:
    """Whether this is the user folder or one of its main folders, which must stay."""
    return path == home().resolve() or path in [place.resolve() for name in KNOWN if (place := known(name))]


def _hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith((".", "~$")):
        return True
    return bool(getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x6)  # hidden or system


def _walk(roots: list[Path], seconds: float = 4, depth: int = 6):
    """Folders and files under the given places, nearest first, for a limited time."""
    stop, level, seen = time.monotonic() + seconds, [Path(root) for root in roots], set()
    for _ in range(depth):
        below = []
        for folder in level:
            if folder in seen or time.monotonic() > stop:
                continue
            seen.add(folder)
            try:
                for entry in os.scandir(folder):
                    if _hidden(entry):
                        continue
                    yield entry
                    if entry.is_dir(follow_symlinks=False) and entry.name.lower() not in IGNORED_FOLDERS:
                        below.append(Path(entry.path))
            except OSError:
                continue
        level = below


def _score(wanted: str, name: str) -> float:
    wanted, name = (re.sub(r"[\W_]+", " ", text.lower()).strip() for text in (wanted, name))
    if wanted == name or wanted.replace(" ", "") == name.replace(" ", ""):
        return 1
    words = wanted.split()
    if words and all(re.search(rf"\b{re.escape(word)}", name) for word in words):
        return 0.9 - min(len(name) - len(wanted), 60) / 400
    return max(difflib.SequenceMatcher(None, wanted, name).ratio() * 0.9, names.score(wanted, name) * 0.9)


def find(name: str, folders: bool, only: set[str] | None = None, count: int = 8) -> list[Path]:
    """The best matches for a spoken file or folder name, best first."""
    roots = [place for key in ("desktop", "documents", "downloads", "videos", "pictures", "music") if (place := known(key))]
    found = []
    for entry in _walk([*roots, home()]):
        if entry.is_dir(follow_symlinks=False) != folders:
            continue
        stem, ending = (entry.name, "") if folders else os.path.splitext(entry.name)
        if only and ending.lower() not in only:
            continue
        score = max(_score(name, stem), _score(name, entry.name))
        if score >= 0.72:
            found.append((score, entry.path))
    ranked = sorted(dict.fromkeys(found), key=lambda item: (-item[0], len(item[1])))
    return [Path(path) for _, path in ranked[:count]]


def fits(name: str, path: Path) -> float:
    return max(_score(name, path.stem), _score(name, path.name))


def inside(folder: Path, name: str) -> list[tuple[float, Path]]:
    """What fits a spoken name in an open folder, best first. Deeper folders only count when the folder itself has nothing."""
    for depth, seconds in ((1, 1), (4, 1.5)):
        found = [(score, Path(entry.path)) for entry in _walk([folder], seconds=seconds, depth=depth) if (score := fits(name, Path(entry.path))) >= 0.72]
        if found:
            return _ranked(found)
    return []


def anywhere(name: str) -> list[tuple[float, Path]]:
    """Files and folders of the student that fit a spoken name, best first."""
    roots = [place for key in ("desktop", "documents", "downloads", "pictures", "videos", "music") if (place := known(key))]
    found = []
    for entry in _walk([*roots, home()], seconds=3.5):
        if (score := fits(name, Path(entry.path))) >= 0.72:
            found.append((score, Path(entry.path)))
            if score == 1:
                break
    return _ranked(found)


def _ranked(found: list[tuple[float, Path]]) -> list[tuple[float, Path]]:
    return sorted(dict.fromkeys(found), key=lambda item: (-item[0], len(str(item[1]))))[:8]


def plan_topic(folder: Path, topic: str, target: str = "") -> dict:
    """Work out which loose files in a folder are about something, to put them in one folder."""
    folder = allowed(folder)
    whole = plan(folder, "type")  # refuses coding projects and the user folder itself
    words = names.simple(topic).split()
    wanted = [" ".join(words[:size]) for size in range(len(words), min(len(words), 2) - 1, -1)]  # "deep fake detection" is also "deep fake"
    fitting = [name for name in os.listdir(folder) if (folder / name).is_dir() and _score(topic, name) >= 0.85]
    group, taken, moves = target or (fitting[0] if fitting else topic.title()), set(), []
    group = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", group).strip(" .")[:80] or "Files"
    for move in whole["moves"]:
        if any(names.score(part, Path(move["name"]).stem) >= 0.88 for part in wanted):
            moves.append({"name": move["name"], "from": move["from"], "to": str(free_name(folder / group / move["name"], taken)), "group": group})
    return {"folder": str(folder), "name": folder.name, "by": "topic", "moves": moves, "skipped": 0, "groups": {group: len(moves)} if moves else {}}


def newest(folder: Path) -> Path | None:
    """The file that arrived last."""
    found = [entry for entry in os.scandir(folder) if entry.is_file() and not _hidden(entry) and os.path.splitext(entry.name)[1].lower() not in SKIP]
    return Path(max(found, key=lambda entry: entry.stat().st_mtime).path) if found else None


def folder_named(name: str) -> Path | None:
    if place := known(name):
        return place
    name = re.sub(r"^(?:my|the) |\s+(?:folder|directory)$", "", name.strip(" ."), flags=re.I)
    matches = find(name, folders=True, count=1) if len(name) > 1 else []
    return matches[0] if matches else None


def show(path: Path, on_screen: bool = False) -> None:
    """Open a folder, or a file in its own program. Programs are shown in their folder instead of being run.

    `on_screen` is for something in a folder that the student has open, which can be on another drive.
    """
    path = Path(path) if on_screen else allowed(path)
    if not path.exists():
        raise FileProblem("That file or folder is not there any more.")
    if sys.platform != "win32":
        return
    if path.is_file() and path.suffix.lower() in RUNS:
        subprocess.Popen(f'explorer.exe /select,"{path}"')
    else:
        os.startfile(path)


def listing(folder: Path) -> dict:
    folder = allowed(folder)
    if not folder.is_dir():
        raise FileProblem("That folder is not there.")
    folders, files = [], []
    try:
        for entry in os.scandir(folder):
            if _hidden(entry):
                continue
            info = entry.stat(follow_symlinks=False)
            item = {"name": entry.name, "path": entry.path, "changed": datetime.fromtimestamp(info.st_mtime).isoformat(timespec="minutes")}
            if entry.is_dir():
                folders.append(item)
            else:
                files.append(item | {"size": info.st_size, "group": group_of(entry.name)})
    except OSError as error:
        raise FileProblem("Windows did not let me read that folder.") from error
    root = home().resolve()
    return {
        "path": str(folder), "name": folder.name, "parent": str(folder.parent) if folder != root and root in folder.parents else None,
        "folders": sorted(folders, key=lambda f: f["name"].lower()), "files": sorted(files, key=lambda f: f["changed"], reverse=True),
        "groups": dict(Counter(file["group"] for file in files).most_common()),
    }  # fmt: skip


def group_of(name: str) -> str:
    return TYPE_OF.get(os.path.splitext(name)[1].lower(), "Other files")


def free_name(target: Path, taken: set[Path] | None = None) -> Path:
    """The same name with a number when it is already used, so that nothing is ever overwritten."""
    taken = set() if taken is None else taken
    choice, count = target, 1
    while choice in taken or choice.exists():
        count += 1
        choice = target.with_name(f"{target.stem} ({count}){target.suffix}")
    taken.add(choice)
    return choice


def _name_words(name: str) -> list[str]:
    """'Physics_Unit-2 notes (1)' as physics, unit, notes. Numbers and dates say nothing about the topic."""
    return [word for word in re.findall(r"[^\W\d_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower()) if len(word) > 2]


def group_by_name(names: list[str], folders: list[str]) -> dict[str, str]:
    """Files go to the folder that has their name, or to a new one when several names start alike. The rest go by type."""
    words = {name: _name_words(os.path.splitext(name)[0]) for name in names}
    ready = {folder: set(_name_words(folder)) for folder in folders if folder not in GROUPS and folder != "Other files" and _name_words(folder)}
    starts = Counter(tuple(found[:size]) for found in words.values() for size in (1, 2) if len(found) >= size)
    result = {}
    for name, found in words.items():
        fitting = [folder for folder, wanted in ready.items() if wanted <= set(found)]
        shared = next((found[:size] for size in (2, 1) if len(found) >= size and starts[tuple(found[:size])] > 1 and found[0] not in COMMON), None)
        result[name] = max(fitting, key=lambda folder: len(ready[folder])) if fitting else " ".join(shared).title() if shared else group_of(name)
    return result


def plan(folder: Path, by: str = "type") -> dict:
    """Work out where each loose file would go, by type, name or date. Nothing is changed."""
    folder = allowed(folder)
    if not folder.is_dir():
        raise FileProblem("That folder is not there.")
    if folder == home().resolve():
        raise FileProblem("Please choose a folder inside your user folder, such as Downloads.")
    names = {name.lower() for name in os.listdir(folder)}
    project = names & {".git", "package.json", "requirements.txt", "pyproject.toml", "node_modules", ".venv", "assets", "pom.xml"}
    if project and folder not in [place.resolve() for key in KNOWN if (place := known(key))]:
        raise FileProblem("That folder looks like a coding project, and moving its files would break it. I left it as it is.")
    moves, taken, skipped = [], set(), 0
    entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    by_name = group_by_name([entry.name for entry in entries if entry.is_file()], [entry.name for entry in entries if entry.is_dir()]) if by == "name" else {}
    for entry in entries:
        if not entry.is_file(follow_symlinks=False):
            continue
        if _hidden(entry) or os.path.splitext(entry.name)[1].lower() in SKIP:
            skipped += 1
            continue
        if by == "date":
            group = datetime.fromtimestamp(entry.stat().st_mtime).strftime("%Y-%m")
        else:
            group = by_name.get(entry.name) or group_of(entry.name)
        target = free_name(folder / group / entry.name, taken)
        moves.append({"name": entry.name, "from": entry.path, "to": str(target), "group": group})
    return {
        "folder": str(folder), "name": folder.name, "by": by, "moves": moves, "skipped": skipped,
        "groups": dict(Counter(move["group"] for move in moves).most_common()),
    }  # fmt: skip


def arrange(store: Store, planned: dict) -> dict:
    """Carry out a plan. What was moved is written down first, so that it can be undone after a crash."""
    folder = allowed(planned["folder"])
    # Old downloads folders on some computers already have a folder named like a group.
    made = [str(folder / group) for group in planned["groups"] if not (folder / group).exists()]
    items = [[move["from"], move["to"]] for move in planned["moves"]]
    record = store.run(
        "INSERT INTO moves (folder, items, dirs, created) VALUES (?, ?, ?, ?)", str(folder), json.dumps(items), json.dumps(made), now()
    )
    moved, failed = [], []
    for source, target in items:
        try:
            Path(target).parent.mkdir(exist_ok=True)
            if Path(target).exists():
                raise FileExistsError(target)
            os.rename(source, target)
            moved.append([source, target])
        except OSError:
            failed.append(Path(source).name)  # open in another program, or already gone
    store.run("UPDATE moves SET items = ? WHERE id = ?", json.dumps(moved), record)
    if not moved:
        _remove_empty(made)
        store.run("DELETE FROM moves WHERE id = ?", record)
    return {"moved": len(moved), "failed": failed, "folder": str(folder), "name": folder.name}


def _remove_empty(folders: list[str]) -> None:
    for folder in folders:
        try:
            os.rmdir(folder)  # refuses when anything is inside
        except OSError:
            pass


def undo(store: Store) -> dict | None:
    """Put the files of the last arrangement back."""
    rows = store.rows("SELECT * FROM moves WHERE undone = 0 ORDER BY id DESC LIMIT 1")
    if not rows:
        return None
    back, failed = 0, []
    for source, target in json.loads(rows[0]["items"]):
        try:
            if Path(source).exists():
                raise FileExistsError(source)
            os.rename(target, source)
            back += 1
        except OSError:
            failed.append(Path(target).name)
    _remove_empty(json.loads(rows[0]["dirs"]))
    store.run("UPDATE moves SET undone = 1 WHERE id = ?", rows[0]["id"])
    return {"moved": back, "failed": failed, "name": Path(rows[0]["folder"]).name, "folder": rows[0]["folder"]}


def create(name: str, inside: Path) -> Path:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    if not name or name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}:
        raise FileProblem("Please give the folder a simple name.")
    path = allowed(inside) / name[:80]
    if path.exists():
        raise FileProblem(f"There is already a folder called {name}.")
    path.mkdir()
    return path


def local_movies(query: str = "", count: int = 60) -> list[dict]:
    """Films and long videos on this computer."""
    if query:
        paths = find(query, folders=False, only=VIDEO, count=count)
    else:
        roots = [place for key in ("videos", "downloads", "desktop") if (place := known(key))]
        paths = [Path(e.path) for e in _walk(roots, seconds=3, depth=4) if os.path.splitext(e.name)[1].lower() in VIDEO]
    return [{"name": path.stem, "path": str(path), "size": path.stat().st_size, "folder": path.parent.name} for path in paths[:count]]


def disk() -> tuple[float, float]:
    usage = shutil.disk_usage(home())
    return usage.free / 1024**3, usage.total / 1024**3
