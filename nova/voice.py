"""The microphone and the speaking voice for the bar. The page uses the browser's own voice features."""

import logging
import queue
import sys
import threading
import time

log = logging.getLogger("nova.voice")

try:
    import speech_recognition
except ImportError:
    speech_recognition = None


class Speaker:
    """Speaks with the voices that come with Windows. One thread owns the voice."""

    def __init__(self, rate: float = 1.0):
        self.rate = rate
        self.busy = threading.Event()
        self._words: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        if sys.platform == "win32":
            threading.Thread(target=self._work, name="speaker", daemon=True).start()

    def say(self, text: str) -> None:
        if text and sys.platform == "win32":
            self.stop()
            self.busy.set()
            self._words.put(text)

    def stop(self) -> None:
        self._stop.set()

    def _work(self) -> None:
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            for choice in voice.GetVoices():
                if any(name in choice.GetDescription().lower() for name in ("heera", "zira", "hazel", "female")):
                    voice.Voice = choice
                    break
        except Exception:
            log.exception("Windows speech is not available")
            voice = None
        while True:
            text = self._words.get()
            self._stop.clear()
            try:
                if voice:
                    voice.Rate = max(-6, min(8, round((self.rate - 1) * 8)))
                    voice.Speak(text, 1)  # 1: return at once, so that speech can be interrupted
                    while not voice.WaitUntilDone(80):
                        if self._stop.is_set():
                            voice.Speak("", 3)  # 3: drop what is left
                            break
            except Exception:
                log.exception("Speaking failed")
            if self._words.empty():
                self.busy.clear()


class MicrophoneProblem(Exception):
    """Why listening did not work, in words for the student."""


class Listener:
    """Records one sentence and turns it into text with Google's free speech service."""

    def __init__(self):
        self._lock = threading.Lock()
        self.cancelled = threading.Event()
        if speech_recognition:
            self._recognizer = speech_recognition.Recognizer()
            self._recognizer.pause_threshold = 0.9
            self._recognizer.dynamic_energy_threshold = True

    def listen(self, language: str, wait: float = 7, longest: float = 14, on_heard=lambda: None) -> str:
        """Returns what was said, or an empty string when nobody spoke."""
        if not speech_recognition:
            raise MicrophoneProblem("The microphone part is not installed. Run start.bat again.")
        with self._lock:
            self.cancelled.clear()
            try:
                with speech_recognition.Microphone() as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.3)
                    audio = self._recognizer.listen(source, timeout=wait, phrase_time_limit=longest)
            except speech_recognition.WaitTimeoutError:
                return ""
            except (OSError, AttributeError, AssertionError) as error:  # no PyAudio, no microphone, or access is off
                log.warning("Microphone: %s", error)
                raise MicrophoneProblem("I cannot use the microphone. Check that it is connected and allowed in Windows settings.") from error
            if self.cancelled.is_set():
                return ""
            on_heard()
            try:
                return self._recognizer.recognize_google(audio, language=language).strip()
            except speech_recognition.UnknownValueError:
                return ""
            except (speech_recognition.RequestError, OSError) as error:
                raise MicrophoneProblem("I need the internet to understand speech. Please check the connection.") from error


class Ears:
    """Listens for the wake word in the background while hands-free is on."""

    def __init__(self, listener: Listener, speaker: Speaker, language, allowed, heard):
        self._listener, self._speaker = listener, speaker
        self._language, self._allowed, self._heard = language, allowed, heard
        threading.Thread(target=self._work, name="ears", daemon=True).start()

    def _work(self) -> None:
        failures = 0
        while True:
            if not self._allowed() or self._speaker.busy.is_set():
                time.sleep(0.4)
                continue
            try:
                text = self._listener.listen(self._language(), wait=4, longest=9)
                failures = 0
                if text and not self._speaker.busy.is_set() and self._allowed():
                    self._heard(text)
            except MicrophoneProblem:
                failures += 1
                time.sleep(min(5 * failures, 60))
