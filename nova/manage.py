"""Screenshots into a folder, and moving, copying, renaming and deleting files by voice.

Deleting always asks first and only puts things in the Recycle Bin, so that a misheard word can never lose any work.
"""

import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import files, windows
from .text import Reply

_IT = r"(?:it|that|this|them|this one|(?:the |this |that |selected |last |same )+(?:one|files?|folders?|documents?|photos?|pictures?|images?|items?|screen ?shots?))"
SHOT = r"(?:(?:take|capture|get|grab|click|save|make)(?: me)?(?: an?| the| this| one)* )?(?:screen ?shots?|screen ?short|screen as (?:an? )?(?:image|picture)|(?:picture|photo|image) of (?:my|the) screen)(?: of (?:my |the |this )?(?:full |whole )?(?:screen|page|window|desktop))?"
_INTO = r"(?:in ?to|in|to|on|inside|at)(?: the| my| a| that)*"
_KINDS = {
    "screen ?shots?": "screenshot", "(?:images?|photos?|pictures?)": "Images", "videos?": "Videos", "(?:songs?|music)(?: files?)?": "Music", "pdfs?(?: files?)?": "PDFs",
    "(?:word )?documents?": "Documents", "(?:zip|archive)s?(?: files?)?": "Archives", "(?:programs?|installers?|setup files?)": "Programs", "(?:files?|things?|everything)": "",
}  # fmt: skip
RULES = [
    (rf"{SHOT}(?:,? (?:and |then )*(?:save|keep|put|store|place|move)(?: it| that| the screen ?shot)?)?(?: {_INTO} (?P<place>.+?)(?: folders?| directory)?)?(?:,? (?:(?:and )?(?:save|name|call) it )?(?:as|named|called|with(?: the)? name)? (?P<name>(?!and\b).+?))??", "screenshot"),
    (rf"(?:save|keep|put|store|move)(?: it| that| this| the| last| my)* screen ?shot {_INTO} (?P<place>.+?)(?: folders?)?(?: (?:as|named|called) (?P<name>.+))?", "keep_screenshot"),
    (r"(?:restore|recover|undelete|un delete)(?: .+)?|(?:undo|cancel)(?: the)? (?:delete|deleting|deletion)|bring (?:it|them|that|the files?) back(?: from .+)?", "restore"),
    (r"(?:delete|remove|erase|trash)(?: the| my| old)* (?P<kind>screen ?shots)(?: (?:in|from)(?: the| my)* (?P<place>.+?)(?: folder)?)?", "delete_many"),
    (rf"(?:delete|remove|erase|trash)(?: the| my| of| every| all)* all(?: of)?(?: the| my)* (?P<kind>{'|'.join(_KINDS)})(?:(?: (?:which|that) (?:is|are))? (?:in|from|inside|on)(?: the| my| this)* (?P<place>.+?)(?: folder)?)?|(?:delete|remove|erase|trash) (?P<kind2>everything)(?: (?:in|from|inside|on)(?: the| my| this)* (?P<place2>.+?)(?: folder)?)?", "delete_many"),
    (rf"(?:delete|remove|erase|trash)(?: the| my)* (?P<what>{_IT}|.+?)(?: (?:to|into|in)(?: the)? (?:recycle bin|trash))?", "delete"),
    (rf"(?:rename|change the name of)(?: the| my)* (?P<what>{_IT}|.+?) (?:to|as|into) (?P<name>.+)", "rename_file"),
    (rf"(?P<how>move|shift|transfer|copy|duplicate)(?: the| my)* (?P<what>{_IT}|.+?) (?:in ?to|to|in|inside)(?: the| my)* (?P<place>.+?)(?: folder| directory)?", "move_file"),
    (r"save(?: this| the| it| my| that)*(?: (?:file|document|page|work|code|program|note|sheet))? (?:in ?to|in|to|inside)(?: the| my)* (?P<place>.+?)(?: folder)?(?: (?:as|named|called|with(?: the)? name) (?P<name>.+))?", "save_as"),
]  # fmt: skip


def _file_name(said: str) -> str:
    """A spoken name as a file name: 'unit two notes dot pdf' is 'unit two notes.pdf'."""
    said = re.sub(r"\s+(?:dot|point)\s+(?=\w{1,5}$)", ".", said.strip(), flags=re.I)
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", said).strip(" .")[:100]


