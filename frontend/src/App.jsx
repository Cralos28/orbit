import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { dayOf, request, stream } from "./api.js";
import { doingOf } from "./capabilities.js";
import Chat from "./Chat.jsx";
import Network from "./Network.jsx";
import Summary from "./Summary.jsx";

const HEALTH_INTERVAL = 30_000;
const BRIEF_INTERVAL = 2_000;
const BRIEF_HOUR = 6; // The summary of the day is not shown before this.
const LEFT_OPEN = 60_000; // After this, somebody may not be looking at the page.
const EMPTY = {
  hello: "",
  topics: [],
  network: { points: [], links: [] },
  capabilities: [],
};
const NOTHING = { answer: "", trail: [] };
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
  const [turn, setTurn] = useState(NOTHING); // What is being written, and the path of the last request.
  const [confirmation, setConfirmation] = useState(null);
  // loading, idle, thinking, stopping or confirming
  const [status, setStatus] = useState("loading");
  const [problem, setProblem] = useState(null);
  const [theme, setTheme] = useState(() => (recall("theme") === "light" ? "light" : "dark"));
  const [brief, setBrief] = useState(NO_NEWS); // The news of the day.
  const [text, setText] = useState("");
  const [talking, setTalking] = useState(false); // The conversation has started.
  const [now, setNow] = useState(() => new Date());
  const [summary, setSummary] = useState(null); // Its settings, while it is open.
  const [summaryTrail, setSummaryTrail] = useState([]);
  const [suggestion, setSuggestion] = useState(null); // A fact to remember, or a memory to replace.
  const latest = useRef(0); // Tells apart the suggestions of older messages.
  const input = useRef(null);
  const slot = useRef(null); // Where the network is drawn.

  const add = (message) => setMessages((current) => [...current, message]);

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
    loadState().then((state) => {
      setMessages(state.messages ?? []);
      setStatus("idle");
    });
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
  const today = hasNews && now.getHours() >= BRIEF_HOUR ? dayOf(now) : null;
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
        loadState(); // Show the new memory right away.
      } else if (event.confirm) {
        setConfirmation(event.confirm);
        setStatus("confirming");
        return;
      } else {
        const error = Boolean(event.error);
        const content = event.error ?? event.answer;
        add({ role: error ? "error" : "assistant", content });
        setTurn((current) => ({ ...current, answer: "" }));
        if (error) checkHealth();
      }
    }
    await loadState();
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
    setTalking(true);
    setTurn(NOTHING);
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

  const working = status === "thinking" || status === "stopping";
  const view = summary ? "in-summary" : talking ? "talking" : "";
  return (
    <div className={`app ${view}`}>
      <Network
        slot={slot}
        network={saved.network}
        trail={summary ? summaryTrail : turn.trail}
        status={summary && summaryTrail.length ? "thinking" : status}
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
            {hasNews && (
              <button onClick={() => showSummary(false)} disabled={status !== "idle"}>
                Resumo do dia
              </button>
            )}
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

      {summary ? (
        <Summary
          slot={slot}
          hello={saved.hello}
          wait={summary.wait}
          brief={brief}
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
              messages={messages}
              doing={working ? describe(status, turn) : ""}
              answer={turn.answer}
              confirmation={confirmation}
              onConfirm={answerConfirmation}
              suggestion={suggestion}
              onSuggestion={answerSuggestion}
            />
          ) : (
            <h2>{saved.hello && `${saved.hello} Em que posso ajudar?`}</h2>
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
            {working ? (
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

// What Orbit is doing, until it starts to write.
function describe(status, { answer, trail }) {
  if (status === "stopping") return "a parar";
  if (answer) return "";
  return (trail.length && doingOf(trail.at(-1).capability)) || "a pensar";
}
