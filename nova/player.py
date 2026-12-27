"""Videos, tabs and windows: skip, next, speed, several tabs, a new window, and one window by its name."""

import re

from . import files, screen, web, windows
from .text import Reply, digits

_VIDEO = r"(?: (?:the|this|that|my))?(?: (?:video|movie|film|song|music|it|episode))?"
_WINDOW = r"(?: (?:window|app|application))?"
_MANY = r"(?:\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|some|many|multiple|several|few|a few|more)"
RULES = [
    (rf"(?:skip|forward|fast forward|move|go|jump|rewind|back)(?: (?:the|this))?(?: (?:video|movie|film|song|music))?(?: (?:forward|ahead|back|backward|backwards|by|for|to))*(?: {_VIDEO})? ?(?P<count>\w+(?: \w+)?) (?P<unit>seconds?|secs?|minutes?|mins?)(?: (?P<way>forward|ahead|back|backward|backwards))?", "seek"),
    (rf"(?:fast )?forward{_VIDEO}|rewind{_VIDEO}|skip (?:ahead|forward|back)", "seek_little"),
    (r"skip(?: the| this| these)? (?:ads?|advertisements?|add|intro|recap|credits)", "skip_part"),
    (r"(?:(?:play|go to|move to|open|skip to|change to|show|give me)(?: me)?(?: the)? |the )?(?P<way>next|previous|last)(?: (?:video|song|movie|film|episode|track|one|short|reel))(?: please)?|skip(?: this| the)?(?: video| song| movie| episode| one)?|change(?: the| this)? (?:video|song)|(?:from )?(?:this|the|one) (?:video|movie|song) to (?:the )?(?P<way2>next)(?: (?:video|movie|song))?", "next_video"),
    (r"(?:play|start|resume|continue|unpause|pause|stop|hold)(?: the| this| that)? (?:video|movie|film)(?: again| now| please)?", "play_pause"),
    (r"(?:replay|restart|play)(?: the| this)? (?:video|movie|song|it)(?: from the (?:start|beginning)| from (?:start|beginning))|(?:replay|restart)(?: the| this)? (?:video|movie|song)", "replay"),
    (r"(?:play|watch|set|make|run|change|increase|decrease|reduce|raise)(?: it| the| this| at| video| movie| speed| of| to| in)* ?(?P<speed>(?:\d+(?:\.\d+)?|double|half|normal|one point five)(?: ?x| times)? speed|(?:speed|video speed)|speed (?:to )?(?:\d+(?:\.\d+)?|double|half|normal)(?: ?x)?|speed of(?: the| this) (?:video|movie))", "video_speed"),
    (r"(?:un)?mute(?: the| this)? (?:video|movie|song|tab)", "mute_video"),
    (rf"(?:open|create|make|give me)(?: me)?(?: up)?(?: the)? (?P<count>{_MANY})?(?: (?:new|other|more|different|empty|chrome))* tabs", "many_tabs"),
    (r"(?:open|create|start)(?: up)?(?: an?| the| one| another)*(?: new| another)(?: (?P<app>chrome|browser|google chrome|explorer|file explorer|notepad))? window", "new_window"),
    (r"(?:open|launch|go to|show) (?P<what>.+?) in(?: an?| the)?(?: new| another| separate| different)+ (?P<where>tab|window)", "open_apart"),
    (r"(?:go(?: back)? to|switch to|move to|open|show|bring back)(?: me)?(?: the| my)? (?P<what>(?!.*\b(?:new|next|previous|last|first|second|third|another|closed|incognito|private|in|empty)\b).+?) tab", "tab_named"),
    (r"(?:open|launch|start) (?P<what>.+?(?:,| and ).+?)(?: (?:together|at once|at the same time|in (?:multiple|different|separate|new) (?:tabs|windows)))?", "open_several"),
    (rf"(?P<how>minimi[sz]e|maximi[sz]e|restore|bring back|hide|enlarge)(?: the| my| this)* (?P<what>(?!the\b|my\b|all\b|everything\b|yourself\b|window\b|app\b|page\b|it\b|this\b|icon\b|circle\b)[\w .]+?){_WINDOW}", "window_named"),
    (r"(?:restore|bring back|show)(?: the| this| that| my| last)* window(?: again| back)?", "window_back"),
    (r"(?:open|show)(?: me)?(?: the| my)* (?P<last>last|latest|newest|recent) screen ?shot|(?:open|show)(?: me)?(?: the| my| all)* screen ?shots(?: folder)?", "open_shot"),
]  # fmt: skip
VIDEO_PAGE = r"youtube|netflix|prime video|hotstar|zee5|sonyliv|aha|video|movie"


