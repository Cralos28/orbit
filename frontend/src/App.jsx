import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { dayOf, request, stream } from "./api.js";
import Agenda from "./Agenda.jsx";
import { doingOf } from "./capabilities.js";
import Chat from "./Chat.jsx";
import Network from "./Network.jsx";
import Settings from "./Settings.jsx";
import { recall, remember } from "./storage.js";
import Summary from "./Summary.jsx";
import Voice from "./voice.js";

const HEALTH_INTERVAL = 30_000;
const BRIEF_INTERVAL = 2_000;
const BRIEF_HOUR = 6; // The summary of the day is not shown before this.
const REST = 10_000; // Orbit falls asleep this long after a written answer, or later if it is long.
const READING = 70; // Milliseconds to read each letter, without hurry.
const LEFT_OPEN = 60_000; // After this, somebody may not be looking at the page.
const EMPTY = {
  hello: "",
  topics: [],
  network: { points: [], links: [] },
  capabilities: [],
};
const NOTHING = { answer: "", trail: [] };
const ASLEEP = { awake: false, speaking: false };
const NO_CARDS = [];
const NO_NEWS = { news: [], working: false, notes: [] };

export default function App() {
  const [saved, setSaved] = useState(EMPTY); // What is in the database.
  // The last request: { question, cards, reply, failed }. It leaves the screen when Orbit falls asleep.
  const [shown, setShown] = useState(null);
  const [turn, setTurn] = useState(NOTHING); // What is being written, and the path of the last request.
  const [confirmation, setConfirmation] = useState(null);
  // loading, idle, thinking, stopping or confirming
  const [status, setStatus] = useState("loading");
  const [problem, setProblem] = useState(null);
  const [theme, setTheme] = useState(() => (recall("theme") === "light" ? "light" : "dark"));
  const [brief, setBrief] = useState(NO_NEWS); // The news of the day.
  const [agendaOpen, setAgendaOpen] = useState(() => recall("agenda") !== "closed");
  const [text, setText] = useState("");
  const [greeted, setGreeted] = useState(false); // The user already spoke, so the greeting is over.
  const [now, setNow] = useState(() => new Date());
  const [summary, setSummary] = useState(null); // Its settings, while it is open.
  const [summaryTrail, setSummaryTrail] = useState([]);
  const [choosing, setChoosing] = useState(false); // The settings are open.
  const [suggestion, setSuggestion] = useState(null); // A fact to remember, or a memory to replace.
  const [voice, setVoice] = useState(null); // The microphone and the voice, while they are on.
  const [hearing, setHearing] = useState(null); // What the server hears, or null until it is ready.
  const [speaking, setSpeaking] = useState(false); // Orbit is speaking.
  const [awake, setAwake] = useState(false); // Orbit sleeps until somebody calls it or writes.
  const [voiceProblem, setVoiceProblem] = useState(null);
  const aloud = useRef(false); // The last request was spoken, so the answer is too.
  const waiting = useRef(null); // What was asked while Orbit was still stopping.
  const page = useRef({}); // The current functions, for the voice, which lives longer than one drawing.
  const latest = useRef(0); // Tells apart the suggestions of older messages.
  const input = useRef(null);
  const slot = useRef(null); // Where the network is drawn.

  const loadState = useCallback(async () => {
    const state = await request("/api/state");
    if (state.error) setProblem(state.error);
    else setSaved(state);
    return state;
  }, []);

  const checkHealth = useCallback(async () => {
    const result = await request("/api/health");
    setProblem(result.error ?? result.problem);
  }, []);

  useEffect(() => {
    loadState().then(() => setStatus("idle"));
  }, [loadState]);

  useEffect(() => {
    // Whoever comes to the page is about to write, so the model starts to load.
    function arrive() {
      checkHealth();
      request("/api/wake", {});
    }
    arrive();
    const timer = setInterval(checkHealth, HEALTH_INTERVAL);
    const clock = setInterval(() => setNow(new Date()), 5_000);
    window.addEventListener("focus", arrive);
    return () => {
      clearInterval(timer);
      clearInterval(clock);
      window.removeEventListener("focus", arrive);
    };
  }, [checkHealth]);

  // Before the other effects, because the network reads its colours from the page.
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    remember("theme", theme);
  }, [theme]);

  useEffect(() => {
    if (status === "idle" && !summary) input.current.focus();
  }, [status, summary]);

  const showSummary = useCallback(
    async (alone) => {
      const [state, result] = await Promise.all([loadState(), request("/api/brief", {})]);
      if (!result.error) setBrief(result);
      if (state.error) return;
      setSummary({ wait: alone && performance.now() > LEFT_OPEN });
    },
    [loadState]
  );

  // Show the summary the first time each day, also when the page was left open during the night.
  const hasNews = saved.capabilities.includes("news"); // Without news there is nothing to show.
  const hasAgenda = saved.capabilities.includes("calendar");
  const hasSummary = hasNews || hasAgenda;
  const today = hasSummary && now.getHours() >= BRIEF_HOUR ? dayOf(now) : null;
  useEffect(() => {
    if (status !== "idle" || !today || recall("summary") === today) return;
    remember("summary", today);
    showSummary(true);
  }, [status, today, showSummary]);

  useEffect(() => {
    if (!brief.working) return;
    const timer = setInterval(async () => {
      const result = await request("/api/brief");
      if (!result.error) setBrief(result);
    }, BRIEF_INTERVAL);
    return () => clearInterval(timer);
  }, [brief.working]);

  // Each article is a new point in the network.
  useEffect(() => {
    if (brief.news.length) loadState();
  }, [brief.news.length, loadState]);

  const listening = Boolean(hearing);
  const active =
    Boolean(summary || speaking || text || hearing?.awake) || (status !== "idle" && status !== "loading");
  useEffect(() => {
    if (active) return setAwake(true);
    // With the microphone, the silence was already waited for. A written answer may still be being read.
    const heard = listening && (aloud.current || !shown);
    const rest = heard ? 0 : Math.max(REST, (shown?.reply?.length ?? 0) * READING);
    const timer = setTimeout(() => setAwake(false), rest);
    return () => clearTimeout(timer);
  }, [active, listening, shown]);

  // A question that waits for the user stays, with the answer it is about.
  useEffect(() => {
    if (!awake && !active && !suggestion) setShown(null);
  }, [awake, active, suggestion]);

  async function rate(id, interesting) {
    const result = await request("/api/news", { id, interesting });
    if (!result.error) setBrief(result);
    loadState(); // Show what was learned from it.
  }

  // After the answer, so that it is never delayed.
  async function lookForMemory() {
    const asked = ++latest.current;
    const { suggestion } = await request("/api/suggestion", {});
    if (!suggestion || asked !== latest.current) return;
    setSuggestion(suggestion);
    say(
      suggestion.replaces
        ? `Troco “${suggestion.replaces}” por “${suggestion.fact}”?`
        : `Queres que me lembre disto? ${suggestion.fact}`
    );
  }

  async function answerSuggestion(accepted) {
    setSuggestion(null);
    const state = await request("/api/suggestion/answer", { id: suggestion.id, accepted });
    if (state.error) return;
    setSaved(state);
    say(!accepted ? "Está bem." : suggestion.replaces ? "Já troquei." : "Fica guardado.");
    // The new memory may make an older one false.
    if (accepted && !suggestion.replaces) lookForMemory();
  }

  async function report() {
    const { exchange } = shown;
    const result = await request("/api/report", { exchange });
    // Another request may have taken its place in the meantime.
    setShown((current) =>
      current?.exchange === exchange ? { ...current, reported: result.error ?? "Guardado nas Definições." } : current
    );
  }

  async function forget(topic) {
    const state = await request("/api/topics/forget", { topic });
    if (!state.error) setSaved(state);
  }

  // Send a request and show what comes back, until an answer, an error or a confirmation.
  async function exchange(path, body) {
    setStatus("thinking");
    for await (const event of stream(path, body)) {
      if (event.text) {
        setTurn((current) => ({ ...current, answer: current.answer + event.text }));
      } else if (event.say) {
        if (page.current.busy) say(event.say); // Not after being told to stop.
      } else if (event.use) {
        setTurn((current) => ({ ...current, trail: extend(current.trail, event.use) }));
      } else if (event.action) {
        setShown((current) => ({ ...current, cards: [...current.cards, event.action] }));
        loadState(); // Show the new memory right away.
      } else if (event.confirm) {
        setConfirmation(event.confirm);
        setStatus("confirming");
        return;
      } else {
        const failed = Boolean(event.error);
        const reply = event.error ?? event.answer;
        setShown((current) => ({ ...current, reply, failed, exchange: event.exchange }));
        setTurn((current) => ({ ...current, answer: "" }));
        if (failed) {
          say(reply);
          checkHealth();
        }
      }
    }
    await loadState();
    setStatus("idle");
    const next = waiting.current;
    waiting.current = null;
    if (next) ask(next, true);
    else lookForMemory();
  }

  function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (!question || status !== "idle") return;
    setText("");
    voice?.silence();
    ask(question, false);
  }

  function ask(question, spoken) {
    aloud.current = spoken;
    latest.current++;
    setSuggestion(null);
    setShown({ question, cards: [] });
    setGreeted(true);
    setTurn(NOTHING);
    exchange("/api/messages", { text: question, aloud: spoken });
  }

  function stop() {
    voice?.silence();
    if (status !== "thinking") return;
    setStatus("stopping");
    request("/api/stop", {});
  }

  function say(sentence) {
    if (aloud.current) page.current.voice?.say(sentence);
  }

  // Do what was said. The server already threw away what was not for Orbit.
  function hear({ text, called, stop: quiet, answer, awake, speaking }) {
    setHearing((current) =>
      current?.awake === awake && current.speaking === speaking ? current : { awake, speaking }
    );
    if ((!text && !called && !quiet) || status === "loading") return;
    // "Obrigado", said to somebody else, must not stop the answer to a written question.
    if (quiet && !called && status === "thinking" && !aloud.current) return;
    if (summary) setSummary(null);
    if (confirmation) {
      if (answer !== null || quiet) answerConfirmation(answer === true);
      else if (text) voice.say("Diz sim ou não.");
      else voice.chime();
      return;
    }
    stop();
    if (quiet) {
      if (suggestion && answer !== null) answerSuggestion(answer);
      else voice.chime([660, 440]);
      return;
    }
    if (!text) voice.chime();
    else if (suggestion && answer !== null) answerSuggestion(answer);
    else if (status === "idle") ask(text, true);
    else waiting.current = text;
  }

  page.current = { hear, voice, busy: status === "thinking" };

  function toggleVoice() {
    if (voice) return voice.end();
    const started = new Voice({
      isBusy: () => page.current.busy,
      onHeard: (heard) => page.current.hear(heard),
      onSpeaking: setSpeaking,
      onEnd: (reason) => {
        setVoice(null);
        setHearing(null);
        setVoiceProblem(reason);
      },
    });
    setVoiceProblem(null);
    setVoice(started);
    started.start().then(() => started.on && setHearing((current) => current ?? ASLEEP));
  }

  // The microphone must not stay on after the page is gone.
  useEffect(() => () => voice?.end(), [voice]);

  function answerConfirmation(accepted) {
    setConfirmation(null);
    exchange("/api/confirm", { id: confirmation.id, accepted });
  }

  const working = status === "thinking" || status === "stopping";
  // The events that the last answer used.
  const cards = shown?.cards ?? NO_CARDS;
  const used = useMemo(() => cards.flatMap(({ events = [] }) => events), [cards]);
  const showAgenda = hasAgenda && agendaOpen && !summary;

  function toggleAgenda() {
    remember("agenda", agendaOpen ? "closed" : "open");
    setAgendaOpen(!agendaOpen);
  }

  function closeSettings() {
    setChoosing(false);
    loadState(); // The house may have just been turned on or off.
  }

  const talking = Boolean(shown || suggestion);
  return (
    <div className={showAgenda ? "app with-agenda" : "app"}>
      <Network
        slot={slot}
        network={saved.network}
        trail={summary ? summaryTrail : turn.trail}
        status={summary && summaryTrail.length ? "thinking" : status}
        awake={awake}
        written={turn.answer.length}
        theme={theme}
        enabled={saved.capabilities}
      />
      <header>
        <h1 className="hidden-label">Orbit</h1>
        {summary ? (
          <button onClick={() => setSummary(null)}>Saltar resumo</button>
        ) : (
          <>
            {hasAgenda && (
              <button className="wide" onClick={toggleAgenda} aria-expanded={agendaOpen}>
                {agendaOpen ? "Esconder agenda" : "Agenda"}
              </button>
            )}
            {hasSummary && (
              <button onClick={() => showSummary(false)} disabled={status !== "idle"}>
                Resumo do dia
              </button>
            )}
            <button onClick={() => setChoosing(true)}>Definições</button>
            <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
              {theme === "dark" ? "Tema claro" : "Tema escuro"}
            </button>
          </>
        )}
      </header>
      {problem && (
        <p className="problem" role="status">
          {problem}
        </p>
      )}

      {choosing && <Settings onClose={closeSettings} />}
      {showAgenda && <Agenda today={dayOf(now)} used={used} />}
      {summary ? (
        <Summary
          slot={slot}
          hello={saved.hello}
          wait={summary.wait}
          brief={brief}
          agendaDay={hasAgenda ? dayOf(now) : null}
          topics={saved.topics}
          onRate={rate}
          onForget={forget}
          onTrail={setSummaryTrail}
          onFinish={() => setSummary(null)}
        />
      ) : (
        <main>
          <div className="slot" ref={slot} />
          {talking ? (
            <Chat
              shown={shown}
              doing={working ? describe(status, turn) : ""}
              writing={turn.answer}
              confirmation={confirmation}
              onConfirm={answerConfirmation}
              suggestion={suggestion}
              onSuggestion={answerSuggestion}
              onReport={report}
            />
          ) : (
            <h2>{!greeted && saved.hello && `${saved.hello} Em que posso ajudar?`}</h2>
          )}
          {(voice || voiceProblem) && (
            <p className={voiceProblem ? "voice error" : "voice"} role="status">
              {voiceProblem ?? describeVoice(hearing, status, speaking)}
            </p>
          )}
          <form onSubmit={submit}>
            <label htmlFor="text" className="hidden-label">
              Fala com o Orbit
            </label>
            <input
              id="text"
              ref={input}
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={4000}
              autoComplete="off"
              placeholder="Fala com o Orbit"
            />
            {saved.voice && (
              <button
                type="button"
                className="microphone"
                onClick={toggleVoice}
                aria-pressed={Boolean(voice)}
                aria-label="Falar com o Orbit"
                title={voice ? "Desligar o microfone" : "Falar com o Orbit"}
              >
                <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                  <rect x="9" y="3" width="6" height="11" rx="3" />
                  <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" />
                </svg>
              </button>
            )}
            {working || speaking ? (
              <button key="stop" type="button" onClick={stop} disabled={status === "stopping"}>
                Parar
              </button>
            ) : (
              <button key="send" className="primary" disabled={status !== "idle"}>
                Enviar
              </button>
            )}
          </form>
        </main>
      )}
    </div>
  );
}

// Add a step to the path, joining it to the last one when it is the same capability.
function extend(trail, { capability, ids }) {
  const last = trail.at(-1);
  if (last?.capability !== capability) return [...trail, { capability, ids }];
  return [...trail.slice(0, -1), { capability, ids: [...new Set([...last.ids, ...ids])] }];
}

function describeVoice(hearing, status, speaking) {
  if (!hearing) return "a preparar a voz";
  if (speaking) return "a falar: diz “Orbit, para” para me calar";
  if (status === "thinking" || status === "stopping") return "";
  if (hearing.speaking) return "estou a ouvir-te";
  if (status === "confirming") {
    return hearing.awake ? "diz “sim” ou “não”" : "diz “Orbit, sim” ou “Orbit, não”";
  }
  return hearing.awake ? "podes falar" : "à espera de “Hey Orbit”";
}

// What Orbit is doing, until it starts to write.
function describe(status, { answer, trail }) {
  if (status === "stopping") return "a parar";
  if (answer) return "";
  return (trail.length && doingOf(trail.at(-1).capability)) || "a pensar";
}
