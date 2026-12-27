"""Commands that belong to the window in front: a chat in WhatsApp, a file in the open folder, a link on the page.

"Open Shiva Kumar" means a person while WhatsApp is open, and a file while a folder is open. When that window is
minimised or closed, the next window counts.
"""

import re
import time
from pathlib import Path

from . import chats, files, names, screen, web, windows
from .text import Reply

NUMBERS = {"first": 0, "1st": 0, "one": 0, "1": 0, "second": 1, "2nd": 1, "two": 1, "2": 1, "third": 2, "3rd": 2, "three": 2, "3": 2, "fourth": 3, "4th": 3, "four": 3, "4": 3}
HIM = r"(?:him|her|them|this (?:person|chat|contact|number|group)|that person|the same person)"
MESSAGE = r"(?:send|reply|write|type)(?: (?:him|her|them))?(?: an?| the| this)? (?:message|msg|reply)\b"  # clear enough to be about the open chat, whatever is in front
ME = r"(?:me|my ?self|yourself)"
# These commands say nothing about where to look, so the window in front decides.
GENERAL = {"nth", "people", "read_results", "find_for_cart", "my_repository", "find_here", "open", "search", "open_file", "find_file", "type_text", "whatsapp"}
ONLY_IN_CHAT = {"message_in_chat", "message_here", "send_it"}
# Pressing one of these can spend money, send something or lose something.
RISKY = (
    r"\b(?:send|pay|buy|order|delete|remove|post|publish|submit|transfer|confirm|purchase|check ?out|place|call|block|report|leave|log ?out|sign ?out|"
    r"uninstall|install|format|unfriend|unfollow|follow|clear|share|donate|subscribe|accept|agree|allow|apply|invite|reset|sell|withdraw|recharge|book)\b"
)
# These are never pressed. Only the student pays.
PAYS = r"\b(?:pay|payment|buy now|buy|purchase|place (?:your |the )?order|order now|check ?out|proceed to (?:buy|pay|check ?out)|donate|recharge|transfer|withdraw|subscribe now)\b"
EDITORS = ("notepad.exe", "code.exe", "winword.exe", "excel.exe", "powerpnt.exe", "windowsterminal.exe", "cmd.exe", "powershell.exe", "wordpad.exe", "onenote.exe")
PLACES = {
    "gallery": "shell:::{e88865ea-0e1c-4e20-9aa6-edc0212c87c8}", "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder", "home": "shell:::{f874310e-b6b7-47dc-bc84-b9e6b38f5903}",
}  # fmt: skip
PLACE = r"(?:desktop|documents?|downloads?|pictures?|videos?|music|gallery|home|this pc|my computer)"
SEARCHES = r"(?:search(?: for)?|find(?: me)?|look for)"


