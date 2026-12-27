"""Optional answers from Google Gemini, with the student's own free key."""

import logging
import re
import time

import httpx

from .store import Store, lock_secret, unlock_secret

log = logging.getLogger("nova.ai")
ADDRESS = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
KEY_PAGE = "https://aistudio.google.com/apikey"
MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
_busy_until: dict[str, float] = {}

SYSTEM = """You are {name}, a friendly voice assistant on a student's Windows laptop in India.{who}
Your answers are read aloud, so start with one or two short sentences that answer the question directly. Then add detail only if it helps: short steps, a small example, or a code block. Use Markdown. Write mathematics as $...$ with LaTeX. Answer in the language the student used.
You are strong at school and college subjects, mathematics, HTML, CSS, JavaScript, Node.js and Python. When you are not sure, say so. You cannot see live prices or scores.
{commands}"""
COMMANDS = """If the student is asking you to DO something on the laptop, in any language or with misheard words, reply with exactly one line and nothing else:
COMMAND: <one of these, filled in, in English>
open <website, app or folder> | close <website or app> | play <song> | play movie <name> | search <site> for <words> | search for <words> | arrange my files by type | arrange my files by name | write a <language> program to <task> | start typing | stop typing | stop listening | open the latest download | set a timer for <n> minutes | remind me to <thing> at <time> | add <thing> to my tasks | take a note <text> | weather in <city> | volume up | volume down | mute | take a screenshot | type <text> | news about <topic> | brief me | scroll down | scroll up | new tab | go back | switch to <app> | write an email about <subject> saying <text> | send a whatsapp message saying <text> | translate <text> to <language> | check my mail | open the first result | open my repositories | find AI engineers at <company> on LinkedIn | add <product> to my cart | open my cart"""


class AIProblem(Exception):
    """A problem with Gemini, in words that are safe to show."""


def clean_key(pasted: str) -> str:
    if found := re.search(r"AIza[\w-]{35}|AQ\.[\w.-]+", pasted, re.A):
        return found.group()
    return pasted.strip(" \t\r\n\"'`\u201c\u201d\u2018\u2019\ufeff\u200b")


def _reason(response: httpx.Response) -> str:
    try:
        body = response.json()
        body = body[0] if isinstance(body, list) else body
        return str(body["error"]["message"])[:240]
    except (LookupError, TypeError, ValueError):
        return response.text[:200]


def _ask(key: str, chosen: str, messages: list[dict], patience: float) -> str:
    """Ask the chosen model, then the backups when Google is busy."""
    start = time.monotonic()
    models = sorted(dict.fromkeys((chosen, *MODELS)), key=lambda model: _busy_until.get(model, 0) > start)
    problem = "Gemini did not answer. Please try again in a minute."
    for model in models:
        if time.monotonic() - start > patience * 2.5:
            break
        try:
            response = httpx.post(
                ADDRESS, headers={"Authorization": f"Bearer {key}"}, json={"model": model, "messages": messages}, timeout=patience
            )
        except httpx.TimeoutException:
            _busy_until[model] = time.monotonic() + 300
            continue
        except httpx.HTTPError as error:
            raise AIProblem("I could not reach Gemini. Please check the internet connection.") from error
        if response.status_code == 200:
            try:
                text = response.json()["choices"][0]["message"]["content"]
            except (LookupError, TypeError, ValueError):
                text = ""
            if text:
                return text.strip()
            continue
        reason = _reason(response)
        log.warning("%s answered %s: %s", model, response.status_code, reason)
        if response.status_code in (401, 403) or (response.status_code == 400 and re.search(r"\bkey\b", reason, re.I)):
            raise PermissionError(f"Google did not accept the key. Its reason: {reason}")
        if response.status_code == 429:
            _busy_until[model] = time.monotonic() + 60
            problem = "The free Gemini limit has been reached for now. Please wait a minute and try again."
        elif response.status_code >= 500:
            _busy_until[model] = time.monotonic() + 300
            problem = "Google's AI is busy right now. Please try again in a minute."
        else:
            problem = f"Gemini could not answer this. Its reason: {reason}"
    raise AIProblem(problem)


def ready(store: Store) -> bool:
    return bool(store.get("ai_key"))


def ask(store: Store, question: str, history: list[dict], can_command: bool = True) -> str:
    who = f" The student's name is {store.get('user_name')}." if store.get("user_name") else ""
    system = SYSTEM.format(name=store.get("assistant_name"), who=who, commands=COMMANDS if can_command else "")
    messages = [{"role": "system", "content": system}]
    messages += [{"role": "assistant" if row["role"] == "nova" else "user", "content": row["text"][:2000]} for row in history]
    messages.append({"role": "user", "content": question[:20_000]})
    try:
        return _ask(unlock_secret(store.get("ai_key")), store.get("ai_model"), messages, patience=14)
    except PermissionError as error:
        raise AIProblem(str(error)) from error


def save_key(store: Store, pasted: str) -> dict:
    """Test a key and keep it. A key is only refused when Google itself refuses it."""
    key = clean_key(pasted)
    if len(key) < 20:
        return {"saved": False, "message": "That does not look like a Gemini key. Copy the whole key and paste it again."}
    try:
        _ask(key, store.get("ai_model"), [{"role": "user", "content": "Reply with the word ready."}], patience=12)
        message = "Connected. Gemini is ready."
    except PermissionError as error:
        return {"saved": False, "message": str(error)}
    except AIProblem as error:
        message = f"The key is saved, but the test did not finish. {error}"
    store.set("ai_key", lock_secret(key))
    return {"saved": True, "message": message}
