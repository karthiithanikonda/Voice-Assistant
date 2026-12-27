"""Everything that touches the Windows desktop: apps, windows, tabs, sound, screen and power."""

import base64
import ctypes
import difflib
import json
import logging
import os
import re
import struct
import subprocess
import sys
import threading
import time
import zlib
from xml.sax.saxutils import escape

log = logging.getLogger("nova.windows")
WINDOWS = sys.platform == "win32"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
KEY_LINK = os.path.expandvars(r"%AppData%\Microsoft\Windows\Start Menu\Programs\Nova on and off.lnk")
PAGE_TITLE = "Nova voice assistant"  # the title of our own page, see index.html

if WINDOWS:
    from ctypes import wintypes

    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    # Handles are 64-bit, so the argument types must be stated.
    user32.GetForegroundWindow.restype = wintypes.HWND
    for _name in ("IsWindowVisible", "GetWindowTextLengthW", "SetForegroundWindow", "IsIconic"):
        getattr(user32, _name).argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GlobalAlloc.restype = kernel32.GlobalLock.restype = user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    ctypes.windll.dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# Apps that are part of Windows. The rest come from the Start menu.
BUILT_IN = {
    "notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "file explorer": "explorer.exe",
    "command prompt": "cmd.exe", "powershell": "powershell.exe", "task manager": "taskmgr.exe", "control panel": "control.exe",
    "settings": "ms-settings:", "wifi settings": "ms-settings:network-wifi", "bluetooth settings": "ms-settings:bluetooth",
    "display settings": "ms-settings:display", "sound settings": "ms-settings:sound", "windows update": "ms-settings:windowsupdate",
    "camera": "microsoft.windows.camera:", "microsoft store": "ms-windows-store:", "snipping tool": "ms-screenclip:",
    "clock": "ms-clock:", "photos": "ms-photos:",
}  # fmt: skip
APP_ALIASES = {
    "calc": "calculator", "explorer": "file explorer", "files": "file explorer", "cmd": "command prompt", "terminal": "command prompt",
    "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code", "chrome": "google chrome",
    "browser": "google chrome", "edge": "microsoft edge", "ms word": "word", "microsoft word": "word", "ms excel": "excel",
    "microsoft excel": "excel", "microsoft powerpoint": "powerpoint", "power point": "powerpoint", "ms paint": "paint",
    "wi-fi settings": "wifi settings", "wi-fi": "wifi settings", "wifi": "wifi settings", "bluetooth": "bluetooth settings", "store": "microsoft store",
}  # fmt: skip
# The program file behind an app whose name does not say it.
PROGRAMS = {
    "calculator": "calculatorapp.exe", "paint": "mspaint.exe", "command prompt": "cmd.exe", "visual studio code": "code.exe",
    "google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "word": "winword.exe", "powerpoint": "powerpnt.exe",
    "task manager": "taskmgr.exe", "vlc media player": "vlc.exe", "windows terminal": "windowsterminal.exe",
}  # fmt: skip


# Opening apps

_start_menu: dict[str, str] = {}
_scan_lock = threading.Lock()
_scanned = [0.0]


def start_menu(refresh: bool = False) -> dict[str, str]:
    """Every app in the Start menu, by lower-case name. The first call takes a second or two."""
    with _scan_lock:
        if WINDOWS and (refresh or not _start_menu):
            command = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
            try:
                done = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                    capture_output=True, timeout=25, creationflags=HIDDEN,
                )  # fmt: skip
                found = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
                for app in found if isinstance(found, list) else [found]:
                    name, target = app["Name"].lower(), app["AppID"]
                    if not target.startswith("http") and not re.search(r"\b(?:uninstall|readme|help|documentation|manual)\b", name):
                        _start_menu[name] = target
            except (OSError, subprocess.SubprocessError, ValueError, KeyError):
                log.exception("Could not read the Start menu")
        return _start_menu