class Inside:
    """The part of the assistant that works in the window in front."""

    def _front(self) -> tuple[str, dict | None]:
        """What kind of window is in front: 'whatsapp', 'folder', 'page' or 'app'."""
        window = windows.front_window()
        if self._on_its_way(window):
            return ("whatsapp", {}) if "whatsapp" in self._opened[1].lower() else ("", None)
        if window:
            self._was = (time.monotonic(), window)
        elif self._was and time.monotonic() - self._was[0] < 600:  # our own page is in front, so the last window counts
            window = next((one for one in windows.windows() if one["handle"] == self._was[1]["handle"] and not windows.minimised(one["handle"])), None)
        if not window:
            return "", None
        if chats.is_whatsapp(window):
            return "whatsapp", window
        if window["class"] == "CabinetWClass":
            return "folder", window
        return ("page" if window["program"] in windows.BROWSERS else "app"), window

    def _on_its_way(self, window: dict | None) -> bool:
        """Whether something that was just opened is not in front yet, so that the window in front says nothing."""
        when, name, before = self._opened
        since = time.monotonic() - when
        if not name or since > 5 or window and window["handle"] not in before:
            return False
        if window and window["program"] not in windows.BROWSERS and names.score(name, window["title"]) >= 0.95:
            return False  # it was open already
        # A website opens as a tab in a window that was there before.
        return not (window and window["program"] in windows.BROWSERS and since > 2.5)

    def _arrive(self) -> None:
        """'Open Settings and search Bluetooth': wait for Settings before searching in it."""
        while "whatsapp" not in self._opened[1].lower() and self._on_its_way(windows.front_window()):
            time.sleep(0.2)

    def _chatting(self) -> bool:
        return self._front()[0] == "whatsapp"

    def _known(self, name: str) -> bool:
        """Whether this is the name of a website, an app or a standard folder."""
        if web.site_name(name) or web.address(name) or files.known(name):
            return True
        app = windows.find_app(name)
        return bool(app) and names.score(name, app[0]) >= 0.97

    def _general(self, text: str) -> bool:
        """Whether no other rule has something special for this command, such as 'open my tasks'."""
        mine = {name for _, name in RULES}
        for pattern, action in self._rules:
            if action.__name__ in mine:
                continue
            if action.__name__ == "shortcut":
                if self.is_shortcut(text):
                    return False
            elif pattern.fullmatch(text):
                return action.__name__ in GENERAL
        return True

    # Choosing between several

    def _choose(self, question: str, labels: list[str], then, private: bool = False) -> Reply:
        self._options = (time.monotonic() + 90, labels, then)
        rows = "\n".join(f"{number}. {label}" for number, label in enumerate(labels, 1))
        spoken = ". ".join(f"{word}, {_spoken(label)}" for word, label in zip(("First", "Second", "Third", "Fourth"), labels, strict=False))
        return Reply(f"{question} {spoken}. Which one?", f"{question}\n\n{rows}\n\nSay **first**, **second**, or the name.", "choose", {"private": private})

    def picks(self, text: str) -> int | None:
        """Which of the offered names was said. Carries nothing out."""
        if not self._options or time.monotonic() > self._options[0]:
            return None
        labels = self._options[1]
        said = re.sub(r"^(?:open|select|choose|play|send (?:it )?to|i mean|it is|it's)\s+|^(?:the|number|option)\s+|\s+(?:one|option|person|contact)$", "", text.lower().strip())
        said = re.sub(r"^(?:the|number|option)\s+", "", said)
        number = len(labels) - 1 if said == "last" else NUMBERS.get(said)
        if number is not None:
            return number if number < len(labels) else None
        ranked, clear = names.best(said, labels, least=0.85)
        exact = [label for label in labels if names.simple(label) == names.simple(said)]
        return labels.index(exact[0]) if len(exact) == 1 else labels.index(ranked[0]) if clear else None

    def picked(self, text: str) -> Reply | None:
        number = self.picks(text)
        options, self._options = self._options, None
        return options[2](options[1][number]) if number is not None else None

    # WhatsApp

    def _whatsapp(self) -> bool:
        """Have WhatsApp open and ready."""
        if not chats.windows_of():
            app = windows.find_app("whatsapp")
            if not (windows.open_app(app[1]) if app else web.open_url(web.SITES["whatsapp"])):
                return False
        self._last = (time.monotonic(), "whatsapp")
        return chats.ready(20)

    def _person(self, said: str, then) -> Reply:
        """Find somebody in WhatsApp and go on with that chat, after a question when several names fit."""
        said = re.sub(r"(?:'s)?(?:\s+(?:contact|chat|profile|conversation|messages?|number|name|dp))+$|^(?:the |my )?(?:chat|contact|profile|conversation) (?:of|with|for) |^my (?=\w)", "", said.strip(), flags=re.I)
        if not self._whatsapp():
            return Reply("WhatsApp is not ready. Open it, wait until you see your chats, and tell me again.", ok=False)
        said = _myself(said)
        if re.fullmatch(HIM, said, re.I):
            name = chats.current()
            return then(name) if name else Reply("Open the person's chat first. Say: open, and then the name.", ok=False)
        if name := self._people.get(names.simple(said)):
            return then(name)  # it was asked before, so there is no need to look again
        return self._which(said, chats.look(said), then)

    def _which(self, said: str, found: list, after) -> Reply:
        def then(name: str) -> Reply:
            self._people[names.simple(said)] = name
            return after(name)

        ranked, clear = names.best(said, found, lambda chat: chat.name)
        if not ranked:
            near, _ = names.best(said, found, lambda chat: chat.name, least=0.6)
            if near:
                return self._choose(f"I did not find {said} in WhatsApp. These are close.", [chat.name for chat in near[:3]], then, private=True)
            return Reply(f"I could not find {said} in WhatsApp. Say the name as it is saved there. For the internet, say: search Google for {said}.", kind="unknown", ok=False)
        if clear:
            return then(ranked[0].name)
        return self._choose("Several names fit.", [chat.name for chat in ranked[:4]], then, private=True)

    def _open_person(self, name: str) -> Reply:
        if not chats.open_chat(name):
            return Reply(f"I could not open the chat with {_spoken(name)}.", ok=False)
        self._chat = (time.monotonic(), name)
        return Reply(f"Here is {_spoken(name)}. Tell me the message, such as: send message, hello.", f"Here is **{name}**. Say **send message** and then the words.", "open", {"private": True})

    def _write_to(self, name: str, text: str) -> Reply:
        """Write a message to somebody and send it after a yes, because a sent message cannot be taken back."""
        if not chats.same(chats.current(), name) and not chats.open_chat(name):
            return Reply(f"I could not open the chat with {_spoken(name)}.", ok=False)
        self._chat = (time.monotonic(), name)
        if not text:
            self._message_to = (time.monotonic() + 40, name)
            return Reply(f"What shall I write to {_spoken(name)}?", kind="ask", data={"private": True})
        self._message_to = None
        for spoken, mark in self.marks:
            text = re.sub(spoken, lambda found, mark=mark: mark, text, flags=re.I)
        text = (text[:1].upper() + text[1:]).strip()
        if not chats.write(name, text):
            return Reply("I could not write in the message box. Click the box once, and tell me again.", ok=False)

        def send() -> Reply:
            if chats.send(name, text):
                return Reply(f"Sent to {_spoken(name)}.", kind="sent", data={"private": True})
            return Reply("I could not send it. The message is still in the box, so you can press send.", ok=False)

        reply = self.ask_first(f"To {_spoken(name)}: {text.rstrip('.')}{'' if text[-1:] in '?!' else '.'} Shall I send it?", send, f"To **{name}**:\n\n> {text}\n\nShall I send it?", private=True)
        return reply

    def message(self, match) -> Reply | None:
        """'Send a message to Shiva Kumar hello how are you': the name ends where the contacts say it ends."""
        said = match if isinstance(match, dict) else match.groupdict()
        if said.get("who"):
            return self._person(said["who"], lambda name: self._write_to(name, said.get("what") or ""))
        rest = (said.get("rest") or "").strip()
        if him := re.match(rf"{HIM}\b[ ,:]*(?:that |saying )?", rest, re.I):
            return self._person("him", lambda name: self._write_to(name, rest[him.end() :]))
        if not self._whatsapp():
            return Reply("WhatsApp is not ready. Open it, wait until you see your chats, and tell me again.", ok=False)
        rest = re.sub(rf"^{ME}\b", "you", rest, flags=re.I)
        words = rest.split()
        for count in range(min(len(words), 5), 0, -1):
            if name := self._people.get(names.simple(" ".join(words[:count]))):
                return self._write_to(name, re.sub(r"^(?:that|saying|says)\s+", "", " ".join(words[count:]), flags=re.I))
        found = chats.look(rest)
        fits = []
        for count in range(1, min(len(words), 5) + 1):
            ranked, _ = names.best(" ".join(words[:count]), found, lambda chat: chat.name, least=0.85)
            if ranked:
                fits.append((names.score(" ".join(words[:count]), ranked[0].name) + count * 0.03, count))
        count = max(fits)[1] if fits else min(len(words), 2)
        text = re.sub(r"^(?:that|saying|says)\s+", "", " ".join(words[count:]), flags=re.I)
        return self._which(" ".join(words[:count]), found, lambda name: self._write_to(name, text))

    def message_in_chat(self, match) -> Reply | None:
        """'Tell Siva I am coming' is a message while WhatsApp is open. Anywhere else it is a question."""
        return self.message({"rest": match["rest"]}) if self._chatting() else None

    def message_words_first(self, match) -> Reply | None:
        """'Send hi to Siva'. Without such a person, 'send I will come to college' is a message for the open chat."""
        if re.search(r"\b(?:e-?mail|mail|gmail|file|photo|picture|document|location|video)\b", match["what"], re.I):
            return None
        here = self._chatting()
        if not here and not re.search(r"whats ?app|\b(?:message|text)\b", match[0], re.I) and len(match["what"].split()) > 6:
            return None
        if not self._whatsapp():
            return Reply("WhatsApp is not ready. Open it, wait until you see your chats, and tell me again.", ok=False)
        if re.fullmatch(HIM, match["who"], re.I):
            return self._person("him", lambda name: self._write_to(name, match["what"]))
        who = _myself(match["who"])
        found = chats.look(who)
        name = chats.current() if here else None
        if name and not names.best(who, found, lambda chat: chat.name, least=0.88)[0]:
            return self._write_to(name, re.sub(r"^send (?:an? |the )?(?:message |msg |text )?", "", match[0], flags=re.I))
        return self._which(who, found, lambda name: self._write_to(name, match["what"]))

    def message_here(self, match) -> Reply | None:
        """'Send message hello' and 'type hello' in the chat that is open."""
        clear = bool(re.match(MESSAGE, match[0], re.I))
        if not self._general(match[0]) or not clear and not self._chatting():
            return None
        what = (match["what"] or "").strip()
        name = chats.current()
        if not name:
            return Reply("Whose chat? Say: send message to, then the name, and then the words.", ok=False) if clear or re.match(r"send|reply", match[0], re.I) else None
        return self._write_to(name, what)

    def send_it(self, match) -> Reply | None:
        """'Send it' sends what is in the box of the open chat."""
        if not self._chatting():
            return None
        name = chats.current()
        text = chats.waiting(name) if name else None
        if not text:
            return Reply("There is no message in the box yet. Say: send message, and then the words.", ok=False)
        if not self._chat or not chats.same(self._chat[1], name):
            return self.ask_first(f"Send what is in the box to {_spoken(name)}?", lambda: self._sent(name, text), private=True)
        return self._sent(name, text)

    def _sent(self, name: str, text: str) -> Reply:
        return Reply(f"Sent to {_spoken(name)}.", kind="sent", data={"private": True}) if chats.send(name, text) else Reply("I could not send it. Press send yourself.", ok=False)

    # Files and folders

    def go_place(self, match) -> Reply | None:
        """'Open the documents section', in the window of File Explorer that is open."""
        name = (match["what"] or "").lower()
        if name == "desktop" and re.fullmatch(r"(?:show|go to)(?: me)?(?: the| my)* desktop", match[0], re.I):
            return None  # that puts all windows away
        if not name:
            return self._open_one("file explorer")
        if name in PLACES:
            done = windows.explorer_go(PLACES[name]) or windows.open_place(PLACES[name])
            return Reply(f"Opening {name.title()}." if done else "I could not open that.", kind="open", ok=done)
        folder = files.known(name)
        if not folder:
            return None
        self._go_folder(folder)
        return Reply(f"Opening your {folder.name} folder.", kind="open")

    def _go_folder(self, folder: Path) -> None:
        self._folder = (time.monotonic(), folder)
        if self._front()[0] == "folder" and windows.explorer_go(str(folder)):
            self._last = (time.monotonic(), folder.name)
        else:
            self._show_folder(folder)

    def find_about(self, match) -> Reply | None:
        """'Search the folder of my passport details' looks on this computer, not on the internet."""
        what = _topic(match["what"])
        return self._on_computer(what) if what else None

    def _show_path(self, path: Path) -> Reply:
        if path.is_dir():
            self._go_folder(path)
            return Reply(f"Opening the folder {path.name}.", kind="open")
        files.show(path, on_screen=True)
        return Reply(f"Opening {path.name}.", kind="open")

    def _on_computer(self, what: str, asked: str = "", found: list | None = None) -> Reply:
        """Look in the open folder first, and then in all folders of the student."""
        if found is None:
            opened = windows.explorer_folder()
            found = files.inside(Path(opened), what) if opened and Path(opened).is_dir() else []
        found = found or files.anywhere(what)
        if not found:
            return Reply(f"I could not find {asked or what} in your folders. To look on the internet, say: search Google for {asked or what}.", kind="unknown", ok=False)
        top = [path for score, path in found if found[0][0] - score < 0.04]
        if len(top) == 1 or found[0][0] == 1 > found[1][0]:
            return self._show_path(found[0][1])
        labels = {}
        for path in top[:4]:
            labels.setdefault(path.name if path.name not in labels else f"{path.name} in {path.parent.name}", path)
        return self._choose(f"I found {len(top)} that fit." if len(top) <= 4 else "These fit best.", list(labels), lambda label: self._show_path(labels[label]))

    def gather(self, match) -> Reply | None:
        """'Put all files related to deepfake detection in one folder.'"""
        topic = _topic(match["what"])
        if not topic:
            return None
        opened, (when, last) = windows.explorer_folder(), self._folder
        folder = Path(opened) if opened and Path(opened).is_dir() else last if last and time.monotonic() - when < 600 else files.known("downloads")
        planned = files.plan_topic(folder, topic, match["name"] or "")
        total, target = len(planned["moves"]), next(iter(planned["groups"]), "")
        if not total:
            return Reply(f"I found no loose files about {topic} in {folder.name}. Open the folder that has them, and tell me again.", ok=False)
        rows = "\n".join(f"- {move['name']}" for move in planned["moves"][:30])
        return self.ask_first(
            f"I would move {total} file{'s' if total > 1 else ''} about {topic} in {folder.name} into the folder {target}. Shall I?", lambda: self._arranged(planned),
            f"In **{folder.name}** I would move these into **{target}**. You can undo it.\n\n{rows}\n\nShall I do it?",
        )  # fmt: skip

    # Whatever is in front

    def here(self, match) -> Reply | None:
        """'Open' or 'search' and a name: the window in front decides where."""
        text, what = match[0], match["what"].strip()
        searching = bool(re.match(SEARCHES, text, re.I))
        if on := re.fullmatch(r"(.+?)(?:'s)? (?:(?:contact|chat|profile|number)(?: (?:in|on|from)(?: the)? whats ?app)?|(?:in|on|from)(?: the)? whats ?app(?: contacts?)?)", what, re.I):
            if windows.find_app("whatsapp") or self._chatting():
                return self._person(on[1], self._open_person)
        if not self._general(text) or searching and self._last_site():
            return None
        self._arrive()
        kind, window = self._front()
        if kind != "folder" and _topic(what) and not self._known(what) and not self._known(_topic(what)):
            # "Open the marks file" and "find my resume" are about this computer, wherever the student is.
            if re.search(r"\b(?:file|document|pdf)$", what, re.I):
                return self._on_computer(_topic(what), what)
            if re.match(r"\w+(?: \w+)? my ", text, re.I) and (reply := self._on_computer(_topic(what), what)).kind != "unknown":
                return reply
        if kind == "whatsapp":
            if self._known(what) or re.search(r"\b(?:website|site|folder|app|file|document|pdf)\b", what, re.I):
                return None
            reply = self._person(what, self._open_person)
            # "Search for jobs in Hyderabad" is no name of a person.
            return None if reply.kind == "unknown" and (len(what.split()) > 2 or re.search(r"\bmy\b", text, re.I)) else reply
        if kind == "folder":
            return self._in_folder(what, searching)
        if kind == "page":
            return self._in_page(window, what, searching)
        return self._in_app(window, what, searching) if kind == "app" else None

    def _in_folder(self, what: str, searching: bool) -> Reply | None:
        if files.known(what):
            return self.go_place({0: "", "what": re.sub(r"^(?:my|the) |\s+(?:folder|directory)$", "", what.lower())})
        name = _topic(what) or what
        opened = windows.explorer_folder()
        found = files.inside(Path(opened), name) if opened and Path(opened).is_dir() else []
        if not searching and self._known(what) and not (found and found[0][0] >= 0.97):
            return None
        if found or searching or not (windows.find_app(what) or web.site_name(what) or re.search(r"\b(?:website|site|app)$", what, re.I)):
            reply = self._on_computer(name, what, found)
            return None if reply.kind == "unknown" and len(what.split()) > 2 else reply
        return None

    def _in_page(self, window: dict, what: str, searching: bool) -> Reply | None:
        site = self._site_here()
        if searching:
            if site:
                return None  # the search rule knows how to search this website
            return self._search_box(window, what)
        if self._known(what) or re.search(r"\b(?:website|site|folder|app|file)$", what, re.I):
            return None
        if link := screen.named(window["handle"], what, screen.LINK, screen.BUTTON, screen.TAB, screen.ITEM):
            return self._press(window, link)
        if site and site not in ("google", "gmail", "google drive", "google news"):
            return self.search({"what": what, 0: f"search for {what}"})
        return None

    def _last_site(self) -> bool:
        """Right after 'open Amazon' the page is still loading, and its title says nothing yet."""
        when, name = self._last
        return time.monotonic() - when < 8 and web.site_name(name) in web.SEARCH

    def _in_app(self, window: dict, what: str, searching: bool) -> Reply | None:
        if window["program"] in EDITORS or not searching and self._known(what):
            return None
        if searching:
            return self._search_box(window, what)
        found = screen.named(window["handle"], what)
        return self._press(window, found) if found else None

    def _search_box(self, window: dict, what: str) -> Reply | None:
        """Use the search box that the app or page has."""
        fresh, boxes = time.monotonic() - self._opened[0] < 15, []
        for _ in range(10 if fresh else 1):  # an app that was just opened shows its search box a little later
            boxes = [box for box in screen.controls(window["handle"], screen.EDIT, screen.COMBO) if box.shown and re.search(r"search|find a setting|type here", f"{box.name} {box.id}", re.I)]
            boxes = [box for box in boxes if not re.search(r"address|omnibox|google or type", box.name, re.I)]
            if boxes or not windows.WINDOWS:
                break
            time.sleep(0.3)
        if not boxes or not screen.fill(boxes[0], what, window["handle"], enter=True):
            return None
        return Reply(f"Searching here for {what}.", kind="open")

    def _press(self, window: dict, found: screen.Control) -> Reply:
        label = found.name.split("\n")[0][:60]
        if window["program"] in windows.BROWSERS and found.kind in (screen.BUTTON, screen.LINK) and len(label) < 40 and re.search(PAYS, label, re.I):
            return Reply(f"I never pay or place an order. Press {label} yourself if you want it.", ok=False)

        def press() -> Reply:
            windows.bring_forward(window["handle"])
            done = found.press()
            return Reply(f"Opening {label}." if done else f"I could not press {label}.", kind="open", ok=done)

        if re.search(RISKY, found.name[:60], re.I):
            return self.ask_first(f"Shall I press {label}?", press)
        return press()

    def click(self, match) -> Reply | None:
        """'Click on Settings' presses what has that name, in any program."""
        text, what = match[0], match["what"].strip()
        if not self._general(text):
            return None
        self._arrive()
        _, window = self._front()
        if not window:
            return None
        found = screen.named(window["handle"], what, least=0.85)
        if not found:
            return Reply(f"I do not see {what} in this window.", ok=False)
        return self._press(window, found)


