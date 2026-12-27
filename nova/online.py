"""Work on websites in the student's own browser: Gmail, GitHub, LinkedIn, shopping, and any other page.

The browser is already signed in, so no password is needed here, and none is ever typed or kept.
An email is only sent, and a product only added to the cart, after a yes. Nothing is bought, and no one is invited by itself.
"""

import re
import time
from urllib.parse import quote_plus, unquote

from . import ai, names, screen, web, windows
from .text import Reply, plain

_NTH = r"(?P<number>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d{1,2}(?:st|nd|rd|th)?|last)"
_ORDER = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]
_THING = r"(?:results?|links?|websites?|sites?|products?|items?|mails?|e-?mails?|repositor(?:y|ies)|repos?|projects?|profiles?|persons?|people|jobs?|posts?|articles?|options?)"
_MAIL = r"(?:e-?mails?|mails?|g ?mails?|inbox|mail ?box|messages in gmail)"
_CART = r"(?:cart|kart|card|basket|bag|trolley)"
_LINKED = r"(?:linked ?in)"
_PEOPLE = r"(?:connections?|profiles?|people|persons?|engineers?|recruiters?|developers?|professionals?|experts?|scientists?|researchers?|hrs?|employees)"
_COMPANIES = ("Google", "Microsoft", "Amazon", "Meta", "Apple", "Nvidia", "IBM", "Intel", "Adobe", "Oracle", "Salesforce", "Accenture", "Deloitte", "TCS", "Infosys", "Wipro", "Cognizant", "Capgemini", "Samsung", "Qualcomm", "Cisco", "SAP", "Netflix", "OpenAI", "Flipkart")
_TOP = ("Google", "Microsoft", "Amazon", "Nvidia", "IBM")
RULES = [
    # Any page
    (rf"(?:open|click|click on|tap|select|choose|show|go to|read)(?: me)?(?: the)? {_NTH}(?: one)?(?: {_THING})?(?: (?:in|on|from) (?:this|the) (?:page|list|website))?", "nth"),
    (r"(?:read|tell me|say|what are|list|show me)(?: out)?(?: the| all| these| top| first| few| three| five)* (?:results?|products?|options?|links?|profiles?|repositories|jobs?)(?: (?:on|in) (?:this|the) page| here| names?)*", "read_results"),
    (r"(?:what|which)(?: things| buttons| options| all)? can i (?:click|press|open|do)(?: (?:here|on this page|now))?|(?:show|read|tell|list)(?: me)?(?: the| all)* buttons(?: (?:here|on (?:this|the) page))?", "buttons"),
    (r"(?:type|write|enter|put|fill(?: in)?) (?P<what>.+?) (?:in|into|inside|in to)(?: the| this)? (?P<box>[\w .-]+?) (?:box|field|column|input)", "fill_box"),
    (r"(?:find|search|look)(?: for)? (?P<what>.+?) (?:on|in) (?:this|the) (?:page|website|site|web page)", "find_here"),
    (rf"(?:go to|open|switch to|show)(?: the)? {_NTH} tab|(?:go to|open|switch to) tab(?: number)? (?P<number2>\d)", "tab_number"),
    (r"(?:open|show)(?: me)?(?: the| my)? (?:chrome|browser) downloads(?: page)?", "browser_downloads"),
    # Gmail
    (rf"(?:check|read|show|see|open|tell me|any|are there|do i have|have i got|what(?:'s| is| are))(?: me| out)?(?: if| there| i| have| any| my| the| all| new| unread| latest| recent| last| today'?s)* {_MAIL}(?: inbox)?(?: (?:for me|in (?:my )?(?:gmail|inbox)|today|now|please))*|how many (?:new |unread )*{_MAIL}(?: (?:do i have|are there|are unread))?", "read_mail"),
    (rf"(?:find|search|show|open|get|look)(?: me)?(?: for| the| my| all)* {_MAIL} (?P<way>from|about|with|of|regarding|by|for) (?P<what>.+?)(?: in (?:my )?(?:gmail|inbox))?", "find_mail"),
    (r"(?:send|submit)(?: the| this| that| my)+ (?:e-?mail|mail|g ?mail)(?: now)?|send it by (?:e-?mail|mail)", "send_mail"),
    (r"(?:reply|answer)(?: to)?(?: this| the| that)? (?:e-?mail|mail)(?: (?:saying|with|that|and say) (?P<what>.+))?", "reply_mail"),
    # GitHub
    (r"(?:open|show|see|check|go to|read)(?: me)?(?: the| my| all)* (?:git ?hub )?(?P<what>repositor(?:y|ies)|repos?|pull requests?|issues|git ?hub notifications?|git ?hub projects?|git ?hub stars|gists?|trending(?: repositories| projects)?)(?: (?:on|in|from|of)(?: my)? git ?hub)?|git ?hub (?P<what2>notifications?|trending|stars)", "github"),
    (r"(?:open|show|go to)(?: me)?(?: the| my)* (?P<what>[\w .-]+?) (?:repository|repo)(?: (?:on|in|from)(?: my)? git ?hub)?", "my_repository"),
    (r"(?:create|make|start|add|open)(?: an?| the)?(?: new)? (?:git ?hub )?(?:repository|repo)(?: (?:on|in) git ?hub)?(?: (?:called|named) (?P<name>.+))?", "new_repository"),
    # LinkedIn
    (rf"(?:analy[sz]e|analysis|analysis of|review|check|rate|improve|study|look at|read)(?: me)?(?: the| my| of| on)* (?:{_LINKED}(?: profile| account| page)?|profile)(?: (?:on|in|of|from) {_LINKED})?(?: and .*)?", "review_profile"),
    (rf"(?:open|show|go to)(?: me)?(?: the)? my {_LINKED} profile|(?:open|show|go to)(?: the)? my profile (?:on|in) {_LINKED}", "my_profile"),
    (rf"(?:open|show|find|search(?: for)?|look for|get)(?: me)?(?: the| some| my)* (?P<what>.*?)\s*(?P<page>jobs?|internships?)(?: (?:for|in|as|at|related to) (?P<what2>.+?))?(?: (?:on|in|from) {_LINKED})", "linkedin_jobs"),
    (rf"(?:write|make|create|give|prepare|draft|copy)(?: me)?(?: an?| the)? (?:connection|connect|invitation|{_LINKED}) (?:note|message|request)(?: (?:for|to) .+)?", "note"),
    (rf"(?=.*\b{_PEOPLE}\b)(?:make|build|get|create|find|search|show|connect|open|look|suggest|send|give|add|grow)\b.+", "people"),
    # Shopping
    (rf"(?:add|put|save|keep|move)(?: (?:this|it|that|the))?(?: (?:product|item|one|thing))?(?: also)? (?:in ?to|to|in)(?: the| my)* (?:shopping )?(?P<where>{_CART}|wish ?list)(?: .*)?|add to (?P<where2>{_CART}|wish ?list)", "to_cart"),
    (rf"(?:add|put|save|keep)(?: me)?(?: an?| the| some)? (?P<what>.+?) (?:in ?to|to|in)(?: the| my)* (?:(?P<site>\w+) )?(?:shopping )?(?:{_CART}|wish ?list)(?: (?:on|in|of|from) (?P<site2>\w+))?(?: for (?:future|later).*)?", "find_for_cart"),
    (rf"(?:delete|remove|clear|take|take out|drop)(?: out)?(?: the| my)? ?(?P<what>.+?)? ?(?:from|in|out of|off|on)(?: the| my)* (?:(?P<site>\w+) )?(?:shopping )?{_CART}(?: (?:on|in|of|from) (?P<site2>\w+))?", "from_cart"),
    (rf"(?:open|show|go to|see|check)(?: me)?(?: the| my)* (?:(?P<site>\w+) )?(?:shopping )?{_CART}(?: (?:on|in|of|from) (?P<site2>\w+))?", "open_cart"),
    (r"(?:what(?:'s| is)|tell me|read|how much is)(?: me)?(?: the| this)* (?:price|cost|rate|product)(?: (?:of|for) (?:this|it|the product))?|how much (?:is|does) (?:this|it)(?: cost)?", "price"),
    (r"(?:place|confirm|complete)(?: the| my| this)? order|(?:pay|check ?out|proceed to (?:pay|buy|check ?out))(?: now| for it)?|(?:buy|order) (?:it|this|this product|this item)?(?: now)?", "not_pay"),
]  # fmt: skip
# What a link must point to, so that menus and adverts are not counted as results. The group tells two links to one thing apart.
RESULT = {
    "amazon": r"amazon\.[\w.]+/.*?/?(?:dp|gp/product)/(\w{10})", "flipkart": r"flipkart\.com/.+?/p/(\w+)", "myntra": r"myntra\.com/.+/(\d+)/buy",
    "linkedin": r"linkedin\.com/(?:in|jobs/view)/([^/?]+)", "github": r"github\.com/([\w.-]+/[\w.-]+)/?$", "youtube": r"youtube\.com/(?:watch\?v=|shorts/)([\w-]+)",
}  # fmt: skip
CARTS = {
    "amazon": "https://www.amazon.in/gp/cart/view.html", "flipkart": "https://www.flipkart.com/viewcart", "myntra": "https://www.myntra.com/checkout/cart",
}  # fmt: skip
SECRET = r"password|passcode|\bpin\b|\botp\b|cvv|card number|account number|upi"
INBOX = "https://mail.google.com/mail/u/0/#inbox"
NOT_OPEN = "Open the website in your browser first, and then ask me again."