def find_app(spoken: str) -> tuple[str, str] | None:
    """Match a spoken name to an app. Returns its name and what to launch."""
    name = re.sub(r"^(?:the|my) |\s+(?:app|application|program|software)$", "", spoken.lower().strip(" ."))
    name = APP_ALIASES.get(name, name)
    if name in BUILT_IN:
        return name, BUILT_IN[name]
    apps = start_menu()
    if name in apps:
        return name, apps[name]
    if len(name) < 3:
        return None
    whole_words = [app for app in apps if re.search(rf"\b{re.escape(name)}\b", app)]
    if whole_words:
        best = min(whole_words, key=len)
        return best, apps[best]
    plain = {re.sub(r"[^a-z0-9]", "", app.encode("ascii", "ignore").decode()): app for app in apps}  # without ®, dots and brackets
    if same := plain.get(re.sub(r"[^a-z0-9]", "", name)):
        return same, apps[same]
    close = difflib.get_close_matches(name, apps, n=1, cutoff=0.82)
    if not close and WINDOWS and time.monotonic() - _scanned[0] > 120:
        _scanned[0] = time.monotonic()  # perhaps it was installed a moment ago, so look again for the next time
        threading.Thread(target=start_menu, args=(True,), daemon=True).start()
    return (close[0], apps[close[0]]) if close else None


def open_app(target: str) -> bool:
    if not WINDOWS:
        return False
    try:
        if target.startswith("ms-") or target.endswith(":"):
            os.startfile(target)
        elif target.startswith("shell:"):
            subprocess.Popen(["explorer.exe", target.removeprefix("shell:") if ":\\" in target else target])
        elif target.endswith(".exe") and "\\" not in target and target in BUILT_IN.values():
            subprocess.Popen(target)
        else:
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + target])
        return True
    except OSError:
        # Task Manager asks for administrator rights, which only a shell launch can request.
        try:
            os.startfile(target)
            return True
        except OSError:
            log.exception("Could not open an app")
            return False


# Windows and tabs


def windows() -> list[dict]:
    """The windows a person can see, front to back."""
    if not WINDOWS:
        return []
    found = []

    def visit(handle, _):
        length = user32.GetWindowTextLengthW(handle)
        if user32.IsWindowVisible(handle) and length and not _cloaked(handle):
            title, kind = ctypes.create_unicode_buffer(length + 1), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(handle, title, length + 1)
            user32.GetClassNameW(handle, kind, 256)
            process = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
            if process.value != os.getpid() and kind.value not in ("Progman", "Shell_TrayWnd"):
                found.append({"handle": handle, "title": title.value, "class": kind.value, "program": _program(process.value)})
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return found


def minimised(handle) -> bool:
    return bool(WINDOWS and user32.IsIconic(handle))


def _cloaked(handle) -> bool:
    """Store apps that sleep, and windows on another desktop, count as visible although nobody sees them."""
    cloaked = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), 4)
    return bool(cloaked.value)


def _program(process: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, process)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return os.path.basename(path.value).lower() if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def _title(handle) -> str:
    text = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(handle, text, 512)
    return text.value


def title_of(handle) -> str:
    return _title(handle) if WINDOWS and handle else ""


def is_browser(handle) -> bool:
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
    return _program(process.value) in BROWSERS


def _ask_to_close(window: dict) -> None:
    user32.PostMessageW(window["handle"], 0x0010, 0, 0)  # WM_CLOSE, so that unsaved work is asked about


def matches_app(window: dict, name: str) -> bool:
    """Whether a window belongs to the named app."""
    name = APP_ALIASES.get(name, name)
    if name == "file explorer":
        return window["class"] == "CabinetWClass"
    if window["class"] == "CabinetWClass":
        return False
    program = PROGRAMS.get(name)
    if program and window["program"] == program:
        return True
    if window["program"] in BROWSERS:
        return False  # a page about an app is not the app
    title = window["title"].lower()
    return window["program"].removesuffix(".exe") == name.replace(" ", "") or title == name or title.endswith((f"- {name}", f"— {name}"))


def close_app(spoken: str) -> int:
    """Ask every window of an app to close. Returns how many there were."""
    name = re.sub(r"^(?:the|my) |\s+(?:app|application|program)$", "", spoken.lower().strip())
    found = [window for window in windows() if matches_app(window, name)]
    for window in found:
        _ask_to_close(window)
    return len(found)


def close_window(handle) -> bool:
    """Close one window, when it is still there."""
    found = next((window for window in windows() if window["handle"] == handle), None)
    if found:
        _ask_to_close(found)
    return bool(found)


