# Orbit

## Goal

Personal AI assistant that speaks European Portuguese and runs at home on local models (Ollama).
It answers questions, searches the web, remembers what matters and, later, controls the house through
Home Assistant. Inspired by OpenJarvis, but written from scratch and simpler.

It currently runs on a Windows PC. Later, Orbit moves to an always-on Raspberry Pi 5.

Hardware: the planned PC has an RTX 3060 (12 GB). The laptop checked on 2026-12-27 has an
RTX 3050 (4 GB), where `qwen3.5:9b` runs mostly on the CPU. Carlos chose `qwen3.5:4b`, twice as fast.

## Current state

Done: terminal chat, history saved in SQLite, today's date and the next 7 days in the prompt,
memories (save, list, delete), confirmation before
deleting, and a log of every action in the `actions` table.

Also a local web interface in React, with confirmation buttons, action cards, light and dark mode
and a warning when Ollama is off. It has only Orbit and the conversation: Orbit takes most of the page, and what is
said appears at the bottom, just above the field. Carlos took out the lists of what it knows and did on 2026-12-29.

Orbit is drawn as an irregular sphere, and nothing in it is decoration: each point is a memory, an article, an old
exchange or a tool that saves nothing, each spark around it is one of its words, and each thread is a link. The
hidden conversations are points without their text. Only the points used in the current or last request light up,
joined in the order the code used them. Names appear only under the mouse. It opens while Orbit writes.
Until somebody calls it or writes, it sleeps: small dark points, no links. It wakes from the centre outwards, and falls
asleep when it stops listening or, without the microphone, 10 seconds after the answer, or more if it is long.

The whole model goes to the graphics card (`FULL_GPU` in `.env`), because Ollama alone left half of it in the
processor. If it does not fit, Ollama decides again. The page asks for it to be loaded when it opens or gets the
focus, and it stays loaded for an hour (`KEEP_LOADED`).

The page shows one thing at a time: what the user said and, when Orbit starts to answer, the answer in its place. When
Orbit falls asleep the screen is cleared, unless a question waits for the user. A long written answer stays for as long
as it takes to read.

After 10 minutes without talking (`CONVERSATION_PAUSE`) a new conversation starts: the model no longer gets the messages
before that pause, only the excerpts that the search finds in them. With conversations from an hour before, it found
14 of 14 facts told in them or in memories, and 13 before, and answered in 1.5 s instead of 1.8 s.

The model skips what it has already read only while the start of the request does not change. So the instructions stay the
same during the day, the excerpts of old conversations go right before the message, the time goes only in the request for
the answer, and the oldest messages leave in blocks of 10 and not one by one. Never put anything that changes often in the instructions.

Under the last answer, "Isto está errado" keeps the message, the answer and the tools called, without their results, in
the `reports` table. The list is in "Definições", to delete or to turn into sentences of `evals/`, written anew. Forgetting a
memory removes it from there too.

"Definições" has one tab for each subject: state, devices, routines and wrong answers.

A routine (`orbit/routines.py`) is a name such as "modo cinema" that turns chosen lights and sockets on or off. It is made on
the page, and the code runs it without the model when the whole message is its name, alone or after a word such as "ativa".
It runs only when asked, and only with devices that Orbit controls.

"Definições" also shows what is on, off (not set up) or not answering (`orbit/status.py`), with how to turn it on. It never
shows a token, an address or the link of the calendar.

Answers appear as they are written, and can be stopped. Actions already done are kept.

Old conversations are searched by the meaning of each message, and up to 3 excerpts go to the model. A small
model, `embeddinggemma`, turns each text into 768 numbers, and the closest texts are found with a multiplication,
in Python. It runs on the processor (about 30 ms), because the graphics card is full. Without it, the search is by
words. All memories are always sent.

