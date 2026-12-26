"""Find a person in WhatsApp and send a message there.

It works in the WhatsApp window that is open, through the same names that a screen reader hears. Nothing about
the chats is saved or sent anywhere by this program.
"""

import logging
import re
import time

from . import names, screen, windows
from .screen import BUTTON, DATA_ITEM, EDIT

log = logging.getLogger(__name__)

SEARCH_BOX = r"^search\b|^ask meta ai or search"
FILLED_BOX = SEARCH_BOX + "|^$"  # it loses its name while something is written in it
WRITE_BOX = r"^type (?:a )?message"
WHEN = r"\s*(?:\d{1,2}:\d\d(?:\s*[ap]\.?m\.?)?|yesterday|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\s*$"
HEADINGS = {"chats", "contacts", "messages", "groups in common", "channels", "photos", "links", "videos", "documents"}
PEOPLE = ("chats", "contacts", "")


class Chat:
    def __init__(self, name: str, row):
        self.name, self.row = name, row


def is_whatsapp(window: dict | None) -> bool:
    return bool(window) and (window["program"].startswith("whatsapp") or bool(re.search(r"(?:^|\) )WhatsApp(?: Web)?(?:$| - )", window["title"])))


def windows_of() -> list[dict]:
    """The windows of WhatsApp. The app has two: a frame, and the page with everything in it."""
    return [window for window in windows.windows() if is_whatsapp(window)]


def _page(seconds: float = 0) -> int | None:
    stop = time.monotonic() + seconds
    while True:
        found = windows_of()
        # The page is the one to ask. The frame repeats everything many times.
        found.sort(key=lambda window: (window["program"] != "msedgewebview2.exe", window["program"] in windows.BROWSERS))
        if found:
            return found[0]["handle"]
        if time.monotonic() >= stop:
            return None
        time.sleep(0.3)


def _front() -> bool:
    """Bring WhatsApp to the front, unless it is there."""
    mine = windows_of()
    if windows.foreground() in [window["handle"] for window in mine]:
        return True
    frame = next((window for window in mine if window["program"] != "msedgewebview2.exe"), mine[0] if mine else None)
    return bool(frame) and windows.bring_forward(frame["handle"])


def ready(seconds: float = 0) -> bool:
    """Whether WhatsApp is open and signed in. Can wait while it starts."""
    page = _page(seconds)
    return bool(page and screen.control(page, FILLED_BOX, EDIT, seconds=seconds))


def _close_forward(page: int) -> None:
    """'Send message to' is a list that covers the chats, so close it."""
    if screen.control(page, r"^(?:send message to|forward message to)$", screen.TEXT):
        if button := screen.control(page, r"^close$", BUTTON):
            button.press()
            time.sleep(0.5)


def _rows(page: int) -> list[Chat]:
    """The people and groups in the list on the left, without the names inside groups that both are in."""
    found, heading = [], ""
    cells = [cell for cell in screen.controls(page, DATA_ITEM) if cell.name and cell.box[3] > cell.box[1]]
    for at, cell in enumerate(cells):
        name = names.simple(cell.name)
        if name in HEADINGS:
            heading = name
            continue
        inside = [other for other in cells[at + 1 : at + 5] if other.box[1] >= cell.box[1] and other.box[3] <= cell.box[3] and other.box[0] > cell.box[0]]
        # A row holds one narrower cell with the name and the time.
        if not inside or heading not in PEOPLE or found and found[-1].row.box[1] <= cell.box[1] < found[-1].row.box[3]:
            continue
        title = re.sub(WHEN, "", inside[0].name, flags=re.I).strip()
        if title:
            found.append(Chat(title, cell))
    return found


def _search(page: int, text: str, wanted: str = "") -> list[Chat]:
    """Type in the search box and wait until the list stops changing, or until it shows the wanted name."""
    box = screen.control(page, FILLED_BOX, EDIT)
    if not box:
        return []
    before = [chat.name for chat in _rows(page)]
    if box.text != text:
        box.put(text)
    last, still, stop = before, 0, time.monotonic() + 3
    while True:
        time.sleep(0.15)
        found = _rows(page)
        shown = [chat.name for chat in found]
        if wanted and any(same(name, wanted) for name in shown):
            return found
        still = still + 1 if shown == last else 0
        # The list of all chats stays until the results are ready, and so do the results of the search before.
        if not screen.control(page, r"^search results", screen.GRID) and time.monotonic() < stop:
            if screen.control(page, r"^no (?:chats|results|contacts)\b.*", screen.TEXT):
                return []
            continue
        if time.monotonic() > stop or not wanted and still >= (6 if shown == before else 2):
            return found
        last = shown


