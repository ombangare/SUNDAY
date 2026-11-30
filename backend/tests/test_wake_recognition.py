from types import SimpleNamespace

import numpy as np
import pytest

from sunday_agent.voice import Speech, WAKE_PHRASE, voice_stop


def test_quiet_segment_reaches_whisper_in_full():
    observed = []

    class Recognizer:
        def transcribe(self, samples, **options):
            observed.append((samples, options))
            return [SimpleNamespace(text="Hey Sunday, open Notepad", no_speech_prob=.1, avg_logprob=-.3)], None

    recognizer = Speech()
    recognizer.local = Recognizer()
    pcm = np.array([0, 1200, -1200, 0] * 100, dtype=np.int16)
    assert recognizer.transcribe(pcm.tobytes()) == "Hey Sunday, open Notepad"
    samples, options = observed[0]
    assert len(samples) == len(pcm)
    assert .5 < max(samples) < 1
    assert not options["vad_filter"]
    assert options["no_speech_threshold"] is None
    assert options["language"] == "en"


def test_wake_phrase_can_lock_english_without_changing_commands():
    observed = []

    class Recognizer:
        def transcribe(self, samples, **options):
            observed.append(options["language"])
            return [SimpleNamespace(text="Sunday, hello", no_speech_prob=.1, avg_logprob=-.3)], None

    recognizer = Speech()
    recognizer.local = Recognizer()
    pcm = np.array([0, 1200, -1200, 0] * 100, dtype=np.int16).tobytes()
    assert recognizer.transcribe(pcm, language="en") == "Sunday, hello"
    assert recognizer.transcribe(pcm) == "Sunday, hello"
    assert observed == ["en", "en", "hi"]


@pytest.mark.parametrize("phrase", ["Hey Sunday.", "Hey, Sundae!", "हे संडे।", "हाय संडे", "SUNDAY"])
def test_standalone_wake(phrase):
    match = WAKE_PHRASE.fullmatch(phrase)
    assert match and not match[1]


def test_wake_boundary_and_spoken_stop():
    assert WAKE_PHRASE.fullmatch("Hey, Sunday — open Notepad")[1] == "open Notepad"
    assert not WAKE_PHRASE.fullmatch("Hey Sundays")
    assert not WAKE_PHRASE.fullmatch("a lovely Sunday")
    assert voice_stop("Hey, Sunday, stop.")


def test_repeated_hallucination_is_not_a_command():
    from sunday_agent.voice import reliable_transcript
    assert not reliable_transcript('lap ' * 25)
    assert not reliable_transcript('hello world again ' * 5)
    assert reliable_transcript('Hey Sunday start month end sales')


def test_sustained_noise_does_not_reach_recognizer():
    class MustNotDecode:
        def transcribe(self, *args, **kwargs):
            raise AssertionError('Non-speech must not be decoded')
    speech = Speech()
    speech.local = MustNotDecode()
    pcm = np.random.default_rng(9).normal(0,300,64000).astype(np.int16).tobytes()
    assert speech.transcribe(pcm) == ''
    assert speech.transcribe(pcm,wake=True) == ''
