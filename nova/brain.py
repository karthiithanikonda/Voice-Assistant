"""Understand a command and carry it out.

Each rule is a pattern and the method that handles it. The first rule that returns a Reply wins; a rule
that returns None passes the command on. Questions that no rule knows go to Gemini or Wikipedia.
"""

import logging
import random
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

from . import ai, clock, files, knowledge, maths, web, windows
from .store import Store, now
from .text import Reply, digits, plain, strip_wake, tidy

log = logging.getLogger("nova.brain")
VERBS = r"(?:open|close|play|search|set|remind|add|take|show|mute|unmute|increase|decrease|create|make|arrange|start|launch|visit|go to|turn|google|tell|minimi[sz]e|maximi[sz]e|lock|pause|type|write|press|scroll|switch|read|translate|send|refresh|copy|paste|give|brief)"
# What follows these words belongs to them, even when it contains "and open".
WRITES = r"(?:type|write|send|compose|translate|email)"
YES = r"yes|yeah|yep|yes please|sure|confirm|do it|go ahead|okay do it|ok do it|yes do it|haan|avunu"
NO = r"no|nope|cancel|cancel it|stop|don't|do not|don't do it|never mind|nevermind|leave it"
FRONT = r"(?:this|the|current|that)(?: current)?"
LANGUAGES = {
    "telugu": "te", "hindi": "hi", "english": "en", "tamil": "ta", "kannada": "kn", "malayalam": "ml", "marathi": "mr", "bengali": "bn",
    "gujarati": "gu", "urdu": "ur", "punjabi": "pa", "french": "fr", "german": "de", "spanish": "es", "japanese": "ja", "korean": "ko",
    "chinese": "zh-CN", "arabic": "ar", "sanskrit": "sa",
}  # fmt: skip
THIS = r"(?: (?:this|it|that|the|my))?"
SHORTCUTS = [
    (r"(?:scroll|page|go) down(?: more| a bit| a little)?", ("page_down",), "Scrolling down."),
    (r"(?:scroll|page|go) up(?: more| a bit| a little)?", ("page_up",), "Scrolling up."),
    (r"(?:scroll|go) (?:up )?to (?:the )?(?:top|start|beginning)(?: of the page)?", ("ctrl", "home"), "This is the top."),
    (r"(?:scroll|go) (?:down )?to (?:the )?(?:bottom|end)(?: of the page)?", ("ctrl", "end"), "This is the end."),
    (r"(?:open )?(?:an? )?(?:new|another) tab", ("ctrl", "t"), "New tab."),
    (r"(?:go to |switch to |open )?(?:the )?next tab", ("ctrl", "tab"), "Next tab."),
    (r"(?:go to |switch to |open )?(?:the )?previous tab", ("ctrl", "shift", "tab"), "Previous tab."),
    (r"(?:reopen|open)(?: the)? (?:last |closed )+tab(?: again)?", ("ctrl", "shift", "t"), "Opened it again."),
    (r"go back(?: (?:one|a|to the (?:last|previous)) page)?|previous page", ("alt", "left"), "Going back."),
    (r"go forward|next page", ("alt", "right"), "Going forward."),
    (rf"(?:refresh|reload){THIS}(?: (?:page|tab|website|site))?", ("f5",), "Refreshed."),
    (rf"copy{THIS}(?: text)?", ("ctrl", "c"), "Copied."),
    (rf"paste{THIS}(?: text)?(?: here)?", ("ctrl", "v"), "Pasted."),
    (rf"cut{THIS}(?: text)?", ("ctrl", "x"), "Cut."),
    (r"select (?:all|everything)(?: the text)?", ("ctrl", "a"), "Selected everything."),
    (rf"save{THIS}(?: (?:file|document|page|work))?", ("ctrl", "s"), "Saving."),
    (r"(?:press |hit )(?:the )?enter(?: key)?", ("enter",), "Okay."),
    (r"(?:press |hit )(?:the )?(?:escape|esc)(?: key)?", ("escape",), "Okay."),
    (r"(?:press |hit )(?:the )?space(?: ?bar)?(?: key)?", ("space",), "Okay."),
    (r"(?:press |hit )(?:the )?tab(?: key)?", ("tab",), "Okay."),
    (r"(?:press |hit )(?:the )?backspace(?: key)?", ("backspace",), "Okay."),
    (r"zoom in(?: more)?", ("ctrl", "plus"), "Zooming in."),
    (r"zoom out(?: more)?", ("ctrl", "minus"), "Zooming out."),
    (r"(?:make (?:it |this )?)?full ?screen|(?:exit|leave) full ?screen", ("f11",), "Okay."),
]
NO_WINDOW = "Click the window you want first. Then tell me from the circle at the top of the screen."
GONE = "I could not do that. It only works on Windows."