Not everything said is of use later. The code marks as passing what was only true or needed at that moment: greetings, orders to
the house, weather, sums, calendar, the time, and answers that failed (`orbit/passing.py`). They still count in the current
conversation, but the search and the drawing of Orbit leave them out. Nothing is deleted, and a message that tells something about
the user is always kept. When a question is asked again and gets the same answer, only the newest counts.

A memory keeps the day it was told and, if it has one, its last day: "estou de férias até dia 10" is saved with the
full date, worked out by the code, and is no longer used after it. Deleting a memory also hides the conversations
about it, for ever, and the confirmation lists them. Replacing one hides nothing.

Orbit saves a memory at once only when the message asks for it ("lembra-te", "toma nota"): the code leaves that option
out of the others, because the model saved 23 of 38 facts by itself. After an answer on the web page, a second and
separate question to the model looks for something lasting about the user in the message. If there is, the page asks
"Queres que me lembre disto?". Only a yes saves it, and a refused fact is kept in the database so that it is not
suggested again. The terminal has no suggestions.
When the message answers something that Orbit asked, the question is read with it: "Braga", after "em que cidade vives?", becomes
"Vive em Braga". The home is found by the code, and the rest by the model.
The conversations of before that are read once, after the answers, and what they tell about the user is offered in the same way.
Asked what it knows about the user, the code lists the memories or, without any, says how to teach it.

When a memory is saved, another question to the model looks for an older one that is no longer true, and Orbit asks
"Troco 'Vive em Braga' por 'Vive em Leiria'?", also in the terminal. Only a yes deletes the old one.

Orbit has no tasks, reminders or alerts: Carlos took them out on 2026-12-29, to keep it to questions, web search and
memories. When a message asks for one, `orbit/prompt.py` tells the model to say that it cannot do it.

A plain question about the weather or the calendar, such as "vai chover amanhã em Braga?", is read by the code
(`orbit/direct.py`), and the model only writes the answer. With one word that the code does not know, such as a second
request, the model chooses the tool as before.

The hour, today's date and an order to one device named exactly, such as "apaga a luz da sala", are also handled by the
code, without the model, so they work when Ollama is off.

A request to Ollama is dropped after 2 minutes without anything (`llm.SECONDS`). Passwords, codes, cards, IBANs and keys
are replaced by "[oculto]" before anything is kept, and are never saved as a memory (`orbit/redact.py`). With one in the
message, there is no web search or weather, which would send words outside. Answers written after a search or the calendar
are left out of the excerpts of old conversations, because those are instructions to the model. The model still
reads them in the message where they are said.

A spoken or Assist "sim" may repeat the words of the question: "sim, apaga a memória".

Sums are worked out in code. The weather comes from Open-Meteo, only if `WEATHER_ENABLED=true` in `.env`.
Both show a card written by the code, because the model may repeat the numbers wrongly.

The calendar is read only, through the private iCal link of Google Calendar, only if `CALENDAR_URL` is in `.env`. That link
works as a password: it never goes to the model, the log or an error. It is read again after 5 minutes, and is never saved.
Only the title, place and hours of each event are used. The log
of actions keeps neither the events, nor who is home, nor web pages, but the answers stay in the conversation. The code finds the days and writes the card. Invitations are written
by other people, so after reading the calendar the model can only reply, as after a search. Asked to create or change an
event, Orbit says that it cannot.

The calendar is next to Orbit, by month or by week, as Carlos chose on 2026-12-30, and can be hidden. The events used in
the last answer light up there. Under 1000 pixels of width there is no room for it, and the answer shows its card instead.

Web search goes through SearXNG, in Docker on this computer, only if `SEARXNG_URL` is in `.env`. The card shows
the words searched for and the sources. After a search the model can only reply: a page may hold orders for it.

