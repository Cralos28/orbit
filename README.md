# Orbit

A personal AI assistant that speaks European Portuguese and runs at home, on local models through
[Ollama](https://ollama.com). Your conversations and memories stay in a SQLite file on your
computer. Only the weather, web search, news and calendar, all off by default, go outside.

## What it does

- Chats in European Portuguese, in the browser or the terminal. Answers appear as they are written
  and can be stopped.
- Draws what it keeps: each point is a memory, an article or an old conversation, and each spark is one of its
  words. It sleeps until you call it or write, and then the ones it uses to answer light up.
- Remembers facts you ask it to remember, and forgets them when you ask. On the web page, it also asks
  if it should remember something lasting you mention. It never saves it without your yes.
  When a new fact contradicts an old one, it asks if it should replace it.
  A fact with an end, such as "estou de férias até dia 10", leaves by itself after that day.
- Shows only your last message or its answer. After 10 minutes without talking, a new conversation starts
  (`CONVERSATION_PAUSE` in `.env`).
- Finds what you said in old conversations when it matters for your question, even if you now use other
  words.
- Works out sums, and if you turn them on, tells the weather and searches the web, showing its sources.
- If you give it the private link of your Google Calendar, shows it next to Orbit, by month or by week, and answers
  questions about it. It only reads: it cannot create, change or delete events.
- If you turn it on, shows a summary in the morning with news about AI, software development and
  Salesforce, in Portuguese.
- If you install its voice, listens and speaks. Say "Hey Orbit" and ask. What it hears never leaves your computer.
- If you connect it to Home Assistant, answers in Assist, also on the phone. It can also see the
  devices you choose and turn lights and sockets on and off.
- Always asks before deleting, and logs every action. Forgetting a fact also hides the conversations
  about it, and the question lists them.

## Setup

You need Python 3.12 and Ollama. The default model, `qwen3.5:4b`, runs on a graphics card
with 4 GB of memory. `qwen3.5:9b` is slower there, but makes fewer mistakes. `embeddinggemma` finds
old conversations by their meaning. It uses the processor and about 700 MB of memory, and Orbit also
works without it.

```
ollama pull qwen3.5:4b
ollama pull embeddinggemma
git clone https://github.com/Cralos28/orbit.git
cd orbit
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python web.py
```

On Linux, activate with `source .venv/bin/activate`. Orbit has only been tested on Windows so far.

Then open the link that it prints, such as `http://localhost:8000/#key=...`. It is needed once in each browser: the page
keeps the key, and without it the server gives nothing. The key is in `data/web.key`: delete that file and restart
to change it. For the terminal version, run `python main.py`.

To change the model or the port, copy `.env.example` to `.env` and edit it.

For the weather, set `WEATHER_ENABLED=true` there, and your town in `HOME_PLACE` if you like. Orbit
then sends the name of the place, its coordinates and the day to [Open-Meteo](https://open-meteo.com),
which provides the data under CC BY 4.0.

For the news, set `NEWS_ENABLED=true`. Orbit then asks a few sites for their latest articles, once a day.
The sites are in `orbit/news.py`.
Mark each one as interesting or not, and Orbit chooses the next ones by your taste. The page shows what it learned,
and you can make it forget any topic.

For the calendar, open Google Calendar on a computer, then Settings, the name of your calendar and "Integrate calendar".
Copy the "Secret address in iCal format" to `CALENDAR_URL` in `.env`, and restart Orbit. Treat this link like a password:
whoever has it can read your calendar. "Reset", in the same place in Google, makes the old link stop working. Orbit asks
Google for the calendar at most once every 5 minutes, and does not save it. Google may take a while to put a new event in
this link. Links of other calendars in the iCal format should work too, but were not tried.

Web search uses [SearXNG](https://docs.searxng.org) in Docker, on your computer. See
[infra/README.md](infra/README.md). After that, `python infra/start.py` starts everything.

To talk to Orbit from Home Assistant, or let it see and control the house, see [infra/README.md](infra/README.md).

## Voice

```
python infra/voice.py
```

This downloads the models once: about 550 MB, and 720 MB on the disk. Restart Orbit and press the microphone on
the page. Use Edge or Chrome. The browser asks for the microphone the first time.

- Say "Hey Orbit" and your question, together or after the sound. Then go on talking without the name.
  After 10 seconds of silence Orbit waits for its name again.
- "Ok, obrigado", "é tudo" or "até logo" ends the conversation at once, with a short sound.
- "Orbit, para" stops an answer. While Orbit speaks, only its name or a goodbye interrupts it.
- When Orbit asks something, such as before deleting, answer "sim" or "não".
- What is said before the name is turned into text on your computer, only to look for the name, and thrown away.

The voice uses the processor and up to 2 GB of memory, and very little while it waits. Change it with `VOICE` in `.env`,
and how much it sounds like a machine with `VOICE_ROBOT`, from 0 (a person) to 1. Restart Orbit after changing them.
Speech is recognised by [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) (CC BY 4.0) and spoken by
[Piper](https://github.com/OHF-Voice/piper1-gpl) voices, through [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx).
The voices Dii and Miro are for non-commercial use only (CC BY-NC 4.0 family); `pt_PT-tugao-medium` is free of
restrictions (CC0), but less clear.

## Speed

Orbit puts the whole model in the graphics card and keeps it there for an hour after the last use. With
`qwen3.5:4b` this fills a card of 4 GB. If games or other programs become slow, set `FULL_GPU=false` or a
shorter `KEEP_LOADED` in `.env`. Set `FULL_GPU=false` too for a model bigger than your card.

## Limits

- There is no login, so the web server only accepts connections from the same computer.
- With Home Assistant connected, everybody who can use its Assist talks to the same Orbit, with your memories and calendar.
- Orbit does not know who is speaking. After its name, anybody in the room can answer it, the television too.
- There are no tasks or reminders. Orbit says so when you ask for one.
- The model can misunderstand a request. Check the action cards, which show what was really done.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
```

The page is written in React, in `frontend/`. After changing it, run `npm --prefix frontend install`
once and `npm --prefix frontend run build`. It needs Node 22.12 or newer. The built page in `static/` is committed, so Node is not
needed to run Orbit.
