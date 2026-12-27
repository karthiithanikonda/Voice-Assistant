"""The microphone and the speaking voice of the assistant. The page only uses the browser's voice when these are missing."""

import json
import logging
import math
import os
import queue
import sys
import threading
import time
from array import array
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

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
        self.text, self.ended = "", 0.0  # what it says now, and when it last finished
        self._words: queue.Queue[str] = queue.Queue()
        self.listening = lambda: False  # while it listens, the ears turn other sounds down
        self.keep: Path | None = None  # where the volumes of other programs are noted meanwhile
        self._stop = threading.Event()
        if sys.platform == "win32":
            threading.Thread(target=self._work, name="speaker", daemon=True).start()

    def say(self, text: str) -> None:
        if text and sys.platform == "win32":
            self.stop()
            self.text = text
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
        others = None
        while True:
            text = self._words.get()
            self._stop.clear()
            try:
                if voice:
                    if self.keep and not self.listening():
                        others = others or Sound(self.keep)
                        others.lower()
                    voice.Rate = max(-6, min(8, round((self.rate - 1) * 8)))
                    voice.Speak(text, 1)  # 1: return at once, so that speech can be interrupted
                    while not voice.WaitUntilDone(80):
                        if self._stop.is_set():
                            voice.Speak("", 3)  # 3: drop what is left
                            break
            except Exception:
                log.exception("Speaking failed")
            if self._words.empty():
                if others:
                    others.restore()
                self.ended = time.monotonic()
                self.busy.clear()


class MicrophoneProblem(Exception):
    """Why listening did not work, in words for the student."""


RATE, FRAMES = 16_000, 480  # one piece of sound is 30 milliseconds
PER_SECOND = RATE / FRAMES


@dataclass
class Utterance:
    """One thing somebody said."""

    sound: bytes
    music: bool  # the laptop was playing something
    own: bool  # the assistant was speaking
    at: float = field(default_factory=time.monotonic)


