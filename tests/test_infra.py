import hashlib
import io
import subprocess
import tarfile

import httpx
import pytest

from infra import start
from infra import voice as infra_voice
from orbit import config, voice


def test_no_services_without_web_search(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("not needed"))
    start.start_services()


def test_starts_the_services(monkeypatch):
    commands = []
    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: commands.append(command))
    start.start_services()
    assert commands == [[*start.COMPOSE, "up", "-d"]]


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.CalledProcessError(1, "docker")]
)
def test_orbit_starts_even_without_docker(monkeypatch, capsys, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    monkeypatch.setattr(subprocess, "run", fail)
    start.start_services()
    assert "Docker" in capsys.readouterr().out


@pytest.fixture
def models(monkeypatch, tmp_path):
    """A site with the models, already packed. Return the addresses that were asked for."""
    asked = []

    def packed(name):
        content = io.BytesIO()
        with tarfile.open(fileobj=content, mode="w:bz2") as archive:
            archive.addfile(tarfile.TarInfo(f"{name}/tokens.txt"), io.BytesIO())
        return content.getvalue()

    files = {f"{name}.tar.bz2": packed(name) for name in (voice.LISTENER, "vits-piper-x")} | {voice.DETECTOR: b"model"}

    def download(address, file):
        asked.append(address.rsplit("/", 1)[1])
        file.write(files[asked[-1]])

    checksums = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
    monkeypatch.setattr(infra_voice, "CHECKSUMS", checksums)

    monkeypatch.setattr(infra_voice, "download", download)
    monkeypatch.setattr(config, "VOICE", "x")
    monkeypatch.setattr(voice, "available", lambda: True)
    return asked


def test_the_voice_is_downloaded_once(models):
    infra_voice.main()
    infra_voice.main()
    assert models == [voice.DETECTOR, f"{voice.LISTENER}.tar.bz2", "vits-piper-x.tar.bz2"]
    names = {path.name for path in config.VOICE_DIR.iterdir()}
    assert names == {voice.DETECTOR, voice.LISTENER, "vits-piper-x"}


def test_an_interrupted_download_leaves_nothing_behind(models, monkeypatch):
    def fail(address, file):
        file.write(b"half")
        raise httpx.ReadError("gone")

    monkeypatch.setattr(infra_voice, "download", fail)
    with pytest.raises(SystemExit, match="descarregar"):
        infra_voice.main()
    assert list(config.VOICE_DIR.iterdir()) == []


def test_a_changed_file_is_not_installed(models, monkeypatch):
    monkeypatch.setattr(infra_voice, "download", lambda address, file: file.write(b"another model"))
    with pytest.raises(SystemExit, match="não é o esperado"):
        infra_voice.main()
    assert list(config.VOICE_DIR.iterdir()) == []


def test_a_voice_without_a_checksum_is_not_downloaded(models, monkeypatch):
    monkeypatch.setattr(config, "VOICE", "unknown")
    with pytest.raises(SystemExit, match="soma de verificação"):
        infra_voice.main()
    assert "vits-piper-unknown.tar.bz2" not in models
