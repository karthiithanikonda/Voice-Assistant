"""Everyday requests that need no page of their own: settings, bookings, stories, a quiz, reading a page aloud."""

import random
import re
import socket
import time
from datetime import date

from . import ai, web, windows
from .text import Reply, plain

STORIES = [
    "A thirsty crow found a pot with a little water at the bottom. It dropped in small stones, one by one, until the water rose to the top. Small steps solve big problems.",
    "A hare laughed at a slow tortoise and raced it. The hare was so sure of winning that it slept on the way. The tortoise never stopped, and won. Steady work beats talent that rests.",
    "A farmer gave his quarrelling sons a bundle of sticks. Nobody could break it. Then he untied it, and each stick broke easily. Together you are strong.",
    "A lion let a small mouse go free. Days later the lion was caught in a net, and the mouse bit through the ropes. No kindness is ever too small.",
]
COURAGE = [
    "You don't have to finish everything today. Finish one page, then one more.",
    "Every expert was once a beginner who did not stop. Start with ten minutes now.",
    "A bad mark is information, not a verdict. Fix one mistake at a time and you will improve.",
    "Dream, dream, dream. Then open the book and do the first question.",
]
QUIZ = [
    ("Which planet is known as the red planet?", "Mars"), ("What is the chemical formula of water?", "H2O"), ("What is the square of 15?", "225"),
    ("Which part of a plant makes food?", "The leaf"), ("Which data structure works last in, first out?", "A stack"), ("What does CPU stand for?", "Central processing unit"),
    ("How many bits are in a byte?", "Eight"), ("What is the capital of Australia?", "Canberra"), ("Who wrote the Indian national anthem?", "Rabindranath Tagore"),
    ("What is the unit of force?", "The newton"), ("What does HTML stand for?", "HyperText Markup Language"), ("What is the derivative of x cubed?", "3x squared"),
    ("Which gas do plants take in to make food?", "Carbon dioxide"), ("What is the largest ocean?", "The Pacific Ocean"), ("Which language runs inside web browsers?", "JavaScript"),
]  # fmt: skip
SETTINGS = [
    ("bluetooth", "bluetooth", "Bluetooth"), ("wi-?\\s?fi", "network-wifi", "Wi-Fi"), ("(?:dark|light) (?:mode|theme)", "colors", "colour"), ("night (?:light|mode)", "nightlight", "night light"),
    ("(?:air|aero)plane mode|flight mode", "network-airplanemode", "airplane mode"), ("(?:mobile )?hotspot", "network-mobilehotspot", "hotspot"), ("battery saver", "batterysaver", "battery saver"),
    ("notifications?|do not disturb", "notifications", "notification"), ("wallpaper|background", "personalization-background", "wallpaper"), ("location", "privacy-location", "location"),
]  # fmt: skip
_SETTING = "|".join(pattern for pattern, _, _ in SETTINGS)
BOOKINGS = [
    (r"\bmovie|\bfilm|\bcinema|\bshow", "https://in.bookmyshow.com", "BookMyShow"), (r"\btrain|\brailway", "https://www.irctc.co.in/nget/train-search", "IRCTC"),
    (r"\bbus", "https://www.redbus.in", "redBus"), (r"\bflight|\bplane", "https://www.google.com/travel/flights", "Google Flights"),
    (r"\bhotel|\broom", "https://www.google.com/travel/hotels", "Google Hotels"), (r"\bcab|\btaxi|\bauto|\bride", "https://www.uber.com/in/en/", "Uber"),
    (r"\bfood|\blunch|\bdinner|\bbreakfast|\bbiryani|\bpizza|\bburger", "https://www.swiggy.com", "Swiggy"),
]  # fmt: skip
_BOOKED = "|".join(pattern for pattern, _, _ in BOOKINGS).replace("\\b", "")

