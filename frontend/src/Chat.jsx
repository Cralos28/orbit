import { useEffect, useRef } from "react";

import Card from "./Card.jsx";
import Confirmation from "./Confirmation.jsx";

const NEAR_END = 80; // Pixels. Further up, the user is reading something older.

// Only the last request: what the user said and, from when Orbit starts to answer, the answer in its
// place. `doing` and `writing` are what Orbit is doing and writing now.
export default function Chat({ shown, doing, writing, confirmation, onConfirm, suggestion, onSuggestion, onReport }) {
  const box = useRef(null);
  const following = useRef(true); // The end is on the screen, so it stays there.
  const { question, cards = [], reply, failed, exchange, reported } = shown ?? {};

  useEffect(() => {
    following.current = true;
  }, [question]);

  useEffect(() => {
    if (following.current) box.current.scrollTop = box.current.scrollHeight;
  }, [shown, doing, writing, confirmation, suggestion]);

  function scrolled() {
    const { scrollTop, scrollHeight, clientHeight } = box.current;
    following.current = scrollHeight - scrollTop - clientHeight < NEAR_END;
  }

  return (
    <div className="chat" ref={box} onScroll={scrolled} tabIndex="0" role="log" aria-label="Conversa">
      {question && !writing && !reply && !confirmation && <p className="user">{question}</p>}
      {/* Screen readers get the finished answer, not every piece. */}
      {writing && (
        <p className="assistant" aria-hidden="true">
          {writing}
        </p>
      )}
      {reply && <p className={failed ? "error" : "assistant"}>{reply}</p>}
      {cards.map((card, index) => (
        <Card key={index} card={card} />
      ))}
      {reply && exchange &&
        (reported ? (
          <p className="doing" role="status">
            {reported}
          </p>
        ) : (
          <button type="button" className="wrong" onClick={onReport}>
            Isto está errado
          </button>
        ))}
      {doing && !reply && <p className="doing">{doing}</p>}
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
