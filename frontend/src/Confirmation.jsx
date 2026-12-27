import { useEffect, useRef } from "react";

export default function Confirmation({ data, onAnswer }) {
  const cancel = useRef(null);
  const answer = useRef(onAnswer);
  answer.current = onAnswer;

  useEffect(() => {
    cancel.current.focus();
    // Answer "no" shortly before the server gives up waiting.
    const timer = setTimeout(() => answer.current(false), (data.seconds - 3) * 1000);
    return () => clearTimeout(timer);
  }, [data.seconds]);

  return (
    <section className="confirmation" role="alertdialog" aria-labelledby="question">
      <p id="question">{data.question}</p>
      <button type="button" ref={cancel} onClick={() => onAnswer(false)}>
        Cancelar
      </button>
      <button type="button" className="danger" onClick={() => onAnswer(true)}>
        Apagar
      </button>
    </section>
  );
}
