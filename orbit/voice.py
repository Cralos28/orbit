"""Hear and speak European Portuguese. It all runs on the processor of this computer.

The models are downloaded once, with `python infra/voice.py`. Without them, Orbit has no voice and
the rest works in the same way.
"""

import io
import random
import sys
import threading
import wave
from array import array
from functools import cache

from orbit import config
from orbit.speech import speakable

RATE = 16_000  # Of the sound that is heard, in samples per second.
LISTENER = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
DETECTOR = "silero_vad.onnx"
THREADS = 4
RINGING = 0.1  # Seconds that the robotic effect goes on after the last word.
PAUSE = 0.7  # Seconds of silence that end a phrase.
# The browser removes the noise, and after a perfect silence the detector missed 1 in 4 short phrases.
# With a hiss that nobody would hear, it found all 96 of a test. Only the detector gets it.
HISS = 0.004
BEFORE = 0.4  # Seconds kept from before a phrase: "hey" is said softly, and was cut.
SHORTEST = 0.03  # Seconds. With more, a quick "sim" was missed.
LONGEST = 25  # Seconds of a phrase.
# The model hears 25 languages and guesses which one it is. In a short "sim" it heard "see". With
# this said before, by Orbit itself, it keeps to Portuguese. The words are then thrown away.
PRIMER = "Olá, bom dia. Estou a ouvir o que tens para dizer, podes falar."
PRIMER_PAUSE = 0.6
# The name is not a word of any language, so the model is told to expect it. With more weight it
# starts to hear it everywhere.
NAMES = "Hey Orbit/Olá Orbit/Orbit/orbit"
NAMES_WEIGHT = 2.0

_loading = threading.Lock()
_hearing = threading.Lock()
_speaking = threading.Lock()


def available():
    """Tell whether everything the voice needs is installed."""
    files = [config.VOICE_DIR / LISTENER / "tokens.txt", config.VOICE_DIR / DETECTOR, _voice_file()]
    if not all(path.exists() for path in files):
        return False
    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        return False
    return True


def load():
    """Load the models, which takes about 4 seconds the first time."""
    with _loading:
        _listener()
        _speaker()
        _primer()