def close_folder(name: str) -> bool:
    """Close the File Explorer window or tab that shows this folder. Other folders stay open."""
    for window in windows():
        if window["class"] == "CabinetWClass" and window["title"].lower().startswith(name.lower()):
            if re.search(r" more tabs?\b", window["title"]):
                return bring_forward(window["handle"]) and bool(keys("ctrl", "w"))
            _ask_to_close(window)
            return True
    return False


def browser_windows() -> list[dict]:
    return [window for window in windows() if window["program"] in BROWSERS]


def close_browsers() -> int:
    found = browser_windows()
    for window in found:
        _ask_to_close(window)
    return len(found)


KEYS = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "w": 0x57, "t": 0x54, "d": 0x44, "left": 0x25, "right": 0x27,
    "up": 0x26, "down": 0x28, "home": 0x24, "end": 0x23, "page_up": 0x21, "page_down": 0x22, "enter": 0x0D, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "a": 0x41, "c": 0x43, "b": 0x42, "f": 0x46, "h": 0x48, "i": 0x49, "j": 0x4A, "n": 0x4E, "p": 0x50, "u": 0x55, "y": 0x59, "z": 0x5A, "l": 0x4C, "s": 0x53, "v": 0x56, "x": 0x58, "f5": 0x74, "f11": 0x7A, "f12": 0x7B, "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE, "0": 0x30, "k": 0x4B, "m": 0x4D, **{str(number): 0x30 + number for number in range(1, 10)},
    "printscreen": 0x2C, "mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "next": 0xB0, "previous": 0xB1, "play_pause": 0xB3,
}  # fmt: skip
EXTENDED = {"win", "left", "right", "up", "down", "home", "end", "page_up", "page_down", "delete", "printscreen", "mute", "volume_down", "volume_up", "next", "previous", "play_pause"}


def press(*names: str) -> None:
    if not WINDOWS:
        return
    for name in names:
        user32.keybd_event(KEYS[name], 0, 1 if name in EXTENDED else 0, 0)
    for name in reversed(names):
        user32.keybd_event(KEYS[name], 0, 3 if name in EXTENDED else 2, 0)


def click(x: int, y: int) -> None:
    """Click a place on the screen and put the mouse back where the student had it."""
    if not WINDOWS:
        return
    before = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(before))
    user32.SetCursorPos(x, y)
    # Web pages only notice a click when the mouse rests there for a moment.
    for event in (1, 2, 4):
        user32.mouse_event(event, 0, 0, 0, 0)
        time.sleep(0.08)
    user32.SetCursorPos(before.x, before.y)


def bring_forward(handle) -> bool:
    if user32.GetForegroundWindow() == handle:
        return True  # pressing Alt here would open the program's menu
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)
    # Windows only lets the last program that had input change the front window, so press Alt first.
    press("alt")
    user32.SetForegroundWindow(handle)
    for _ in range(20):
        if user32.GetForegroundWindow() == handle:
            return True
        time.sleep(0.03)
    return False


def _clean(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def close_tab(name: str) -> bool:
    """Find a browser tab by the words in its title and close only that tab."""
    if find_tab(name):
        press("ctrl", "w")
        return True
    return False


def find_tab(name: str, limit: int = 40) -> bool:
    """Bring the browser tab with these words in its title to the front."""
    wanted = _clean(name)
    if not WINDOWS or not wanted:
        return False
    from . import screen

    for window in browser_windows():
        handle = window["handle"]
        tabs = [tab for tab in screen.controls(handle, screen.TAB, whole=True) if re.fullmatch(r"(?:Edge)?Tab", tab.look)]  # and not the tabs inside a page
        for tab in tabs:
            if wanted in _clean(tab.name) and (PAGE_TITLE not in tab.name or name == PAGE_TITLE):
                if bring_forward(handle) and tab.press():
                    time.sleep(0.2)
                    return True
        if tabs or not bring_forward(handle):
            continue
        first, seen = _title(handle), 0
        while True:
            if user32.GetForegroundWindow() != handle:
                break  # the student clicked elsewhere, so stop pressing keys
            title = _title(handle)
            if wanted in _clean(title) and (PAGE_TITLE not in title or name == PAGE_TITLE):
                return True
            press("ctrl", "tab")
            time.sleep(0.16)
            seen += 1
            if seen >= limit or _title(handle) == first:
                break
    return False


def close_front_tab() -> bool:
    """Close the tab the student is looking at. Never closes our own page."""
    for window in browser_windows()[:1]:
        if PAGE_TITLE not in window["title"] and bring_forward(window["handle"]):
            press("ctrl", "w")
            return True
    return False


def closable() -> list[dict]:
    """Every open window except the page of the assistant and parts of Windows itself."""
    return [window for window in windows() if PAGE_TITLE not in window["title"] and window["class"] != "ApplicationManager_ImmersiveShellWindow" and window["program"] not in ("textinputhost.exe", "")]


def close_all() -> None:
    """Ask every window to close. Programs with unsaved work show their own question."""
    for window in closable():
        _ask_to_close(window)


def close_front_window() -> str | None:
    for window in windows():
        if PAGE_TITLE not in window["title"] and window["class"] not in ("ApplicationManager_ImmersiveShellWindow",):
            _ask_to_close(window)
            return window["title"]
    return None


# Working in the window in front


class _Key(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t),
    ]  # fmt: skip


