import { useEffect, useRef, useState } from "react";

import { formatDue } from "./api.js";
import Confirmation from "./Confirmation.jsx";

// React shows these strings as text, so HTML written by the model is never run.
function Message({ message }) {
  if (message.role === "action") {
    const { label, text, due_date, links = [] } = message.action;
    return (
      <div className="card">
        <strong>✓ {label}</strong> {text}
        {due_date && <small>{formatDue(message.action)}</small>}
        {links.length > 0 && (
          <ul>
            {links.map(({ title, url, site }) => (
              <li key={url}>
                <a href={url} target="_blank" rel="noopener noreferrer">
                  {title}
                </a>{" "}
                ({site})
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }
  return <div className={`message ${message.role}`}>{message.content}</div>;
}

export default function Chat({
  messages,
  draft,
  status,
  confirmation,
  onSend,
  onStop,
  onConfirm,
}) {
  const [text, setText] = useState("");
  const list = useRef(null);
  const following = useRef(true); // False while the user reads earlier messages.
  const input = useRef(null);

  useEffect(() => {
    if (messages.at(-1)?.role === "user") following.current = true;
  }, [messages]);

  useEffect(() => {
    if (following.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages, draft, status]);

  useEffect(() => {
    if (status === "idle") input.current.focus();
  }, [status]);

  const working = status === "thinking" || status === "stopping";

  function handleScroll() {
    const { scrollTop, scrollHeight, clientHeight } = list.current;
    following.current = scrollHeight - scrollTop - clientHeight < 40;
  }

  function submit(event) {
    event.preventDefault();
    if (!text.trim() || status !== "idle") return;
    onSend(text.trim());
    setText("");
  }

  return (
    <>
      <div
        className="messages"
        ref={list}
        onScroll={handleScroll}
        role="log"
        aria-label="Conversa"
        tabIndex="0"
      >
        <div className="column">
          {messages.length === 0 && status === "idle" && (
            <p className="empty">
              Diz-me o que tens para fazer, por exemplo “Tenho de pagar a luz na sexta”.
            </p>
          )}
          {messages.map((message, index) => (
            <Message key={index} message={message} />
          ))}
          {draft && (
            // Screen readers get the finished answer, not every piece.
            <div className="message assistant" aria-hidden="true">
              {draft}
            </div>
          )}
          {working && (!draft || status === "stopping") && (
            <div className="thinking">
              <span className="orbit" aria-hidden="true" />
              {status === "stopping" ? "A parar…" : "A pensar…"}
            </div>
          )}
        </div>
      </div>

      <div className="column">
        {confirmation && (
          <Confirmation key={confirmation.id} data={confirmation} onAnswer={onConfirm} />
        )}
        <form onSubmit={submit}>
          <label htmlFor="text" className="hidden-label">
            Mensagem
          </label>
          <input
            id="text"
            ref={input}
            value={text}
            onChange={(event) => setText(event.target.value)}
            maxLength={4000}
            autoComplete="off"
            placeholder="Escreve ao Orbit"
          />
          {working ? (
            <button key="stop" type="button" onClick={onStop} disabled={status === "stopping"}>
              Parar
            </button>
          ) : (
            <button key="send" className="primary" disabled={status !== "idle"}>
              Enviar
            </button>
          )}
        </form>
      </div>
    </>
  );
}
