import { useCallback, useEffect, useState } from "react";

import Alerts from "./Alerts.jsx";
import { request, stream } from "./api.js";
import Chat from "./Chat.jsx";
import Sidebar from "./Sidebar.jsx";
import useAlerts from "./useAlerts.js";

const HEALTH_INTERVAL = 30_000;

function savedTheme() {
  try {
    return localStorage.getItem("theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export default function App() {
  const [messages, setMessages] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [memories, setMemories] = useState([]);
  const [draft, setDraft] = useState(""); // The answer while it is being written.
  const [confirmation, setConfirmation] = useState(null);
  // loading, idle, thinking, stopping or confirming
  const [status, setStatus] = useState("loading");
  const [health, setHealth] = useState({ model: "", problem: null });
  const [theme, setTheme] = useState(savedTheme);
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth > 700);

  const { alerts, check, answer, permission, allowNotifications } = useAlerts();

  const add = (...added) => setMessages((current) => [...current, ...added]);

  const loadState = useCallback(async () => {
    const state = await request("/api/state");
    if (!state.error) {
      setTasks(state.tasks);
      setMemories(state.memories);
    }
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
      setMessages(
        state.error
          ? [{ role: "error", content: state.error }]
          : state.messages
      );
      setStatus("idle");
    });
  }, [loadState]);

  useEffect(() => {
    checkHealth();
    const timer = setInterval(checkHealth, HEALTH_INTERVAL);
    window.addEventListener("focus", checkHealth);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", checkHealth);
    };
  }, [checkHealth]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("theme", theme);
    } catch {
      // Private windows may refuse to save it. The theme still works.
    }
  }, [theme]);

  // Send a request and show what comes back, until an answer, an error or a confirmation.
  async function exchange(path, body) {
    setStatus("thinking");
    for await (const event of stream(path, body)) {
      if (event.text) {
        setDraft((current) => current + event.text);
      } else if (event.action) {
        add({ role: "action", action: event.action });
      } else if (event.confirm) {
        setConfirmation(event.confirm);
        setStatus("confirming");
        return;
      } else {
        setDraft("");
        add(
          event.error
            ? { role: "error", content: event.error }
            : { role: "assistant", content: event.answer }
        );
        if (event.error) checkHealth();
      }
    }
    await loadState();
    check();
    setStatus("idle");
  }

  function stop() {
    setStatus("stopping");
    request("/api/stop", {});
  }

  function send(text) {
    add({ role: "user", content: text });
    exchange("/api/messages", { text });
  }

  function answerConfirmation(accepted) {
    setConfirmation(null);
    exchange("/api/confirm", { id: confirmation.id, accepted });
  }

  async function answerAlert(id, done) {
    await answer(id, done);
    loadState();
  }

  return (
    <div className="app">
      {sidebarOpen && (
        <Sidebar
          tasks={tasks}
          memories={memories}
          model={health.model}
          onClose={() => setSidebarOpen(false)}
        />
      )}
      <main>
        <header>
          {!sidebarOpen && (
            <button onClick={() => setSidebarOpen(true)}>Tarefas e memórias</button>
          )}
          {permission === "default" && (
            <button onClick={allowNotifications}>Ativar notificações</button>
          )}
          <button
            className="theme-button"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? "Tema claro" : "Tema escuro"}
          </button>
        </header>
        {health.problem && (
          <p className="problem" role="status">
            {health.problem}
          </p>
        )}
        <Alerts alerts={alerts} onAnswer={answerAlert} />
        <Chat
          messages={messages}
          draft={draft}
          status={status}
          confirmation={confirmation}
          onSend={send}
          onStop={stop}
          onConfirm={answerConfirmation}
        />
      </main>
    </div>
  );
}