class _KeyOrMouse(ctypes.Union):
    _fields_ = [("key", _Key), ("mouse", ctypes.c_byte * 32)]  # the largest member decides the size Windows expects


class _Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("data", _KeyOrMouse)]


def front_window() -> dict | None:
    """The window the student works in. There is none while our own page is in front, so that nothing is typed in a window nobody looks at."""
    if not WINDOWS:
        return None
    front = foreground()
    if front and PAGE_TITLE in _title(front):
        return None
    seen = [
        window for window in windows()
        if not user32.IsIconic(window["handle"]) and window["program"] not in ("textinputhost.exe", "shellexperiencehost.exe")
    ]  # fmt: skip
    return next((window for window in seen if window["handle"] == front), seen[0] if seen else None)


def front_page() -> str:
    """The title of the web page in front, or nothing when another program is in front."""
    window = front_window() if WINDOWS else None
    return window["title"] if window and window["program"] in BROWSERS else ""


def go_to(url: str) -> bool:
    """Open an address in the tab that is in front, so that one song does not play over another."""
    if not front_page() or not keys("ctrl", "l"):
        return False
    time.sleep(0.2)
    if not write(url):
        return False
    press("delete")  # removes what the browser adds by itself
    press("enter")
    return True


def foreground():
    return user32.GetForegroundWindow() if WINDOWS else None


def keys(*names: str) -> str | None:
    """Press a shortcut in the front window. Returns the window's title."""
    window = front_window()
    if not window or not bring_forward(window["handle"]):
        return None
    press(*names)
    return window["title"]


