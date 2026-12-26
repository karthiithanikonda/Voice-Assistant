"""Write programs by voice, change them, keep them as files and run them after a yes."""

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import ai, files, web, windows
from .text import Reply

log = logging.getLogger("nova.programs")
ENDINGS = {
    "python": ".py", "javascript": ".js", "java": ".java", "c++": ".cpp", "c": ".c", "c#": ".cs", "html": ".html", "css": ".css", "sql": ".sql",
    "php": ".php", "typescript": ".ts", "kotlin": ".kt", "r": ".r", "go": ".go",
}  # fmt: skip
SPOKEN = {
    "java script": "javascript", "node js": "javascript", "node.js": "javascript", "node": "javascript", "see plus plus": "c++", "c plus plus": "c++", "cpp": "c++",
    "c sharp": "c#", "type script": "typescript", "py": "python", "web": "html",
}  # fmt: skip
_LANGUAGE = "|".join(re.escape(name) for name in sorted([*ENDINGS, *SPOKEN], key=len, reverse=True))
_THING = r"(?:programs?|codes?|scripts?|functions?|web ?pages?|websites?|web ?sites?|apps?|application|class|quer(?:y|ies)|games?|login page|form)"
CODE = (
    rf"(?!.*\b(?:folder|letter|e-?mail|note|task|message|reminder)\b)(?:write|create|make|generate|build|give me|code|develop|type)(?: me| down)?(?: an?| the| some| my)?(?: (?:simple|small|basic|short|new|good))*(?: (?P<language>{_LANGUAGE}))?"
    rf"(?: [\w-]+){{0,3}}? {_THING}\b(?P<what>.*)"
)
RULES = [
    (CODE, "write_code"),
    (r"(?:change|update|modify|edit|fix|improve|correct)(?: the| this| my| that)? (?:code|program|script|web ?page|website)(?: (?:to|so that|and|by|with))?(?P<what>.*)|add (?P<what2>.+) (?:to|in|into) (?:the|this|my) (?:code|program|script|web ?page|website)", "change_code"),
    (r"(?:run|execute|start|test)(?: the| this| my| that)? (?:code|program|script|file|it|web ?page)|(?:run|execute) (?:it|this|that)", "run_code"),
    (r"(?:open|show)(?: me)?(?: the| this| my)? (?:code|program)(?: folder| files?)?|open (?:the )?nova code(?: folder)?", "open_code"),
]  # fmt: skip


