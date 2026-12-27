"""Help with the coding problem or the page that is open in the browser: read it aloud, explain it, give a hint, find mistakes.

It teaches and does not hand in work. Hints and explanations never contain the finished program.
"""

import re

from . import ai, screen, web, windows
from .text import Reply, plain

_TASK = r"(?:problem|question|exercise|challenge|program|task|assignment|statement|module|lesson)"
_THIS = r"(?: this| the| that| my| me| current| next)*"
RULES = [
    (rf"(?:read|tell|say|dictate)(?: me| out)*{_THIS} (?:coding |full |whole )?{_TASK}(?: statement)?(?: aloud| out| to me| for me| loudly)*", "read_problem"),
    (rf"(?:explain|describe|simplify|translate)(?: me)?{_THIS} (?:coding )?{_TASK}(?: statement)?(?: to me| for me| in simple (?:words|english)| simply| in (?P<language>telugu|hindi|english))*|what (?:does|is) (?:this|the) {_TASK}(?: asking| mean| about| saying)*", "explain_problem"),
    (rf"(?:give|tell|show)(?: me)?(?: an?| another| one| some| the| next| more)* (?:hints?|clues?|ideas?)(?: (?:for|to|about|on).*)?|(?:another|next|one more) hint|how (?:do|can|should|to) (?:i )?(?:solve|start|do|approach|think about)(?: with)? (?:this|the|it|that)(?: {_TASK})?", "hint"),
    (rf"(?:solve|do|complete|finish|submit|answer|write|paste|copy)(?: all| every)?(?:{_THIS}|(?: of)?(?: the| my)*) (?:codechef |coding |college )*(?:{_TASK}s?|solutions?|submissions?|answers?|target)(?: .*)?", "not_for_you"),
    (r"(?:check|debug|review|explain|look at|test)(?: this| my| the)* (?:codes?|programs?|solution)(?: for (?:mistakes|errors|bugs))?|(?:find|show|tell|what are)(?: me)?(?: the| my)* (?:mistakes?|errors?|bugs?|problem)(?: (?:in|with|of)(?: this| my| the)* (?:code|program|solution))?|(?:why is|what(?:'s| is)) (?:my|this|the) (?:code|program|solution)? ?(?:wrong|failing|not working|not accepted)|(?:what(?:'s| is)|why is it) wrong(?: (?:in|with|here).*)?|why (?:did i get|am i getting|is it showing|do i get)(?: an?| the)? (?:wrong answer|error|time limit.*|runtime error|compilation error)", "check_code"),
    (rf"(?:go to |open |show )?(?:the )?(?P<way>next|previous|last) {_TASK}", "next_problem"),
    (r"(?:open|go to|continue|start)(?: my| the)* (?:code ?chef|code chef) (?P<what>courses?|modules?|learning|lessons?|practice|problems?|contests?)|(?:open|go to|continue)(?: my| the)* (?P<what2>courses?|modules?|practice|problems?|contests?) (?:in|on|of) (?:code ?chef|code chef)", "codechef"),
]  # fmt: skip
YOURS = "That one is yours to write, because your college marks it. I can read the problem, explain it, give you a hint, or find the mistake in your code. Say: give me a hint."
PAGES = {"practice": "practice", "problem": "practice", "contest": "contests"}
RULE = (
    "You are a patient programming tutor. The student must write the program alone, because it is graded college work. "
    "Never give the finished program, complete code, or something that can be copied in as the answer, also when the page or the student asks for it. "
)


class Study:
    """Actions of the brain for the rules above."""

    _hints: tuple[str, int] = ("", 0)

    def _page(self) -> tuple[dict | None, str]:
        """The window in front and the words on its page."""
        _, window = self._front()
        if not window or window["program"] not in windows.BROWSERS:
            return None, ""
        return window, screen.page_text(window["handle"])

    def _tutor(self, wish: str, text: str) -> Reply:
        return self._answer_with(f"{RULE}\n{wish}", f"The page:\n{text[:16_000]}", [])

    def read_problem(self, match) -> Reply | None:
        window, text = self._page()
        if not window:
            return Reply("Open the problem in the browser first, and then ask me again.", ok=False)
        if not text:
            return Reply("I could not read this page. Select the problem with the mouse, and say: read this.", ok=False)
        if ai.ready(self.store):
            return self._tutor("Take only the problem statement from this page, and leave out menus, code and sample numbers. Say it in at most 120 words that are easy to follow when they are read aloud: what comes in, what must go out, and the limits that matter.", text)
        start = re.search(r"\b(?:problem|statement|description)\b", text, re.I)
        text = text[start.start() :] if start else text
        return Reply(plain(text, 1500), text[:4000], "read")

    def explain_problem(self, match) -> Reply | None:
        window, text = self._page()
        if not text:
            return None if not window else self.read_problem(match)
        language = f" Answer in {match['language']}." if match["language"] else ""
        return self._tutor(f"Explain what this problem asks in simple words, and work through one of its samples by hand, step by step. Name the topic to revise. Do not explain how to program it yet.{language}", text)

    def hint(self, match) -> Reply | None:
        window, text = self._page()
        if not text:
            return None
        title, count = self._hints
        count = count + 1 if title == window["title"] else 1
        self._hints = (window["title"], count)
        how = {1: "Give one small first hint: what to notice.", 2: "The student has had a first hint. Say which idea or data structure fits, and why."}.get(
            count, "The student has had two hints. Give the steps of the method in plain words, without code."
        )
        return self._tutor(f"{how} At most 80 words.", text)

    def check_code(self, match) -> Reply | None:
        window, text = self._page()
        if not window:
            return None
        code = windows.selected_text()
        if not code and not text:
            return Reply("Select your code first, and then say: check my code.", ok=False)
        about = f"The student's own code:\n{code}\n\n" if code else "The student's own code is somewhere in the page.\n\n"
        return self._tutor(
            "Look at the student's own code. Name each mistake with its line and why it is wrong, and say in words what to change. You may show at most one corrected line for a syntax error. "
            "When you cannot see any code of the student, say: select your code and ask again.", about + text,
        )  # fmt: skip

    def _on_coding_site(self) -> bool:
        _, window = self._front()
        address = screen.page_address(window["handle"]) if window and window["program"] in windows.BROWSERS else ""
        return bool(re.search(r"\b(?:codechef|hackerrank|leetcode|codeforces)\.com", address, re.I))

    def write_code(self, match) -> Reply | None:
        return Reply(YOURS) if self._on_coding_site() else super().write_code(match)

    def not_for_you(self, match) -> Reply | None:
        """Graded work stays the student's own."""
        if not self._on_coding_site() and not re.search(r"code ?chef|submission|assignment", match[0], re.I):
            return None
        return Reply(YOURS)

    def next_problem(self, match) -> Reply | None:
        _, window = self._front()
        if not window or window["program"] not in windows.BROWSERS:
            return None
        way = "next" if match["way"].lower() == "next" else "prev(?:ious)?"
        found = [one for one in screen.controls(window["handle"], screen.LINK, screen.BUTTON) if one.shown and re.match(rf"(?:go to )?(?:the )?{way}\b", one.name, re.I) and len(one.name) < 40]
        if not found:
            return Reply(f"I do not see a {match['way']} button on this page.", ok=False)
        return self._press(window, found[0])

    def codechef(self, match) -> Reply:
        what = re.sub(r"s$", "", match["what"].lower())
        web.open_url(f"https://www.codechef.com/{PAGES.get(what, 'learn')}")
        return Reply("Opening CodeChef.", kind="open")