RULES = [
    (rf"(?:(?:turn|switch) (?:on|off)|enable|disable|connect(?: to)?|change|open)(?: the| my)? (?P<what>{_SETTING})(?: settings?)?|(?P<what2>{_SETTING}) (?:on|off)", "setting"),
    (rf"(?:book|order|reserve|i want to (?:book|order)|get me)(?: me)?(?: an?| the| some)?(?: [\w]+)?? ?(?P<what>(?:{_BOOKED})\w*(?: .+)?|tickets? .+)", "book"),
    (r"(?:call|phone|ring|video call|make a call to)(?: to)? (?!me\b|you\b|it\b)(?P<what>[\w .]{2,30})", "call"),
    (r"(?:tell(?: me)?|say|read(?: me)?|give me)(?: an?| another| one more| some)?(?: small| short| moral| good| nice)* stor(?:y|ies)", "story"),
    (r"(?:motivate|inspire|encourage) me|(?:tell|give|say)(?: me)?(?: an?| some)?(?: good)? (?:motivation(?:al)?(?: quote| line| speech)?|quotes?|inspiration)|i (?:am|feel|'m) (?:sad|tired|stressed|low|lazy|unhappy)", "motivate"),
    (r"(?:quiz me|(?:ask me|give me)(?: an?| another| some| the next)? (?:quiz|questions?)(?: .*)?|start (?:a |the )?quiz|(?:play|take) (?:a )?quiz|another question)", "quiz"),
    (r"(?:what(?:'s| is) the |tell me the |say the |show (?:me )?the )?answer|i don't know(?: the answer)?", "quiz_answer"),
    (r"help me (?:to )?(?:study|learn|focus)|(?:make|give|create|prepare)(?: me)?(?: an?| my)? (?:study|exam|revision) (?:plan|time ?table|schedule)", "study_plan"),
    (r"(?:what(?:'s| is)|show(?: me)?|tell me|read)(?: my| the) (?:schedule|agenda|plan)(?: today| for today)?", "briefing"),
    (r"empty(?: the| my)? (?:recycle bin|trash|bin)|open(?: the| my)? (?:recycle bin|trash)", "recycle_bin"),
    (r"(?:put|send)(?: the| my| this)? (?:laptop|computer|pc|system) to sleep|(?:sleep|hibernate) (?:the |my )?(?:laptop|computer|pc|system)", "sleep_computer"),
    (r"(?:what(?:'s| is) |tell me |show )?my ip(?: address)?", "ip_address"),
    (r"(?:is|check)(?: the| my)? (?:internet|network|wi-?fi|connection)(?: connection)?(?: working| connected| on| okay| fine| there)?|am i (?:online|connected)|do i have internet", "internet"),
    (r"is (?:the|my) (?:laptop|computer|battery|charger|pc) (?:charging|plugged in|connected|full)", "battery"),
    (r"how (?:much|long)(?: more)? ?(?:time )?(?:is |do i have )?(?:left|remaining)(?: (?:on|in|for)(?: the| my)? (?:timer|alarm|clock))?", "time_left"),
    (r"(?:start|open|run|set)(?: an?| the)? stop ?watch", "stopwatch"),
    (r"(?:speak|talk|read)(?: a bit| a little| more)? (?P<what>slow(?:er|ly)?|fast(?:er)?|quick(?:er|ly)?|normal(?:ly)?)", "speed"),
    (r"(?:change|set) (?:your|the) name to (?P<what>[\w ]{2,20})|(?:your (?:new )?name is|i (?:will|'ll) call you) (?P<what2>[\w ]{2,20})", "rename"),
    (r"(?:read|summari[sz]e|explain)(?: me| out)?(?: this| the)(?: whole| full| entire)? (?:page|article|website|document|screen)(?: aloud| out| to me| for me)*|what(?:'s| is) on (?:my|the) screen", "read_page"),
    (r"(?P<what>\d[\d.,]*(?: \w+){1,2}) (?:in|to|into) (?P<other>rupees|inr|dollars|usd|euros?|pounds?|dirhams?|yen|telugu)", "money"),
    (r"(?:synonyms?|antonyms?|opposite|another word)(?: of| for| to)? .+|(?:what(?:'s| is) )?(?:the )?(?:live )?(?:cricket |ipl |match )+scores?(?: .*)?|who won .+", "google_it"),
    (r"(?:close|exit|quit|shut)(?: down)?(?: (?:all|every|each and every|all of))*(?: the| my| these| open| opened)* (?:everything|windows?|apps?|applications?|programs?)(?: (?:and|or) (?:all |every )?(?:the )?(?:tabs?|windows?|apps?|websites?))*(?: (?:in|on|from) (?:my |the |this )?(?:system|laptop|computer|screen))?", "close_all"),
    (r"(?:close|exit)(?: (?:all|every|each and every))+(?: the| my| open)* (?:tabs?|websites?|sites?)(?: (?:and|or) (?:all |every )?(?:the )?windows?)?", "close_web"),
    (r"open google maps(?: and)? (?:search(?: for)?|find|show(?: me)?) (?P<what>.+)", "map"),
    (r"(?:find|where is|locate|show me|search for)(?: a| the)?(?: my)? file (?:called|named)? ?(?P<what>.+)|(?:find|where is|locate) my (?P<what2>(?!phone\b|mobile\b|location\b).+)", "find_file"),
    (r"(?:open|show)(?: the| my)? (?P<what>file explorer|files|my computer|this pc)", "open"),
    (r"(?:open|show)(?: me)?(?: the| my)? (?P<what>[a-z] drive)|(?:open|show)(?: me)? my (?:pc|computer)", "drive"),
    (r"(?:open notepad and )?(?:write|make|type|prepare)(?: me)? (?:an? |the |my )?(?:leave |sick |permission |formal )*(?:letter|application)(?: to (?:my |the )?(?P<to>.+?))?(?: (?:for|about|regarding|asking for) (?P<what>.+))?(?: in notepad)?", "letter"),
    (r"(?:show me|i want to see)(?: some| the)? (?P<what>.+ videos?)", "play"),
    (r"(?:full|maximum|max) (?:volume|sound)|(?:volume|sound) (?:to )?(?:full|max|maximum)", "full_volume"),
    (r"make (?:it|the screen) (?:a bit |a little )?(?:brighter|darker|dimmer)|(?:brighter|dimmer|darker)", "brightness"),
    (r"i(?: am|'m) bored", "suggest_movie"),
]  # fmt: skip