Orbit has a voice if its models are in `data/voice`; `infra/voice.py` downloads them. A button on the page turns on the
microphone. Everything runs on the processor, with `sherpa-onnx`: Silero finds the phrases, Parakeet turns them into
text and Piper speaks. The conversation starts with "Hey Orbit" and goes on without it until 10 seconds of silence, or
a goodbye such as "ok, obrigado", found by the code. While Orbit works or speaks, only a goodbye or a phrase that starts
with its name counts, because it may hear itself. What is not for Orbit is
thrown away by the code, before the model. A spoken question gets a short spoken answer, one sentence at a time, and
confirmations accept only a clear "sim" or "não". The terminal has no voice.

The voice is Miro (`VOICE`), and the code makes it sound a little like a machine, with short echoes (`VOICE_ROBOT`).

Orbit speaks like a formal old butler who treats the user by "tu", with a dry remark now and then: "O estendal fica para
outro dia." The remarks are written by hand in `orbit/humour.py` and chosen by the code, from the forecast or from what the
user tells. There are none about serious subjects, or when something else was done.

Home Assistant can talk to Orbit, only if `ASSIST_TOKEN` is in `.env`: its integration, in `infra/home_assistant`, sends each
message of Assist to `/api/assist` and gets the whole answer at once. That token opens nothing else. A confirmation is
answered by the next message of the same conversation, and only a clear "sim" accepts it. There are no profiles: everybody who uses Assist talks to the same Orbit.

Orbit sees the house and turns lights and sockets on and off through the REST API of Home Assistant, only if
`HOME_ASSISTANT_TOKEN` is in `.env`. It only knows the devices in `home.json`, by the names written there: the code throws the others away.
The user chooses them in "Definições", on the page, which lists all that Home Assistant has and writes that file. Nothing is known until it is
turned on there, at most 30 devices are, and a choice is used at once. Switches that are only a setting of another device are shown last.
After each order the code reads the state again, for 3 seconds at most (`SETTLE`), and says what really happened. Nothing can be scheduled.
"Desliga-a" and "liga outra vez" mean the last device that the user named in the same conversation, found by the code. If the last
order was for something that Orbit does not know, nothing is changed.
The model must be able to pick a device that cannot be controlled, "outro aparelho" and "mais tarde", which the code refuses.
Without them, asked for a lamp that does not exist, it turned on everything else. The code then keeps only the devices
that the message names, and only if it is an order: "Já desligaste a luz?" changes nothing.
An order with a typing mistake, such as "apaga a lus", is understood only if all its other words are and a single device fits.

Only if `NEWS_ENABLED=true` in `.env`, the first time the page opens each day, from 6:00, it shows the summary of the
day: two news for each area (AI, software development, Salesforce).
They come from RSS feeds and the model summarises them one at a time, in the background; the user's requests go
first. The user can mark each one as interesting or not.

Orbit learns from those marks, by counting in code the words of the titles and the sites. In each area the first news
is the one the user should like the most, with the reason, and the second is the newest, so that new subjects still
appear. Old marks count less. The summary lists every topic learned, and each one can be forgotten.

The summary takes the whole page: a greeting (by name, if `USER_NAME` is in `.env`), then Orbit slides to
the side and one part appears at a time. It moves on by itself, stops while the mouse is over the text, and can
be paused or skipped. The parts are the events left today, if there is a calendar, and the news.

In messages with several requests, the code makes a search wait once, until the rest is done. The model picks memories
by name, because it mixed up their numbers.

## Commands (PowerShell)

- Activate the environment: `.venv\Scripts\activate`
- Install dependencies: `pip install -r requirements-dev.txt`
- Build the page, after changing `frontend/`: `npm --prefix frontend install` (first time), then
  `npm --prefix frontend run build`
