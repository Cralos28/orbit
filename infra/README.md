# Infrastructure

What Orbit needs around it. The application itself is in the folder above.

- `start.py`: starts the services and then the web page
- `voice.py`: downloads the models of the voice to `data/voice`
- `compose.yml`: the services, in Docker
- `searxng/settings.yml`: settings of the search engine
- `home_assistant/`: the integration that lets Home Assistant talk to Orbit

Run these from the main folder:

| To | Command |
|---|---|
| Start everything | `python infra/start.py` |
| Install the voice | `python infra/voice.py` |
| See the services | `docker compose --env-file .env -f infra/compose.yml ps` |
| See their messages | `docker compose --env-file .env -f infra/compose.yml logs` |
| Update SearXNG | `docker pull searxng/searxng:latest`, put its digest (`docker image inspect searxng/searxng:latest`) in `compose.yml`, then start again |
| Stop them | `docker compose --env-file .env -f infra/compose.yml down` |

Ctrl+C stops the web page only. The services keep running, and come back when Docker starts.

## Talk to Orbit from Home Assistant

Orbit becomes an agent that Assist can talk to. Tested with Home Assistant 2026.12 in Docker Desktop, on the same computer.

1. In `.env`, set `ASSIST_TOKEN` to any long random text, and restart Orbit.
2. Copy `home_assistant/custom_components/orbit` to the folder `custom_components` of the settings of Home Assistant,
   and restart it.
3. In Home Assistant, open Settings, "Devices & services", "Add integration" and choose Orbit. Paste the token.
4. In Settings, "Voice assistants", choose Orbit as the conversation agent. With "Prefer handling commands locally",
   Home Assistant does simple commands such as "acende a luz" by itself, and Orbit gets the rest.

When Orbit asks before deleting, answer "sim" or "não" in the same conversation, within a minute. Anything else means no.
The cards and the suggestions of memories appear only on the page of Orbit. Orbit still listens only on this computer:
the phone talks to Home Assistant, and Home Assistant to Orbit.

## Let Orbit see and control the house

This works on the page, by voice and in Assist.

1. In Home Assistant, open your profile, Security, "Long-lived access tokens" and create one. Treat it like a password:
   whoever has it can control the house.
2. In `.env`, paste it in `HOME_ASSISTANT_TOKEN`, and check `HOME_ASSISTANT_URL`.
3. Restart Orbit.
4. On its page, open "Definições", turn on the devices Orbit may know and give each one the name you use. The fewer, the
   better. The choices are saved in `home.json`, which can also be written by hand, as in `home.example.json`.

Orbit turns on and off only what starts with `light.` or `switch.`, without asking. It can only read the others. Do not
choose a socket that is dangerous to turn on or off by mistake.

## Web search

1. Install Docker (Docker Desktop on Windows) and open it.
2. In `.env`, set `SEARXNG_URL=http://127.0.0.1:8888` and `SEARXNG_SECRET` to any long random text.
   This writes one: `python -c "import secrets; print(secrets.token_hex(32))"`
3. Run `python infra/start.py`.

SearXNG only accepts connections from this computer. It sends the words searched for to outside
search engines, which see the address of your internet connection. They sometimes refuse searches.