def hear(samples, primed=True):
    """Return what was said, as text. `primed` keeps the model in Portuguese."""
    load()
    before = _primer() if primed else array("f", bytes(4 * RATE // 5))
    stream = _listener().create_stream(hotwords=NAMES)
    stream.accept_waveform(RATE, before + array("f", samples) + array("f", bytes(4 * RATE // 2)))
    with _hearing:
        _listener().decode_stream(stream)
    result = stream.result
    if not primed:
        return result.text.strip()
    start = len(before) / RATE - PRIMER_PAUSE / 2
    said = "".join(piece for piece, at in zip(result.tokens, result.timestamps) if at >= start)
    return said.lstrip(" .,!?")


def say(text):
    """Return the text spoken by Orbit, as the bytes of a WAV file."""
    load()
    samples, rate = _speak(speakable(text))
    samples = robotic(samples, rate, config.VOICE_ROBOT)
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(rate)
        sound.writeframes(to_bytes(samples))
    return file.getvalue()


def robotic(samples, rate, amount):
    """Make the voice metallic: two copies of it a few thousandths of a second late, and a short ringing."""
    if not amount:
        return samples
    near, far, ring = (int(seconds * rate) for seconds in (0.0045, 0.0098, 0.0065))
    dry = [0.0] * far + list(samples) + [0.0] * int(RINGING * rate)
    wet = [0.0] * len(dry)
    for i in range(far, len(dry)):
        copies = 0.7 * dry[i - near] + 0.5 * dry[i - far] + 0.55 * wet[i - ring]
        wet[i] = dry[i] + amount * copies
    # The copies make it louder, so it goes back to the volume it had.
    volume = max(map(abs, samples), default=0) / (max(map(abs, wet)) or 1)
    return array("f", [sample * volume for sample in wet[far:]])


def to_bytes(samples):
    """Turn samples from -1 to 1 into 16 bits each, the least significant first."""
    numbers = array("h", [int(max(-1, min(1, sample)) * 32767) for sample in samples])
    if sys.byteorder == "big":
        numbers.byteswap()
    return numbers.tobytes()


def from_bytes(data):
    """The opposite of `to_bytes`."""
    numbers = array("h", data)
    if sys.byteorder == "big":
        numbers.byteswap()
    return array("f", [number / 32768 for number in numbers])


class Detector:
    """Cuts the sound into phrases, ignoring noise and silence."""

    def __init__(self):
        import sherpa_onnx as sherpa

        self._detector = sherpa.VoiceActivityDetector(
            sherpa.VadModelConfig(
                silero_vad=sherpa.SileroVadModelConfig(
                    model=str(config.VOICE_DIR / DETECTOR),
                    min_silence_duration=PAUSE,
                    min_speech_duration=SHORTEST,
                    max_speech_duration=LONGEST,
                ),
                sample_rate=RATE,
            ),
            buffer_size_in_seconds=2 * LONGEST,
        )
        self._recent = array("f")
        self._dropped = 0  # Samples already taken out of `_recent`.

    def add(self, samples):
        self._recent.extend(samples)
        extra = len(self._recent) - 2 * LONGEST * RATE
        if extra > 0:
            del self._recent[:extra]
            self._dropped += extra
        self._detector.accept_waveform([sample + random.uniform(-HISS, HISS) for sample in samples])

    @property
    def speaking(self):
        return self._detector.is_speech_detected()

    def phrases(self):
        """Return the phrases that have ended, only once each."""
        found = []
        while not self._detector.empty():
            phrase = self._detector.front
            start = phrase.start - self._dropped
            end = start + len(phrase.samples)
            found.append(self._recent[max(0, start - int(BEFORE * RATE)) : end])
            self._detector.pop()
        return found


def _voice_file():
    return config.VOICE_DIR / f"vits-piper-{config.VOICE}" / f"{config.VOICE}.onnx"


@cache
def _listener():
    import sherpa_onnx as sherpa

    folder = config.VOICE_DIR / LISTENER
    # To expect a name, the library needs the pieces of words in another format.
    pieces = config.VOICE_DIR / "pieces.txt"
    if not pieces.exists():
        lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
        pairs = (line.rsplit(" ", 1) for line in lines)
        pieces.write_text("".join(f"{piece}\t-{n}\n" for piece, n in pairs), "utf-8", newline="\n")
    return sherpa.OfflineRecognizer.from_transducer(
        *(str(folder / f"{part}.int8.onnx") for part in ("encoder", "decoder", "joiner")),
        str(folder / "tokens.txt"),
        num_threads=THREADS,
        model_type="nemo_transducer",
        decoding_method="modified_beam_search",
        hotwords_score=NAMES_WEIGHT,
        modeling_unit="bpe",
        bpe_vocab=str(pieces),
    )


@cache
def _speaker():
    import sherpa_onnx as sherpa

    file = _voice_file()
    voice = sherpa.OfflineTtsVitsModelConfig(
        model=str(file),
        tokens=str(file.parent / "tokens.txt"),
        data_dir=str(file.parent / "espeak-ng-data"),
    )
    model = sherpa.OfflineTtsModelConfig(vits=voice, num_threads=THREADS)
    return sherpa.OfflineTts(sherpa.OfflineTtsConfig(model=model))


@cache
def _primer():
    samples, rate = _speak(PRIMER)
    return _resample(samples, rate) + array("f", bytes(4 * int(PRIMER_PAUSE * RATE)))


def _speak(text):
    with _speaking:
        sound = _speaker().generate(text, speed=config.VOICE_SPEED)
    return sound.samples, sound.sample_rate


def _resample(samples, rate):
    """Change to the rate of the model that listens. Good enough for speech."""
    step = rate / RATE
    found = array("f")
    for n in range(int((len(samples) - 1) / step)):
        place = n * step
        left = int(place)
        found.append(samples[left] + (samples[left + 1] - samples[left]) * (place - left))
    return found