def _inside_count(path: Path) -> int:
    return sum(1 for number, _ in zip(range(1000), path.rglob("*"), strict=False) if number >= 0)


class Manage:
    """Actions of the brain for the rules above."""

    _touched: tuple[float, Path] | None = None  # the file or folder that "it" means
    _shot: tuple[float, Path] | None = None  # the last screenshot
    _deleted: list[Path] = []

    # Which file and which folder

    def _place(self, said: str) -> Path | None:
        """A folder by its name. The folder that is open, and folders inside it, come first."""
        said = re.sub(r"^(?:the|my|a) |\s+(?:folder|directory)$", "", said.strip(), flags=re.I)
        opened = self._open_folder()
        if re.fullmatch(r"(?:this|same|current|open(?:ed)?|here)", said, re.I):
            return opened
        if place := files.known(said):
            return place
        if parts := re.fullmatch(r"(.+?)(?: folder)? (?:in|on|inside)(?: the| my)* (.+)", said, re.I):
            outer = self._place(parts[2])
            found = [path for score, path in files.inside(outer, parts[1]) if path.is_dir() and score >= 0.85] if outer else []
            if found:
                return found[0]
        if opened and files.fits(said, opened) >= 0.9:
            return opened
        near = [path for score, path in files.inside(opened, said) if path.is_dir() and score >= 0.85] if opened else []
        return near[0] if near else files.folder_named(said)

    @staticmethod
    def _open_folder() -> Path | None:
        opened = windows.explorer_folder()
        return Path(opened) if opened and Path(opened).is_dir() else None

    def _items(self, said: str) -> list[Path]:
        """The files or folders that somebody means, best first. Several mean that it is not clear."""
        if re.fullmatch(_IT, said, re.I):
            if re.search(r"screen ?shot", said, re.I) and (last := self._last_shot()):
                return [last]
            if chosen := windows.selected_files():
                return [Path(path) for path in chosen]
            if self._touched and time.monotonic() - self._touched[0] < 600 and self._touched[1].exists():
                return [self._touched[1]]
            return []
        folders = bool(re.search(r"\bfolder$", said, re.I))
        name = re.sub(r"^(?:(?:the|my|file|folder|document|called|named) )+|\s+(?:file|folder|document)$", "", said, flags=re.I)
        found = []
        if parts := re.fullmatch(r"(.+?)(?: file| folder)? (?:in|from|inside|on)(?: the| my| this)* (.+)", name, re.I):
            place = self._place(parts[2])
            found = files.inside(place, parts[1]) if place else []
        if not found and (opened := self._open_folder()):
            found = files.inside(opened, name)
        found = found or files.anywhere(name)
        found = [one for one in found if one[1].is_dir()] if folders else found
        return [path for score, path in found if found[0][0] - score < 0.04][:4] if found else []

    def _with_item(self, said: str, then) -> Reply:
        """Go on with one file, after a question when several fit."""
        found = self._items(said)
        if not found:
            if re.fullmatch(_IT, said, re.I):
                return Reply("Which one? Click the file once in its folder, or tell me its name.", ok=False)
            return Reply(f"I could not find {said} in your folders.", ok=False)
        if len(found) == 1:
            return then(found[0])
        labels: dict[str, Path] = {}
        for path in found:
            labels.setdefault(path.name if path.name not in labels else f"{path.name} in {path.parent.name}", path)
        return self._choose(f"I found {len(found)} that fit.", list(labels), lambda label: then(labels[label]))

    def _with_place(self, said: str, then) -> Reply:
        """Go on with a folder. A folder that is not there can be made after a yes."""
        if place := self._place(said):
            return then(files.allowed(place))
        name = _file_name(re.sub(r"^(?:new|the|my|a) ", "", said, flags=re.I))
        if not name:
            return Reply("I did not hear the name of the folder.", ok=False)
        return self.ask_first(f"I could not find a folder called {name}. Shall I make it in Documents?", lambda: then(files.create(name, files.known("documents"))))

    # Screenshots

    @staticmethod
    def _shots() -> Path:
        folder = files.known("pictures") / "Screenshots"
        folder.mkdir(exist_ok=True)
        return folder

    def _last_shot(self) -> Path | None:
        return self._shot[1] if self._shot and self._shot[1].exists() else files.newest(self._shots())

    def open_shot(self, match) -> Reply:
        path = self._last_shot() if match["last"] else self._shots()
        if not path:
            return Reply("There are no screenshots yet.", ok=False)
        return self._show_path(path)

    def screenshot(self, match) -> Reply:
        """The picture is taken at once, before any question can cover the screen."""
        name = _file_name(match["name"] or "") or f"Screenshot {datetime.now():%Y-%m-%d %H%M%S}"
        first = self._shots()
        path = files.free_name(first / f"{name}.png")
        if not windows.capture(path):
            return Reply("I could not take a screenshot.", ok=False)
        self._shot = self._touched = (time.monotonic(), path)
        if match["place"]:
            return self._with_place(match["place"], self._keep_shot)
        return Reply("I saved the screenshot in Pictures, Screenshots.", kind="arranged", data={"folder": str(first)})

    def _keep_shot(self, place: Path) -> Reply:
        target = files.free_name(place / self._shot[1].name)
        shutil.move(self._shot[1], target)
        self._shot = self._touched = (time.monotonic(), target)
        self.notify({"type": "files"})
        return Reply(f"I saved the screenshot in {place.name}.", f"Saved as **{target.name}** in {place.name}.", "arranged", {"folder": str(place)})

    def keep_screenshot(self, match) -> Reply:
        if not self._shot or not self._shot[1].exists():
            return self.screenshot(match)
        if name := _file_name(match["name"] or ""):
            renamed = files.free_name(self._shot[1].with_name(name + ".png"))
            self._shot[1].rename(renamed)
            self._shot = (time.monotonic(), renamed)
        return self._with_place(match["place"], self._keep_shot)

    # Deleting and getting back

    def delete(self, match) -> Reply:
        what = match["what"]

        def ask(path: Path) -> Reply:
            path = files.allowed(path)
            if files.standard(path):
                return Reply(f"{path.name} is one of the main folders of Windows, so I leave it.", ok=False)
            many = f" and the {_inside_count(path)} things in it" if path.is_dir() else ""
            kind = "the folder " if path.is_dir() else ""
            return self.ask_first(
                f"Shall I put {kind}{path.name}{many}, from {path.parent.name}, in the Recycle Bin?", lambda: self._bin([path]),
                f"Put **{path.name}**{many} in the Recycle Bin?\n\n`{path}`\n\nYou can say **restore it** afterwards.",
            )  # fmt: skip

        return self._with_item(what, ask)

    def delete_many(self, match) -> Reply:
        said, place = (match["kind"]).lower(), match["place"]
        folder = self._place(place) if place else self._open_folder()
        if "shot" in said and not place and not (folder and any("screenshot" in item["name"].lower() for item in files.listing(folder)["files"])):
            folder = self._shots()
        if not folder:
            return Reply(f"I could not find the folder {place}." if place else "From which folder? Say: delete all screenshots from downloads.", ok=False)
        folder = files.allowed(folder)
        group = next(group for pattern, group in _KINDS.items() if re.fullmatch(pattern, said))
        items = [Path(item["path"]) for item in files.listing(folder)["files"]]
        if group == "screenshot":
            items = [path for path in items if re.search(r"screen ?shot", path.name, re.I)]
        elif group:
            items = [path for path in items if files.group_of(path.name) == group]
        if not items:
            return Reply(f"{folder.name} has no {said if group else 'loose files'}.")
        rows = "\n".join(f"- {path.name}" for path in items[:25]) + (f"\n- and {len(items) - 25} more" if len(items) > 25 else "")
        return self.ask_first(
            f"That is {len(items)} file{'s' if len(items) > 1 else ''} in {folder.name}. Folders stay. Shall I put them in the Recycle Bin?", lambda: self._bin(items),
            f"Put these from **{folder.name}** in the Recycle Bin? You can say **restore it** afterwards.\n\n{rows}",
        )  # fmt: skip

    def _bin(self, paths: list[Path]) -> Reply:
        windows.recycle([str(path) for path in paths])
        gone = [path for path in paths if not path.exists()]
        self._deleted = gone or self._deleted
        self.notify({"type": "files"})
        if not gone:
            return Reply("Windows did not let me delete it. It may be open in another program.", ok=False)
        left = f" {len(paths) - len(gone)} are open in another program, so they stay." if len(gone) < len(paths) else ""
        return Reply(f"{gone[0].name if len(gone) == 1 else f'{len(gone)} files'} went to the Recycle Bin.{left} Say restore it to get {'it' if len(gone) == 1 else 'them'} back.", kind="arranged", data={"folder": str(paths[0].parent)})

    def restore(self, match) -> Reply:
        if not self._deleted:
            return Reply("I have not deleted anything since I started. Say: open the recycle bin.", ok=False)
        windows.restore([str(path) for path in self._deleted])
        back = [path for path in self._deleted if path.exists()]
        if not back:
            return Reply("I could not get it back. Say open the recycle bin, and restore it there.", ok=False)
        self._deleted = [path for path in self._deleted if path not in back]
        self.notify({"type": "files"})
        return Reply(f"{back[0].name if len(back) == 1 else f'{len(back)} files'} {'is' if len(back) == 1 else 'are'} back in {back[0].parent.name}.", kind="arranged", data={"folder": str(back[0].parent)})

    # Moving, copying and names

    def _relocate(self, path: Path, target: Path) -> bool:
        """Move or rename. It is written down like an arrangement, so that undo puts it back."""
        planned = {"folder": str(target.parent), "name": target.parent.name, "groups": {}, "moves": [{"from": str(path), "to": str(target)}]}
        done = files.arrange(self.store, planned)["moved"] == 1
        if done:
            self._touched = (time.monotonic(), target)
            self.notify({"type": "files"})
        return done

    def move_file(self, match) -> Reply | None:
        what, how = match["what"], match["how"].lower()
        if re.search(r"\b(?:window|clipboard|left|right|cursor|mouse|next|previous|page)\b", f"{what} {match['place']}", re.I):
            return None
        copying = how in ("copy", "duplicate")

        def go(path: Path) -> Reply:
            path = files.allowed(path)
            if files.standard(path):
                return Reply(f"{path.name} is one of the main folders of Windows, so I leave it.", ok=False)

            def place(folder: Path) -> Reply:
                if folder == path or path in folder.parents:
                    return Reply("A folder cannot go inside itself.", ok=False)
                if folder == path.parent and not copying:
                    return Reply(f"{path.name} is already in {folder.name}.")
                target = files.free_name(folder / path.name)
                if copying:
                    shutil.copytree(path, target) if path.is_dir() else shutil.copy2(path, target)
                    self._touched = (time.monotonic(), target)
                    self.notify({"type": "files"})
                    return Reply(f"I copied {path.name} to {folder.name}.", kind="arranged", data={"folder": str(folder)})
                if not self._relocate(path, target):
                    return Reply(f"I could not move {path.name}. It may be open in another program.", ok=False)
                return Reply(f"I moved {path.name} to {folder.name}. Say undo to put it back.", kind="arranged", data={"folder": str(folder)})

            return self._with_place(match["place"], place)

        return self._with_item(what, go)

    def rename_file(self, match) -> Reply | None:
        name = _file_name(match["name"])
        if not name or re.fullmatch(r"yourself|you|nova|(?:the )?assistant", match["what"], re.I):
            return None

        def go(path: Path) -> Reply:
            path = files.allowed(path)
            if files.standard(path):
                return Reply(f"{path.name} is one of the main folders of Windows, so I leave it.", ok=False)
            ending = "" if path.is_dir() or name.lower().endswith(path.suffix.lower()) else path.suffix
            target = files.free_name(path.with_name(name + ending))
            if not self._relocate(path, target):
                return Reply(f"I could not rename {path.name}. It may be open in another program.", ok=False)
            return Reply(f"{path.name} is now called {target.name}. Say undo to change it back.", kind="arranged", data={"folder": str(target.parent)})

        return self._with_item(match["what"], go)

    def save_as(self, match) -> Reply | None:
        """'Save this file in college as unit one' fills in the save window of the program in front."""
        if self._shot and time.monotonic() - self._shot[0] < 60 and re.match(r"save (?:it|that)\b", match[0], re.I):
            return self.keep_screenshot(match)
        if not windows.front_window():
            return Reply("Click the window that you want to save first, and tell me again.", ok=False)

        def go(place: Path) -> Reply:
            name = windows.save_as(place, _file_name(match["name"] or ""))
            return Reply(f"I saved {name} in {place.name}." if name else "I could not fill in the save window. Please finish it there.", kind="open", ok=bool(name))

        return self._with_place(match["place"], go)
