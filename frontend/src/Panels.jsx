import { useState } from "react";

import { formatDue } from "./api.js";

const pad = (number) => String(number).padStart(2, "0");
export const dayOf = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;

export function Today({ tasks, completed, now }) {
  const today = dayOf(now);
  const moment = `${today} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
  const next = tasks.find((t) => t.due_date === today && `${today} ${t.due_time ?? "23:59"}` >= moment);
  return (
    <section>
      <h2>O teu dia</h2>
      {tasks.length + completed.length === 0 && <p className="empty">Não tens tarefas por fazer.</p>}
      <ul className="line">
        {completed.map((task) => (
          <li key={task.id} className="done">
            <span>{task.title}</span>
            <small>feito</small>
          </li>
        ))}
        {tasks.map((task) => {
          const late = task.due_date && `${task.due_date} ${task.due_time ?? "23:59"}` < moment;
          return (
            <li key={task.id} className={late ? "late" : task === next ? "next" : ""}>
              <span>{task.title}</span>
              <small>
                {!task.due_date
                  ? "sem prazo"
                  : task.due_date === today
                    ? `hoje${task.due_time ? `, às ${task.due_time}` : ""}`
                    : formatDue(task)}
                {late && ", em atraso"}
              </small>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function Done({ actions, memories, topics, now, onForget }) {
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
              <small>{day === dayOf(now) ? time : `${formatDue({ due_date: day, due_time: time })}`}</small>
            </li>
          );
        })}
      </ul>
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
