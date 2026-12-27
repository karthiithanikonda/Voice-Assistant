"""The circle at the top of the screen, above other windows. It opens into a bar while it listens and answers."""

import ctypes
import logging
import math
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import asdict

from .brain import Brain
from .server import Hub
from .store import Store, data_dir
from .voice import Ears, Speaker, Utterance

log = logging.getLogger("nova.bar")
INK, RAISED, LINE, TEXT, MUTED = "#0d1430", "#1a2450", "#2c3a78", "#eef1ff", "#a3afdf"
# idle: the microphone is off. ready: it is on. listening: somebody is speaking.
COLOURS = {"idle": "#66739f", "ready": "#4fc3ff", "listening": "#ff7a66", "thinking": "#c3a2ff", "speaking": "#6fe3b4"}
WIDTH, HEIGHT, SMALL, TICKS = 500, 60, 60, 30
STAYS_OPEN = 9  # seconds after an answer, before the bar becomes a circle again
WINDOWS = sys.platform == "win32"


class Bar:
    def __init__(self, hub: Hub, brain: Brain, store: Store, open_page, quit_app, own_keys: bool = True, listen: bool = False):
        self.hub, self.brain, self.store = hub, brain, store
        self.open_page, self.quit_app = open_page, quit_app
        self.own_keys = own_keys  # whether Ctrl+Alt+N is ours, and not a shortcut of Windows
        self.events: queue.Queue[dict] = queue.Queue()
        self.state, self.message, self.shown, self.small = "idle", "", False, True
        self.open_until = 0.0
        self.closing, self.raised = False, 0.0
        self.pages, self.visible, self.away_since = 0, 0, time.monotonic()
        self.busy = threading.Lock()  # one spoken command at a time
        self.told = None  # what the page knows about the microphone
        self.enabled, self.mode = store.get("enabled"), store.get("bar_mode")
        self.speaker = Speaker(store.get("voice_rate"))
        self._screen()
        hub.listeners.append(self.events.put)
        self.speaker.keep = data_dir() / "volumes_speaking.json"
        self.ears = hub.ears = Ears(self.speaker, lambda: store.get("language"), self._heard, self._talking, self._problem, data_dir() / "volumes.json")
        self.speaker.listening = lambda: self.ears.on
        hub.speaker = self.speaker
        if self.enabled and (listen or store.get("hands_free")):
            self.ears.turn(True)
        if WINDOWS:
            threading.Thread(target=self._hotkey, name="hotkey", daemon=True).start()

    # Drawing

    def _screen(self) -> None:
        if WINDOWS:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        self.root = root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=INK)
        root.title("Nova bar")
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        self.canvas = tk.Canvas(root, bg=INK, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.entry = tk.Entry(
            root, bg=RAISED, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 12), highlightthickness=1,
            highlightbackground=LINE, highlightcolor=COLOURS["ready"],
        )  # fmt: skip
        self.entry.bind("<Return>", self._typed)
        self.entry.bind("<Escape>", lambda event: self._stop_typing())
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._menu)
        self.canvas.bind("<Motion>", lambda event: self.canvas.configure(cursor="hand2" if self._spot(event.x) != "text" else "xterm"))
        self.place: tuple[int, int] | None = None  # where the student dragged it
        self.typing = False
        self._pressed = None
        self._layout()
        if WINDOWS:
            root.update_idletasks()
            window = self.window = ctypes.c_void_p(ctypes.windll.user32.GetAncestor(root.winfo_id(), 2))
            # A click on the bar must not take the keyboard from the program the student works in.
            style = ctypes.windll.user32.GetWindowLongW(window, -20)
            ctypes.windll.user32.SetWindowLongW(window, -20, style | 0x08000000)
            round_corners = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(window, 33, ctypes.byref(round_corners), 4)

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def _layout(self) -> None:
        """Size the window for the message and draw what does not move."""
        canvas, px = self.canvas, self.px
        canvas.delete("all")
        width, height = (SMALL, SMALL) if self.small else (WIDTH, HEIGHT)
        if not self.small:
            text = self.message or (f"I am listening. Click the circle to pause {self.brain.name}." if self.ears.on else "Click the circle once, and I keep listening. Or click here to type.")
            item = canvas.create_text(
                px(66), px(20), text=text, anchor="nw", width=px(WIDTH - 66 - 86), fill=TEXT if self.message else MUTED,
                font=("Segoe UI", 11), tags="words",
            )  # fmt: skip
            box = canvas.bbox(item)
            lines = (box[3] - box[1]) / self.scale
            if lines > 130:  # keep the bar small; the page has the whole answer
                canvas.itemconfigure(item, text=text[:260].rsplit(" ", 1)[0] + "…")
                box = canvas.bbox(item)
                lines = (box[3] - box[1]) / self.scale
            height = max(HEIGHT, round(lines + 28))
            canvas.coords(item, px(66), (px(height) - (box[3] - box[1])) // 2)
            for x, kind in ((WIDTH - 60, "page"), (WIDTH - 24, "small")):
                y = 30
                if kind == "page":
                    canvas.create_line(px(x - 6), px(y + 6), px(x + 6), px(y - 6), fill=MUTED, width=px(2))
                    canvas.create_line(px(x - 3), px(y - 6), px(x + 6), px(y - 6), px(x + 6), px(y + 3), fill=MUTED, width=px(2))
                else:
                    canvas.create_line(px(x - 7), px(y), px(x + 7), px(y), fill=MUTED, width=px(2))
        canvas.create_rectangle(0, 0, px(width) - 1, px(height) - 1, outline=LINE)
        for tick in range(TICKS):
            canvas.create_line(0, 0, 0, 0, width=px(2), capstyle="round", tags=("tick", f"tick{tick}"))
        canvas.create_oval(px(21), px(21), px(39), px(39), outline="", tags="heart")
        canvas.create_line(px(19), px(41), px(41), px(19), fill=INK, width=px(4), tags="off")
        x, y = self.place or ((self.root.winfo_screenwidth() - px(width)) // 2, px(10))
        self.root.geometry(f"{px(width)}x{px(height)}+{x}+{y}")
        self._ring()

    def _ring(self) -> None:
        """One frame of the ring of marks around the circle."""
        now, colour = time.monotonic(), COLOURS[self.state]
        for tick in range(TICKS):
            angle = tick / TICKS * math.tau
            if self.state == "listening":
                size = 4 + 4 * abs(math.sin(now * 5 + tick * 0.9))
            elif self.state == "thinking":
                size = 2 + 7 * max(0, math.cos(angle - now * 5)) ** 3
            elif self.state == "speaking":
                size = 3 + 5 * abs(math.sin(now * 7 + math.sin(tick * 1.7) * 3))
            elif self.state == "ready":
                size = 4 + 2 * math.sin(now * 2.2 + tick * math.tau / TICKS * 2)
            else:
                size = 3
            inner, outer = 14, 14 + size
            points = [self.px(30 + radius * way(angle)) for radius in (inner, outer) for way in (math.cos, math.sin)]
            self.canvas.coords(f"tick{tick}", *points)
        self.canvas.itemconfigure("tick", fill=colour)
        self.canvas.itemconfigure("heart", fill=colour)
        self.canvas.itemconfigure("off", state="normal" if self.state == "idle" else "hidden")

    # Clicking, typing and dragging

    def _spot(self, x: float) -> str:
        x /= self.scale
        if self.small or x < 58:
            return "voice"
        return "small" if x > WIDTH - 42 else "page" if x > WIDTH - 80 else "text"

    def _press(self, event) -> None:
        self._pressed = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y(), False)

    def _drag(self, event) -> None:
        if self._pressed:
            x, y, left, top, moved = self._pressed
            if moved or abs(event.x_root - x) + abs(event.y_root - y) > 6:
                self._pressed = (x, y, left, top, True)
                self.place = (left + event.x_root - x, max(0, top + event.y_root - y))
                self.root.geometry(f"+{self.place[0]}+{self.place[1]}")

    def _release(self, event) -> None:
        pressed, self._pressed = self._pressed, None
        if not pressed or pressed[4]:
            return
        spot = self._spot(event.x)
        if spot == "voice":
            self._open()
            self.talk()
        elif spot == "page":
            self.open_page()
        elif spot == "small":
            self.speaker.stop()
            self.open_until = 0
            self._resize(True)
        else:
            self._start_typing()

    def _open(self, seconds: float = STAYS_OPEN) -> None:
        self.open_until = max(self.open_until, time.monotonic() + seconds)
        if self.small:
            self._resize(False)

    def _resize(self, small: bool) -> None:
        self._stop_typing()
        if self.place:  # keep the middle where it is
            shift = self.px(WIDTH - SMALL) // 2
            self.place = (max(0, self.place[0] + (shift if small else -shift)), self.place[1])
        self.small = small
        self._layout()

    def _start_typing(self) -> None:
        self.typing = True
        self.speaker.stop()
        self.entry.delete(0, "end")
        self.entry.place(x=self.px(62), y=self.px(12), width=self.px(WIDTH - 62 - 86), height=self.px(36))
        self.root.focus_force()
        self.entry.focus_set()

    def _stop_typing(self) -> None:
        self.typing = False
        self.open_until = time.monotonic() + STAYS_OPEN
        self.entry.place_forget()

    def _typed(self, event) -> None:
        text = self.entry.get().strip()
        self._stop_typing()
        if text:
            threading.Thread(target=self._command, args=(text,), daemon=True).start()

    def _menu(self, event) -> None:
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Open the page", command=self.open_page)
        menu.add_command(label="Pause listening" if self.ears.on else "Start listening", command=self.talk)
        menu.add_command(label="Disable (Ctrl+Alt+N enables it again)", command=self.switch)
        menu.add_separator()
        menu.add_command(label="Quit", command=self.quit_app)
        menu.tk_popup(event.x_root, event.y_root)

    # Voice

    def talk(self) -> None:
        """One click starts a conversation, the next click pauses it."""
        self.speaker.stop()
        self._listen(not self.ears.on)

    def switch(self) -> None:
        """Disable or enable the assistant."""
        on = not self.enabled
        self.speaker.stop()
        self.store.set("enabled", on)
        self.hub.notify({"type": "settings"})  # comes back to this window too

    def _follow_switch(self) -> None:
        """While it is disabled there is no circle, the microphone is closed and nothing is carried out."""
        on = self.store.get("enabled")
        if on == self.enabled:
            return
        self.enabled = on
        if on and self.store.get("speak"):
            self.speaker.say(f"{self.brain.name} is on.")
        self.ears.turn(on)
        self.state, self.message = ("ready", f"{self.brain.name} is on. I am listening.") if on else ("idle", "")
        if on:
            self._open()

    def _listen(self, on: bool) -> None:
        self.ears.turn(on)
        self._show("ready" if on else "idle", "")

    def _talking(self, somebody: bool) -> None:
        if self.state in ("idle", "ready", "listening"):
            self._show("listening" if somebody else "ready", quiet=True)

    def _problem(self, text: str) -> None:
        self._show("idle", text)

    def _heard(self, choices: list[str], utterance: Utterance) -> None:
        if not self.enabled:
            return
        own = self.speaker.text if utterance.own else ""
        text = self.brain.choose(choices, utterance.music, own, self.store.get("name_only"))
        log.info("Heard %d words: %s", len(choices[0].split()), "a command" if text else "nothing for me")
        if text:
            if own:
                self.speaker.stop()
            self._command(text)

    def _command(self, text: str) -> None:
        with self.busy:
            written = text.startswith("dictate: ")
            if not written:
                self._show("thinking", f"“{text}”")
            reply = self.brain.handle(text)
            self.hub.notify({"type": "exchange", "said": text.removeprefix("dictate: "), "reply": asdict(reply)})
            self._show("ready", reply.say or reply.show)
            self._act(reply.kind, reply.say)

    def _act(self, kind: str, say: str) -> None:
        """What an answer means for the voice and the microphone."""
        if kind == "quiet":
            self.speaker.stop()
        elif self.store.get("speak") and say:
            self.speaker.rate = self.store.get("voice_rate")
            self.speaker.say(say)
        if kind in ("sleep", "wake"):
            self.ears.turn(kind == "wake")
        if kind == "exit":
            self.ears.turn(False)
            threading.Timer(1.8, self.events.put, ({"type": "quit"},)).start()

    def _show(self, state: str, message: str | None = None, quiet: bool = False) -> None:
        """Change what the bar shows. Safe to call from any thread."""
        self.events.put({"type": "state", "state": state, "message": message, "quiet": quiet})

    def _hotkey(self) -> None:
        """From any program: Ctrl+Alt+V starts listening, Ctrl+Alt+N disables or enables the assistant."""
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        for number, letter in ((1, "V"), (2, "N"))[: 2 if self.own_keys else 1]:
            if not user32.RegisterHotKey(None, number, 0x4003, ord(letter)):  # Ctrl, Alt, no repeat
                log.warning("Ctrl+Alt+%s is used by another program", letter)
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.events.put({"type": "switch" if message.wParam == 2 else "hotkey"})

    # Main loop

    def _wanted(self) -> bool:
        if not self.enabled:
            return False
        mode = self.mode
        if mode in ("off", "always"):
            return mode == "always"
        away = not self.pages if mode == "closed" else not self.visible
        return away and time.monotonic() - self.away_since > 1.2  # a reload takes a moment

    def _handle(self, event: dict) -> None:
        kind = event["type"]
        if kind == "presence":
            was_away = not self.visible
            self.pages, self.visible = event["open"], event["visible"]
            if not was_away and not self.visible:
                self.away_since = time.monotonic()
                self._open(6)
        elif kind == "state":
            if event["quiet"]:  # only the colour changes while somebody speaks
                if self.state != "thinking":
                    self.state = event["state"]
                    self._ring()
                return
            self.state, self.message = event["state"], event["message"] or ""
            self._open()
            self._layout()
        elif kind == "hotkey":
            if self.enabled:
                self._open()
                self.talk()
        elif kind == "switch":
            self.switch()
        elif kind == "reminder":
            self.message = event["text"]
            self.root.bell()
            if self.store.get("speak"):
                self.speaker.say(event["text"])
            self._open(20)
            self._layout()
        elif kind == "settings":
            self.mode = self.store.get("bar_mode")
            self._follow_switch()
            self._layout()
        elif kind == "said":
            self.message = event["text"]
            if event["aloud"]:
                self._act(event["kind"], event["say"])
            if not self.small:
                self._layout()
        elif kind == "quit":
            self.quit_app()
        elif kind == "close":
            self.closing = True

    def _tick(self) -> None:
        if self.closing:
            self.root.destroy()
            return
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        except Exception:
            log.exception("The bar could not handle an event")
        resting = "ready" if self.ears.on else "idle"
        if self.speaker.busy.is_set() and self.state in ("idle", "ready"):
            self.state = "speaking"
        elif self.state == "speaking" and not self.speaker.busy.is_set() or self.state in ("idle", "ready") and self.state != resting:
            self.state = resting
            self._ring()
        elif self.state == "listening" and not self.ears.on:
            self.state = "idle"
            self._ring()
        if self.told != (now := (self.ears.on, self.state)):
            self.told = now
            self.hub.notify({"type": "voice", "on": self.ears.on, "state": self.state})
        wanted = self._wanted() or self.enabled and self.state == "thinking" and not self.visible
        if wanted != self.shown:
            self.shown = wanted
            if wanted:
                self._layout()
                self.root.deiconify()
                self.root.attributes("-topmost", True)
            else:
                self._stop_typing()
                self.root.withdraw()
        if self.state in ("thinking", "speaking") or self.typing or self._pressed:
            self.open_until = max(self.open_until, time.monotonic() + STAYS_OPEN)
        elif not self.small and time.monotonic() > self.open_until:
            self._resize(True)
        if self.shown and WINDOWS and time.monotonic() - self.raised > 2:
            self.raised = time.monotonic()  # other programs that stay on top must not cover it
            ctypes.windll.user32.SetWindowPos(self.window, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x13)
        if self.shown and self.state != "idle":
            self._ring()
        # Move quickly only while something happens, so that the laptop has nothing to do the rest of the time.
        self.root.after(400 if not self.enabled else 40 if self._pressed or self.state not in ("idle", "ready") else 120, self._tick)

    def run(self) -> None:
        self._tick()
        self.root.mainloop()

    def close(self) -> None:
        self.events.put({"type": "close"})
