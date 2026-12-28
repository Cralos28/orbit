import Brief from "./Brief.jsx";
import Card from "./Card.jsx";
import Confirmation from "./Confirmation.jsx";

const LONG = 180;

// What Orbit is saying now, instead of a list of messages.
export default function Caption({ question, answer, cards, status, error, brief, onRate, confirmation, onConfirm }) {
  const writing = status === "thinking" || status === "stopping";
  return (
    <div className={`caption ${brief ? "with-brief" : ""}`}>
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
      {brief && <Brief {...brief} onRate={onRate} />}
      {confirmation && (
        <Confirmation key={confirmation.id} data={confirmation} onAnswer={onConfirm} />
      )}
    </div>
  );
}
