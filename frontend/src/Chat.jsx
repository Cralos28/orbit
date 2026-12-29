import { useEffect, useRef } from "react";

import Card from "./Card.jsx";
import Confirmation from "./Confirmation.jsx";

const NEAR_END = 80; // Pixels. Further up, the user is reading something older.

// The conversation. `doing` and `answer` are what Orbit is doing and writing now.
export default function Chat({ messages, doing, answer, confirmation, onConfirm, suggestion, onSuggestion }) {
  const box = useRef(null);
  const following = useRef(true); // The end is on the screen, so it stays there.

  useEffect(() => {
    if (messages.at(-1)?.role === "user") following.current = true;
    if (following.current) box.current.scrollTop = box.current.scrollHeight;
  }, [messages, doing, answer, confirmation, suggestion]);

  function scrolled() {
    const { scrollTop, scrollHeight, clientHeight } = box.current;
    following.current = scrollHeight - scrollTop - clientHeight < NEAR_END;
  }

  return (
    <div className="chat" ref={box} onScroll={scrolled} tabIndex="0" role="log" aria-label="Conversa">
      {messages.map((message, index) =>
        message.role === "action" ? (
          <Card key={index} card={message.action} />
        ) : (
          <p key={index} className={message.role}>
            {message.content}
          </p>
        )
      )}
      {/* Screen readers get the finished answer, not every piece. */}
      {answer && (
        <p className="assistant" aria-hidden="true">
          {answer}
        </p>
      )}
      {doing && <p className="doing">{doing}</p>}
      {confirmation && <Confirmation key={confirmation.id} data={confirmation} onAnswer={onConfirm} />}
      {suggestion && (
        <section className="question">
          <p>
            {suggestion.replaces ? (
              <>
                Troco <strong>{suggestion.replaces}</strong> por <strong>{suggestion.fact}</strong>?
              </>
            ) : (
              <>
                Queres que me lembre disto? <strong>{suggestion.fact}</strong>
              </>
            )}
          </p>
          <button type="button" onClick={() => onSuggestion(true)}>
            {suggestion.replaces ? "Trocar" : "Sim"}
          </button>
          <button type="button" onClick={() => onSuggestion(false)}>
            {suggestion.replaces ? "Ficar com os dois" : "Não"}
          </button>
        </section>
      )}
    </div>
  );
}
