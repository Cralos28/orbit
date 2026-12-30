"""Download the models of the voice, once: python infra/voice.py

They take about 720 MB in `data/voice`. After this, everything said and heard stays on this computer.
"""

import sys
import tarfile
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from orbit import config, voice  # noqa: E402

SITE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"


def download(address, file):
    with httpx.stream("GET", address, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        size, done, shown = int(response.headers.get("Content-Length", 0)), 0, -1
        for piece in response.iter_bytes(1 << 20):
            file.write(piece)
            done += len(piece)
            if size and done * 10 // size > shown:
                shown = done * 10 // size
                print(f"  {shown * 10}%", end="\r", flush=True)
    print("  pronto")


def install(group, name):
    """Download a model, unless it is already there. An interrupted download leaves nothing behind."""
    target = config.VOICE_DIR / name
    if target.exists():
        return print(f"{name}: já está instalado")
    print(name)
    with tempfile.TemporaryDirectory(dir=config.VOICE_DIR) as folder:
        part = Path(folder) / "download"
        packed = target.suffix != ".onnx"
        with part.open("wb") as file:
            download(f"{SITE}/{group}/{name}{'.tar.bz2' if packed else ''}", file)
        if packed:
            with tarfile.open(part) as archive:
                archive.extractall(folder, filter="data")
            part = Path(folder) / name
        part.rename(target)


def main():
    config.VOICE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        install("asr-models", voice.DETECTOR)
        install("asr-models", voice.LISTENER)
        install("tts-models", f"vits-piper-{config.VOICE}")
    except (httpx.HTTPError, tarfile.TarError, OSError) as error:
        sys.exit(f"Não consegui descarregar: {error}")
    if not voice.available():
        sys.exit("Falta a biblioteca da voz. Corre: pip install -r requirements.txt")
    print("A voz está pronta. Reinicia o Orbit e carrega no microfone da página.")


if __name__ == "__main__":
    main()