class Online:
    """Actions of the brain for the rules above."""

    def _browser(self) -> dict | None:
        self._arrive()
        _, window = self._front()
        if window and window["program"] in windows.BROWSERS:
            return window
        # A page that was opened a moment ago can be behind another window.
        if time.monotonic() - self._last[0] < 300 and web.site_name(self._last[1]):
            window = next((one for one in windows.browser_windows() if one["title"] and windows.PAGE_TITLE not in one["title"] and not windows.minimised(one["handle"])), None)
            return window if window and windows.bring_forward(window["handle"]) else None
        return None

    def _site(self, window: dict) -> str:
        """Which website is in the window, from its address."""
        address = screen.page_address(window["handle"]).lower()
        return next((name for name in (*RESULT, "google") if re.match(rf"(?:https?://)?(?:[\w-]+\.)*{name}\.", address)), web.site_in(window["title"]) or "")

    # Any page

    def _results(self, window: dict) -> list[tuple[str, screen.Control]]:
        """The results on a page, such as products or people, with their names. Menus are left out."""
        site, seen, found = self._site(window), {}, []
        for link in screen.controls(window["handle"], screen.LINK):
            if len(found) >= 25:
                break
            if site in RESULT:
                try:
                    goes = unquote(link.text)
                except Exception:  # the page changed meanwhile
                    continue
                match = re.search(RESULT[site], goes, re.I)
                if not match:
                    continue
                if match[1] in seen:  # the picture and the title are two links to the same thing, and the longer name says more
                    at = seen[match[1]]
                    if _words(link.name) > _words(found[at][0]):
                        found[at] = (link.name, found[at][1])
                    continue
                if re.match("sponsored", link.name, re.I):
                    continue
                seen[match[1]] = len(found)
                found.append((link.name, link))
            elif len(link.name) >= 20 and link.shown and not re.match(r"(?:skip to|sign in|log in|accessibility|privacy|terms|about this|choose a language)", link.name, re.I):
                found.append((link.name, link))
        return [(name, link) for name, link in found if _words(name)]

    def nth(self, match) -> Reply | None:
        window = self._browser()
        if not window:
            return None if self._front()[1] else Reply(NOT_OPEN, ok=False)
        if web.site_in(window["title"]) == "youtube" and self._played[0]:
            return None  # the search for videos knows its own list
        number = _place(match["number"])
        if "gmail" in window["title"].lower():
            return self._open_mail(window, number)
        found = self._results(window)
        if not found or number >= len(found):
            return Reply(f"I see only {len(found)} on this page." if found else "I do not see any results on this page.", ok=False)
        name, link = found[number]
        windows.bring_forward(window["handle"])
        return Reply(f"Opening {_short(name)}." if link.press() else "I could not open it.", kind="open")

    def read_results(self, match) -> Reply | None:
        window = self._browser()
        if not window:
            return Reply(NOT_OPEN, ok=False)
        found = [_short(name) for name, _ in self._results(window)][:8]
        if not found:
            return Reply("I do not see any results on this page.", ok=False)
        said = ". ".join(f"{_ORDER[at].capitalize()}, {name}" for at, name in enumerate(found[:3]))
        return Reply(f"{said}. Say open the first one, or another number.", "\n".join(f"{at + 1}. {name}" for at, name in enumerate(found)), "list")

    def buttons(self, match) -> Reply:
        _, window = self._front()
        found = []
        for one in screen.controls(window["handle"], screen.BUTTON, screen.TAB) if window else []:
            name = one.name.split("\n")[0].strip()
            if one.shown and 1 < len(name) < 40 and name not in found and name.lower() not in ("minimise", "minimize", "maximise", "maximize", "restore", "close"):
                found.append(name)
        if not found:
            return Reply("I do not see any buttons here.", ok=False)
        return Reply(f"You can say click, and then a name. For example: {', '.join(found[:4])}.", "\n".join(f"- {name}" for name in found[:25]), "list")

    def fill_box(self, match) -> Reply | None:
        if re.search(SECRET, match["box"], re.I):
            return Reply("Type that one yourself. I never fill in passwords, codes or card numbers.", ok=False)
        _, window = self._front()
        if not window:
            return None
        boxes = [box for box in screen.controls(window["handle"], screen.EDIT, screen.COMBO) if box.shown and box.name and not re.search(rf"{SECRET}|address and search", box.name, re.I)]
        found, _ = names.best(match["box"], boxes, lambda one: re.sub(r"\W+", " ", one.name)[:60], 0.75)
        if not found:
            return Reply(f"I do not see a box called {match['box']} here.", ok=False)
        return Reply("Written." if screen.fill(found[0], match["what"], window["handle"]) else "I could not write there.")

    def find_here(self, match) -> Reply | None:
        window = self._browser()
        if not window or not windows.keys("ctrl", "f"):
            return None
        time.sleep(0.3)
        done = windows.write(match["what"])
        windows.press("enter")
        return Reply(f"Here is {match['what']}." if done else "I could not search on this page.", ok=bool(done))

    def tab_number(self, match) -> Reply | None:
        number = _place(match["number"])
        if not self._browser() or number > 7:
            return Reply("I do not see that tab.", ok=False)
        return Reply("Here it is.", ok=bool(windows.keys("ctrl", "9" if number < 0 else str(number + 1))))

    def browser_downloads(self, match) -> Reply | None:
        return Reply("Here are the downloads of the browser.", kind="open", ok=bool(windows.keys("ctrl", "j"))) if self._browser() else None

    # Gmail

    def _gmail(self, address: str = INBOX) -> dict | None:
        """Gmail in front, when it has loaded."""
        if address == INBOX and (re.search("gmail", windows.front_page(), re.I) or windows.find_tab("Gmail")):
            window = windows.front_window()
        else:
            self._show(address, "gmail")
            window = None
        stop = time.monotonic() + 15
        while windows.WINDOWS and time.monotonic() < stop:
            window = next((one for one in windows.browser_windows() if "gmail" in one["title"].lower()), None)
            if window and self._mails(window):
                break
            time.sleep(0.5)
        return window

    @staticmethod
    def _mails(window: dict) -> list[tuple[bool, str, str, screen.Control]]:
        """The rows of the list: whether it is new, who sent it, and the subject."""
        rows = []
        for row in screen.controls(window["handle"], screen.DATA_ITEM, screen.ITEM):
            parts = [part.strip() for part in row.name.split(", ")]
            new = parts[0].lower() == "unread"
            parts = parts[1:] if new else parts
            twice = bool(rows) and rows[-1][1:3] == (parts[0], parts[1] if len(parts) > 1 else "")  # a row and its only cell
            if len(parts) >= 3 and not twice and re.search(r"\b\d{1,2}:\d{2}\b|\b\d{1,2} \w{3}\b|\b\w{3} \d{1,2}\b|\d+/\d+/\d+", row.name):
                rows.append((new, parts[0], parts[1], row))
        return rows

    def read_mail(self, match) -> Reply | None:
        if re.fullmatch(r"(?:open|show)(?: me)?(?: my| the)? (?:g ?mail|e-?mail|mail)", match[0], re.I):
            return None  # only the website
        window = self._gmail()
        rows = self._mails(window) if window else []
        if not rows:
            return Reply("Gmail is open. I could not read the list yet. Sign in if it asks, and then say: check my mail.", kind="open")
        new = [row for row in rows if row[0]]
        if re.match("open", match[0], re.I) and not re.search("unread|new", match[0], re.I):
            return Reply(f"Here is your mail. {len(new)} on this page {'is' if len(new) == 1 else 'are'} unread.", kind="open")
        shown = new or rows
        told = ". ".join(f"{who}: {subject}" for _, who, subject, _ in shown[:3])
        start = f"You have {len(new)} unread on this page. The latest" if new else "Nothing is unread. The latest"
        return Reply(f"{start}: {plain(told, 400)}. Say open the first mail to read it.", "\n".join(f"- **{who}**: {subject}" for _, who, subject, _ in shown[:10]), "list", {"private": True})

    def _open_mail(self, window: dict, number: int) -> Reply:
        rows = self._mails(window)
        if not rows or number >= len(rows):
            return Reply("I do not see that mail. Say: check my mail.", ok=False)
        windows.bring_forward(window["handle"])
        return Reply("Opening it. Say read this page to hear it." if rows[number][3].click() else "I could not open it.", kind="open")

    def find_mail(self, match) -> Reply:
        what = match["what"].strip()
        query = f"from:({what})" if match["way"].lower() in ("from", "by", "of") else what
        self._show(web.search_url("gmail", query), "gmail")
        return Reply(f"Here is the mail {match['way']} {what}.", kind="open")

    def send_mail(self, match) -> Reply:
        window = self._browser()
        found = next((one for one in screen.controls(window["handle"], screen.BUTTON) if re.match(r"send\b(?! feedback)", one.name, re.I) and one.shown), None) if window and "gmail" in window["title"].lower() else None
        if not found:
            return Reply("I do not see a mail that is ready. Say: write an email about leave.", ok=False)

        def send() -> Reply:
            windows.bring_forward(window["handle"])
            return Reply("I pressed send." if found.press() else "I could not press send.")

        return self.ask_first("Check the address and the text on the screen. Shall I send this email?", send)

    def reply_mail(self, match) -> Reply:
        window = self._browser()
        button = screen.control(window["handle"], r"^reply$", screen.BUTTON, screen.LINK) if window and "gmail" in window["title"].lower() else None
        if not button:
            return Reply("Open the mail first. Then say: reply to this mail saying thank you.", ok=False)
        windows.bring_forward(window["handle"])
        button.press()
        if match["what"]:
            box = screen.control(window["handle"], r"message body", screen.EDIT, screen.DOCUMENT, seconds=4)
            if not box:
                return Reply("The reply is open, but I could not write in it.", ok=False)
            box.focus()
            time.sleep(0.2)
            text = match["what"].strip()
            windows.write(text[0].upper() + text[1:])
            return Reply("I wrote it. Read it, and say: send the mail.")
        return Reply("The reply is open. Say type, and then your words.")

    # GitHub

    def github(self, match) -> Reply | None:
        what = match["what"].lower().replace("git hub", "github")
        if what == "issues" and "github" not in match[0].lower().replace("git hub", "github") and self._page_site() != "github":
            return None
        path = "trending" if "trend" in what else "pulls" if "pull" in what else "issues" if "issue" in what else "notifications" if "notif" in what else "stars" if "star" in what else "gist" if "gist" in what else "repos"
        self._show("https://gist.github.com/mine" if path == "gist" else f"https://github.com/{path}", "github")
        return Reply({"repos": "Here are your repositories.", "trending": "Here is what is trending on GitHub."}.get(path, f"Here are your {what.removeprefix('github ')}."), kind="open")

    def my_repository(self, match) -> Reply | None:
        name = re.sub(r"^(?:github|git hub) ", "", match["what"].strip(), flags=re.I)
        if re.fullmatch(rf"(?:{'|'.join(_ORDER)}|last|next|new|this)", name, re.I):
            return None
        self._show(f"https://github.com/repos?q={quote_plus('owner:@me ' + name)}", "github")
        return Reply(f"Here are your repositories for {name}. Say open the first one.", kind="open")

    def new_repository(self, match) -> Reply:
        name = re.sub(r"\s+", "-", (match["name"] or "").strip())
        self._show("https://github.com/new" + (f"?name={quote_plus(name)}" if name else ""), "github")
        return Reply("The page for a new repository is open. Check it, and press Create repository yourself.", kind="open")

    # LinkedIn

    def _page_site(self) -> str:
        return web.site_in(windows.front_page()) or ""

    def my_profile(self, match) -> Reply:
        self._show("https://www.linkedin.com/in/me/", "linkedin")
        return Reply("Here is your LinkedIn profile.", kind="open")

    def review_profile(self, match) -> Reply | None:
        there = self._page_site() == "linkedin"
        if not re.search(_LINKED, match[0], re.I) and not there:
            return None
        self._show("https://www.linkedin.com/in/me/", "linkedin")
        text, stop = "", time.monotonic() + 16
        while windows.WINDOWS and time.monotonic() < stop:
            time.sleep(1)
            window = windows.front_window()
            if window and "linkedin" in window["title"].lower():
                text = screen.page_text(window["handle"])
                if re.search(r"\b(?:experience|education|skills)\b", text, re.I) and len(text) > 800:
                    break
        if len(text) < 300:
            return Reply("Your LinkedIn page is open, but I could not read it yet. Sign in if it asks, and ask me again.", kind="open", ok=False)
        if ai.ready(self.store):
            wish = "This is the student's own LinkedIn profile page. The student wants a career in AI and machine learning. Say what is good in one sentence, then the five changes that help most, each with an example of the words to write. Use only what the page shows, and ignore menus, adverts and other people."
            return self._answer_with(wish, text[:16_000], [])
        missing = [part for part in ("About", "Experience", "Education", "Skills", "Projects", "Licenses & certifications", "Featured") if not re.search(rf"^\s*{re.escape(part)}\b", text, re.I | re.M)]
        if not missing:
            return Reply("Your profile has all the main parts. Write AI and machine learning in the headline, and add a link to each project.")
        return Reply(f"I did not see these parts on your profile: {', '.join(missing)}. Add them, with your projects and their GitHub links first.", kind="list")

    def linkedin_jobs(self, match) -> Reply:
        what = " ".join(part for part in (match["what"], "internship" if "intern" in match["page"].lower() else "") if part).strip() or "machine learning"
        self._show(f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(what)}&location=India", "linkedin")
        return Reply(f"Here are {what} jobs on LinkedIn. Say open the first one.", kind="open")

    def people(self, match) -> Reply | None:
        said = match[0]
        companies = [name for name in _COMPANIES if re.search(rf"\b{name}\b", said, re.I)]
        on_linkedin = re.search(_LINKED, said, re.I) or self._page_site() == "linkedin"
        big = re.search(r"\bm ?n ?c'?s?\b|\b(?:big|top|best|good|large) (?:\w+ )?compan(?:y|ies)\b", said, re.I)
        field = re.search(r"\b(ai|a i|ml|m l|machine learning|deep learning|data science|data|artificial intelligence|python|java|web|full stack|cloud|cyber ?security|software)\b", said, re.I)
        if re.search(r"whats ?app|instagram|facebook", said, re.I) or not on_linkedin and not (re.search(r"\b(?:connect|connections?|profiles?|recruiters?)\b", said, re.I) and (companies or big or field) or companies):
            return None
        role = "recruiter" if re.search(r"\b(?:recruiters?|hrs?)\b", said, re.I) else "engineer" if re.search("engineer|developer", said, re.I) else ""
        topic = "machine learning" if not field or re.fullmatch(r"a ?i|m ?l|artificial intelligence|machine learning", field[1], re.I) else field[1].lower()
        places = companies or (list(_TOP) if big else [])
        words = f'"{topic}"' + (f" {role}" if role else "") + (f" ({' OR '.join(places)})" if len(places) > 1 else f" {places[0]}" if places else "")
        self._show(f"https://www.linkedin.com/search/results/people/?keywords={quote_plus(words)}", "linkedin")
        at = f" at {', '.join(places[:3])}{' and others' if len(places) > 3 else ''}" if places else ""
        return Reply(f"Here are {topic} people{at} on LinkedIn. Open the ones you like, say write a connection note, and press Connect yourself. LinkedIn can block accounts that connect automatically.", kind="open")

    def note(self, match) -> Reply:
        """A short text for the clipboard. LinkedIn takes 200 letters from a free account."""
        title = windows.front_page()
        found = re.match(r"(?:\(\d+\+?\) )?([^\W\d_][\w'.-]*)(?: [^|]*)? \| LinkedIn", title)
        name = f" {found[1]}" if found and found[1].lower() not in ("search", "feed", "my", "jobs", "notifications", "messaging") else ""
        text = f"Hi{name}, I am a student learning AI and machine learning. Your work is what I hope to do one day. I would be glad to connect and learn from you. Thank you!"
        copied = windows.copy(text)
        return Reply(f"The note is {'copied' if copied else 'on the screen'}. Press Connect, then Add a note, and paste it.", text)

    # Shopping

    def _product(self, window: dict) -> tuple[str, str]:
        """The name and the price on a product page."""
        title = re.sub(r"\s[-–—] (?:Google Chrome|Microsoft.? Edge|Mozilla Firefox|Brave|Opera).*$", "", window["title"])
        name = re.sub(r"^(?:Amazon\.\w+\s*:\s*)?(?:Buy )?", "", title, flags=re.I)
        name = re.split(r"\s*(?: : Amazon| Price in India| - Buy | [Oo]nline at | \| |: Amazon\.| Online )", name)[0].strip(" -:")
        text = screen.page_text(window["handle"])
        at = text.lower().find(name.lower()[:25])
        price = re.search(r"(?:₹|Rs\.?)\s?([\d,]{2,})", text[max(at, 0) :])
        return _short(name, 12), f"{price[1].strip(',')} rupees" if price else ""

    def price(self, match) -> Reply | None:
        window = self._browser()
        if not window or self._site(window) not in CARTS:
            return Reply("Open the product on Amazon, Flipkart or Myntra first.", ok=False) if re.search("this|it", match[0], re.I) else None
        name, price = self._product(window)
        return Reply(f"{name} is {price}." if price else f"This is {name}. I could not read the price.")

    def to_cart(self, match) -> Reply | None:
        window = self._browser()
        if not window:
            return Reply("Open the product first, and then say: add it to my cart.", ok=False)
        wish = "wish" in match["where"].lower()
        pattern = r"^(?:add to )?wish ?list" if wish else r"^add to (?:shopping )?(?:cart|bag|basket)\b"
        fits = [one for one in screen.controls(window["handle"], screen.BUTTON, screen.LINK) if re.search(pattern, one.name, re.I)]
        found = next((one for one in fits if "add-to-cart" in one.id), fits[0] if fits else None)  # other products on the page have such buttons too
        place = "wish list" if wish else "cart"
        if not found:
            return Reply(f"I do not see a button to add this to the {place}. Open the product first, or choose its size.", ok=False)
        name, price = self._product(window)

        def add() -> Reply:
            windows.bring_forward(window["handle"])
            return Reply(f"I added it to your {place}. Nothing is ordered." if found.press() else f"I could not press the button for the {place}.")

        return self.ask_first(f"{name}{f', {price}' if price else ', and I could not read the price'}. Shall I add it to your {place}?", add)

    def find_for_cart(self, match) -> Reply | None:
        site = web.site_name(match["site"] or "") or self._page_site()
        if site not in CARTS:
            site = "amazon"
        self._show(web.search_url(site, match["what"]), site)
        return Reply(f"Here is {match['what']} on {site.title()}. Say open the first one, or another number, and then: add it to my cart.", kind="open")

    def open_cart(self, match) -> Reply | None:
        site = web.site_name(match["site"] or "") or self._page_site()
        site = site if site in CARTS else "amazon"
        self._show(CARTS[site], site)
        return Reply(f"Here is your {site.title()} cart.", kind="open")

    def _in_cart(self, window: dict) -> list[tuple[str, screen.Control]]:
        """What is in the cart on this page, each with its own button to take it out."""
        site = self._site(window)
        things = screen.controls(window["handle"], screen.BUTTON, screen.LINK, screen.TEXT)
        products, found = [], []
        for one in things:
            if one.kind == screen.LINK and _words(one.name) > 8 and site in RESULT:
                try:
                    if re.search(RESULT[site], unquote(one.text), re.I):
                        products.append(one)
                except Exception:  # the page changed meanwhile
                    continue
        for one in things:
            if not (said := re.match(r"(?:delete|remove)\b(?: item)?\s*(.*)", one.name, re.I | re.S)) or one.kind == screen.TEXT and len(one.name) > 8 or one.box[3] <= one.box[1]:
                continue
            above = [product for product in products if product.box[1] <= one.box[1]]
            name = said[1] if len(said[1]) > 8 else max(above, key=lambda product: product.box[1]).name if above else ""
            if name and name not in (known for known, _ in found):
                found.append((name, one))
        return found

    def from_cart(self, match) -> Reply | None:
        what = re.sub(r"^(?:the|my|an?)\s+|\s+(?:item|product)$", "", (match["what"] or "").strip(), flags=re.I)
        window = self._browser()
        site = web.site_name(match["site"] or "") or (self._site(window) if window else "")
        site = site if site in CARTS else "amazon"
        if not window or self._site(window) != site or not re.search(r"cart", screen.page_address(window["handle"]), re.I):
            self._show(CARTS[site], site)
            time.sleep(3 if windows.WINDOWS else 0)
        found, stop = [], time.monotonic() + (12 if windows.WINDOWS else 0)
        while not found:
            window = self._browser()
            found = self._in_cart(window) if window else []
            if time.monotonic() >= stop:
                break
            time.sleep(0.5)
        if not found:
            return Reply(f"I do not see anything in your {site.title()} cart.", kind="open", ok=False)
        names_shown = "\n".join(f"{at + 1}. {_short(name)}" for at, (name, _) in enumerate(found))
        if re.fullmatch(r"(?:all|everything|every ?thing|all items|items|products|things)", what, re.I) or not what:
            return Reply("I take out one thing at a time. Say its name, or say remove the first one from my cart.", names_shown, "list")
        if number := re.fullmatch(rf"{_NTH}(?: one| item| product)?", what, re.I):
            at = _place(number["number"])
            chosen = [found[at]] if at < len(found) else []
        elif re.fullmatch(r"(?:it|this|that|this one|that one|item|product)", what, re.I):
            chosen = found if len(found) == 1 else []
        else:
            chosen = [one for one in found if all(re.search(rf"\b{re.escape(word.rstrip('s'))}", one[0], re.I) for word in what.split())] or names.best(what, found, lambda one: one[0], 0.75)[0]
        if len(chosen) != 1:
            asked = "More than one thing fits." if chosen else f"I do not see {what} there." if len(found) > 1 or not re.match("it|th", what) else "Which one?"
            return Reply(f"{asked} Say the first, second or third one.", names_shown, "list", ok=False)
        name, button = chosen[0]

        def remove() -> Reply:
            windows.bring_forward(window["handle"])
            before = len(self._in_cart(window))
            if not button.press():
                return Reply("I could not press the button.", ok=False)
            time.sleep(1.2 if windows.WINDOWS else 0)
            # Flipkart asks once more in a small window, which has its own button.
            sure = [one for one in screen.controls(window["handle"], screen.BUTTON, screen.TEXT) if re.fullmatch(r"remove|cancel", one.name.strip(), re.I) and one.shown]
            if any(one.name.strip().lower() == "cancel" for one in sure) and len(self._in_cart(window)) >= before:
                [one for one in sure if one.name.strip().lower() == "remove"][-1].press()
            return Reply(f"I took {_short(name, 6)} out of your cart.")

        return self.ask_first(f"Shall I take {_short(name)} out of your {site.title()} cart?", remove)

    def not_pay(self, match) -> Reply | None:
        if self._page_site() not in CARTS and re.match("confirm|complete", match[0], re.I):
            return None
        return Reply("I do not order or pay. Check the page, and press that button yourself. I can add it to your cart.", ok=False)


def _words(name: str) -> int:
    """How much a link says about the product. A price or 'Hot Deal' is no name."""
    return 0 if re.search(r"₹|% off|^[\d,.\s]+$|^\+?\d+ other (?:colou?rs|options|sizes|patterns)|^hot deal|\bratings?$", name, re.I) else len(name.strip())


def _place(said: str) -> int:
    """'second' is 1 and 'last' is -1."""
    said = said.lower()
    return -1 if said == "last" else _ORDER.index(said) if said in _ORDER else max(0, int(re.match(r"\d+", said)[0]) - 1)


def _short(name: str, words: int = 9) -> str:
    return " ".join(re.sub(r"[^\w\s.,&'/%-]|_", " ", name.split("\n")[0]).split()[:words]).strip(" ,-")