def _clipboard(text: str | None = None) -> str | None:
    """Read the text on the clipboard, or put text there. None when it is in use or holds something else, such as a picture."""
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        return None
    try:
        if text is None:
            if not user32.CountClipboardFormats():
                return ""
            if not (memory := user32.GetClipboardData(13)):  # Unicode text
                return None
            held = ctypes.wstring_at(kernel32.GlobalLock(memory))
            kernel32.GlobalUnlock(memory)
            return held
        user32.EmptyClipboard()
        # The second entry keeps this out of the clipboard history.
        for kind, raw in ((13, text.encode("utf-16-le") + b"\0\0"), (user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0")):
            memory = kernel32.GlobalAlloc(2, len(raw))
            ctypes.memmove(kernel32.GlobalLock(memory), raw, len(raw))
            kernel32.GlobalUnlock(memory)
            user32.SetClipboardData(kind, memory)
        return text
    finally:
        user32.CloseClipboard()


_borrowed: dict = {}  # the text that was on the clipboard before we used it


def paste(text: str) -> bool:
    """Put text in the front window at once. The clipboard gets its old text back a little later, because some programs read it late."""
    if _borrowed.get("number") == user32.GetClipboardSequenceNumber():
        _borrowed["timer"].cancel()
        before = _borrowed["text"]
    else:
        before = _clipboard()
    if before is None or _clipboard(text.replace("\n", "\r\n")) is None:
        return False
    number = user32.GetClipboardSequenceNumber()
    time.sleep(0.05)
    press("ctrl", "v")
    time.sleep(0.3)

    def give_back() -> None:
        if user32.GetClipboardSequenceNumber() == number:  # nobody copied anything else
            _clipboard(before)

    timer = threading.Timer(2.5, give_back)
    timer.daemon = True
    _borrowed.update(number=number, text=before, timer=timer)
    timer.start()
    return True


def copy(text: str) -> bool:
    """Put text on the clipboard, for the student to paste."""
    return bool(WINDOWS and _clipboard(text) is not None)


def write(text: str, only=None) -> str | None:
    """Type text in the front window, in any language. Returns the window's title. `only` is the one window that may get it."""
    window = front_window()
    if not window or only and window["handle"] != only or not bring_forward(window["handle"]):
        return None
    # Notepad loses letters that arrive quickly, so paste. The calculator only takes keys.
    if window["title"] != "Calculator" and paste(text):
        return window["title"]
    type_letters(text, [window["handle"]])
    return window["title"]


def type_letters(text: str, places: list) -> bool:
    """Type letter by letter, for boxes that cannot be pasted in, and when the clipboard holds a picture that must stay."""
    raw = text.encode("utf-16-le")
    for at in range(0, len(raw), 2):
        if user32.GetForegroundWindow() not in places:
            return False  # the student moved to another window, so stop typing
        letter = int.from_bytes(raw[at : at + 2], "little")
        if letter == 10:
            press("enter")
            continue
        strokes = (_Input * 2)()
        for stroke, flags in zip(strokes, (4, 6), strict=True):  # a Unicode letter: down, then up
            stroke.type, stroke.data.key.scan, stroke.data.key.flags = 1, letter, flags
        user32.SendInput(2, strokes, ctypes.sizeof(_Input))
        time.sleep(0.015)
    return True


def wait_for_app(name: str, before: set, seconds: float = 10):
    """Bring an app that was just opened to the front and return its window. `before` holds the windows that were open already."""
    start = time.monotonic()
    while WINDOWS and time.monotonic() - start < seconds:
        found = [window for window in windows() if matches_app(window, name.lower()) or _clean(name) in _clean(window["title"])]
        found = [window for window in found if PAGE_TITLE not in window["title"]]
        new = [window for window in found if window["handle"] not in before]
        if not found and time.monotonic() - start > 1.5:  # its window has another name than the app
            new = [window for window in windows() if window["handle"] not in before and window["program"] not in BROWSERS]
        # Some apps show the window they already had, so accept that after a moment.
        if ready := new or (found if time.monotonic() - start > 5 else []):
            time.sleep(0.6)
            return ready[0]["handle"] if bring_forward(ready[0]["handle"]) else None
        time.sleep(0.15)
    return None


def blank_page(app: str, handle, before: set) -> None:
    """Make sure that dictation starts on an empty page, and never in a document that was open already."""
    if app == "notepad" and handle in before:
        press("ctrl", "n")
        time.sleep(0.8)
    elif app.startswith("word"):
        time.sleep(2.5)
        press("ctrl", "n") if handle in before else press("escape")  # escape leaves the start screen for a blank document
        time.sleep(1)


def keep_in_front(app: str, handle):
    """Watch for a moment that the app stays in front. Returns its window."""
    for _ in range(4):
        time.sleep(0.4)
        front = front_window()
        if front and matches_app(front, app):
            handle = front["handle"]  # some apps open the document in a second window
        else:
            bring_forward(handle)
    return handle


def _explorer():
    """The File Explorer window in front, as an object that knows its folder and can go to another one."""
    window = front_window() if WINDOWS else None
    if not window or window["class"] != "CabinetWClass":
        return None
    try:
        shell = _shell()
        opened = [item for item in (shell.Windows().Item(number) for number in range(shell.Windows().Count)) if item and item.HWND == window["handle"]]
        # A window can have several tabs. The one in front gives the window its title.
        for item in opened:
            folder = item.Document.Folder
            if (folder.Title or "").lower() in window["title"].lower() or os.path.basename(folder.Self.Path).lower() in window["title"].lower():
                return item
        return opened[0] if len(opened) == 1 else None
    except Exception:
        log.exception("Could not ask File Explorer for its folder")
        return None


def explorer_folder() -> str | None:
    """The folder that File Explorer shows, when it is in front."""
    item = _explorer()
    return item.Document.Folder.Self.Path if item else None


def explorer_go(path: str) -> bool:
    """Show another folder in the File Explorer window that is in front."""
    result = []

    def go() -> None:
        item = _explorer()
        result.append(bool(item))
        if item:
            try:
                item.Navigate(path)
            except Exception:
                log.exception("File Explorer did not go to the folder")
                result[0] = False

    # The Gallery loads all photos before File Explorer answers, so do not wait for the end.
    worker = threading.Thread(target=go, daemon=True)
    worker.start()
    worker.join(2)
    return bool(result and result[0])


def open_place(place: str) -> bool:
    """Open a place that is not a real folder, such as This PC or the Gallery."""
    if not WINDOWS:
        return False
    subprocess.Popen(["explorer.exe", place])
    return True


def resize_window(bigger: bool) -> str | None:
    window = front_window()
    if window:
        user32.ShowWindow(window["handle"], 3 if bigger else 6)
    return window["title"] if window else None


def switch_to(spoken: str) -> str | None:
    """Bring an open window to the front by its app or title."""
    name = re.sub(r"^(?:the|my) |\s+(?:app|application|program|window|tab)$", "", spoken.lower().strip())
    found = [window for window in windows() if matches_app(window, name)] or [window for window in windows() if _clean(name) and _clean(name) in _clean(window["title"])]
    return found[0]["title"] if found and bring_forward(found[0]["handle"]) else None


def show_window(spoken: str, how: int) -> str | None:
    """Minimise (6), maximise (3) or restore (9) an open window by the name of its app or its title."""
    name = re.sub(r"^(?:the|my) |\s+(?:app|application|program|window|tab)$", "", spoken.lower().strip())
    found = [window for window in windows() if matches_app(window, name)] or [window for window in windows() if _clean(name) and _clean(name) in _clean(window["title"])]
    if not found:
        return None
    user32.ShowWindow(found[0]["handle"], how)
    if how != 6:
        bring_forward(found[0]["handle"])
    return found[0]["title"]


def selected_text() -> str:
    """Copy what is selected in the front window. Returns nothing when nothing is selected."""
    if not WINDOWS:
        return ""
    before = user32.GetClipboardSequenceNumber()
    keys("ctrl", "c")
    time.sleep(0.4)
    if user32.GetClipboardSequenceNumber() == before:
        return ""
    command = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, timeout=10, creationflags=HIDDEN)
    return done.stdout.decode("utf-8", "replace").strip()


def volume(change: str, amount: int = 10) -> None:
    if change == "mute":
        press("mute")
        return
    for _ in range(max(1, min(amount, 100) // 2)):  # each key press is 2 percent
        press("volume_up" if change == "up" else "volume_down")


def volume_to(percent: int) -> None:
    volume("down", 100)
    if percent > 1:
        volume("up", percent)


def brightness(percent: int) -> bool:
    if not WINDOWS:
        return False
    script = f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1) | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={int(percent)}}}"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=15, creationflags=HIDDEN)
    return done.returncode == 0 and not done.stderr


