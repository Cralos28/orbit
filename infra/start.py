"""Start everything: the services in compose.yml, if they are used, and the web page."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import web  # noqa: E402
from orbit import config  # noqa: E402

COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "infra/compose.yml"]


def start_services():
    """Start SearXNG if web search is on. Orbit works without it, so a failure only warns."""
    if not config.SEARXNG_URL:
        return
    print("A arrancar a pesquisa na web...")
    try:
        subprocess.run([*COMPOSE, "up", "-d"], cwd=ROOT, check=True)
    except (OSError, subprocess.CalledProcessError):
        print("A pesquisa na web não arrancou. Confirma que o Docker está aberto.")
        print("O resto do Orbit funciona na mesma.")


if __name__ == "__main__":
    start_services()
    web.main()
