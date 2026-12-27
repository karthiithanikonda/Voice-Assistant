"""Find and press the buttons, boxes and list items of a window by their names, the way a screen reader does.

Everything stays on this computer: names that are read here are only compared with what the student said.
"""

import logging
import re
import threading
import time

from . import names, windows

log = logging.getLogger(__name__)

BUTTON, CHECK, COMBO, EDIT, LINK, ITEM, MENU_ITEM, TAB, TREE_ITEM, TEXT, GRID, DATA_ITEM = (
    50000, 50002, 50003, 50004, 50005, 50007, 50011, 50019, 50024, 50020, 50028, 50029,
)  # fmt: skip
DOCUMENT = 50030
_NAME, _KIND, _INVOKE, _VALUE, _SELECT, _WORDS = 30005, 30003, 10000, 10002, 10010, 10014
_here = threading.local()


def _automation():
    if not hasattr(_here, "uia"):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        module = comtypes.client.GetModule("UIAutomationCore.dll")
        _here.module = module
        _here.uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=module.IUIAutomation)
    return _here.uia


class Control:
    """One button, box or list item on the screen."""

    def __init__(self, element):
        self.element = element
        self.name = (element.CachedName or "").strip()
        self.kind = element.CachedControlType
        box = element.CachedBoundingRectangle
        self.box = (box.left, box.top, box.right, box.bottom)
        self.id = element.CachedAutomationId or ""
        self.look = element.CachedClassName or ""
        self.shown = not element.CachedIsOffscreen and box.right > box.left and box.bottom > box.top

    def focus(self) -> None:
        self.element.SetFocus()

    @property
    def text(self) -> str:
        """What is written in a box right now."""
        pattern = self._pattern(_VALUE, "Value")
        return (pattern.CurrentValue or "") if pattern else ""

    def put(self, text: str) -> None:
        """Fill in a search box without using the keyboard."""
        self._pattern(_VALUE, "Value").SetValue(text)

    def _pattern(self, number: int, name: str):
        pattern = self.element.GetCurrentPattern(number)
        return pattern.QueryInterface(getattr(_here.module, f"IUIAutomation{name}Pattern")) if pattern else None

    def press(self) -> bool:
        """Press it without moving the mouse. A few programs only listen to a real click."""
        if self.kind in (BUTTON, LINK, MENU_ITEM) and (pattern := self._pattern(_INVOKE, "Invoke")):
            pattern.Invoke()
            return True
        if self.kind in (TAB, ITEM, TREE_ITEM) and (pattern := self._pattern(_SELECT, "SelectionItem")):
            pattern.Select()
            return True
        return self.click()

    def click(self) -> bool:
        box = self.element.CurrentBoundingRectangle
        if box.right <= box.left or box.bottom <= box.top:
            return False
        windows.click((box.left + box.right) // 2, (box.top + box.bottom) // 2)
        return True


def _page(handle):
    """The page that a browser shows. Chrome also lists the pages of all the tabs that are hidden behind it."""
    title, known = windows.title_of(handle), getattr(_here, "page", None)
    if known and known[:2] == (handle, title) and time.monotonic() - known[2] < 3:
        return known[3]
    pages = [one for one in controls(handle, DOCUMENT, whole=True) if one.id == "RootWebArea" or not one.id]
    pages = [one for one in pages if one.name and title.startswith(one.name[:200])]
    # Hidden pages are at the corner of the screen, and the one in front is below the address bar.
    found = max(pages, key=lambda one: (one.box[1] > 0, one.shown, one.box[2] - one.box[0]), default=None)
    _here.page = (handle, title, time.monotonic(), found)
    return found


def controls(handle, *kinds: int, whole: bool = False) -> list[Control]:
    """The controls of these kinds in a window, in the order in which they are read. In a browser only the page counts, unless `whole`."""
    if not windows.WINDOWS or not handle:
        return []
    try:
        uia = _automation()
        page = None if whole or not windows.is_browser(handle) else _page(handle)
        wanted = uia.CreatePropertyCondition(_KIND, kinds[0])
        for kind in kinds[1:]:
            wanted = uia.CreateOrCondition(wanted, uia.CreatePropertyCondition(_KIND, kind))
        keep = uia.CreateCacheRequest()
        for number in (_NAME, _KIND, 30001, 30011, 30012, 30022):  # with the place, the id, the class, and whether it is off the screen
            keep.AddProperty(number)
        found = (page.element if page else uia.ElementFromHandle(handle)).FindAllBuildCache(4, wanted, keep)
        return [Control(found.GetElement(at)) for at in range(found.Length)]
    except Exception as error:  # COM reports a window that just closed in many ways
        log.warning("Could not read the window: %s", type(error).__name__)
        return []


def control(handle, name: str, *kinds: int, seconds: float = 0, whole: bool = False) -> Control | None:
    """The first control whose name fits a pattern. Can wait for it to appear."""
    stop = time.monotonic() + seconds
    while True:
        if found := next((one for one in controls(handle, *kinds, whole=whole) if re.search(name, one.name, re.I)), None):
            return found
        if time.monotonic() >= stop:
            return None
        time.sleep(0.2)


def page_address(handle) -> str:
    """What the address bar of a browser says."""
    bar = control(handle, r"^address and search bar|search or enter (?:web )?address|^address (?:bar|field)", EDIT, COMBO, whole=True)
    try:
        return bar.text.strip() if bar else ""
    except Exception as error:
        log.info("No address: %s", type(error).__name__)
        return ""


def page_text(handle) -> str:
    """The words of the page that a browser shows, without touching its selection."""
    try:
        front = _page(handle) if windows.is_browser(handle) else None
        for page in [front] if front else controls(handle, DOCUMENT):
            pattern = page._pattern(_WORDS, "Text")
            if pattern and (text := (pattern.DocumentRange.GetText(60_000) or "").strip()):
                return re.sub(r"\n\s*\n\s*", "\n\n", text.replace("\r", "\n").replace("\ufffc", " "))
    except Exception as error:
        log.info("No page text: %s", type(error).__name__)
    return ""


def named(handle, said: str, *kinds: int, least: float = 0.9) -> Control | None:
    """The button, link or item whose name fits what was said best. Only what is on the screen counts."""
    found = [one for one in controls(handle, *(kinds or (BUTTON, LINK, ITEM, TAB, MENU_ITEM, TREE_ITEM, CHECK))) if one.shown and 0 < len(one.name) < 160]
    ranked, _ = names.best(said, found, lambda one: one.name, least)
    return ranked[0] if ranked else None


def fill(box: Control, text: str, handle, enter: bool = False) -> bool:
    """Put text in a search box, in place of what was there."""
    if not windows.bring_forward(handle):
        return False
    try:
        box.focus()
        time.sleep(0.15)
        box.put(text)
        time.sleep(0.1)
        done = box.text == text
    except Exception as error:  # some boxes only take the keyboard
        log.info("Typing instead: %s", type(error).__name__)
        done = False
    if not done:
        if windows.foreground() != handle:
            return False
        windows.press("ctrl", "a")
        if not windows.paste(text) and not windows.type_letters(text, [handle]):
            return False
    if enter:
        windows.press("enter")
    return True