class Brain:
    def __init__(self, store: Store, notify: Callable[[dict], None] = lambda event: None):
        self.store = store
        self.notify = notify  # tells the page and the bar about changes
        self._pending: tuple[float, str, Callable[[], Reply]] | None = None
        self._lock = threading.Lock()
        self._opened = (0.0, "", set())  # when an app or website was opened, its name, and the windows there were before
        self._rules = [(re.compile(pattern, re.I), getattr(self, name)) for pattern, name in RULES]

    # Entry point

    def handle(self, said: str, extra: str = "") -> Reply:
        """Answer one command. `extra` is material for the question, such as code from the Code page."""
        said = said.strip()[:2000]
        if not said:
            return Reply("I did not hear anything. Please try again.", ok=False)
        history = self.store.recent(8)
        try:
            reply = self._answer_with(said, extra, history) if extra else self._run(tidy(said, self.name) or "hello", said, history)
        except files.FileProblem as problem:
            reply = Reply(str(problem), kind="error", ok=False)
        except Exception:
            log.exception("Command failed: %s", said)
            reply = Reply("Something went wrong with that. Please try again or say it in another way.", kind="error", ok=False)
        self.store.remember("user", said)
        self.store.remember("nova", reply.show or reply.say)
        return reply

    @property
    def name(self) -> str:
        return self.store.get("assistant_name") or "Nova"

    def _run(self, text: str, said: str, history: list[dict], from_ai: bool = False) -> Reply:
        if reply := self._confirmation(text):
            return reply
        parts = self._split(text)
        if len(parts) > 1:
            replies = [self._one(part) or Reply(f"I did not understand: {part}.", ok=False) for part in parts]
            return Reply(
                " ".join(reply.say for reply in replies), "\n\n".join(reply.show or reply.say for reply in replies),
                replies[-1].kind, replies[-1].data, all(reply.ok for reply in replies),
            )  # fmt: skip
        text = parts[0]
        if reply := self._one(text):
            return reply
        if (command := self._command_inside(text)) and (reply := self._one(self._split(command)[0])):
            return reply
        return self._question(text, said, history, from_ai)

    @staticmethod
    def _command_inside(text: str) -> str | None:
        """The microphone can add up to three wrong words before a command, as in 'Lenovo open YouTube'."""
        words = text.split()
        for count in range(1, min(4, len(words) - 1)):
            before = " ".join(words[:count]).lower()
            if re.search(r"\b(?:who|what|which|where|when|why|how|is|are|do|does|did|not|never|to|a|an|the|define|explain|describe)\b|n't\b", before):
                return None
            if re.match(r"(?:open|close|play|search|google|remind|arrange|start|launch|set|show|increase|decrease|create)\b", words[count], re.I):
                return " ".join(words[count:])
        return None

    def _one(self, text: str) -> Reply | None:
        for pattern, action in self._rules:
            if (match := pattern.fullmatch(text)) and (reply := action(_Match(match))):
                return reply
        return maths.answer(text)

    def _split(self, text: str) -> list[str]:
        """'open YouTube and play a song' is two commands, but a reminder or note is one."""
        if not re.match(VERBS + r"\b", text, re.I) or re.match(r"(?:remind|add|take a note|note|set a reminder)\b", text, re.I):
            return [text]
        if re.match(WRITES + r"\b", text, re.I):
            return [text]
        if last := re.search(rf"\s*(?:,|\band then\b|\bthen\b|\band\b)\s+(?={WRITES}\b)", text, re.I):
            return [*self._split(text[: last.start()]), text[last.end() :]]
        parts = re.split(rf"\s*(?:,|\band then\b|\band also\b|\bthen\b|\band\b)\s+(?={VERBS}\b)", text, flags=re.I)[:4]
        if len(parts) == 2 and (first := re.fullmatch(r"(?:open|go to|launch|start) (.+)", parts[0], re.I)):
            site = web.site_name(first[1])
            follow = re.fullmatch(r"(?:search(?: for)?|find|play) (.+)", parts[1], re.I)
            if site in web.SEARCH and follow and " on " not in parts[1].lower():
                return [f"play {follow[1]} on youtube" if site == "youtube" and parts[1].lower().startswith("play") else f"search {site} for {follow[1]}"]
        return parts

    # Confirming risky steps

    def ask_first(self, question: str, action: Callable[[], Reply], show: str = "", **data) -> Reply:
        with self._lock:
            self._pending = (time.monotonic() + 120, question, action)
        return Reply(question, show, "confirm", data)

    def _confirmation(self, text: str) -> Reply | None:
        with self._lock:
            pending = self._pending if self._pending and self._pending[0] > time.monotonic() else None
            if pending and re.fullmatch(YES, text, re.I):
                self._pending = None
            elif pending:
                self._pending = None  # any other command drops the question
                return Reply("Okay, I left it as it is.") if re.fullmatch(NO, text, re.I) else None
            else:
                # Gemini may have asked something, so a yes is then part of that conversation.
                return Reply("There is nothing waiting for a yes.") if re.fullmatch(YES, text, re.I) and not ai.ready(self.store) else None
        return pending[2]()

    # Talking

    def hello(self, match) -> Reply:
        who = f", {self.store.get('user_name')}" if self.store.get("user_name") else ""
        greeting = "Hello"
        if part := re.search(r"good (morning|afternoon|evening|night)", match[0], re.I):
            greeting = f"Good {part[1].lower()}"
            if part[1].lower() == "night":
                return Reply(f"Good night{who}. Sleep well.")
        return Reply(f"{greeting}{who}! What would you like me to do?")

    def set_name(self, match) -> Reply | None:
        name = re.split(r"\s+(?:and|nice|good|thanks?|i am|i'm)\b", match["name"], flags=re.I)[0]
        name = re.sub(r"[^\w\s'-]", "", name).strip()
        if not name or len(name.split()) > 3:
            return None
        self.store.set("user_name", name.title())
        self.notify({"type": "settings"})
        return Reply(f"Nice to meet you, {name.title()}. I will remember your name.")

    def tell_name(self, match) -> Reply:
        name = self.store.get("user_name")
        return Reply(f"Your name is {name}." if name else "You have not told me your name yet. Say: my name is, and then your name.")

    def about(self, match) -> Reply:
        return Reply(f"I am {self.name}, your voice assistant. I run on this computer and help you study and get things done.")

    def small_talk(self, match) -> Reply:
        text = match[0].lower()
        if "how are you" in text:
            return Reply("I am doing well, thank you. What shall we do today?")
        if "thank" in text:
            return Reply("You're welcome.")
        if "bored" in text:
            return Reply("Let's fix that. Say: suggest a comedy movie, play a song, or tell me a joke.")
        if "sorry" in text:
            return Reply("No problem at all.")
        if "love you" in text:
            return Reply("That's kind of you. I am always happy to help.")
        return Reply("Good. What shall we do next?")

    def joke(self, match) -> Reply:
        return Reply(knowledge.joke())

    def study_tip(self, match) -> Reply:
        return Reply(knowledge.tip())

    def help(self, match) -> Reply:
        examples = [
            "open YouTube", "play Naatu Naatu", "close YouTube", "play movie Interstellar", "open downloads", "arrange downloads",
            "solve x squared minus 5x plus 6 equals 0", "what is flexbox", "remind me to study at 6 pm", "weather in Guntur",
            "brief me", "news about cricket", "open Notepad and type hello", "scroll down", "switch to Chrome", "write an email about leave",
        ]  # fmt: skip
        return Reply(
            "I can open and close websites and apps, play songs and movies, type for you, tell the news, arrange your folders, solve maths, explain code, and keep your reminders and notes.",
            "Try saying one of these:\n\n" + "\n".join(f"- {example}" for example in examples), "help",
        )  # fmt: skip

    def repeat(self, match) -> Reply:
        last = [row["text"] for row in self.store.recent(4) if row["role"] == "nova"]
        return Reply(plain(last[-1]) if last else "I have not said anything yet.")

    def be_quiet(self, match) -> Reply:
        return Reply("", "Okay.", "quiet")

    def leave(self, match) -> Reply:
        return Reply("Goodbye. Start me again whenever you need me.", kind="exit")

    def to_bar(self, match) -> Reply:
        windows.close_tab(windows.PAGE_TITLE)
        return Reply("I am here at the top of the screen.", kind="bar")

    # Time

    def time(self, match) -> Reply | None:
        place = match.groupdict().get("place")
        if not place:
            return Reply(f"It is {clock.clock(datetime.now())}.")
        found = clock.zone(place)
        if not found:
            return None
        moment = datetime.now(found[1])
        return Reply(f"It is {clock.clock(moment)} on {moment.strftime('%A')} in {found[0]}.")

    def date(self, match) -> Reply:
        shift = {"tomorrow": 1, "yesterday": -1}.get((match.groupdict().get("day") or "").lower(), 0)
        word = {1: "Tomorrow is", -1: "Yesterday was", 0: "Today is"}[shift]
        return Reply(f"{word} {clock.day(datetime.now() + timedelta(days=shift))}.")

    def day_count(self, match) -> Reply | None:
        moment = clock.a_date(match["what"], datetime.now().date())
        if not moment:
            return None
        days = (moment - datetime.now().date()).days
        if match[0].lower().startswith("how many"):
            text = "That is today!" if not days else f"There {'is 1 day' if days == 1 else f'are {days} days'} until {clock.day(moment)}." if days > 0 else f"That was {-days} days ago."
            return Reply(text)
        return Reply(f"That is {clock.day(moment)}.")

    def timer(self, match) -> Reply | None:
        length = clock.span(match[0])
        if not length:
            return Reply("How long should the timer be? Say: set a timer for 10 minutes.", ok=False)
        return self._remind("Your timer is finished.", datetime.now() + timedelta(seconds=length[0]), "timer", f"Timer set for {clock.spoken_span(length[0])}.")

    def study_session(self, match) -> Reply:
        length = clock.span(match[0])
        seconds = length[0] if length else 25 * 60
        return self._remind("Your study session is over. Take a 5 minute break.", datetime.now() + timedelta(seconds=seconds), "timer", f"Study session started for {clock.spoken_span(seconds)}. Put your phone away and focus.")

    def reminder(self, match) -> Reply:
        found = clock.when(match["what"], datetime.now())
        alarm = "alarm" in match[0].lower() or "wake me" in match[0].lower()
        if not found:
            return Reply("When should I remind you? Say: remind me to study at 6 pm, or in 20 minutes.", ok=False)
        moment, rest = found
        text = re.sub(r"^(?:to|that|about|for|me to)\s+|\s+(?:to|at|on|for)$", "", rest).strip()
        text = "Time to wake up!" if alarm and not text else text or "This is your reminder."
        day = "" if moment.date() == datetime.now().date() else "tomorrow " if moment.date() == datetime.now().date() + timedelta(days=1) else f"on {clock.day(moment)} "
        said = f"Alarm set for {day}{clock.clock(moment)}." if alarm else f"I will remind you {day}at {clock.clock(moment)}: {text}."
        return self._remind(text[0].upper() + text[1:], moment, "alarm" if alarm else "reminder", said.replace(" on ", " for " if alarm else " on ", 1) if alarm else said)

    def _remind(self, text: str, due: datetime, kind: str, said: str) -> Reply:
        self.store.run("INSERT INTO reminders (text, due, kind) VALUES (?, ?, ?)", text, due.isoformat(timespec="seconds"), kind)
        self.notify({"type": "planner"})
        return Reply(said, kind="reminder", data={"due": due.isoformat(timespec="seconds")})

    def list_reminders(self, match) -> Reply:
        rows = self.store.rows("SELECT * FROM reminders WHERE fired = 0 ORDER BY due")
        if not rows:
            return Reply("You have no reminders waiting.")
        lines = [f"{row['text'].rstrip('.!')} at {clock.clock(datetime.fromisoformat(row['due']))}, {clock.day(datetime.fromisoformat(row['due']))}" for row in rows]
        return Reply(f"You have {len(rows)}. The next one: {lines[0]}.", "\n".join(f"- {line}" for line in lines), "list")

    def cancel_reminders(self, match) -> Reply:
        kinds = {"timer": ("timer",), "alarm": ("alarm",)}.get(match["what"].lower().rstrip("s"), ("reminder", "alarm", "timer"))
        gone = sum(self.store.run("DELETE FROM reminders WHERE fired = 0 AND kind = ?", kind) for kind in kinds)
        self.notify({"type": "planner"})
        return Reply(f"Cancelled {gone}." if gone else "There was nothing to cancel.")

    # Tasks and notes

    def add_task(self, match) -> Reply:
        text = match["what"].strip()
        text = text[0].upper() + text[1:]
        self.store.run("INSERT INTO tasks (text, created) VALUES (?, ?)", text, now())
        self.notify({"type": "planner"})
        return Reply(f"Added to your tasks: {text}.")

    def list_tasks(self, match) -> Reply:
        rows = self.store.rows("SELECT * FROM tasks WHERE done = 0 ORDER BY id")
        if not rows:
            return Reply("Your task list is empty.")
        return Reply(
            f"You have {len(rows)} task{'s' if len(rows) > 1 else ''}: " + ", ".join(row["text"] for row in rows[:5]) + ".",
            "\n".join(f"- {row['text']}" for row in rows), "list",
        )  # fmt: skip

    def finish_task(self, match) -> Reply | None:
        wanted = match["what"].lower()
        rows = self.store.rows("SELECT * FROM tasks WHERE done = 0")
        found = next((row for row in rows if row["text"].lower() == wanted), None) or next((row for row in rows if wanted in row["text"].lower()), None)
        if not found:
            return Reply(f"I could not find a task called {wanted}.", ok=False) if "task" in match[0].lower() else None
        self.store.run("UPDATE tasks SET done = 1 WHERE id = ?", found["id"])
        self.notify({"type": "planner"})
        return Reply(f"Well done. I marked {found['text']} as finished.")

    def add_note(self, match) -> Reply:
        self.store.run("INSERT INTO notes (text, created) VALUES (?, ?)", match["what"].strip(), now())
        self.notify({"type": "planner"})
        return Reply("I saved your note.", f"Note saved: {match['what'].strip()}")

    def list_notes(self, match) -> Reply:
        rows = self.store.rows("SELECT * FROM notes ORDER BY id DESC LIMIT 8")
        if not rows:
            return Reply("You have no notes yet.")
        return Reply(f"Your latest note says: {rows[0]['text']}", "\n".join(f"- {row['text']}" for row in rows), "list")

    # Opening

    def open(self, match) -> Reply | None:
        name = match["what"].strip()
        pieces = [piece for piece in re.split(r"\s*(?:,|\band\b)\s*", name) if piece]
        if 1 < len(pieces) <= 5 and all(web.site_name(p) or web.address(p) or files.known(p) or windows.find_app(p) for p in pieces):
            opened = [self._open_one(piece) for piece in pieces]
            return Reply("Opening " + " and ".join(pieces) + ".", ok=all(reply.ok for reply in opened), kind="open")
        return self._open_one(name)

    def _open_one(self, name: str) -> Reply:
        wants_folder = re.search(r"\b(?:folder|directory)$", name, re.I)
        wants_site = re.search(r"\b(?:website|web site|site|web page)$", name, re.I)
        if not wants_site and (place := files.known(name)):
            files.show(place)
            return Reply(f"Opening your {place.name} folder.", kind="open")
        if not wants_folder:
            if url := web.address(name):
                return self._visit(url, url.split("//")[1].split("/")[0])
            app = None if wants_site else windows.find_app(name)
            site = web.site_name(name)
            # "Open WhatsApp" prefers the installed app; an app with a longer name does not beat the website.
            if app and (not site or app[0] == name.lower()):
                return self._launch(app)
            if site:
                return self._visit(web.SITES[site], site)
        if not wants_site and (folder := files.folder_named(name)) and (wants_folder or folder.name.lower() == name.lower()):
            files.show(folder)
            return Reply(f"Opening the folder {folder.name}.", kind="open")
        if wants_folder:
            return Reply(f"I could not find a folder called {re.sub(r' (?:folder|directory)$', '', name)}.", ok=False)
        name = re.sub(r"\s+(?:website|web site|site|web page|app)$", "", name, flags=re.I)
        return self._visit(web.first_result(name), name)

    def _visit(self, url: str, name: str) -> Reply:
        shown = name if "." in name else name.title() if name.islower() and len(name) > 3 else name
        shown = {"youtube": "YouTube", "github": "GitHub", "linkedin": "LinkedIn", "whatsapp": "WhatsApp", "chatgpt": "ChatGPT", "imdb": "IMDb"}.get(name.lower(), shown)
        self._opened = (time.monotonic(), shown, {window["handle"] for window in windows.windows()})
        opened = web.open_url(url)
        return Reply(f"Opening {shown}." if opened else f"I could not open {shown}.", kind="open", data={"url": url}, ok=opened)

    def _launch(self, app: tuple[str, str]) -> Reply:
        name = app[0].title() if app[0].islower() else app[0]
        self._opened = (time.monotonic(), app[0], before := {window["handle"] for window in windows.windows()})
        opened = windows.open_app(app[1])
        threading.Thread(target=windows.wait_for_app, args=(app[0], before), daemon=True).start()  # Windows may leave it behind the others
        return Reply(f"Opening {name}." if opened else GONE, kind="open", ok=opened)

    def open_file(self, match) -> Reply | None:
        name = match["what"].strip()
        found = files.find(name, folders=False, count=5)
        if not found:
            return Reply(f"I could not find a file called {name}.", ok=False)
        files.show(found[0])
        others = "\n".join(f"- `{path}`" for path in found)
        return Reply(f"Opening {found[0].name}.", f"Opening **{found[0].name}**\n\n{others}", "open")

    # Closing

    def close_front(self, match) -> Reply | None:
        what = match["what"].lower()
        if what in ("tab", "page", "website", "site"):
            done = windows.close_front_tab()
            return Reply("Closed the tab." if done else "I could not find a browser tab to close.", ok=done)
        title = windows.close_front_window()
        return Reply(f"Closed {title}." if title else "I could not find a window to close.", ok=bool(title))

    def close_web(self, match) -> Reply:
        count = len(windows.browser_windows())
        if not count:
            return Reply("No browser windows are open.")

        def close() -> Reply:
            windows.close_browsers()
            return Reply("Closed all websites.", kind="close")

        return self.ask_first(f"This closes {count} browser window{'s' if count > 1 else ''} with all their tabs. Shall I?", close)

    def close(self, match) -> Reply | None:
        pieces = [piece for piece in re.split(r"\s*(?:,|\band\b)\s*", match["what"]) if piece]
        if 1 < len(pieces) <= 5:
            closed = [self._close_one(piece) for piece in pieces]
            return Reply(" ".join(reply.say for reply in closed), kind="close", ok=all(reply.ok for reply in closed))
        return self._close_one(match["what"])

    def _close_one(self, what: str) -> Reply:
        name = re.sub(r"^(?:the|my) |\s+(?:website|site|tab|page)$", "", what.strip(), flags=re.I)
        site = web.site_name(name)
        if re.fullmatch(r"(?:google )?chrome|(?:microsoft )?edge|browser|firefox|brave", name, re.I):
            return self.close_web(None)
        if files.known(name) or re.search(r"\bfolders?$", name, re.I):
            name = "file explorer"
        if count := windows.close_app(name):
            return Reply(f"Closed {name}." if count == 1 else f"Closed {count} {name} windows.", kind="close")
        # Google opens under other titles, such as "cats - Google Search".
        words = {"twitter": " / X", "x": " / X", "prime video": "Prime Video", "google classroom": "Classroom", "node js": "Node.js"}.get(site or "", site or name)
        if windows.close_tab(words):
            return Reply(f"Closed {name}.", kind="close")
        return Reply(f"I could not find {name} open.", ok=False)

    # Searching and playing

    def search_on(self, match) -> Reply | None:
        site = web.site_name(match["site"])
        if site not in web.SEARCH:
            return None
        query = re.sub(r"^(?:for|about)\s+", "", match["what"].strip(), flags=re.I)
        opened = web.open_url(web.search_url(site, query))
        return Reply(f"Searching {site.title() if site != 'youtube' else 'YouTube'} for {query}.", kind="open", ok=opened)

    def search(self, match) -> Reply:
        query = match["what"].strip()
        opened = web.open_url(web.search_url("google", query))
        return Reply(f"Searching Google for {query}.", kind="open", ok=opened)

    def pictures(self, match) -> Reply:
        web.open_url(web.search_url("google", match["what"]) + "&udm=2")
        return Reply(f"Here are pictures of {match['what']}.", kind="open")

    def directions(self, match) -> Reply:
        web.open_url("https://www.google.com/maps/dir/?api=1&destination=" + web.quote_plus(match["what"]))
        return Reply(f"Opening directions to {match['what']}.", kind="open")

    def map(self, match) -> Reply:
        web.open_url(web.search_url("google maps", match["what"]))
        return Reply(f"Showing {match['what']} on the map.", kind="open")

    def play(self, match) -> Reply:
        words, site = match["what"].strip(), (match.groupdict().get("site") or "youtube")
        site = web.site_name(site) or "youtube"
        query = re.sub(r"^(?:the |a |an |some )?(?:songs?|music|video|videos)(?: of| by| from)? |^(?:the|some) ", "", words, flags=re.I).strip()
        if re.fullmatch(r"(?:a |some |the )?(?:songs?|music|something)", words, re.I):
            query = "latest hit songs playlist"
        if site != "youtube" and site in web.SEARCH:
            web.open_url(web.search_url(site, query))
            return Reply(f"Searching {site.title()} for {query}.", kind="open")
        web.open_later(lambda: web.youtube_video(query))
        return Reply(f"Playing {query} on YouTube.", kind="play")

    def trailer(self, match) -> Reply:
        name = match["what"].strip()
        web.open_later(lambda: web.youtube_video(f"{name} official trailer"))
        return Reply(f"Playing the trailer of {name}.", kind="play")

    def play_movie(self, match) -> Reply:
        name = re.sub(r"^(?:called|named|the movie|movie|the film)\s+", "", match["what"].strip(), flags=re.I)
        if re.fullmatch(r"(?:an?|any|some|the|good|one|movies?|films?|\s)+", name, re.I):
            return self.suggest_movie(match)
        if name.lower() in knowledge.FILMS or name.lower() in knowledge.FILM_WORDS:
            return self.suggest_movie(match)
        site = web.site_name(match.groupdict().get("site") or "")
        if site in web.SEARCH:
            web.open_url(web.search_url(site, name))
            return Reply(f"Searching {site.title()} for {name}.", kind="movie", data={"movie": name})
        if local := files.local_movies(name, 1):
            files.show(Path(local[0]["path"]))
            return Reply(f"Playing {local[0]['name']} from your computer.", kind="movie", data={"movie": name})
        web.open_url(web.search_url("justwatch", name))
        return Reply(
            f"{name} is not on your computer, so I opened the page that shows where you can watch it.",
            f"**{name}** is not on your computer. I opened JustWatch, which lists the services that have it.", "movie", {"movie": name},
        )  # fmt: skip

    def suggest_movie(self, match) -> Reply:
        kind, films = knowledge.films(match[0])
        return Reply(
            f"For a {kind} film, try {films[0]}, or {films[1]}.", f"Some {kind} films:\n\n" + "\n".join(f"- {film}" for film in films),
            "films", {"films": films},
        )  # fmt: skip

    def about_movie(self, match) -> Reply | None:
        try:
            article = web.look_up(f"{match['what'] or match['what2']} film")
        except ConnectionError:
            return Reply("I could not reach the internet to look that up.", kind="error", ok=False)
        return Reply(plain(article["text"], 320), f"**{article['title']}**\n\n{article['text']}", "article", article) if article else None

    def my_movies(self, match) -> Reply:
        found = files.local_movies(count=20)
        if not found:
            return Reply("I found no movies in your Videos, Downloads or Desktop folders.")
        return Reply(f"You have {len(found)} videos. The first is {found[0]['name']}.", "\n".join(f"- {movie['name']}" for movie in found), "list")

    # Folders

    def arrange(self, match) -> Reply:
        text = match["what"].strip()
        by = "date" if re.search(r"\bby (?:date|month|time)\b", text, re.I) else "type"
        name = re.sub(r"\s*\b(?:by|according to|based on)\b.*$", "", text, flags=re.I)
        name = re.sub(r"^(?:all )?(?:the |my )?(?:files|folders|everything)?\s*(?:in|on|inside)?\s*(?:the |my )?|\s+files$", "", name, flags=re.I).strip() or "downloads"
        folder = files.folder_named(name)
        if not folder:
            return Reply(f"I could not find a folder called {name}.", ok=False)
        planned = files.plan(folder, by)
        return self.offer_arrange(planned)

    def offer_arrange(self, planned: dict) -> Reply:
        total = len(planned["moves"])
        if not total:
            return Reply(f"{planned['name']} is already tidy. It has no loose files to arrange.")
        rows = "\n".join(f"| {group} | {count} |" for group, count in planned["groups"].items())

        def run() -> Reply:
            result = files.arrange(self.store, planned)
            self.notify({"type": "files"})
            missed = f" {len(result['failed'])} could not be moved, probably because they are open." if result["failed"] else ""
            return Reply(f"Done. I moved {result['moved']} files in {result['name']}.{missed} Say undo to put them back.", kind="arranged", data={"folder": result["folder"]})

        return self.ask_first(
            f"I would move {total} file{'s' if total > 1 else ''} in {planned['name']} into {len(planned['groups'])} folders. Nothing is deleted. Shall I?", run,
            f"In **{planned['name']}** I would move {total} files into these folders. Nothing is deleted, and you can undo it.\n\n| Folder | Files |\n|---|---|\n{rows}\n\nShall I do it?",
        )  # fmt: skip

    def undo(self, match) -> Reply:
        result = files.undo(self.store)
        if not result:
            return Reply("There is no arrangement to undo.")
        self.notify({"type": "files"})
        missed = f" {len(result['failed'])} could not be moved back." if result["failed"] else ""
        return Reply(f"I put {result['moved']} files back in {result['name']}.{missed}", kind="arranged", data={"folder": result["folder"]})

    def create_folder(self, match) -> Reply:
        place = files.folder_named(match["place"]) if match["place"] else files.known("desktop")
        if not place:
            return Reply(f"I could not find {match['place']}.", ok=False)
        path = files.create(match["what"], place)
        self.notify({"type": "files"})
        return Reply(f"I created the folder {path.name} in {place.name}.", kind="arranged", data={"folder": str(place)})

    def list_folder(self, match) -> Reply | None:
        folder = files.known(match["what"])
        if not folder:
            return None
        content = files.listing(folder)
        lines = [f"- 📁 {item['name']}" for item in content["folders"][:8]] + [f"- {item['name']}" for item in content["files"][:12]]
        return Reply(f"{folder.name} has {len(content['folders'])} folders and {len(content['files'])} files.", f"**{folder.name}**: {len(content['folders'])} folders, {len(content['files'])} files\n\n" + "\n".join(lines), "list")

    def find_file(self, match) -> Reply:
        name = match["what"].strip()
        found = files.find(name, folders=False, count=6) + files.find(name, folders=True, count=3)
        if not found:
            return Reply(f"I could not find anything called {name} in your folders.", ok=False)
        return Reply(f"I found {len(found)}. The best match is {found[0].name}, in {found[0].parent.name}.", "\n".join(f"- `{path}`" for path in found), "found", {"paths": [str(path) for path in found]})

    def no_delete(self, match) -> Reply:
        return Reply("I don't delete files, so that a misheard word can never lose your work. I can open the folder for you to do it.", ok=False)

    def storage(self, match) -> Reply:
        free, total = files.disk()
        return Reply(f"You have {free:.0f} gigabytes free out of {total:.0f}.")

    # The laptop

    def volume(self, match) -> Reply:
        text = digits(match[0].lower())
        if "mute" in text:
            windows.volume("mute")
            return Reply("Okay.", kind="quiet_ok")
        if to := re.search(r"\bto (\d+)", text):
            level = min(int(to[1]), 100)
            windows.volume_to(level)
            return Reply(f"Volume is at {level} percent.")
        up = bool(re.search(r"\bup\b|increase|louder|raise", text))
        step = int(by[1]) if (by := re.search(r"\bby (\d+)", text)) else 10
        windows.volume("up" if up else "down", step)
        return Reply("Volume up." if up else "Volume down.")

    def media(self, match) -> Reply:
        text = match[0].lower()
        key = "next" if "next" in text or "skip" in text else "previous" if "previous" in text else "play_pause"
        windows.press(key)
        return Reply({"next": "Next one.", "previous": "Going back.", "play_pause": "Okay."}[key])

    def brightness(self, match) -> Reply:
        text = digits(match[0].lower())
        level = re.search(r"(\d+)", text)
        percent = min(int(level[1]), 100) if level else 100 if re.search(r"\b(?:full|max|maximum)\b", text) else 80 if re.search("increase|up|brighter", text) else 30
        done = windows.brightness(percent)
        return Reply(f"Brightness is at {percent} percent." if done else "This screen does not let me change its brightness.", ok=done)

    def battery(self, match) -> Reply:
        status = windows.battery()
        if not status:
            return Reply("I could not read the battery.", ok=False)
        return Reply(f"The battery is at {status[0]} percent{' and charging' if status[1] and status[0] < 100 else ''}.")

    def screenshot(self, match) -> Reply:
        done = windows.screenshot()
        return Reply("Screenshot saved in Pictures, in the Screenshots folder." if done else GONE, ok=done)

    def show_desktop(self, match) -> Reply:
        done = windows.show_desktop()
        return Reply("Here is your desktop." if done else GONE, ok=done)

    def lock(self, match) -> Reply:
        done = windows.lock()
        return Reply("Locking the computer." if done else GONE, ok=done)

    # Working in the window in front

    def _ready(self) -> Reply | None:
        """After 'open Notepad and type hello', wait until Notepad is in front. Returns a reply when it did not come."""
        (when, name, before), self._opened = self._opened, (0.0, "", set())
        if time.monotonic() - when < 5 and not windows.wait_for_app(name, before):
            return Reply(f"{name.capitalize()} did not come to the front in time, so I typed nothing.", ok=False)
        return None

    def type_text(self, match) -> Reply:
        if problem := self._ready():
            return problem
        done = windows.write(match["what"])
        return Reply("Typed." if done else NO_WINDOW, kind="typed", ok=bool(done))

    def shortcut(self, match) -> Reply | None:
        text = match[0].lower()
        for pattern, names, said in SHORTCUTS:
            if re.fullmatch(pattern, text):
                if problem := self._ready():
                    return problem
                done = windows.keys(*names)
                return Reply(said if done else NO_WINDOW, ok=bool(done))
        return None

    def resize(self, match) -> Reply:
        bigger = match[0].lower().startswith("max")
        done = windows.resize_window(bigger)
        return Reply(("Maximised." if bigger else "Minimised.") if done else "I could not find a window for that.", ok=bool(done))

    def switch(self, match) -> Reply:
        title = windows.switch_to(match["what"])
        return Reply(f"Here is {match['what']}." if title else f"I could not find {match['what']} open.", ok=bool(title))

    def read_selection(self, match) -> Reply:
        text = windows.selected_text()
        if not text:
            return Reply("Select some text first, and then ask me to read it.", ok=False)
        return Reply(plain(text, 3000), text[:3000], "read")

    # Messages. The student always presses Send.

    def whatsapp(self, match) -> Reply:
        text = quote(match["what"] or "")
        if not windows.open_whatsapp(f"whatsapp://send?text={text}"):
            web.open_url(f"https://web.whatsapp.com/send?text={text}")
        return Reply("I wrote it in WhatsApp. Choose the person and press send.", kind="open")

    def email(self, match) -> Reply:
        found = match.groupdict()
        to = re.sub(r"\s+", "", re.sub(r"\s+at\s+", "@", re.sub(r"\s+dot\s+", ".", found.get("to") or "")))
        known = bool(re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", to))
        parts = {"to": to.lower() if known else "", "su": (found.get("subject") or "").capitalize(), "body": found.get("body") or ""}
        web.open_url("https://mail.google.com/mail/?view=cm&fs=1&" + urlencode({key: value for key, value in parts.items() if value}))
        return Reply("The email is open in Gmail. Check it and press send." if known else "The email is open in Gmail. Add the address, check it and press send.", kind="open")

    def translate(self, match) -> Reply | None:
        code = LANGUAGES.get(match["language"].lower())
        if not code:
            return None
        web.open_url("https://translate.google.com/?" + urlencode({"sl": "auto", "tl": code, "text": match["what"], "op": "translate"}))
        return Reply(f"Here it is in {match['language'].title()}.", kind="open")

    # News, the day and small things

    def news(self, match) -> Reply:
        topic = re.sub(r"^(?:the|today's|latest)\s+|\s+(?:today|now)$", "", match["what"] or "", flags=re.I).strip()
        try:
            found = web.news("" if topic.lower() in ("today", "now", "india") else topic)
        except (web.httpx.HTTPError, SyntaxError):  # a page that is not XML is a SyntaxError
            return Reply("I could not reach the news. Please check the internet connection.", kind="error", ok=False)
        if not found:
            return Reply(f"I found no news about {topic}.", ok=False)
        said = ". ".join(item["title"].rstrip(".") for item in found[:3])
        return Reply(f"Here is the news. {said}.", "\n".join(f"- [{re.sub(r'[\[\]]', '', item['title'])}]({item['url']}) ({item['source']})" for item in found), "news")

    def briefing(self, match) -> Reply:
        moment, name = datetime.now(), self.store.get("user_name")
        part = "morning" if moment.hour < 12 else "afternoon" if moment.hour < 17 else "evening"
        lines = [f"Good {part}{f', {name}' if name else ''}. It is {moment:%A}, {moment.day} {moment:%B}."]
        try:
            if report := web.weather(self.store.get("city") or "Hyderabad"):
                lines.append(f"It is {report['temperature']} degrees in {report['city']} with {report['sky']}.")
        except (web.httpx.HTTPError, LookupError, ValueError):
            pass
        tasks = self.store.rows("SELECT text FROM tasks WHERE done = 0 ORDER BY id")
        lines.append(f"You have {len(tasks)} task{'s' if len(tasks) != 1 else ''} to do{': ' + ', '.join(row['text'] for row in tasks[:3]) if tasks else ''}.")
        today = f"{moment:%Y-%m-%d}T23:59:59"
        for row in self.store.rows("SELECT text, due FROM reminders WHERE fired = 0 AND due <= ? ORDER BY due LIMIT 3", today):
            lines.append(f"At {datetime.fromisoformat(row['due']):%I:%M %p}: {row['text']}.".replace("At 0", "At "))
        try:
            if headlines := web.news(count=2):
                lines.append("In the news: " + ". ".join(item["title"].rstrip(".") for item in headlines) + ".")
        except (web.httpx.HTTPError, SyntaxError):
            pass
        return Reply(" ".join(lines), "\n\n".join(lines), "briefing")

    def laptop(self, match) -> Reply:
        free, total = files.disk()
        parts = [f"{free:.0f} of {total:.0f} gigabytes of storage are free"]
        if (used := windows.memory_used()) is not None:
            parts.insert(0, f"{used} percent of the memory is in use")
        if status := windows.battery():
            parts.insert(0, f"the battery is at {status[0]} percent")
        said = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
        return Reply(said[0].upper() + said[1:] + ".")

    def chance(self, match) -> Reply:
        text = digits(match[0].lower())
        if "coin" in text:
            return Reply(random.choice(["Heads.", "Tails."]))
        limits = sorted(int(number) for number in re.findall(r"\d+", text)[:2])
        low, high = (1, 6) if "dice" in text or "die" in text else (limits[0], limits[1]) if len(limits) == 2 else (1, limits[0] if limits else 100)
        return Reply(f"It is {random.randint(low, max(low, high))}.")

    def power(self, match) -> Reply:
        text = match[0].lower()
        if re.search(r"\b(?:cancel|stop|don't)\b", text):
            done = windows.power("cancel")
            return Reply("Okay, the shutdown is cancelled." if done else "No shutdown was planned.", ok=done)
        action = "restart" if re.search("restart|reboot", text) else "shutdown"
        word = "restart" if action == "restart" else "shut down"

        def run() -> Reply:
            done = windows.power(action)
            return Reply(f"The computer will {word} in one minute. Say cancel shutdown to stop it." if done else GONE, ok=done)

        return self.ask_first(f"Shall I {word} the computer? Save your work first.", run)

    def weather(self, match) -> Reply | None:
        city = (match.groupdict().get("place") or self.store.get("city") or "Hyderabad").strip()
        city = re.sub(r"\s*\b(?:today|tomorrow|now|right now|this week)\b.*$", "", city, flags=re.I) or self.store.get("city")
        try:
            report = web.weather(city)
        except (web.httpx.HTTPError, LookupError, ValueError):
            return Reply("I could not reach the weather service. Please check the internet connection.", ok=False)
        if not report:
            return Reply(f"I could not find a place called {city}.", ok=False)
        first = report["days"][1 if "tomorrow" in match[0].lower() else 0]
        if "tomorrow" in match[0].lower():
            said = f"Tomorrow in {report['city']}: {first['sky']}, from {first['low']} to {first['high']} degrees."
        else:
            said = f"It is {report['temperature']} degrees in {report['city']} with {report['sky']}. Today goes up to {first['high']}."
        if first["rain"] >= 50:
            said += f" There is a {first['rain']} percent chance of rain, so take an umbrella."
        return Reply(said, kind="weather", data=report)

    # Questions

    def coding(self, match) -> Reply | None:
        found = knowledge.topic(match["what"])
        return Reply(found[0], found[1], "code") if found else None

    def _answer_with(self, question: str, extra: str, history: list[dict]) -> Reply:
        if not ai.ready(self.store):
            return Reply("Connect Gemini in Settings, and I can explain your own code. It is free.", kind="needs_ai", ok=False)
        try:
            return self._from_ai(ai.ask(self.store, f"{question}\n\n{extra}", history[-2:], can_command=False))
        except ai.AIProblem as problem:
            return Reply(str(problem), kind="error", ok=False)

    @staticmethod
    def _from_ai(text: str) -> Reply:
        return Reply(plain(text) or "The answer is on the screen.", text, "ai")

    def _question(self, text: str, said: str, history: list[dict], from_ai: bool) -> Reply:
        if fact := knowledge.fact(text):
            return Reply(fact)
        problem = ""
        if ai.ready(self.store) and not from_ai:
            try:
                answer = ai.ask(self.store, said, history)
                if command := re.match(r"\s*COMMAND:\s*(.+)", answer):
                    return self._run(tidy(command[1].splitlines()[0], self.name), said, history, from_ai=True)
                return self._from_ai(answer)
            except ai.AIProblem as error:
                problem = str(error)
        asks = re.match(
            r"(?:who|what|which|where|when|why|how|is|are|was|were|do|does|did|can|define|explain|describe|meaning of|definition of|tell me (?:about|more about|something about)|information (?:about|on))\b",
            text, re.I,
        )  # fmt: skip
        words = len(text.split())
        if asks or 1 <= words <= 4 and not re.match(VERBS + r"\b", text, re.I):
            topic = re.sub(r"^(?:(?:who|what) (?:is|are|was|were)|what's|who's|define|explain|describe|meaning of|definition of|tell me (?:more |something )?about|information (?:about|on))\s+(?:the |a |an )?", "", text, flags=re.I)
            try:
                if article := web.look_up(topic):
                    show = f"**{article['title']}**\n\n{article['text']}"
                    return Reply(plain(article["text"], 320), show, "article", article)
            except ConnectionError:
                problem = problem or "I could not reach the internet to look that up."
            return Reply(
                problem or "I don't have a good answer to that. Shall I search Google? Say: search it.",
                kind="unknown", ok=False, data={"search": text, "ai_ready": ai.ready(self.store)},
            )  # fmt: skip
        return Reply(
            problem or "I did not understand that. Say it another way, or say help to see what I can do.",
            kind="unknown", ok=False, data={"search": text, "ai_ready": ai.ready(self.store)},
        )  # fmt: skip

    def search_last(self, match) -> Reply:
        asked = [row["text"] for row in self.store.recent(6) if row["role"] == "user"]
        if not asked:
            return Reply("What shall I search for?")
        query = strip_wake(asked[-1], self.name)[1]
        web.open_url(web.search_url("google", query))
        return Reply(f"Searching Google for {query}.", kind="open")


SITE_WORD = r"(?:youtube|you tube|google|wikipedia|amazon prime|amazon|flipkart|github|netflix|prime video|prime|jio ?hotstar|hotstar|spotify|imdb|justwatch|reddit|linkedin|google maps|maps|stack ?overflow|geeks ?for ?geeks|gfg|google scholar|bing|udemy|coursera|mdn|npm|pypi|google news|youtube music|gmail|google drive|drive|myntra)"
FOLDER_WORD = r"(?:downloads?|documents?|desktop|pictures?|photos?|videos?|music)"
RULES = [
    # Talking
    (r"(?:hello|hi|hey|namaste|good (?:morning|afternoon|evening|night))(?: there| everyone)?", "hello"),
    (r"(?:hello |hi |hey )?(?:my name is|call me|i am called) (?P<name>.+)", "set_name"),
    (r"(?:what(?:'s| is) my name|who am i|do you (?:know|remember) my name)", "tell_name"),
    (r"(?:what(?:'s| is) your name|who are you|introduce yourself|are you (?:real|a robot|human)|who (?:made|created|built) you)", "about"),
    (r"(?:hello |hi )?how are you(?: doing)?(?: today)?|thank you(?: so much| very much)?|thanks(?: a lot)?|i(?: a|')m (?:bored|sorry|fine|good|okay)|sorry|i love you|okay|ok|fine|good|great|nice|alright|nice to meet you", "small_talk"),
    (r"(?:tell me |say )?(?:a |another |one more )?joke|make me laugh", "joke"),
    (r"(?:give me )?(?:a )?(?:study tips?|tips? (?:for|to) stud(?:y|ying))|how (?:can|do|should) i study(?: better| well)?", "study_tip"),
    (r"(?:help|help me|what can you do|what can i (?:say|ask)|show (?:me )?(?:the )?commands)", "help"),
    (r"(?:repeat|repeat that|say (?:that|it) again|what did you say)", "repeat"),
    (r"(?:stop|be quiet|quiet|shut up|stop talking|stop speaking|silence|enough)", "be_quiet"),
    (r"(?:exit|quit|goodbye|good bye|bye|bye bye|(?:close|exit|quit|stop) (?:the )?(?:assistant|nova|yourself)(?: app| application| completely)?)", "leave"),
    (r"(?:minimi[sz]e yourself|go (?:to )?(?:the )?(?:top|mini mode|small mode)|mini mode|close (?:your|this assistant) (?:page|tab|window)|hide)", "to_bar"),
    # Time
    (r"(?:what(?:'s| is) the time|what time is it|time|tell me the time|current time|the time)(?: now| right now| please)?(?: (?:in|at) (?P<place>.+))?", "time"),
    (r"(?:what(?:'s| is) )?(?:the )?(?:current )?time (?:now )?in (?P<place>.+?)(?: now| right now)?", "time"),
    (r"(?:what(?:'s| is) )?(?:the |today's )?(?:date|day)(?: is it)?(?: today)?|what day is (?:it|today)(?: today)?|which day is (?:it|today)|(?:what(?:'s| is) )?(?:the date|the day|date|day) (?P<day>tomorrow|yesterday)", "date"),
    (r"(?:what|which) (?:day|date) is (?P<what>.+)|how many days (?:are )?(?:left )?(?:until|till|to|for) (?P<what2>.+)", "day_count"),
    (r"(?:set|start|put)(?: me)?(?: an?| the)?(?: [\w. -]+?)? timer(?: for| of)?(?: .+)?|timer (?:for )?.+", "timer"),
    (r"(?:start|begin)(?: an?| my| the)?(?: [\w. -]+?)? ?(?:study|focus|pomodoro)(?: session| timer| mode)?(?: (?:for|of) .+)?", "study_session"),
    (r"(?:remind me|set (?:an? |the )?(?:reminder|alarm)|wake me up|wake me)(?P<what>\b.*)", "reminder"),
    (r"(?:show|list|what are|read|tell me)(?: me)?(?: all)?(?: my| the)? (?:reminders|alarms|timers)", "list_reminders"),
    (r"(?:cancel|stop|delete|clear|remove|turn off)(?: all)?(?: my| the)? (?P<what>reminders?|alarms?|timers?)", "cancel_reminders"),
    # Tasks and notes
    (r"(?:add|put) (?P<what>.+?) (?:to|in|on) (?:my |the )?(?:to-?\s?do(?: list)?|tasks?(?: list)?|list)", "add_task"),
    (r"(?:add|create|new)(?: an?| the)? (?:new )?task(?: to| called| named|:)? (?P<what>.+)", "add_task"),
    (r"(?:show|list|what are|read|tell me|open|what's on|what is on)(?: me)?(?: all)?(?: my| the)? (?:tasks?|to-?\s?dos?)(?: list)?|what (?:do i|should i) (?:have to )?do today", "list_tasks"),
    (r"(?:mark|tick|check)(?: off)?(?: the)?(?: task)? (?P<what>.+?) (?:as )?(?:done|finished|complete|completed)|(?:complete|finish)(?: the)? task (?P<what2>.+)|i (?:have )?(?:finished|completed|done) (?P<what3>.+)", "finish_task"),
    (r"(?:take|make|write|add|save)(?: an?| the)? (?:quick )?note(?: that| to| saying|:)? (?P<what>.+)|note(?: that| down|:) (?P<what2>.+)|remember that (?P<what3>.+)", "add_note"),
    (r"(?:show|list|read|what are|open)(?: me)?(?: all)?(?: my| the)? notes", "list_notes"),
    # Working in the window in front
    (r"type (?:out |this )?(?P<what>.+)|write (?:down )?(?!(?:an?|the|me|some|code|program|down)\b)(?P<what2>.+)", "type_text"),
    (r"(?:scroll|page|go|press|hit|open|new|next|previous|switch|reopen|refresh|reload|copy|paste|cut|select|save|zoom|full|make|exit|leave)\b.*", "shortcut"),
    (r"(?:maximi[sz]e|minimi[sz]e)(?: (?:this|the|it))?(?: (?:window|app|page))?", "resize"),
    (r"(?:switch(?: over)?|go back|change) to (?P<what>.+)", "switch"),
    (r"read (?:out )?(?:this|it|that|(?:the |this )?(?:selected |highlighted )?(?:text|paragraph|selection))(?: aloud| out| out loud| to me| for me)*", "read_selection"),
    # Messages
    (r"(?:send|write|type|open)(?: an?| the)? (?:whats ?app(?: message| text)?|message on whats ?app)(?: to [\w ]+?)?(?:,? (?:saying|that says|that)|:) (?P<what>.+)", "whatsapp"),
    (r"(?:send|write|compose|draft)(?: an?| the)? (?:e-?mail|mail|gmail)(?: to (?P<to>.+?))?(?: (?:about|regarding|for|on|with (?:the )?subject) (?P<subject>.+?))?(?:,? (?:saying|that says) (?P<body>.+))?", "email"),
    (r"(?:translate|how (?:do|can) (?:you|i|we) say|what is) (?P<what>.+?) (?:in ?to|to|in) (?P<language>telugu|hindi|english|tamil|kannada|malayalam|marathi|bengali|gujarati|urdu|punjabi|french|german|spanish|japanese|korean|chinese|arabic|sanskrit)", "translate"),
    # News, the day and small things
    (r"(?:tell me |show me |read(?: me)? |give me |what(?:'s| is|s) |what are )?(?:the |today's )?(?:latest |top |breaking )?(?:news|headlines)(?: today| now)?(?: (?:about|on|in|of|for) (?P<what>.+))?|(?:tell me |show me |give me |what(?:'s| is) )?(?:the )?(?:latest )?(?!(?:open|close|go|visit|search|find|play|google|start)\b)(?P<what2>\w+(?: \w+)?) news", "news"),
    (r"brief me|(?:give me |tell me |read )?(?:my |the |a )?(?:daily |morning |today's )?(?:briefing|day plan)|start my day|(?:what(?:'s| is)|how(?:'s| is)) my day(?: look(?:ing)? like| today)?|what do i have today", "briefing"),
    (r"(?:how(?:'s| is)|check|status of)(?: the| my)? (?:laptop|computer|system|pc)(?: doing| status)?|(?:laptop|computer|system) (?:status|health|report)|(?:what(?:'s| is) )?(?:the |my )?(?:ram|memory) usage", "laptop"),
    (r"(?:flip|toss)(?: an?| the)? coin|(?:roll|throw)(?: an?| the)? (?:dice|die)|(?:pick|give me|choose|tell me)?(?: ?an?)? ?(?:random )number(?: (?:between|from) .+)?", "chance"),
    # Sound, screen, power
    (r"(?:un)?mute(?: the)?(?: volume| sound| laptop| computer)?|(?:turn |put )?(?:the )?(?:volume|sound) (?:up|down)(?: by .+)?|(?:turn|increase|decrease|reduce|raise|lower|set)(?: up| down)?(?: the)? (?:volume|sound)(?: (?:by|to) .+)?|(?:make it )?(?:louder|quieter|softer)|volume (?:to )?\d+.*", "volume"),
    (r"(?:pause|resume|continue)(?: the)?(?: song| music| video| movie| it)?|play (?:it )?again|(?:play )?(?:the )?(?:next|previous)(?: song| video| track| one)|skip(?: this)?(?: song| video)?|stop (?:the )?(?:song|music|video|movie)", "media"),
    (r"(?:turn |set |increase|decrease|reduce|raise|lower|make)?(?: ?(?:up|down))?(?: ?the)? ?(?:screen )?brightness.*", "brightness"),
    (r"(?:what(?:'s| is)|how much|check|show)?(?: ?(?:is )?(?:the|my))? ?battery.*", "battery"),
    (r"(?:take|capture|get)?(?: ?an?| ?the)? ?screen ?shots?", "screenshot"),
    (r"(?:show|go to)(?: me)?(?: the| my)? desktop|minimi[sz]e (?:all|everything|all windows)", "show_desktop"),
    (r"lock (?:the |my |this )?(?:computer|laptop|pc|screen|system)", "lock"),
    (r"(?:cancel|stop|don't)(?: the)? (?:shut ?down|restart)|(?:shut ?down|restart|reboot|turn off|switch off)(?: the| my| this)? ?(?:computer|laptop|pc|system)?", "power"),
    (r"(?:what(?:'s| is) |how(?:'s| is) )?(?:the )?(?:weather|temperature|climate|forecast)(?: today| tomorrow| now| like| outside)*(?: (?:in|at|for|of) (?P<place>.+?))?(?: today| tomorrow| now)?|will it rain(?: today| tomorrow)?(?: in (?P<place2>.+))?", "weather"),
    # Folders
    (r"(?:arrange|organi[sz]e|sort|clean up|tidy(?: up)?|clean)(?: up)? (?P<what>.+)", "arrange"),
    (r"undo(?: that| it| the arrange(?:ment)?| the last (?:one|change|move))?|put (?:them|it|the files|everything) back", "undo"),
    (rf"(?:create|make|add)(?: an?| the)?(?: new)? folder(?: called| named| with (?:the )?name)? (?P<what>.+?)(?: (?:in|on|inside)(?: the| my)? (?P<place>{FOLDER_WORD}|.+? folder))?", "create_folder"),
    (rf"(?:create|make|add)(?: an?| the)?(?: new)? folder(?: in| on| inside)(?: the| my)? (?P<place>{FOLDER_WORD})(?: called| named) (?P<what>.+)", "create_folder"),
    (rf"(?:what(?:'s| is| are)(?: the files)? (?:in|on|inside)|list|show(?: me)?(?: the)? files (?:in|on))(?: the| my)? (?P<what>{FOLDER_WORD})(?: folder)?", "list_folder"),
    (r"(?:delete|remove|erase) (?P<what>.+)", "no_delete"),
    (r"(?:how much )?(?:free )?(?:storage|disk space|space|memory)(?: is| do i have)?(?: left| free| available)?(?: .*)?", "storage"),
    (r"(?:find|locate|where is|search for)(?: the| my)? (?:file|folder|document)(?: called| named)? (?P<what>.+)", "find_file"),
    (r"(?:open|show)(?: the| my)? (?:file|document|pdf|photo|picture)(?: called| named)? (?P<what>.+)|open (?P<what2>.+\.(?:pdf|docx?|pptx?|xlsx?|txt|jpe?g|png|csv|mp3|mp4|mkv))", "open_file"),
    # Films
    (r"(?:tell me (?:more )?about|who is in|what is)(?: the)? (?:movie|film)(?: called| named)? (?P<what>.+?)(?: about)?|(?:tell me (?:more )?about)(?: the)? (?P<what2>.+) (?:movie|film)", "about_movie"),
    (r"(?:suggest|recommend|show|tell|give)(?: me)?(?: an?| some| any)?(?: good| nice| best)?(?: [\w-]+){0,3} (?:movies?|films?).*|(?:what|which) (?:movie|film) (?:should|can|shall) (?:i|we) watch.*|(?:good|best) (?:[\w-]+ )?(?:movies|films)", "suggest_movie"),
    (r"(?:show|list|what are|what)(?: me)?(?: the| my)? (?:movies|films|videos) (?:do i have|on my (?:computer|laptop)|i have)|(?:show|list) my (?:movies|films|videos)", "my_movies"),
    (r"(?:play|show|watch|open)(?: me)?(?: the)? trailer (?:of|for) (?P<what>.+)|(?:play|show|watch)(?: me)?(?: the)? (?P<what2>.+?)(?: movie| film)? trailer", "trailer"),
    (r"(?P<what>(?:play|watch|search for|search|find)(?: an?| some)? (?:movies?|films?))", "suggest_movie"),
    (rf"(?:play|watch|open|search|find|search for|i want to watch)(?: an?| the)? (?:movies?|films?|cinema)(?: called| named| for)? (?P<what>.+?)(?: on (?P<site>{SITE_WORD}))?", "play_movie"),
    (rf"(?:play|watch|find|search for|search|i want to watch)(?: the)? (?P<what>.+?) (?:movies?|films?|cinema)(?: on (?P<site>{SITE_WORD}))?", "play_movie"),
    (r"watch (?P<what>.+?) on (?P<site>netflix|prime video|amazon prime|prime|jio ?hotstar|hotstar)", "play_movie"),
    # Closing
    (rf"close {FRONT} (?P<what>tab|page|website|site|window|app|application|one)", "close_front"),
    (r"(?:close|shut)(?: down)?(?: all| every)?(?: of)?(?: the| my| these)? ?(?:websites?|sites|web ?pages|tabs|browsers?|online(?: .*)?|internet|everything online|chrome tabs)", "close_web"),
    (r"(?:close|exit|quit|shut|stop) (?P<what>.+)", "close"),
    # Searching and playing
    (r"(?:search|google|search for|google for) (?:it|that|this)(?: on google| in google)?|yes search(?: it)?", "search_last"),
    (r"(?:show(?: me)?|find|search(?: for)?|open)(?: some| the)? (?:images?|pictures?|photos?|pics) (?:of|for) (?P<what>.+)", "pictures"),
    (r"(?:navigate to|directions? to|show me the way to|take me to|route to|drive to|how (?:do|can) i (?:go|get) to) (?P<what>.+)", "directions"),
    (r"(?:where is|show(?: me)?|find|locate) (?P<what>.+?) (?:on|in)(?: the| google)? maps?", "map"),
    (rf"(?:search|look up|find|check)(?: in| on)? (?P<site>{SITE_WORD}) (?:for )?(?P<what>.+)", "search_on"),
    (rf"(?:search|look up|find|check|show me)(?: for)? (?P<what>.+?) (?:on|in|from) (?P<site>{SITE_WORD})", "search_on"),
    (r"(?:play|watch|listen to|put on|start playing) (?P<what>.+?)(?: on (?P<site>youtube|you tube|spotify|jiosaavn|youtube music))?", "play"),
    (r"(?:search(?: the (?:web|internet))?(?: for)?|google(?: search)?(?: for)?|look up|browse(?: for)?) (?P<what>.+)", "search"),
    # Opening
    (r"(?:open|launch|start|run|visit|go to|show me|bring up|take me to)(?: up)?(?: the| my)? (?P<what>.+)", "open"),
    # Coding topics
    (r"(?:what(?:'s| is| are| does)|explain|define|tell me about|describe|meaning of|how (?:does|do|to use))(?: the)? (?P<what>.+?)(?: work| mean| works)?(?: with (?:an )?example| to me| in simple words)?", "coding"),
]  # fmt: skip


class _Match:
    """Lets a rule use what, what2 and what3 for the same thing, because a name may appear only once."""

    def __init__(self, match: re.Match):
        self._match = match

    def groupdict(self) -> dict:
        found = self._match.groupdict()
        return {re.sub(r"\d$", "", key): None for key in found} | {re.sub(r"\d$", "", k): v for k, v in found.items() if v is not None}

    def __getitem__(self, key):
        return self._match[0] if key == 0 else self.groupdict()[key]
