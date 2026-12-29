import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import Alerts from "./Alerts.jsx";
import { request, stream } from "./api.js";
import { nameOf } from "./capabilities.js";
import Caption from "./Caption.jsx";
import Conversation from "./Conversation.jsx";
import Network from "./Network.jsx";
import { Done, Today, dayOf } from "./Panels.jsx";
import Summary from "./Summary.jsx";
import useAlerts from "./useAlerts.js";

const HEALTH_INTERVAL = 30_000;
const BRIEF_INTERVAL = 2_000;
const BRIEF_HOUR = 6; // The summary of the day is not shown before this.
const LEFT_OPEN = 60_000; // After this, somebody may not be looking at the page.
const EMPTY = {
  hello: "",
  greeting: "",
  tasks: [],
  completed: [],
  memories: [],
  topics: [],
  actions: [],
  network: { points: [], links: [] },
  capabilities: [],
};
const NOTHING = { question: "", answer: "", cards: [], trail: [], error: false };
const NO_NEWS = { news: [], working: false, notes: [] };

// Private windows may refuse to save things. The page still works.
function recall(name) {
  try {
    return localStorage.getItem(name);
  } catch {
    return null;
  }
}

function remember(name, value) {
  try {
    localStorage.setItem(name, value);
  } catch {
    // Nothing else to do.
  }
}