class _Power(ctypes.Structure):
    _fields_ = [
        ("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
        ("left", ctypes.c_uint32), ("full", ctypes.c_uint32),
    ]  # fmt: skip


def battery() -> tuple[int, bool] | None:
    """The charge in percent, and whether the charger is connected."""
    status = _Power()
    if not WINDOWS or not kernel32.GetSystemPowerStatus(ctypes.byref(status)) or status.percent > 100:
        return None
    return status.percent, status.line == 1


class _Memory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), *[(f"part{number}", ctypes.c_uint64) for number in range(7)]]


def memory_used() -> int | None:
    """How much of the memory is in use, in percent."""
    status = _Memory(size=ctypes.sizeof(_Memory))
    return status.load if WINDOWS and kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None


def capture(path) -> bool:
    """Save a picture of the whole screen as a PNG file."""
    if not WINDOWS:
        return False
    left, top, width, height = (user32.GetSystemMetrics(number) for number in (76, 77, 78, 79))  # all screens together
    gdi = ctypes.windll.gdi32
    user32.GetDC.restype = gdi.CreateCompatibleDC.restype = gdi.CreateCompatibleBitmap.restype = gdi.SelectObject.restype = ctypes.c_void_p
    screen = ctypes.c_void_p(user32.GetDC(None))
    memory, picture = ctypes.c_void_p(gdi.CreateCompatibleDC(screen)), ctypes.c_void_p(gdi.CreateCompatibleBitmap(screen, width, height))
    before = ctypes.c_void_p(gdi.SelectObject(memory, picture))
    try:
        copied = gdi.BitBlt(memory, 0, 0, width, height, screen, left, top, 0x40CC0020)  # with windows that are see-through
        gdi.SelectObject(memory, before)
        row = (width * 3 + 3) & ~3
        header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, row * height, 0, 0, 0, 0)
        colours = ctypes.create_string_buffer(row * height)
        if not copied or not gdi.GetDIBits(memory, picture, 0, height, colours, ctypes.create_string_buffer(header, 40), 0):
            return False
    finally:
        gdi.DeleteObject(picture)
        gdi.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
    data = bytearray(colours.raw)
    data[0 : row * height], rows = data, bytearray()
    for at in range(0, row * height, row):
        line = data[at : at + width * 3]
        line[0::3], line[2::3] = line[2::3], line[0::3]  # Windows keeps blue first
        rows += b"\0" + line
    part = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))  # noqa: E731
    with open(path, "wb") as file:
        file.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 3)) + part(b"IEND", b""))
    return True


