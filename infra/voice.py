"""Download the models of the voice, once: python infra/voice.py

They take about 720 MB in `data/voice`. After this, everything said and heard stays on this computer.
"""

import hashlib
import sys
import tarfile
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from orbit import config, voice  # noqa: E402

SITE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
# The SHA-256 of each file, as GitHub published it on 2027-01-02. The files of a release can be replaced,
# and a changed model could attack the library that reads it. A new model or voice needs its line here.
CHECKSUMS = {
    "silero_vad.onnx":
        "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2":
        "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d",
    "vits-piper-pt_PT-miro-high.tar.bz2":
        "4b6d115b184104eb234cc8c955354f3c4af2db04faf18a48862d3dc199c2de31",
    "vits-piper-pt_PT-dii-high.tar.bz2":
        "d0859dd3e4fac69aac33a3e58958d56cd4a8721446d597e21734a7048b977225",
    "vits-piper-pt_PT-tugao-medium.tar.bz2":
        "6b4f0a7bfc957bef26d6ac0703a8fa1ba659c8ab2df8b294f20206551859070c",
}


class Untrusted(Exception):
    """The file is not one of those expected."""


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
    packed = target.suffix != ".onnx"
    file_name = f"{name}.tar.bz2" if packed else name
    if file_name not in CHECKSUMS:
        raise Untrusted(f"{name}: não conheço a soma de verificação. Junta-a a infra/voice.py.")
    print(name)
    with tempfile.TemporaryDirectory(dir=config.VOICE_DIR) as folder:
        part = Path(folder) / "download"
        with part.open("wb") as file:
            download(f"{SITE}/{group}/{file_name}", file)
        with part.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != CHECKSUMS[file_name]:
                raise Untrusted(f"{name}: o ficheiro não é o esperado, por isso não o instalei.")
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
    except Untrusted as error:
        sys.exit(str(error))
    except (httpx.HTTPError, tarfile.TarError, OSError) as error:
        sys.exit(f"Não consegui descarregar: {error}")
    if not voice.available():
        sys.exit("Falta a biblioteca da voz. Corre: pip install -r requirements.txt")
    print("A voz está pronta. Reinicia o Orbit e carrega no microfone da página.")


if __name__ == "__main__":
    main()