export default function App() {
  const [saved, setSaved] = useState(EMPTY); // What is in the database.
  const [messages, setMessages] = useState([]);
  const [turn, setTurn] = useState(NOTHING); // The request being answered, or the last one.
  const [confirmation, setConfirmation] = useState(null);
  // loading, idle, thinking, stopping or confirming
  const [status, setStatus] = useState("loading");
  const [health, setHealth] = useState({ model: "", problem: null });
  const [theme, setTheme] = useState(() => (recall("theme") === "light" ? "light" : "dark"));
  const [brief, setBrief] = useState(NO_NEWS); // The news of the day.
  const [text, setText] = useState("");
  const [talking, setTalking] = useState(false); // The conversation is open.
  const [now, setNow] = useState(() => new Date());
  const [summary, setSummary] = useState(null); // The tasks it shows, while it is open.
  const [summaryTrail, setSummaryTrail] = useState([]);
  const [suggestion, setSuggestion] = useState(null); // A fact to remember, or a memory to replace.
  const latest = useRef(0); // Tells apart the suggestions of older messages.
  const input = useRef(null);
  const slot = useRef(null); // Where the network is drawn.

  const { alerts, check, answer, permission, allowNotifications } = useAlerts();

  const add = (message) => setMessages((current) => [...current, message]);

  const loadState = useCallback(async () => {
    const state = await request("/api/state");
    if (!state.error) setSaved(state);
    return state;
  }, []);

  const checkHealth = useCallback(async () => {
    const result = await request("/api/health");
    setHealth((current) =>
      result.error ? { ...current, problem: result.error } : result
    );
  }, []);

  useEffect(() => {
    loadState().then((state) => {
      setTurn({ ...NOTHING, answer: state.error ?? state.greeting, error: Boolean(state.error) });
      setMessages(state.messages ?? []);
      setStatus("idle");
    });
  }, [loadState]);

  useEffect(() => {
    checkHealth();
    const timer = setInterval(checkHealth, HEALTH_INTERVAL);
    const clock = setInterval(() => setNow(new Date()), 5_000);
    window.addEventListener("focus", checkHealth);
    return () => {
      clearInterval(timer);
      clearInterval(clock);
      window.removeEventListener("focus", checkHealth);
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
      if (state.error) return setTurn({ ...NOTHING, answer: state.error, error: true });
      const day = dayOf(new Date());
      const due = state.tasks.filter((task) => task.due_date && task.due_date <= day);
      const late = (task) => Number(task.due_date < day);
      setSummary({
        tasks: due.sort((a, b) => late(a) - late(b)), // The late ones at the end.
        wait: alone && performance.now() > LEFT_OPEN,
      });
    },
    [loadState]
  );

  function closeSummary() {
    setSummary(null);
    setTurn({ ...NOTHING, answer: "Estou aqui se precisares." });
  }

  // Show the summary the first time each day, also when the page was left open during the night.
  const today = now.getHours() >= BRIEF_HOUR ? dayOf(now) : null;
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

  async function rate(id, interesting) {
    const result = await request("/api/news", { id, interesting });
    if (!result.error) setBrief(result);
    loadState(); // Show what was learned from it.
  }

  // After the answer, so that it is never delayed.
  async function lookForMemory() {
    const asked = ++latest.current;
    const { suggestion } = await request("/api/suggestion", {});
    if (suggestion && asked === latest.current) setSuggestion(suggestion);
  }

  async function answerSuggestion(accepted) {
    setSuggestion(null);
    const state = await request("/api/suggestion/answer", { id: suggestion.id, accepted });
    if (state.error) return;
    setSaved(state);
    // The new memory may make an older one false.
    if (accepted && !suggestion.replaces) lookForMemory();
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
      } else if (event.use) {
        setTurn((current) => ({ ...current, trail: extend(current.trail, event.use) }));
      } else if (event.action) {
        add({ role: "action", action: event.action });
        setTurn((current) => ({ ...current, cards: [...current.cards, event.action] }));
        loadState(); // Show the new task or memory right away.
      } else if (event.confirm) {
        setConfirmation(event.confirm);
        setStatus("confirming");
        return;
      } else {
        const error = Boolean(event.error);
        const content = event.error ?? event.answer;
        add({ role: error ? "error" : "assistant", content });
        setTurn((current) => ({ ...current, answer: content, error }));
        if (error) checkHealth();
      }
    }
    await loadState();
    check();
    setStatus("idle");
    lookForMemory();
  }

  function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (!question || status !== "idle") return;
    setText("");
    latest.current++;
    setSuggestion(null);
    add({ role: "user", content: question });
    setTurn({ ...NOTHING, question });
    exchange("/api/messages", { text: question });
  }

  function stop() {
    setStatus("stopping");
    request("/api/stop", {});
  }

  function answerConfirmation(accepted) {
    setConfirmation(null);
    exchange("/api/confirm", { id: confirmation.id, accepted });
  }

  async function answerAlert(id, done) {
    await answer(id, done);
    loadState();
  }

  const working = status === "thinking" || status === "stopping";
  return (
    <div className={`app ${summary ? "in-summary" : ""}`}>
      <header>
        <h1>Orbit</h1>
        <p>
          <strong>{now.toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })}</strong>{" "}
          {now.toLocaleDateString("pt-PT", { weekday: "long", day: "numeric", month: "long" })}
        </p>
        {summary ? (
          <button className="skip" onClick={closeSummary}>
            Saltar resumo
          </button>
        ) : (
          <>
            <p className="state">{describe(status, turn)}</p>
            {permission === "default" && (
              <button onClick={allowNotifications}>Ativar notificações</button>
            )}
            <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
              {theme === "dark" ? "Tema claro" : "Tema escuro"}
            </button>
          </>
        )}
      </header>

      <div className="notices">
        {health.problem && (
          <p className="problem" role="status">
            {health.problem}
          </p>
        )}
        {!summary && <Alerts alerts={alerts} onAnswer={answerAlert} />}
      </div>

      <div className="stage">
        <Network
          slot={slot}
          network={saved.network}
          trail={summary ? summaryTrail : turn.trail}
          status={summary && summaryTrail.length ? "thinking" : status}
          theme={theme}
          enabled={saved.capabilities}
        />
        {summary ? (
          <Summary
            slot={slot}
            hello={saved.hello}
            wait={summary.wait}
            tasks={summary.tasks}
            open={saved.tasks.map(({ id }) => id)}
            brief={brief}
            today={dayOf(now)}
            onDone={answerAlert}
            onRate={rate}
            onTrail={setSummaryTrail}
            onFinish={closeSummary}
          />
        ) : (
          <div className="columns">
            <Today tasks={saved.tasks} completed={saved.completed} now={now} />
            <main>
              <div className="network" ref={slot} />
              <Caption
                {...turn}
                status={status}
                confirmation={confirmation}
                onConfirm={answerConfirmation}
                suggestion={suggestion}
                onSuggestion={answerSuggestion}
              />
            </main>
            <Done
              actions={saved.actions}
              memories={saved.memories}
              topics={saved.topics}
              now={now}
              onForget={forget}
            />
          </div>
        )}
      </div>

      {!summary && (
        <footer>
          <form onSubmit={submit}>
            <label htmlFor="text" className="hidden-label">
              Do que precisas?
            </label>
            <input
              id="text"
              ref={input}
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={4000}
              autoComplete="off"
              placeholder="Do que precisas?"
            />
            {working ? (
              <button key="stop" type="button" onClick={stop} disabled={status === "stopping"}>
                Parar
              </button>
            ) : (
              <button key="send" className="primary" disabled={status !== "idle"}>
                Pedir
              </button>
            )}
          </form>
          <p>
            {health.model}{" "}
            <button type="button" onClick={() => showSummary(false)} disabled={status !== "idle"}>
              Resumo do dia
            </button>
            <button type="button" onClick={() => setTalking(true)}>
              Ver a conversa
            </button>
          </p>
        </footer>
      )}
      {talking && <Conversation messages={messages} onClose={() => setTalking(false)} />}
    </div>
  );
}

// Add a step to the path, joining it to the last one when it is the same capability.
function extend(trail, { capability, ids }) {
  const last = trail.at(-1);
  if (last?.capability !== capability) return [...trail, { capability, ids }];
  return [...trail.slice(0, -1), { capability, ids: [...new Set([...last.ids, ...ids])] }];
}

function describe(status, { answer, trail }) {
  if (status === "loading") return "a ligar";
  if (status === "idle") return "pronto";
  if (status === "confirming") return "à espera da tua decisão";
  if (status === "stopping") return "a parar";
  if (answer) return "a responder";
  return trail.length ? `a usar: ${nameOf(trail.at(-1).capability).toLowerCase()}` : "a pensar";
}