class _FileWork(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_void_p), ("what", ctypes.c_uint), ("source", ctypes.c_void_p), ("target", ctypes.c_void_p), ("flags", ctypes.c_ushort),
        ("stopped", ctypes.c_int), ("names", ctypes.c_void_p), ("title", ctypes.c_wchar_p),
    ]  # fmt: skip


def recycle(paths: list[str]) -> bool:
    """Put files or folders in the Recycle Bin. Windows warns when something is too big for it, instead of deleting it for good."""
    if not WINDOWS or not paths:
        return False
    source = ctypes.create_unicode_buffer("\0".join(paths) + "\0")
    # 0x40: with undo, 0x10: we have asked already, 0x4: no progress window, 0x4000: warn before deleting for good
    work = _FileWork(None, 3, ctypes.cast(source, ctypes.c_void_p), None, 0x4054, 0, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(work)) == 0 and not work.stopped


def _shell():
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    return comtypes.client.CreateObject("Shell.Application", dynamic=True)


def restore(paths: list[str]) -> None:
    """Put things from the Recycle Bin back where they were."""
    if not WINDOWS:
        return
    try:
        wanted = {os.path.normcase(path) for path in paths}
        items = _shell().NameSpace(10).Items()
        for item in [items.Item(number) for number in range(items.Count)]:
            was_in = item.ExtendedProperty("System.Recycle.DeletedFrom") or ""
            # The shown name can miss its ending, so the ending comes from the file in the bin.
            name, ending = item.Name, os.path.splitext(item.Path)[1]
            place = os.path.normcase(os.path.join(was_in, name if name.lower().endswith(ending.lower()) else name + ending))
            if place in wanted:
                wanted.discard(place)
                item.InvokeVerb("undelete")
        stop = time.monotonic() + 4
        while time.monotonic() < stop and not all(os.path.exists(path) for path in paths):
            time.sleep(0.2)
    except Exception:
        log.exception("Could not restore from the Recycle Bin")


def selected_files() -> list[str]:
    """What is selected in the File Explorer window in front."""
    item = _explorer()
    try:
        chosen = item.Document.SelectedItems() if item else None
        return [chosen.Item(number).Path for number in range(chosen.Count)] if chosen else []
    except Exception:
        log.exception("Could not ask File Explorer for the selection")
        return []


def save_as(folder, name: str) -> str | None:
    """Save what is in the front window in a folder. Returns the name of the new file."""
    from . import screen

    window = front_window()
    if not window:
        return None
    program = window["program"]
    if program in ("winword.exe", "excel.exe", "powerpnt.exe"):
        keys("f12")
    elif program in BROWSERS:
        keys("ctrl", "s")
    else:
        keys("ctrl", "shift", "s")
    stop = time.monotonic() + 6
    while time.monotonic() < stop:
        time.sleep(0.25)
        dialog = user32.GetForegroundWindow()
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(dialog, kind, 64)
        if kind.value != "#32770" or not (box := screen.control(dialog, r"^file name", screen.EDIT)):
            continue
        offered = os.path.basename(box.text)
        name = name or offered
        if not name:
            return None
        if "." not in name[-6:]:
            name += os.path.splitext(offered)[1]
        before = set(os.listdir(folder))
        if not screen.fill(box, os.path.join(str(folder), name), dialog):
            return None
        press("enter")
        until = time.monotonic() + 5  # a file with that name makes Windows ask, and then the student decides
        while time.monotonic() < until:
            time.sleep(0.25)
            new = [found for found in set(os.listdir(folder)) - before if found.lower().startswith(os.path.splitext(name)[0].lower())]
            if new:
                return new[0]
        return None
    return None