class Player:
    """Actions of the brain for the rules above."""

    def _video(self) -> str | None:
        """The video website in front. A window with YouTube that is behind others comes to the front."""
        title = windows.front_page()
        if re.search(VIDEO_PAGE, title, re.I):
            return "youtube" if web.site_in(title) == "youtube" else "other"
        for window in windows.browser_windows():
            if web.site_in(window["title"]) == "youtube" and windows.bring_forward(window["handle"]):
                return "youtube"
        # The video can be in another tab of the same window. Only looked for when Nova played it.
        return "youtube" if self._played[0] and windows.find_tab("YouTube") else None

    @staticmethod
    def _no_video() -> Reply:
        return Reply("I don't see a video. Play one or bring it to the front first.", ok=False)

    def _press_many(self, key: str, times: int) -> bool:
        return all([bool(windows.keys(key)) for _ in range(times)])

    def seek(self, match) -> Reply | None:
        number = re.search(r"\d+", digits(match["count"].lower()))
        if not number:
            return None
        if not (site := self._video()):
            return self._no_video()
        seconds = min(int(number[0]) * (60 if match["unit"].startswith("m") else 1), 600)
        back = bool(re.search(r"\b(?:back|backwards?|rewind)\b", match[0], re.I))
        tens, fives = (seconds // 10, round(seconds % 10 / 5)) if site == "youtube" else (0, max(1, round(seconds / 10)))
        done = self._press_many("j" if back else "l", tens) and self._press_many("left" if back else "right", fives)
        return Reply(f"Going {'back' if back else 'forward'} {seconds} seconds.", ok=done)

    def seek_little(self, match) -> Reply | None:
        back = bool(re.search("back|rewind", match[0], re.I))
        return self.seek({0: "back" if back else "forward", "count": "10", "unit": "seconds"})

    def skip_part(self, match) -> Reply:
        window = windows.front_window()
        if not self._video() or not window:
            return self._no_video()
        found = [one for one in screen.controls(windows.foreground(), screen.BUTTON) if one.shown and re.match(r"skip\b", one.name, re.I)]
        if not found:
            return Reply("There is no skip button on the screen now.", ok=False)
        return Reply("Skipped." if found[0].click() else "I could not press skip.")

    def next_video(self, match) -> Reply | None:
        back = (match["way"] or "").lower() in ("previous", "last")
        if self._video() != "youtube":
            return self.media({0: "previous" if back else "next"})
        done = windows.keys("alt", "left") if back else windows.keys("shift", "n")
        return Reply("Going back to the last one." if back else "Next video.", ok=bool(done))

    def play_pause(self, match) -> Reply:
        query, number = self._played
        if query and number == -1 and re.match("play|start", match[0], re.I):  # after a search there is a list and no video yet
            self._play_video(query, 0)
            return Reply("Playing it.", kind="play")
        self.play_or_pause(match[0])
        return Reply("Okay.")

    def play_or_pause(self, said: str) -> None:
        """The key switches between the two, so it is not pressed when YouTube in front is already as asked."""
        plays = None
        if web.site_in(windows.front_page()) == "youtube":
            button = next((one.name for one in screen.controls(windows.foreground(), screen.BUTTON) if re.fullmatch(r"(?:play|pause) \(k\)", one.name, re.I)), "")
            plays = button.lower().startswith("pause") if button else None
        wanted = not re.match(r"(?:pause|stop|hold|turn off|switch off)\b", said.strip(), re.I)
        if plays is None or plays != wanted:
            windows.press("play_pause")

    def replay(self, match) -> Reply:
        return Reply("From the start.", ok=bool(windows.keys("0"))) if self._video() == "youtube" else self._no_video()

    def video_speed(self, match) -> Reply:
        if self._video() != "youtube":
            return self._no_video()
        text = match[0].lower().replace("one point five", "1.5").replace("double", "2").replace("half", "0.5")
        number = re.search(r"\d+(?:\.\d+)?", text)
        if number or "normal" in text:
            wanted = min(2.0, max(0.25, float(number[0]) if number else 1.0))
            self._press_many_shift("comma", 8)  # the slowest is 0.25
            self._press_many_shift("period", round((wanted - 0.25) / 0.25))
            return Reply(f"The speed is {wanted:g}.")
        slower = bool(re.match("decrease|reduce", text))
        self._press_many_shift("comma" if slower else "period", 1)
        return Reply("A little slower." if slower else "A little faster.")

    @staticmethod
    def _press_many_shift(key: str, times: int) -> None:
        for _ in range(times):
            windows.keys("shift", key)

    def mute_video(self, match) -> Reply:
        return Reply("Okay.", ok=bool(windows.keys("m"))) if self._video() == "youtube" else self._no_video()

    # Tabs and windows

    def many_tabs(self, match) -> Reply:
        said = (match["count"] or "").lower()
        number = re.search(r"\d+", digits(said))
        count = min(int(number[0]), 10) if number else 1 if said in ("a", "an") else 3
        if windows.front_page():
            for _ in range(count):
                windows.keys("ctrl", "t")
        else:
            for _ in range(count):
                web.open_url(web.SITES["google"])
        return Reply(f"Here {'is' if count == 1 else 'are'} {count} new tab{'' if count == 1 else 's'}.", kind="open")

    def new_window(self, match) -> Reply | None:
        app = (match["app"] or "").lower()
        window = windows.front_window()
        if "explorer" in app or not app and window and window["class"] == "CabinetWClass":
            self._show_folder(files.known("documents")) if not window else windows.keys("ctrl", "n")
            return Reply("Here is a new window.", kind="open")
        if app == "notepad":
            return self._open_one("notepad")
        if not app and window and window["program"] not in windows.BROWSERS:
            return Reply("Here is a new window.", kind="open", ok=bool(windows.keys("ctrl", "n")))
        return Reply("Here is a new window.", kind="open", ok=web.open_url(web.SITES["google"], new_window=True))

    def _address(self, name: str) -> str | None:
        site = web.site_name(name)
        return web.address(name) or (web.SITES[site] if site else None)

    def open_apart(self, match) -> Reply | None:
        url = self._address(match["what"])
        if not url:
            return self._open_one(match["what"])
        opened = web.open_url(url, new_window=match["where"].lower() == "window")
        return Reply(f"Opening {match['what']}.", kind="open", data={"url": url}, ok=opened)

    def tab_named(self, match) -> Reply | None:
        name = match["what"]
        if windows.find_tab(name):
            return Reply(f"Here is {name}.")
        return self._open_one(name) if self._address(name) else Reply(f"No tab with {name} is open.", ok=False)

    def open_several(self, match) -> Reply | None:
        pieces = [piece for piece in re.split(r"\s*(?:,|\band\b)\s*", match["what"]) if piece]
        pieces = [re.sub(r"^(?:open|the|my|also|then) ", "", piece, flags=re.I) for piece in pieces]
        if not 1 < len(pieces) <= 6 or not all(self._known(piece) for piece in pieces):
            return None
        done = all([self._open_one(piece).ok for piece in pieces])
        return Reply("Opening " + ", ".join(pieces[:-1]) + f" and {pieces[-1]}.", kind="open", ok=done)

    def window_named(self, match) -> Reply | None:
        how = {"min": 6, "hid": 6, "max": 3, "enl": 3}.get(match["how"][:3].lower(), 9)
        title = windows.show_window(match["what"], how)
        if not title:
            return None if how == 9 else Reply(f"{match['what']} is not open.", ok=False)
        if how == 6:
            self._shrunk = match["what"]
        return Reply({6: "Minimised.", 3: "Maximised."}.get(how, "Here it is again."))

    _shrunk = ""

    def window_back(self, match) -> Reply | None:
        name = self._shrunk or (self._was[1]["title"] if self._was else "")
        return Reply("Here it is again.") if name and windows.show_window(name, 9) else Reply("Which window? Say its name.", ok=False)
