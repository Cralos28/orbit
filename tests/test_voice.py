import io
import wave
from array import array
from types import SimpleNamespace

import pytest

from orbit import config, voice


class Stream:
    def __init__(self, tokens, timestamps):
        self.result = SimpleNamespace(text="".join(tokens), tokens=tokens, timestamps=timestamps)

    def accept_waveform(self, rate, samples):
        self.samples = samples


@pytest.fixture
def models(monkeypatch):
    """Fake models. The one that hears always finds the same words."""
    stream = Stream([" Ol", "á", ".", " S", "im", "."], [0.1, 0.3, 0.9, 2.0, 2.1, 2.3])
    listener = SimpleNamespace(create_stream=lambda hotwords: stream, decode_stream=lambda stream: None)
    monkeypatch.setattr(voice, "_listener", lambda: listener)
    monkeypatch.setattr(voice, "_speaker", lambda: None)
    monkeypatch.setattr(voice, "_primer", lambda: array("f", bytes(4 * 2 * voice.RATE)))
    monkeypatch.setattr(voice, "_speak", lambda text: ([0, 0.5, -2], 22_050))
    return stream


def test_what_orbit_said_to_prepare_the_model_is_left_out(models):
    assert voice.hear([0.0] * 10) == "Sim."
    assert len(models.samples) > 2 * voice.RATE + 10
    assert voice.hear([0.0] * 10, primed=False) == "Olá. Sim."


def test_speech_is_a_sound_file(models, monkeypatch):
    monkeypatch.setattr(config, "VOICE_ROBOT", 0)
    with wave.open(io.BytesIO(voice.say("Olá"))) as sound:
        assert (sound.getframerate(), sound.getnchannels()) == (22_050, 1)
        samples = voice.from_bytes(sound.readframes(3))
    assert list(samples) == pytest.approx([0, 0.5, -1], abs=0.001)


def test_the_robotic_effect_repeats_the_voice_without_making_it_louder():
    click = [0.0, 0.5] + [0.0] * 998
    metallic = voice.robotic(click, 10_000, 0.5)
    assert len(metallic) == len(click) + voice.RINGING * 10_000
    assert max(metallic) == pytest.approx(0.5) and metallic[1] == max(metallic)
    assert metallic[1 + 45] == pytest.approx(0.5 * 0.5 * 0.7)
    assert abs(metallic[-1]) < 0.001
    assert voice.robotic(click, 10_000, 0) == click


def test_the_voice_needs_every_model(monkeypatch):
    monkeypatch.setattr(config, "VOICE", "x")
    files = [f"{voice.LISTENER}/tokens.txt", voice.DETECTOR, "vits-piper-x/x.onnx"]
    for file in files:
        assert not voice.available()
        path = config.VOICE_DIR / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert voice.available()


def test_a_phrase_keeps_what_came_just_before_it(monkeypatch):
    detector = voice.Detector.__new__(voice.Detector)
    found = [SimpleNamespace(start=voice.RATE, samples=[0.0] * 100)]
    detector._detector = SimpleNamespace(
        accept_waveform=lambda samples: None,
        empty=lambda: not found,
        front=found[0],
        pop=lambda: found.pop(),
    )
    detector._recent, detector._dropped = array("f"), 0
    detector.add(array("f", [n / 100_000 for n in range(2 * voice.RATE)]))
    [phrase] = detector.phrases()
    before = int(voice.BEFORE * voice.RATE)
    assert len(phrase) == before + 100
    assert phrase[before] == pytest.approx(voice.RATE / 100_000)
    assert detector.phrases() == []
