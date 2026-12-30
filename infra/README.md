# Infrastructure

What Orbit needs around it. The application itself is in the folder above.

- `start.py`: starts the services and then the web page
- `voice.py`: downloads the models of the voice to `data/voice`
- `compose.yml`: the services, in Docker
- `searxng/settings.yml`: settings of the search engine

Run these from the main folder:

| To | Command |
|---|---|
| Start everything | `python infra/start.py` |
| Install the voice | `python infra/voice.py` |
| See the services | `docker compose --env-file .env -f infra/compose.yml ps` |
| See their messages | `docker compose --env-file .env -f infra/compose.yml logs` |
| Update them | `docker compose --env-file .env -f infra/compose.yml pull`, then start again |
| Stop them | `docker compose --env-file .env -f infra/compose.yml down` |

Ctrl+C stops the web page only. The services keep running, and come back when Docker starts.

## Web search

1. Install Docker (Docker Desktop on Windows) and open it.
2. In `.env`, set `SEARXNG_URL=http://127.0.0.1:8888` and `SEARXNG_SECRET` to any long random text.
   This writes one: `python -c "import secrets; print(secrets.token_hex(32))"`
3. Run `python infra/start.py`.

SearXNG only accepts connections from this computer. It sends the words searched for to outside
search engines, which see the address of your internet connection. They sometimes refuse searches.