def look(said: str) -> list[Chat]:
    """Everybody whose name starts in a similar way."""
    page = _page()
    if not page:
        return []
    _close_forward(page)
    found = {}
    for at, text in enumerate(names.beginnings(said)):
        if at and (said == "you" or at == 2) and names.best(said, list(found))[0]:
            break  # the third spelling is a rare one
        for chat in _search(page, text):
            found.setdefault(chat.name, chat)
    _clear(page)
    return list(found.values())


def current() -> str | None:
    """The person whose chat is open."""
    page = _page()
    box = screen.control(page, WRITE_BOX, EDIT) if page else None
    return _name(box) if box else None


def _name(box) -> str:
    return re.sub(WRITE_BOX + r"(?: to)?(?: group)?\s*", "", box.name, flags=re.I).strip()


def same(one: str | None, other: str | None) -> bool:
    """The list says "Asha (You)" where the open chat says "Asha"."""
    one, other = (re.sub(r"\W", "", re.sub(r"\s*\(you\)\s*$", "", name or "", flags=re.I)).lower() for name in (one, other))
    return bool(one) and one == other


def open_chat(name: str) -> bool:
    """Open the chat with exactly this name and check that it is really the one on the screen."""
    page = _page()
    if not page:
        return False
    if same(current(), name):
        _clear(page)
        return _front()
    for text in [re.sub(r"\s*\(.*", "", name)[:25], *names.beginnings(name)[:1]]:
        found = _search(page, text, name)
        chat = next((chat for chat in found if same(chat.name, name)), None)
        if not chat or not _front():
            continue
        chat.row.click()
        if _opened(page, name):
            return True
        # The student may have moved the mouse just then. Enter opens the first one in the list.
        box = screen.control(page, FILLED_BOX, EDIT)
        if found[0] is chat and box and _front():
            box.focus()
            time.sleep(0.15)
            if windows.foreground() in [window["handle"] for window in windows_of()]:
                windows.press("enter")
                if _opened(page, name):
                    return True
    return False


def _opened(page: int, name: str) -> bool:
    for _ in range(8):
        time.sleep(0.2)
        if same(current(), name):
            _clear(page)
            return True
    return False


def _clear(page: int) -> None:
    box = screen.control(page, FILLED_BOX, EDIT)
    if box and box.text.strip():
        box.put("")


def write(name: str, text: str) -> bool:
    """Put a message in the box of this person's chat, without sending it."""
    page = _page()
    for attempt in range(3):
        box = screen.control(page, WRITE_BOX, EDIT) if page else None
        if not box or not same(_name(box), name) or not _front():
            return False
        # A chat that was just opened can take the cursor away again, so the next try clicks in the box.
        if attempt:
            box.click()
        else:
            box.focus()
        time.sleep(0.2)
        mine = [window["handle"] for window in windows_of()]
        if windows.foreground() not in mine:
            continue
        windows.press("ctrl", "a")
        time.sleep(0.05)
        # Enter would send it, so a typed message stays on one line.
        if not windows.paste(text) and not windows.type_letters(text.replace("\n", " "), mine):
            continue
        for _ in range(5):
            if waiting(name) == _flat(text):
                return True
            time.sleep(0.15)
        log.warning("The message box holds %d letters in place of %d", len(waiting(name) or ""), len(_flat(text)))
    return False


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def waiting(name: str) -> str | None:
    """What is written in the box of this chat and not sent yet."""
    page = _page()
    box = screen.control(page, WRITE_BOX, EDIT) if page else None
    return _flat(box.text) if box and same(_name(box), name) else None


def send(name: str, text: str) -> bool:
    """Send what is in the box, only if it is still this text for this person."""
    if waiting(name) != _flat(text) or not _front():
        return False
    page = _page()
    button = screen.control(page, r"^send$", BUTTON)
    if button:
        button.press()
    else:
        screen.control(page, WRITE_BOX, EDIT).focus()
        time.sleep(0.1)
        if windows.foreground() not in [window["handle"] for window in windows_of()]:
            return False
        windows.press("enter")
    for _ in range(10):
        time.sleep(0.2)
        if not waiting(name):
            return True
    return False