def _editor(path: Path, notepad: bool) -> str:
    """Open a file in VS Code, or in Notepad when that is wanted or VS Code is not installed. Returns the program's name."""
    code = next(
        (place for place in (os.path.expandvars(r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft VS Code\Code.exe")) if os.path.isfile(place)), None,
    )  # fmt: skip
    program = "notepad.exe" if notepad or not code else code
    if windows.WINDOWS:
        subprocess.Popen([program, str(path)])
    return "Notepad" if program == "notepad.exe" else "VS Code"


def _free_name(folder: Path, name: str, ending: str) -> Path:
    path, number = folder / (name + ending), 2
    while path.exists():
        path, number = folder / f"{name}_{number}{ending}", number + 1
    return path


class Programs:
    """Actions of the brain for the rules above."""

    _program: Path | None = None

    @staticmethod
    def _code_folder() -> Path:
        folder = files.known("documents") / "Nova Code"
        folder.mkdir(exist_ok=True)
        return folder

    def _code_from_ai(self, question: str) -> str:
        answer = ai.ask(self.store, question, [], can_command=False)
        blocks = re.findall(r"```[^\n]*\n(.*?)```", answer, re.S)
        return max(blocks, key=len).strip("\n") + "\n" if blocks else ""

    def write_code(self, match) -> Reply | None:
        said = match[0]
        spoken = (match["language"] or "").lower()
        if not spoken and (found := re.search(rf"\b(?:in|using|with) ({_LANGUAGE})(?!\w)", said, re.I)):
            spoken = found[1].lower()
        if not spoken and re.search(r"\b(?:letter|email|essay|story|poem|note)\b", said, re.I):
            return None
        language = SPOKEN.get(spoken, spoken) or ("html" if re.search(r"web ?(?:page|site)|login page|form", said, re.I) else "python")
        if not ai.ready(self.store):
            web.open_url(web.search_url("google", said))
            return Reply("Connect Gemini in Settings, and I write programs for you. For now, here is what Google found.", kind="open")
        in_notepad = bool(re.search(r"\bnotepad\b", said, re.I))
        task = re.sub(r"\s*\b(?:in|into|on|using) (?:the )?(?:notepad|vs ?code|visual studio code)\b.*$", "", said, flags=re.I)
        try:
            code = self._code_from_ai(
                f"{task}\n\nWrite one complete {language} file that a beginner can read, with a few short comments. It must run as it is, without installing anything. "
                "Put CSS and JavaScript inside the page when it is HTML. Reply with one code block and nothing else."
            )
        except ai.AIProblem as problem:
            return Reply(str(problem), kind="error", ok=False)
        if not code:
            return Reply("Gemini did not send any code. Please say it once more.", ok=False)
        about = re.sub(rf"\b(?:write|create|make|generate|build|give|me|an?|the|some|simple|small|basic|short|to|for|of|that|which|in|using|with|and|program|code|script|{_LANGUAGE})\b(?!\w)", " ", task.lower())
        name = "_".join(re.findall(r"[a-z0-9]+", about)[:5]) or "program"
        if language == "java" and (found := re.search(r"public\s+class\s+(\w+)", code)):
            name = found[1]
        self._program = _free_name(self._code_folder(), name, ENDINGS[language])
        self._program.write_text(code, encoding="utf-8")
        self._writing = None
        editor = _editor(self._program, in_notepad)
        return self._program_reply(f"I wrote it and opened it in {editor}. Say run the program to try it.", code, language)

    def _program_reply(self, say: str, code: str, language: str) -> Reply:
        return Reply(say, f"**{self._program.name}**, in Documents, Nova Code\n\n```{language}\n{code}```\n\n{say}", "code")

    def change_code(self, match) -> Reply | None:
        wish = (match["what"] or "").strip()
        if not self._program or not self._program.is_file():
            return None
        if not ai.ready(self.store):
            return Reply("Connect Gemini in Settings, and I change programs for you.", kind="needs_ai", ok=False)
        old = self._program.read_text(encoding="utf-8", errors="replace")
        try:
            code = self._code_from_ai(f"Change this file. What to do: {match[0] if not wish else wish}\nReply with the whole changed file in one code block and nothing else.\n\n```\n{old[:15_000]}\n```")
        except ai.AIProblem as problem:
            return Reply(str(problem), kind="error", ok=False)
        if not code:
            return Reply("Gemini did not send any code. Please say it once more.", ok=False)
        self._program = _free_name(self._program.parent, re.sub(r"_\d+$", "", self._program.stem), self._program.suffix)  # the older one stays
        self._program.write_text(code, encoding="utf-8")
        editor = _editor(self._program, False)
        return self._program_reply(f"I changed it and opened the new file in {editor}. The old one is still there.", code, "")

    def run_code(self, match) -> Reply | None:
        path = self._program
        if not path or not path.is_file():
            return Reply("I have no program to run yet. Say: write a Python program to add two numbers.", ok=False)
        ending = path.suffix
        runner = {".py": [sys.executable.replace("pythonw.exe", "python.exe")], ".js": [shutil.which("node")], ".java": [shutil.which("java")]}.get(ending)
        compiler = shutil.which({".c": "gcc", ".cpp": "g++"}.get(ending, "-"))
        if ending != ".html" and not (runner and runner[0]) and not compiler:
            return Reply(f"I cannot run {ending[1:]} files on this computer, because its tools are not installed.", ok=False)

        def run() -> Reply:
            if ending == ".html":
                os.startfile(path)
                return Reply("Here is your page.", kind="open")
            command = [*runner, str(path)] if runner else [compiler, str(path), "-o", str(path.with_suffix(".exe"))]
            line = subprocess.list2cmdline(command) + ("" if runner else f" && {subprocess.list2cmdline([str(path.with_suffix('.exe'))])}")
            # The window stays open, so that the output can be read.
            subprocess.Popen(f'cmd.exe /s /k "{line}"', cwd=path.parent, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            return Reply("It is running in a new window.", kind="open")

        return self.ask_first(f"Shall I run {path.name}?", run)

    def open_code(self, match) -> Reply:
        self._show_folder(self._code_folder())
        return Reply("Here are your programs.", kind="open")