class Detector:
    """Finds where speech starts and ends, also while the laptop plays music.

    What the speakers play comes back through the microphone. The detector learns how loud that is, and only
    counts sound that is clearly louder as somebody speaking.
    """

    def __init__(self):
        self.talking = False
        self._first: list[float] = []
        self._room = 60.0  # loudness of the quiet room
        self._echo = 1500.0  # microphone loudness for each unit of speaker loudness
        self._before: deque[bytes] = deque(maxlen=16)  # so that the first word is never cut off
        self._loud: deque[bool] = deque(maxlen=4)
        self._played: deque[float] = deque(maxlen=12)
        self._pieces: list[bytes] = []
        self._quiet = 0
        self._music = self._own = self._playing = 0

    def feed(self, piece: bytes, played: float = 0.0, own: bool = False) -> Utterance | None:
        """Take 30 milliseconds of sound. Returns an utterance when somebody has just finished one."""
        samples = array("h", piece)
        level = math.sqrt(sum(sample * sample for sample in samples) / max(1, len(samples)))
        self._played.append(played)
        speaker = max(self._played)
        self._playing = self._playing + 1 if speaker > 0.01 else 0
        learning = 0 < self._playing < 1.2 * PER_SECOND  # something has just started to play
        echo = self._echo * speaker
        if speaker > 0.01:
            ratio = level / speaker
            speed = 0.15 if learning else 0.06 if ratio > self._echo else 0.01
            self._echo += (min(ratio, 40_000) - self._echo) * (speed * 0.08 if self.talking else speed)
        elif len(self._first) < 10:
            self._first.append(level)
            self._room = min(1500.0, sorted(self._first)[len(self._first) // 2])
        elif not self.talking:
            self._room += (level - self._room) * (0.02 if level > self._room else 0.2)
        needed = max(150.0, self._room * 2.6, echo * 1.5)
        if not self.talking:
            self._before.append(piece)
            self._loud.append(level > needed and not learning)
            if sum(self._loud) < 3:
                return None
            self.talking, self._pieces, self._quiet = True, list(self._before), 0
            self._music = self._own = 0
            self._before.clear()
            self._loud.clear()
            return None
        self._pieces.append(piece)
        self._music += speaker > 0.01 and not own
        self._own += own
        self._quiet = 0 if level > needed * 0.65 else self._quiet + 1
        if self._quiet < 0.8 * PER_SECOND and len(self._pieces) < 12 * PER_SECOND:
            return None
        self.talking = False
        spoken = len(self._pieces) - self._quiet - 16
        if spoken < 0.12 * PER_SECOND:  # a click or a cough
            return None
        return Utterance(b"".join(self._pieces), self._music > len(self._pieces) * 0.2, self._own > 3)


class Sound:
    """What the laptop is playing. Other programs are turned down while somebody speaks. Use from one thread."""

    def __init__(self, keep: Path):
        self._keep, self._meter, self._checked = keep, None, 0.0
        self._lowered: list = []
        self.usable = sys.platform == "win32"
        if self.usable:
            try:
                import comtypes

                comtypes.CoInitialize()
                self._restore_after_crash()
            except Exception:
                log.exception("The sound meter is not available")
                self.usable = False

    def playing(self) -> float:
        """How loud the speakers are now, from 0 to 1."""
        if not self.usable:
            return 0.0
        try:
            if not self._meter or time.monotonic() - self._checked > 5:  # the student may plug in headphones
                from pycaw.api.endpointvolume import IAudioMeterInformation
                from pycaw.pycaw import AudioUtilities

                self._checked = time.monotonic()
                self._meter = AudioUtilities.GetSpeakers()._dev.Activate(IAudioMeterInformation._iid_, 23, None).QueryInterface(IAudioMeterInformation)
            return self._meter.GetPeakValue()
        except Exception as error:
            self._meter = None
            log.debug("Meter: %s", error)
            return 0.0

    def _sessions(self) -> list:
        from pycaw.pycaw import AudioUtilities

        return [session for session in AudioUtilities.GetAllSessions() if session.ProcessId not in (0, os.getpid())]

    def lower(self) -> None:
        """Turn other programs almost off, so that only the assistant and the student can be heard."""
        if self._lowered or not self.usable:
            return
        try:
            self._lowered = [(session, session.SimpleAudioVolume.GetMasterVolume()) for session in self._sessions() if session.State == 1]
            # Windows remembers the volume of each program, so it must come back even after a crash.
            self._keep.write_text(json.dumps({session.InstanceIdentifier: volume for session, volume in self._lowered}))
            for session, volume in self._lowered:
                session.SimpleAudioVolume.SetMasterVolume(volume * 0.06, None)
        except Exception:
            log.exception("Could not turn the music down")

    def restore(self) -> None:
        lowered, self._lowered = self._lowered, []
        for session, volume in lowered:
            try:
                session.SimpleAudioVolume.SetMasterVolume(volume, None)
            except Exception as error:  # the program was closed
                log.debug("Volume: %s", error)
        if lowered:
            self._keep.unlink(missing_ok=True)

    def _restore_after_crash(self) -> None:
        if self._keep.exists():
            volumes = json.loads(self._keep.read_text() or "{}")
            for session in self._sessions():
                if session.InstanceIdentifier in volumes:
                    session.SimpleAudioVolume.SetMasterVolume(volumes[session.InstanceIdentifier], None)
            self._keep.unlink(missing_ok=True)


class Ears:
    """Listens the whole time while it is on, and hands over everything that is said.

    One thread records without a gap. Another one turns the sound into text with Google's free speech service.
    """

    def __init__(self, speaker: Speaker, language, heard, talking, problem, keep: Path):
        self._speaker, self._language = speaker, language
        self._heard, self._talking, self._problem = heard, talking, problem
        self._keep = keep
        self._on = threading.Event()
        self._said: queue.Queue[Utterance] = queue.Queue()
        self._recognizer = speech_recognition.Recognizer() if speech_recognition else None
        threading.Thread(target=self._record, name="ears", daemon=True).start()
        threading.Thread(target=self._understand, name="understand", daemon=True).start()

    @property
    def on(self) -> bool:
        return self._on.is_set()

    def turn(self, on: bool) -> None:
        self._on.set() if on else self._on.clear()

    def _record(self) -> None:
        sound = Sound(self._keep)
        while True:
            self._on.wait()
            try:
                self._session(sound)
            except MicrophoneProblem as problem:
                self._on.clear()
                self._problem(str(problem))
            except Exception as error:  # no microphone, or it was unplugged, or access is off
                log.warning("Microphone: %s", error)
                self._on.clear()
                self._problem("I cannot use the microphone. Check that it is connected and allowed in Windows settings.")
            finally:
                sound.restore()
                self._talking(False)

    def _session(self, sound: Sound) -> None:
        if not self._recognizer:
            raise MicrophoneProblem("The microphone part is not installed. Run start.bat again.")
        import pyaudio

        audio = pyaudio.PyAudio()
        stream = None
        try:
            stream = audio.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=FRAMES)
            detector, was, quiet_since = Detector(), False, 0.0
            while self._on.is_set():
                piece = stream.read(FRAMES, exception_on_overflow=False)
                own = self._speaker.busy.is_set() or time.monotonic() - self._speaker.ended < 0.35
                played = sound.playing()
                utterance = detector.feed(piece, played, own)
                if detector.talking != was:
                    was = detector.talking
                    if was and played > 0.01 and not own:
                        sound.lower()
                    if not own:
                        self._talking(was)
                    quiet_since = time.monotonic()
                if self._speaker.busy.is_set():
                    sound.lower()
                    quiet_since = time.monotonic()
                if not was and time.monotonic() - quiet_since > 0.5:
                    sound.restore()
                if utterance:
                    self._said.put(utterance)
        finally:
            if stream:
                stream.close()
            audio.terminate()

    def _understand(self) -> None:
        while True:
            utterance = self._said.get()
            if not self._on.is_set() or time.monotonic() - utterance.at > 10:
                continue
            try:
                found = self._recognizer.recognize_google(speech_recognition.AudioData(utterance.sound, RATE, 2), language=self._language(), show_all=True)
                choices = [choice["transcript"].strip() for choice in found.get("alternative", []) if choice.get("transcript")] if isinstance(found, dict) else []
                if choices and self._on.is_set():
                    self._heard(choices, utterance)
            except (speech_recognition.RequestError, OSError) as error:
                log.warning("Speech service: %s", error)
                self._problem("I need the internet to understand speech. Please check the connection.")
            except Exception:
                log.exception("Could not understand the sound")
