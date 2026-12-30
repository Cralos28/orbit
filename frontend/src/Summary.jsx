import { useEffect, useRef, useState } from "react";

import { Event, useAgenda } from "./Agenda.jsx";
import { formatDay } from "./api.js";
import Topics from "./Topics.jsx";

const GREETING = 3.2; // Seconds that the greeting stays.
const LEAVING = 400; // Milliseconds of the animation of a part that leaves.
const TICK = 100;
const CHOICES = [
  [true, "Interessa"],
  [false, "Não interessa"],
];

// The summary of the day, one part at a time. It moves on by itself, and can be paused or skipped.
export default function Summary({ slot, hello, wait, brief, agendaDay, topics, onRate, onForget, onTrail, onFinish }) {
  const [level, setLevel] = useState(-1); // -1 is the greeting.
  const [leaving, setLeaving] = useState(false);
  const [spent, setSpent] = useState(0);
  const [paused, setPaused] = useState(
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  const [reading, setReading] = useState(false); // The mouse is over the text.
  const [waiting, setWaiting] = useState(wait); // Nobody is at the computer yet.
  const timer = useRef(null);

  const hasNews = brief.working || brief.news.length + brief.notes.length > 0;
  const agenda = useAgenda(agendaDay, agendaDay);
  const today = (agenda.days[0]?.events ?? []).filter(({ over }) => !over);
  const levels = [
    agendaDay && {
      name: "Agenda",
      title: agenda.problem || today.length ? "O que tens hoje" : "Hoje não tens nada marcado",
      seconds: 4 + 2 * today.length,
      trail: { capability: "calendar", ids: [0] },
      items: today.map((event, index) => <Event key={index} event={event} />),
      notes: agenda.problem ? [agenda.problem] : [],
    },
    hasNews && {
      name: "Notícias",
      title: "As notícias de hoje nas tuas áreas",
      seconds: 5 + 2.7 * brief.news.length,
      busy: brief.working,
      trail: { capability: "news", ids: brief.news.map(({ id }) => id) },
      items: brief.news.map((item) => <Article key={item.id} item={item} onRate={act(onRate)} />),
      learned: true,
      notes: [...(brief.working ? ["A preparar as notícias…"] : []), ...brief.notes],
    },
  ].filter(Boolean);
  const current = levels[level];

  // Whoever presses a button wants to stay here.
  function act(action) {
    return (...values) => {
      setPaused(true);
      action(...values);
    };
  }

  function show(next) {
    clearTimeout(timer.current);
    setLeaving(true);
    timer.current = setTimeout(() => {
      if (next >= levels.length) return onFinish();
      setLeaving(false);
      setSpent(0);
      setReading(false);
      setLevel(Math.max(next, -1));
    }, LEAVING);
  }

  useEffect(() => () => clearTimeout(timer.current), []);

  useEffect(() => {
    if (!waiting) return;
    const arrive = () => setWaiting(false);
    const signs = ["pointermove", "pointerdown", "keydown"];
    signs.forEach((sign) => window.addEventListener(sign, arrive));
    return () => signs.forEach((sign) => window.removeEventListener(sign, arrive));
  }, [waiting]);

  const stopped = paused || reading || waiting || leaving || current?.busy;
  useEffect(() => {
    if (stopped) return;
    const clock = setInterval(() => {
      if (!document.hidden) setSpent((seconds) => seconds + TICK / 1000);
    }, TICK);
    return () => clearInterval(clock);
  }, [stopped, level]);

  const seconds = current?.seconds ?? GREETING;
  const over = spent >= seconds;
  useEffect(() => {
    if (over && !stopped) show(level + 1);
  });

  // Light up what this part uses. The text avoids doing it again when nothing changed.
  const used = JSON.stringify(current && !leaving && current.trail.ids.length ? [current.trail] : []);
  useEffect(() => onTrail(JSON.parse(used)), [used, onTrail]);

  useEffect(() => {
    function press(event) {
      if (event.key === "ArrowRight") show(level + 1);
      else if (event.key === "ArrowLeft") show(level - 1);
      else if (event.key === " " && !event.target.closest("button, a")) setPaused((value) => !value);
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });

  return (
    <div className="summary">
      <main className={current ? "beside" : ""}>
        <div className="slot" ref={slot} />
        {current ? (
          <section
            key={level}
            className={`level ${leaving ? "leaving" : ""}`}
            onPointerEnter={(event) => setReading(event.pointerType === "mouse")}
            onPointerLeave={() => setReading(false)}
            onPointerDown={(event) => event.pointerType !== "mouse" && setPaused(true)}
          >
            <h2 role="status">{current.title}</h2>
            <Items>{current.items}</Items>
            {current.notes?.map((note) => (
              <p key={note} className="empty">
                {note}
              </p>
            ))}
            {current.learned && !current.busy && <Topics topics={topics} onForget={act(onForget)} />}
          </section>
        ) : (
          <div className={`hello ${leaving ? "leaving" : ""}`}>
            <h2 role="status">{hello}</h2>
            <p>Este é o teu resumo do dia.</p>
          </div>
        )}
      </main>
      <div className="steps">
        <nav aria-label="Partes do resumo">
          {levels.map(({ name }, index) => (
            <button
              key={name}
              type="button"
              aria-current={index === level ? "step" : undefined}
              style={{ "--share": index < level ? 1 : index === level ? Math.min(spent / seconds, 1) : 0 }}
              onClick={() => show(index)}
            >
              {name}
            </button>
          ))}
        </nav>
        <button type="button" onClick={() => show(level - 1)} disabled={level < 0}>
          Anterior
        </button>
        <button type="button" onClick={() => setPaused(!paused)}>
          {paused ? "Continuar" : "Pausa"}
        </button>
        <button type="button" onClick={() => show(level + 1)}>
          Seguinte
        </button>
      </div>
    </div>
  );
}

// Items appear one by one, as the light reaches their points. Later ones appear right away.
function Items({ children }) {
  const first = useRef(children.length).current;
  return (
    <ul>
      {children.map((child, index) => (
        <li key={child.key} style={{ "--turn": index < first ? index : 0 }}>
          {child}
        </li>
      ))}
    </ul>
  );
}

// React shows the texts as text, never as HTML.
function Article({ item: { id, area, site, title, summary, url, published, interesting, reason }, onRate }) {
  return (
    <div className="item">
      <div>
        <strong>{area}</strong>{" "}
        <small>
          {site}, {formatDay(published)}
        </small>
        <p>
          <a href={url} title={title} lang={summary ? undefined : "en"} target="_blank" rel="noopener noreferrer">
            {summary || title}
          </a>
        </p>
        {reason && <small>Porque te interessaste por “{reason}”</small>}
      </div>
      {CHOICES.map(([value, name]) => (
        <button
          key={name}
          type="button"
          aria-pressed={interesting === value}
          onClick={() => onRate(id, interesting === value ? null : value)}
        >
          {name}
        </button>
      ))}
    </div>
  );
}