def show_desktop() -> bool:
    press("win", "d")
    return WINDOWS


def lock() -> bool:
    return WINDOWS and bool(user32.LockWorkStation())


def power(action: str) -> bool:
    """Shut down or restart after a minute, cancel that, or sleep at once."""
    if not WINDOWS:
        return False
    if action == "sleep":
        return subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], capture_output=True, creationflags=HIDDEN).returncode == 0
    options = {"shutdown": ["/s", "/t", "60"], "restart": ["/r", "/t", "60"], "cancel": ["/a"]}[action]
    return subprocess.run(["shutdown", *options], capture_output=True, timeout=10, creationflags=HIDDEN).returncode == 0


def add_key(command: str, arguments: str, folder: str) -> bool:
    """Put a shortcut with the keys Ctrl+Alt+N in the Start menu. Windows runs it also while the assistant is closed."""
    if not WINDOWS:
        return False
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        link = comtypes.client.CreateObject("WScript.Shell", dynamic=True).CreateShortcut(KEY_LINK)
        wanted = (command, arguments, "Alt+Ctrl+N")
        if (link.TargetPath, link.Arguments, link.Hotkey) != wanted:
            link.TargetPath, link.Arguments, link.Hotkey = command, arguments, "Ctrl+Alt+N"
            link.WorkingDirectory, link.WindowStyle, link.Description = folder, 7, "Turn the voice assistant on and off"
            link.Save()
        return True
    except Exception:
        log.exception("The keys Ctrl+Alt+N only work while the assistant runs")
        return False


def start_with_windows(enabled: bool, command: str) -> bool:
    """Add or remove the assistant from the programs that start when this user signs in."""
    if not WINDOWS:
        return False
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "NovaAssistant", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "NovaAssistant")
            except FileNotFoundError:
                pass
    return True


# Notifications

NOTICES = """
$ErrorActionPreference = 'Stop'
$id = 'Nova.VoiceAssistant'
$key = "HKCU:\\Software\\Classes\\AppUserModelId\\$id"
if (-not (Test-Path $key)) { New-Item $key -Force | Out-Null }
Set-ItemProperty $key DisplayName 'Nova'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$to = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id)
$now = [DateTimeOffset]::Now.AddSeconds(3)
foreach ($old in @($to.GetScheduledToastNotifications())) { if ($old.DeliveryTime -gt $now) { $to.RemoveFromSchedule($old) } }
$list = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:NOVA_NOTICES)) | ConvertFrom-Json
foreach ($one in $list) {
    $when = [DateTimeOffset]::Parse($one.due)
    if ($when -le $now) { continue }
    $page = New-Object Windows.Data.Xml.Dom.XmlDocument
    $page.LoadXml($one.page)
    $to.AddToSchedule((New-Object Windows.UI.Notifications.ScheduledToastNotification $page, $when))
}
"""


def set_notices(reminders: list[tuple[str, str]]) -> bool:
    """Hand the reminders to Windows, in place of the ones it had. Windows shows them on time, also when the assistant is closed."""
    if not WINDOWS:
        return False
    page = (
        '<toast scenario="reminder"><visual><binding template="ToastGeneric"><text>Reminder</text><text>{}</text></binding></visual>'
        '<actions><action activationType="system" arguments="snooze" content=""/><action activationType="system" arguments="dismiss" content=""/></actions>'
        '<audio src="ms-winsoundevent:Notification.Reminder"/></toast>'
    )
    notices = [{"due": due, "page": page.format(escape(text[:200]))} for text, due in reminders[:40]]
    raw = base64.b64encode(json.dumps(notices).encode()).decode()
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", NOTICES], capture_output=True, timeout=30, creationflags=HIDDEN, env={**os.environ, "NOVA_NOTICES": raw}
    )  # fmt: skip
    if done.returncode:
        log.warning("Notifications: %s", done.stderr.decode("utf-8", "replace")[:300])
    return not done.returncode