class Daily:
    """Actions of the brain for the rules above."""

    _question_asked: tuple[str, str] | None = None

    def setting(self, match) -> Reply:
        page, name = next((page, name) for pattern, page, name in SETTINGS if re.fullmatch(pattern, match["what"], re.I))
        opened = windows.open_app(f"ms-settings:{page}")
        return Reply(f"Here is the {name} setting. Click the switch there." if opened else "I could not open the settings.", kind="open", ok=opened)

    def book(self, match) -> Reply:
        for pattern, url, name in BOOKINGS:
            if re.search(pattern, match[0], re.I):
                web.open_url(url)
                return Reply(f"Opening {name}. You choose and pay there yourself.", kind="open")
        return self.google_it(match)

    def google_it(self, match) -> Reply:
        web.open_url(web.search_url("google", match[0]))
        return Reply(f"Here is what Google found for {match[0]}.", kind="open")

    def money(self, match) -> Reply:
        return self.google_it(match)

    def call(self, match) -> Reply:
        def ring(name: str) -> Reply:
            self._open_person(name)
            return Reply("The chat is open. Press the call button at the top.", kind="open", data={"private": True})

        return self._person(match["what"], ring)

    def close_all(self, match) -> Reply | None:
        if not re.search(r"\b(?:all|every|everything|windows|apps|applications|programs)\b", match[0], re.I):
            return None
        count = len(windows.closable())
        if not count:
            return Reply("Nothing is open.")

        def run() -> Reply:
            windows.close_all()
            return Reply("Closed everything. A window with unsaved work asks you first.", kind="close")

        return self.ask_first(f"This closes {count} window{'s' if count > 1 else ''}. I stay open. Shall I?", run)

    def drive(self, match) -> Reply:
        letter = match["what"][0].upper() if match["what"] else ""
        opened = windows.open_app(f"shell:{letter}:\\" if letter else "shell:MyComputerFolder")
        return Reply(f"Opening the {letter} drive." if letter else "Opening This PC.", kind="open", ok=opened)

    def full_volume(self, match) -> Reply:
        windows.volume_to(100)
        return Reply("Full volume.")

    def letter(self, match) -> Reply:
        """A leave letter in Notepad, with gaps to fill in."""
        reason = re.sub(r"^(?:a |my |the )?leave(?: (?:because|as|for|due to))?\s*", "", match["what"] or "").strip()
        to = (match["to"] or "Principal").strip().title()
        self._launch(("notepad", windows.BUILT_IN["notepad"]))
        if problem := self._ready():
            return problem
        name = self.store.get("user_name") or "[your name]"
        text = (
            f"To\nThe {to},\n[school or college name]\n\nDate: {date.today():%d %B %Y}\n\nSubject: Request for leave\n\nRespected Sir or Madam,\n\n"
            f"I am {name}, studying in [class and section]. I request you to grant me leave from [first day] to [last day]{f' because of {reason}' if reason else ' because [reason]'}. "
            f"I will complete the work that I miss.\n\nThank you.\n\nYours sincerely,\n{name}\n"
        )
        written = windows.write(text, self._writing["handle"] if self._writing else None)
        return Reply("I wrote the letter in Notepad. Fill in the parts in square brackets." if written else "I could not write in Notepad.", ok=bool(written))

    def story(self, match) -> Reply:
        return Reply(random.choice(STORIES))

    def motivate(self, match) -> Reply:
        return Reply(random.choice(COURAGE))

    def quiz(self, match) -> Reply:
        self._question_asked = random.choice([one for one in QUIZ if one != self._question_asked])
        return Reply(f"{self._question_asked[0]} Say answer when you are ready.")

    def quiz_answer(self, match) -> Reply | None:
        if not self._question_asked:
            return None
        return Reply(f"The answer is: {self._question_asked[1]}. Say another question to go on.")

    def study_plan(self, match) -> Reply:
        steps = ["Write down the three topics that worry you most", "Study the first one for 25 minutes, with your phone away", "Rest 5 minutes, then explain it aloud without the book",
                 "Solve five questions about it", "Do the same with the next topic", "Before sleep, read your notes once"]  # fmt: skip
        return Reply("Here is a simple plan for today. Say start a study session, and I keep the time.", "**A plan for today**\n\n" + "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1)))

    def recycle_bin(self, match) -> Reply:
        opened = windows.open_app("shell:RecycleBinFolder")
        return Reply("Here is the recycle bin. Please empty it yourself, because that cannot be undone." if opened else "I could not open the recycle bin.", kind="open", ok=opened)

    def sleep_computer(self, match) -> Reply:
        def run() -> Reply:
            done = windows.power("sleep")
            return Reply("Good night." if done else "I could not do that.", ok=done)

        return self.ask_first("Shall I put the computer to sleep?", run)

    def ip_address(self, match) -> Reply:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("192.0.2.1", 9))  # sends nothing, only finds the network card in use
                return Reply(f"Your address on this network is {probe.getsockname()[0]}.")
        except OSError:
            return Reply("You are not connected to a network.", ok=False)

    def internet(self, match) -> Reply:
        try:
            socket.create_connection(("www.google.com", 443), 3).close()
            return Reply("Yes, the internet is working.")
        except OSError:
            return Reply("No, I cannot reach the internet. Check the Wi-Fi.", ok=False)

    def time_left(self, match) -> Reply:
        return self.list_reminders(match)

    def stopwatch(self, match) -> Reply:
        opened = windows.open_app("ms-clock:")
        return Reply("Here is the clock. Choose Stopwatch on the left." if opened else "I could not open the clock.", kind="open", ok=opened)

    def speed(self, match) -> Reply:
        rate = float(self.store.get("voice_rate") or 1)
        word = match["what"].lower()
        rate = 1.0 if word.startswith("normal") else max(0.6, rate - 0.2) if word.startswith("slow") else min(1.6, rate + 0.2)
        self.store.set("voice_rate", round(rate, 1))
        self.notify({"type": "settings"})
        return Reply("Okay, I speak like this now.")

    def rename(self, match) -> Reply:
        name = match["what"].strip().title()
        self.store.set("assistant_name", name)
        self.notify({"type": "settings"})
        return Reply(f"Okay. My name is {name} now.")

    def read_page(self, match) -> Reply:
        window = windows.front_window()
        if not window:
            return Reply("Open the page first, then say: read this page.", ok=False)
        windows.keys("ctrl", "a")
        time.sleep(0.2)
        text = windows.selected_text()
        if not text:
            return Reply(f"{window['title']} is in front, but I could not read any text in it.", ok=False)
        if ai.ready(self.store) and not re.search("gmail|whatsapp|outlook", window["title"], re.I):  # letters stay on this laptop
            return self._answer_with("Summarize this page in five short sentences.", text[:20_000], [])
        return Reply(plain(text, 600), text[:4000])
