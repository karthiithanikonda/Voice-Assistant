"""Everything that touches the Windows desktop: apps, windows, tabs, sound, screen and power."""

import ctypes
import difflib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time

log = logging.getLogger("nova.windows")
WINDOWS = sys.platform == "win32"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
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
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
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
    close = difflib.get_close_matches(name, apps, n=1, cutoff=0.82)
    return (close[0], apps[close[0]]) if close else None


def open_app(target: str) -> bool:
    if not WINDOWS:
        return False
    try:
        if target.startswith("ms-") or target.endswith(":"):
            os.startfile(target)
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
        if user32.IsWindowVisible(handle) and length:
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


def browser_windows() -> list[dict]:
    return [window for window in windows() if window["program"] in BROWSERS]


def close_browsers() -> int:
    found = browser_windows()
    for window in found:
        _ask_to_close(window)
    return len(found)


KEYS = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "w": 0x57, "t": 0x54, "d": 0x44, "left": 0x25, "right": 0x27,
    "printscreen": 0x2C, "mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "next": 0xB0, "previous": 0xB1, "play_pause": 0xB3,
}  # fmt: skip
EXTENDED = {"win", "left", "right", "printscreen", "mute", "volume_down", "volume_up", "next", "previous", "play_pause"}


def press(*names: str) -> None:
    if not WINDOWS:
        return
    for name in names:
        user32.keybd_event(KEYS[name], 0, 1 if name in EXTENDED else 0, 0)
    for name in reversed(names):
        user32.keybd_event(KEYS[name], 0, 3 if name in EXTENDED else 2, 0)


def _bring_forward(handle) -> bool:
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


def close_tab(name: str, limit: int = 40) -> bool:
    """Find a browser tab by the words in its title and close only that tab."""
    wanted = _clean(name)
    if not WINDOWS or not wanted:
        return False
    for window in browser_windows():
        handle = window["handle"]
        if not _bring_forward(handle):
            continue
        first, seen = _title(handle), 0
        while True:
            if user32.GetForegroundWindow() != handle:
                break  # the student clicked elsewhere, so stop pressing keys
            if wanted in _clean(_title(handle)):
                press("ctrl", "w")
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
        if PAGE_TITLE not in window["title"] and _bring_forward(window["handle"]):
            press("ctrl", "w")
            return True
    return False


def close_front_window() -> str | None:
    for window in windows():
        if PAGE_TITLE not in window["title"] and window["class"] not in ("ApplicationManager_ImmersiveShellWindow",):
            _ask_to_close(window)
            return window["title"]
    return None


# Sound, screen and power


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


def screenshot() -> bool:
    """Windows saves the picture in Pictures, Screenshots."""
    press("win", "printscreen")
    return WINDOWS


def show_desktop() -> bool:
    press("win", "d")
    return WINDOWS


def lock() -> bool:
    return WINDOWS and bool(user32.LockWorkStation())


def power(action: str) -> bool:
    """Shut down or restart after a minute, or cancel that."""
    if not WINDOWS:
        return False
    options = {"shutdown": ["/s", "/t", "60"], "restart": ["/r", "/t", "60"], "cancel": ["/a"]}[action]
    return subprocess.run(["shutdown", *options], capture_output=True, timeout=10, creationflags=HIDDEN).returncode == 0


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