def _myself(said: str) -> str:
    """WhatsApp calls the student's own chat "Name (You)"."""
    return "you" if re.fullmatch(rf"{ME}|you|own|my own|my number|my own number", said.strip(), re.I) else said


def _spoken(name: str) -> str:
    """A saved name without the emoji and signs that sound odd."""
    words = re.sub(r"[^\w\s.&'-]|_", " ", name).split()
    return " ".join(words[:4]) or name


def _topic(text: str) -> str:
    """'the my passport details file' is about 'passport'."""
    words = [word for word in text.split() if not re.fullmatch(r"(?:the|my|our|a|an|all|any|some|files?|folders?|documents?|details?|related|of|to|about|for|with|named?|called|section|please|and)", word, re.I)]
    return " ".join(words)


_FILES = r"(?:(?:the|my|all|any|a|of|those|these) )*(?:files?|folders?|documents?|pdfs?|things|stuff)(?: and (?:the )?(?:files?|folders?|documents?))?"
_ABOUT = r"(?:of|for|about|(?:which (?:are|is) |that (?:are|is) )?related (?:to|with)|regarding|containing|(?:that|which) (?:have|has|contain)|named|called|with(?: the)?(?: name)?)"
RULES = [
    # Messages. Names first, because "send message to Siva saying hi" says clearly where the name ends.
    (r"(?:send|write|type)(?: an?| the| this)?(?: whats ?app)?(?: message| msg| text)(?: (?:on|in|from) whats ?app)?,? to (?P<who>.+?)(?:,? (?:saying|that says|and say|and tell (?:him|her|them))(?: that)?|:) (?P<what>.+)", "message"),
    (r"(?:send|write|open)(?: an?| the)? whats ?app(?: message| text)?(?: to (?P<rest>.+))", "message"),
    (r"(?:send|write|type)(?: an?| the| this)? (?:message|msg|text)(?: (?:on|in|from) whats ?app)?,? to (?P<rest>.+)", "message"),
    (r"(?:message|whats ?app|text)(?: to)? (?P<rest>(?!web\b|message\b|saying\b).+)", "message"),
    (r"send(?: an?| the)?(?: message| msg| text)? (?P<what>.+) to (?P<who>[\w' .]+?)(?: (?:on|in|from) whats ?app)?", "message_words_first"),
    (r"(?:tell|ask) (?P<rest>(?!me\b|us\b|about\b|the time\b|jokes?\b|a\b|google\b).+)", "message_in_chat"),
    (r"send(?: it| this| that| the message| message| it now| now)?(?: now)?", "send_it"),
    (r"(?:send|reply|write|type)(?: (?:him|her|them))?(?: back)?(?: an?| the| this)?(?: whats ?app(?= message| msg| text))?(?: (?:message|msg|text|reply))?(?: (?:as|that|saying))? (?P<what>.+)", "message_here"),
    # Places in File Explorer
    (rf"(?:open|go to|go in|show(?: me)?)(?: the| my)* (?P<what>{PLACE})(?: (?:folder|section|page|part|area|files))*(?: (?:in|on)(?: the)? (?:file |folder )?explorer)?(?: first| now| go| open)?", "go_place"),
    (rf"(?:open|go to|show)(?: the| my)? (?:file|files|folder) explorer(?:(?: and| in| to| with| then| go| open| inside|,)*(?: the| my)* (?P<what>{PLACE})(?: (?:folder|section|page|part|area))*)?(?: first| now| again| please| go| open)*", "go_place"),
    # Files by topic
    (rf"(?:arrange|put|move|collect|gather|group|keep|organi[sz]e|bring)(?: {_FILES}(?: {_FILES})*)(?: {_ABOUT})(?: the| my)* (?P<what>.+?)(?:,? (?:in ?to|in|to|under|inside)(?: into| in)?(?: an?| the| my| one| single| same| new)* folder(?: (?:called|named) (?P<name>.+))?| together)", "gather"),
    (r"(?:search(?: for)?|find|look for|open|show(?: me)?|where (?:is|are)|get)(?: me| the| my| all)* (?:files?|folders?|documents?|pdfs?)(?: and (?:the )?(?:files?|folders?))? (?:of|for|about|related to|regarding|with(?: the)? name)(?: the| my)* (?P<what>.+)", "find_about"),
    (r"(?:search(?: for)?|find|look for|open|show(?: me)?|where (?:is|are))(?: me| the| my| all)* (?P<what>.+?) (?:in|on|from)(?: the| my| this)* (?:(?:file|folder) explorer|explorer|file manager|files|folders?|computer|laptop|system)(?: (?:file|folder) explorer)?", "find_about"),
    # Pressing things by name
    (r"(?:click|tap|press|select|choose)(?: on)?(?: the)? (?P<what>.+?)(?: (?:button|link|tab|option|icon|menu))?", "click"),
    # Whatever is in front
    (rf"(?:open|go to|go in|enter|{SEARCHES}|show(?: me)?|chat with|talk to)(?: up| to| into)?(?: the| my)* (?P<what>.+)", "here"),
]  # fmt: skip
