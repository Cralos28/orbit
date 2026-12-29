# Orbit

A personal AI assistant that speaks European Portuguese and runs at home, on local models through
[Ollama](https://ollama.com). Your conversations, tasks and memories stay in a SQLite file on your
computer. Only the weather, web search and news, all off by default, go outside.

## What it does

- Chats in European Portuguese, in the browser or the terminal. Answers appear as they are written
  and can be stopped.
- Shows your tasks, memories and old conversations as a network, and lights up the ones it uses to answer.
- Creates, lists, completes, reopens and deletes tasks, with dates and times said naturally:
  "lembra-me na sexta às três e meia".
- Shows an alert when a task is due, while the web page is open.
- Remembers facts you ask it to remember, and forgets them when you ask. On the web page, it also asks
  if it should remember something lasting you mention. It never saves it without your yes.
  When a new fact contradicts an old one, it asks if it should replace it.
- Finds what you said in old conversations when it matters for your question.
- Works out sums, and if you turn them on, tells the weather and searches the web, showing its sources.
- Shows a summary of the day in the morning, with your tasks and, if you turn them on, news about AI,
  software development and Salesforce, summarised in Portuguese.
- Always asks before deleting, and logs every action.

## Setup

You need Python 3.12 and Ollama. The default model, `qwen3.5:4b`, runs on a graphics card
with 4 GB of memory. `qwen3.5:9b` is slower there, but makes fewer mistakes.

```
ollama pull qwen3.5:4b
git clone https://github.com/Cralos28/orbit.git
cd orbit
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python web.py
```

On Linux, activate with `source .venv/bin/activate`. Orbit has only been tested on Windows so far.

Then open http://localhost:8000. For the terminal version, run `python main.py`.

To change the model, port or reminder time, copy `.env.example` to `.env` and edit it.

For the weather, set `WEATHER_ENABLED=true` there, and your town in `HOME_PLACE` if you like. Orbit
then sends the name of the place, its coordinates and the day to [Open-Meteo](https://open-meteo.com),
which provides the data under CC BY 4.0.

For the news, set `NEWS_ENABLED=true`. Orbit then asks a few sites for their latest articles, once a day.
The sites are in `orbit/news.py`.
Mark each one as interesting or not, and Orbit chooses the next ones by your taste. The page shows what it learned,
and you can make it forget any topic.

Web search uses [SearXNG](https://docs.searxng.org) in Docker, on your computer. See
[infra/README.md](infra/README.md). After that, `python infra/start.py` starts everything.

## Limits

- There is no login, so the web server only accepts connections from the same computer.
- Alerts are not shown while the page is closed. They appear the next time you open it.
- The model can misunderstand a request. Check the action cards, which show what was really done.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
```

The page is written in React, in `frontend/`. After changing it, run `npm --prefix frontend install`
once and `npm --prefix frontend run build`. The built page in `static/` is committed, so Node is not
needed to run Orbit.
