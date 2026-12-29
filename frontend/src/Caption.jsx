import Card from "./Card.jsx";
import Confirmation from "./Confirmation.jsx";

const LONG = 180;

// What Orbit is saying now, instead of a list of messages.
export default function Caption({
  question,
  answer,
  cards,
  status,
  error,
  confirmation,
  onConfirm,
  suggestion,
  onSuggestion,
}) {
  const writing = status === "thinking" || status === "stopping";
  return (
    <div className="caption">
      {question && <p className="question">{question}</p>}
      {/* Screen readers get the finished answer, not every piece. */}
      <p
        className={`answer ${answer.length > LONG ? "long" : ""} ${error ? "error" : ""}`}
        role="status"
        aria-hidden={writing}
      >
        {answer}
      </p>
      {cards.map((card, index) => (
        <Card key={index} card={card} />
      ))}
      {confirmation && (
        <Confirmation key={confirmation.id} data={confirmation} onAnswer={onConfirm} />
      )}
      {suggestion && (
        <section className="suggestion" role="status">
          {suggestion.replaces ? (
            <p>
              Troco <strong>{suggestion.replaces}</strong> por <strong>{suggestion.fact}</strong>?
            </p>
          ) : (
            <p>
              Queres que me lembre disto? <strong>{suggestion.fact}</strong>
            </p>
          )}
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
