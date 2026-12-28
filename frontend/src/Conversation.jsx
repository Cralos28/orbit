import { useEffect, useRef } from "react";

import Card from "./Card.jsx";

export default function Conversation({ messages, onClose }) {
  const dialog = useRef(null);
  const end = useRef(null);

  useEffect(() => {
    dialog.current.showModal();
    end.current.scrollIntoView();
  }, []);

  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="conversation">
      <div className="dialog-top">
        <h2 id="conversation">Conversa</h2>
        <button onClick={() => dialog.current.close()}>Fechar</button>
      </div>
      <div className="messages" tabIndex="0">
        {messages.length === 0 && <p className="empty">Ainda não falámos.</p>}
        {messages.map((message, index) =>
          message.role === "action" ? (
            <Card key={index} card={message.action} />
          ) : (
            <div key={index} className={`message ${message.role}`}>
              {message.content}
            </div>
          )
        )}
        <div ref={end} />
      </div>
    </dialog>
  );
}
