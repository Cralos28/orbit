import { useEffect, useRef, useState } from "react";

import { formatDue } from "./api.js";
import Confirmation from "./Confirmation.jsx";

// React shows these strings as text, so HTML written by the model is never run.
function Message({ message }) {
  if (message.role === "action") {
    const { label, text, due_date } = message.action;
    return (
      <div className="card">
        <strong>✓ {label}</strong> {text}
        {due_date && <small>{formatDue(message.action)}</small>}
      </div>
    );
  }
  return <div className={`message ${message.role}`}>{message.content}</div>;
}

export default function Chat({ messages, status, confirmation, onSend, onConfirm }) {
  const [text, setText] = useState("");
  const end = useRef(null);
  const input = useRef(null);

  useEffect(() => {
    end.current.scrollIntoView({ block: "end" });
  }, [messages, status]);

  useEffect(() => {
    if (status === "idle") input.current.focus();
  }, [status]);

  function submit(event) {
    event.preventDefault();
    if (!text.trim() || status !== "idle") return;
    onSend(text.trim());
    setText("");
  }

  return (
    <>
      <div className="messages" role="log" aria-label="Conversa" tabIndex="0">
        <div className="column">
          {messages.length === 0 && status === "idle" && (
            <p className="empty">
              Diz-me o que tens para fazer, por exemplo “Tenho de pagar a luz na sexta”.
            </p>
          )}
          {messages.map((message, index) => (
            <Message key={index} message={message} />
          ))}
          {status === "thinking" && (
            <div className="thinking">
              <span className="orbit" aria-hidden="true" /> A pensar…
            </div>
          )}
          <div ref={end} />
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
          <button className="primary" disabled={status !== "idle"}>
            Enviar
          </button>
        </form>
      </div>
    </>
  );
}