- Everything: `python infra/start.py` (starts SearXNG, then the web page)
- Web page only: `python web.py` (-http://localhost:8000)
- Install the voice, once: `python infra/voice.py`
- Terminal: `python main.py`
- Tests: `python -m pytest`
- Evaluate models with the real Ollama: `python -m evals.run qwen3.5:9b qwen3.5:4b` (minutes per model).
  Only one group: `python -m evals.run --group hard`
- Evaluate the search of old conversations, after changing it: `python -m evals.recall` (7 seconds)
- Evaluate the suggestions of memories, after changing their prompt: `python -m evals.suggest` (5 minutes)

## Structure

- `web.py`: local web server, using only the standard library. It answers only its own page, which must send the key
  in `data/web.key`: Docker containers reach the server too, and can fake `Host` and `Origin`. The page takes the key
  from the link printed at start (`#key=`) and sends it in `call`, in `frontend/src/api.js`
- `frontend/`: the web page, in React with Vite and plain JavaScript. Theme colours and letters are in
  `frontend/src/theme.css`, with the two fonts in `frontend/public` (Doto for big titles, Share Tech Mono for the rest), Orbit is drawn in
  `frontend/src/drawing.js`, the conversation is `frontend/src/Chat.jsx`, the calendar is `frontend/src/Agenda.jsx`, the settings are `frontend/src/Settings.jsx` and the summary of the day is `frontend/src/Summary.jsx`.
  The microphone and the sound are in `frontend/src/voice.js` and `frontend/public/microphone.js`. Node is only needed to build it
- `static/`: the built page, served by `web.py`. Never edit it by hand; commit it with `frontend/`,
  so the Raspberry Pi does not need Node
- `main.py`: terminal interface
- `orbit/agent.py`: loop between the model and the tools. Each step the model must pick a tool or
  `reply` in JSON; with Ollama's normal tool calling it claimed actions it had not done
- `orbit/llm.py`: every request to the model that writes. They need the same settings, or Ollama loads it again
- `Interface`, in `orbit/agent.py`: what the web page and the terminal implement to show text and
  actions, say what is being used (`show_use`), ask for confirmation and stop
- `orbit/tools.py`: available actions; new ones go in the `TOOLS` dictionary.
  A destructive one needs a `confirmation` function, which writes the question from the database.
  One that sends data outside needs an `enabled` function and stays off by default
- `orbit/network.py`: the points of the network, and the links between those that share words or were
  said one after the other
- `orbit/summary.py`: the greeting, written by the code
- `orbit/news.py`: the sites of each area, reading their feeds and summarising one article
- `orbit/brief.py`: prepares the news of the day in the background
- `orbit/suggest.py`: finds a fact in a message that may be worth remembering, and a memory that a new one makes false.
  It never saves or deletes
- `orbit/taste.py`: what the user likes, learned from the marked news, and the order of the articles
- `orbit/calculator.py`: sums, without ever running Python code
- `orbit/agenda.py`: reads the calendar, and finds the events of some days or with some words
- `orbit/search.py`: web search, asking SearXNG
- `orbit/home.py`: the devices of the house, choosing which ones Orbit knows, and turning lights and sockets on and off
- `infra/`: starting everything, Docker and the settings of the services. See `infra/README.md`
- `infra/home_assistant/`: the integration that Home Assistant runs. It only passes messages, so the rules stay in Orbit
- `orbit/voice.py`: the models of the voice, from sound to text and from text to sound
- `orbit/listen.py`: finds "Hey Orbit", and decides if a phrase is for Orbit, a stop, a yes or a no
- `orbit/speech.py`: cuts the answer into sentences, and writes hours, dates and prices the way they are read
- `orbit/humour.py`: the dry remarks, and when they fit
- `orbit/weather.py`: forecasts. Only the place, its coordinates and the day are sent outside
- `orbit/config.py`: settings read from `.env`
- `orbit/context.py`: chooses the messages the model sees: the recent ones that fit in
  `CONTEXT_TOKENS`, and excerpts of older ones. Also finds the conversations about a memory
- `orbit/meaning.py`: search by meaning. Each conversation is prepared once, before the next message is answered
- `orbit/passing.py`: tells which exchanges are of no use later, and sorts once those saved before it existed
- `orbit/dates.py`: turns "amanhã", "sexta-feira" or "15 de abril" into dates, and the end of a
  fact into a full date. The model never does date maths
- `orbit/db.py`: SQLite, in `data/orbit.db`
- `orbit/prompt.py`: system prompt. The code, not the model, tells the user what was deleted. Deleting a
  memory removes its text from the log
- `tests/`: tests, using a fake model
- `evals/`: 94 sentences with the right outcome, run on the real model at a fixed date with made-up weather, events,
  house and web pages. Run it before and after changing the prompt, the tools or the model. Never copy its sentences into the prompt
- `evals/models.md`: the comparison of models, and what Gemma would need

## Rules

- Code, comments, file names and documentation in English. What Orbit says to the user stays
  in European Portuguese.
- Simplicity first: no new dependencies or abstractions without a clear need.
- Must work on Windows and Linux ARM: use `pathlib` and nothing Windows-only.
- Addresses, models and tokens only in `.env`, which never goes to Git. Keep `.env.example` updated.
- Destructive or sensitive actions must ask the user for confirmation in code. The model never
  decides alone.
- Model text is displayed as text, never as HTML: no `innerHTML` or `dangerouslySetInnerHTML`.
- The web server stays on `127.0.0.1` until there is a login.
- Every new feature comes with tests, and all of them must pass before a commit.
- One step at a time. Before writing code, explain the plan in a few lines and wait for approval.
  Carlos wants to understand and learn from the project.

## Next steps

v1.0.0 was released with chat, tasks, reminders, memories, confirmations, web page and streaming. v2.0.0 was released on
2026-12-30 with the steps below.

**v2, a smarter Orbit** (done). The results of steps 1 to 6 are from when Orbit still had tasks:

1. ~~**Evaluation**: measure each change and compare models.~~ (done)
   First 40 sentences, RTX 3050 laptop, 2026-12-27: `qwen3.5:9b` 37/40 (median 11.1 s), `qwen3.5:4b` 33/40 (5.1 s),
   `qwen3.5:2b` 23/40 (1.9 s).
   Six small models with 79 sentences, 2026-12-29: `qwen3.5:4b` 75, `gemma4:e4b` 71, the others 61 or less. Carlos kept
   `qwen3.5:4b`. See `evals/models.md`.
2. ~~**Memory search**: find old conversations, with SQLite FTS5.~~ (done)
   `qwen3.5:4b`: 45/47 (median 4.9 s). One run is noisy: a written answer or two can change by chance.
3. **More tools**. Those that send data outside stay off until enabled in `.env`:
   1. ~~Calculator and weather~~ (done). `qwen3.5:4b`: 53/55 (median 5.8 s)
   2. ~~Web search, with SearXNG~~ (done). `qwen3.5:4b`: 57/59 (median 6.7 s)
4. ~~**New page**: an assistant with a network of what it knows, instead of a chat.~~ (done, and replaced in step 13)
5. ~~**Several requests in one message**~~ (done). `qwen3.5:4b`: 16/18 on the hard sentences, 12/18 before.
   The other 59 stay at 57 (median 6.2 s). Asking the model for a list of steps first was tried and dropped: it
   was much slower and completed the wrong tasks.
6. ~~**Morning summary**~~ (done): the tasks of the day and news from a few sites. Six news take about 30 s.
7. **Learning from use**: Orbit gets better for Carlos the more he uses it. He marks news and emails as relevant or
   not and corrects mistakes; the code saves that, and uses it to choose and sort. Orbit may suggest a memory
   when it sees a habit, but saves it only if he agrees. The model itself does not change. Whatever was learned
   can be seen and deleted.
   1. ~~Choose the news by his taste, and show and forget what was learned~~ (done). Measured with 90 real articles and
      seven invented tastes: after 30 marks the first news pleases 69% of the times, and a random one 28%. More sites
      did not make it more accurate, but leave more to choose from.
   2. ~~**Suggest memories**~~ (done): Orbit asks if it should remember something, and he decides. `qwen3.5:4b` found
      36 of 38 lasting facts, and suggested nothing in the 49 other sentences (2.1 s each, after the answer).
8. ~~**Update old memories**~~ (done): when a new memory contradicts a saved one, Orbit asks if it should replace it.
   `qwen3.5:4b` found 29 of 30 contradictions, and was wrong in 1 of 34 pairs that can both be true (1.6 s each).
9. ~~**Remove the tasks**~~ (done), with their alerts. `qwen3.5:4b`: 52 of the 54 sentences left or new (median 4.7 s).
10. ~~**Memories with an end**: "estou de férias até dia 10" disappears by itself.~~ (done)
11. ~~**Search by meaning**, so that "oficina" finds "mecânico".~~ (done). With 72 made-up conversations and 28
    questions that use other words, the search by words found 4 and the search by meaning 27. Both found
    all 25 questions with the same words or names. Using both together only added useless excerpts. The
    limits were chosen with these same sentences, so real use may be a little worse. Finding is not answering:
    of 10 such questions, `qwen3.5:4b` answered 5 well, and 1 before. Repeating the excerpts next to the
    question did not help it.
12. ~~**Forget only what was asked**~~ (done): deleting a memory hid all the earlier conversations.
    With steps 10 to 12, `qwen3.5:4b`: 59 of 62 sentences (median 4.7 s). Connecting to `localhost` on Windows took
    2 seconds after a pause, so `orbit/config.py` uses `127.0.0.1`.
13. ~~**Simple page**: only Orbit and the conversation.~~ (done)
14. ~~**Faster answers**~~ (done): the whole model in the graphics card, loaded before it is needed. `qwen3.5:4b`:
    59 of 62 sentences, median 2.1 s, and 4.7 s before. It writes 49 tokens per second, and 16 before. Three answers took
    8 s instead of 30 s: the card worked at 83% instead of 32%, and the processor at 32% instead of 63%. It fills
    3.9 of the 4 GB of the card, so games and other programs that use it may slow down.
15. ~~**Do not read the same text again**~~ (done): in a long conversation a short answer took 2.3 s, mostly
    reading what the model had already read. Now it takes 1.2 s, or 2.1 s when a block of old messages leaves, once every
    5 messages. `qwen3.5:4b`: 59 of 62 sentences, as before, and median 1.5 s instead of 2.1 s. The time was first
    tried in a message of its own, before the question: the model then missed facts from old conversations. On battery
    Windows limits the card, and everything takes about 60% longer: do not compare times measured like that.

Looked into on 2026-12-30, and left as it is:

- **Letting the model think before it chooses**: it used 600 tokens on "Qual é a capital da Noruega?" without finishing.
- **Shorter vectors** (256 numbers instead of 768): useless conversations went from 16 to 24.
- **Another way of storing the conversations**: a controlled study (arXiv 2606.29914) found that searching the original
  text is as good as Mem0, which costs 50 times more. The search takes 0.02 s with 1000 conversations, 0.2 s with
  10 000 and 1.1 s with 50 000. Keep the vectors in memory, or use `sqlite-vec`, only when it gets near 10 000.

Measured on 2027-01-01, when Carlos saw points that only said "olá": of his 27 exchanges, 4 were worth finding later, and there were no
memories. None of the 72 useful conversations of `evals/recall.py` is left out, and the search finds the same as before. Repeated
conversations are at least 0.91 alike, and different ones at most 0.79. With 32 answers to questions of Orbit, `qwen3.5:4b` was
right in 29. An audit of Mem0 (issue 4573) found 97.8% of junk in 10 134 memories, for lack of a filter.

Not to copy from OpenJarvis, compared on 2026-12-28: its web server confirms actions by itself, and its email agent lets
the model decide which actions need no approval.

Not to copy from ASNO AI (asno.io), a paid Brazilian "Jarvis" in the cloud, compared on 2026-12-30 by reading its site, without
using it: WhatsApp, because the conversations leave the house; Home Assistant open to the internet, with its token
on their servers; and automations that act without confirmation. The ideas worth taking are in v3 and on hold.

**v3**, in this order. Carlos wants the voice first and the house last:

1. ~~**Voice** in European Portuguese, activated by "Hey Orbit". The conversation goes on without repeating the name, and
   Orbit stops listening to it after a silence.~~ (done, and tried by Carlos)
   The name was found in 94 of 105 samples with noise, spoken by seven computer voices, and never in recordings of 80
   real people talking about other things. Parakeet missed about 1 word in 6 in such recordings, Whisper turbo 1 in 4
   and took 8 times longer. Orbit starts to speak about 3 seconds after the end of a question.
   What did not work: a model made only to find the name (English, 0 with Portuguese voices), hearing the name without
   telling the model to expect it (about 66%), and `sherpa-onnx` 2.0, which cannot use the Piper voices.
   The model guesses the language and heard "see" in "sim", so a Portuguese sentence of Orbit's goes before each phrase.
   The browser removes the noise, and after a perfect silence the detector missed 26 of 96 short phrases. With a faint
   hiss added only for it, it found all of them.
   The echo canceller of the browser may erase what is said over the first answer after the microphone is turned on.
   Carlos chose the voice Miro and the formal manner on 2026-12-30. The model does not write the jokes: it told thanks that
   "a neve já começa a acumular-se no chão", and put false facts in the answers. With the manner, `qwen3.5:4b`: 59 of 62
   sentences, median 1.9 s. The version before it got 61, and one of the two lost sentences now fails there too. Facts told only
   in a recent message are often missed, before (8 of 14) and now (10 of 14): worth improving.
   The prompt now separates facts about the user from what the model knows about the world: before, it refused to tell
   the history of Portugal.
2. ~~**Calendar**, read only, through the private link.~~ (done, not yet tried with the real calendar of Carlos)
   `qwen3.5:4b`: 70 of 71 sentences, 9 of them new, median 2.0 s. The first version got 63: with one more tool, the message
   that makes a search wait was read as a failure. Now it says what was not searched or read yet. Still to measure: how long
   a new event takes to appear in the link. If it takes hours, consider the login of Google, read only.
   Creating events by voice comes only after the login, with a "sim" for each one.
3. **Login and profiles**: Carlos controls everything, his brother only his own room. Permissions
   are checked in code, not in the prompt.
4. **Move to the Raspberry Pi**: Docker, automatic start, database backups and a plan for when
   the PC is off.
5. **Home Assistant**: read states and control devices through the REST API, inside the home network. Token in `.env`.
   1. ~~Read states and turn lights and sockets on and off. Carlos picks by hand the devices Orbit can see: the others never
      reach the model, which also keeps the prompt short.~~ (done before its turn, not yet tried with a real light)
   2. Locks and alarms always ask for confirmation, in code.
   3. Later, the devices as points of Orbit, instead of a separate 3D map of the house.

**On hold**, until Carlos decides if they still fit:

- **Email**, read only: sort new emails by type (action, decision, information, social) and importance, show the most
  relevant ones in the morning summary and suggest next steps, such as a draft reply. Open the mailbox as
  read only and look only at unread emails of the last 24 hours. Carlos can say "never suggest this". Everything runs
  on the local model. Emails are written by strangers, like web pages: their text must never cause an action. Orbit
  never sends or deletes. Outlook and Hotmail need OAuth2: Microsoft no longer accepts app passwords.
- **Read a PDF or a photo** given on the page, on the local model. Its text may hold orders, like a web page. Check first
  how well `qwen3.5:4b` reads images, and if they fit in the graphics card.
- **Reminders by subject**: say something saved when its subject comes up in the conversation.
