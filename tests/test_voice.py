import math
import random
from array import array

import pytest

from nova.voice import Detector


def sound(random_, loudness):
    return array("h", [int(max(-32767, min(32767, random_.gauss(0, loudness)))) for _ in range(480)]).tobytes()


def hear(*parts):
    """Each part is: seconds, room noise, voice, loudness of the speakers, how much of it the microphone hears, own voice."""
    random_, detector, found, at = random.Random(1), Detector(), [], 0
    for seconds, room, voice, playing, echo, own in parts:
        for _ in range(round(seconds / 0.03)):
            played = playing * (0.6 + 0.4 * abs(math.sin(at / 3)))
            loudness = room + voice * (0.5 + 0.5 * abs(math.sin(at / 2.2))) + echo * played
            if utterance := detector.feed(sound(random_, loudness), played, own):
                found.append(utterance)
            at += 1
    return found


QUIET = (3, 25, 0, 0, 0, False)


@pytest.mark.parametrize("parts", [[(15, 25, 0, 0, 0, False)], [(15, 200, 0, 0, 0, False)], [QUIET, (25, 25, 0, 0.4, 4000, False)], [QUIET, (25, 25, 0, 0.4, 14000, False)]])
def test_silence_a_fan_and_music_are_not_speech(parts):
    assert hear(*parts) == []


@pytest.mark.parametrize("parts", [
    [QUIET, (1.5, 25, 1200, 0, 0, False), QUIET],
    [QUIET, (1.5, 25, 300, 0, 0, False), QUIET],
    [(5, 200, 0, 0, 0, False), (1.5, 200, 2500, 0, 0, False), (3, 200, 0, 0, 0, False)],
])  # fmt: skip
def test_hears_a_command(parts):
    found = hear(*parts)
    assert len(found) == 1
    assert 1.5 < len(found[0].sound) / 32000 < 3.2  # with a little silence before and after
    assert not found[0].music


def test_hears_a_command_over_music():
    found = hear(QUIET, (18, 25, 0, 0.4, 2500, False), (1.8, 25, 4000, 0.4, 2500, False), (4, 25, 0, 0.4, 2500, False))
    assert len(found) == 1
    assert found[0].music


def test_two_commands_are_two_utterances():
    assert len(hear(QUIET, (1.2, 25, 1200, 0, 0, False), (1.4, 25, 0, 0, 0, False), (1.2, 25, 1200, 0, 0, False), QUIET)) == 2


def test_own_voice_is_not_an_utterance():
    assert hear(QUIET, (4, 25, 0, 0.3, 3000, True), QUIET) == []
