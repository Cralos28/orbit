import { useState } from "react";

import { dayOf, formatDay } from "./api.js";

export function Done({ actions, now }) {
  return (
    <section>
      <h2>O que fiz por ti</h2>
      {actions.length === 0 && <p className="empty">Ainda nada.</p>}
      <ul>
        {actions.map(({ text, at }, index) => {
          const [day, time] = at.split(" ");
          return (
            <li key={index}>
              {text}
              <small>{day === dayOf(now) ? time : `${formatDay(day)}, às ${time}`}</small>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function Known({ memories, topics, onForget }) {
  return (
    <section>
      <h2>O que sei de ti</h2>
      {memories.length === 0 && <p className="empty">Ainda não guardei nada sobre ti.</p>}
      <ul>
        {memories.map((memory) => (
          <li key={memory.id}>{memory.content}</li>
        ))}
      </ul>
      <Topics title="Temas que te interessam" topics={topics.filter((topic) => topic.liked)} onForget={onForget} />
      <Topics
        title="Temas que não te interessam"
        topics={topics.filter((topic) => !topic.liked)}
        onForget={onForget}
      />
    </section>
  );
}

const SHOWN = 5;

function Topics({ title, topics, onForget }) {
  const [asking, setAsking] = useState(null); // The topic waiting for a yes or a no.
  if (!topics.length) return null;

  function forget(topic) {
    setAsking(null);
    onForget(topic);
  }

  const list = (some) => (
    <ul>
      {some.map(({ topic, name }) => (
        <li key={topic}>
          <span>{asking === topic ? `Esquecer “${name}”?` : name}</span>
          {asking === topic ? (
            <>
              <button type="button" autoFocus onClick={() => forget(topic)}>
                Sim
              </button>
              <button type="button" onClick={() => setAsking(null)}>
                Não
              </button>
            </>
          ) : (
            <button type="button" aria-label={`Esquecer ${name}`} onClick={() => setAsking(topic)}>
              Esquecer
            </button>
          )}
        </li>
      ))}
    </ul>
  );

  return (
    <div className="topics">
      <h2>{title}</h2>
      {list(topics.slice(0, SHOWN))}
      {topics.length > SHOWN && (
        <details>
          <summary>Mais {topics.length - SHOWN}</summary>
          {list(topics.slice(SHOWN))}
        </details>
      )}
    </div>
  );
}
