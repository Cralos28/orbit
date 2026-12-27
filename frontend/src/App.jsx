import { useCallback, useEffect, useState } from "react";

import Alerts from "./Alerts.jsx";
import { request } from "./api.js";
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
  const [confirmation, setConfirmation] = useState(null);
  const [status, setStatus] = useState("loading"); // loading, idle, thinking or confirming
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

  // Send a request and show what comes back: an answer, an error or a confirmation.
  async function exchange(path, body) {
    setStatus("thinking");
    const result = await request(path, body);
    if (result.confirm) {
      setConfirmation(result.confirm);
      setStatus("confirming");
      return;
    }
    const actions = (result.actions ?? []).map((action) => ({ role: "action", action }));
    const reply = result.error
      ? { role: "error", content: result.error }
      : { role: "assistant", content: result.answer };
    add(...actions, reply);
    await loadState();
    check();
    setStatus("idle");
    if (result.error) checkHealth();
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
          status={status}
          confirmation={confirmation}
          onSend={send}
          onConfirm={answerConfirmation}
        />
      </main>
    </div>
  );
}
