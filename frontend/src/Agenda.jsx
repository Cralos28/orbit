import { useEffect, useRef, useState } from "react";

import { dayOf, formatDay, request } from "./api.js";
import { recall, remember } from "./storage.js";

const INTERVAL = 300_000;
const NOTHING = { days: [], problem: null };
const VIEWS = { month: "Mês", week: "Semana" };
const WEEK = [0, 1, 2, 3, 4, 5, 6];

// Days are written like "2027-03-10". Noon avoids the date moving a day because of the time zone.
const read = (day) => new Date(`${day}T12:00:00`);
const write = (date, options) => date.toLocaleDateString("pt-PT", options);
// Written here because browsers do not agree on the short names.
const weekday = (day) => write(read(day), { weekday: "long" }).slice(0, 3);
const short = (day) => `${read(day).getDate()} ${write(read(day), { month: "long" }).slice(0, 3)}`;

function add(day, count) {
  const date = read(day);
  date.setDate(date.getDate() + count);
  return dayOf(date);
}
const monday = (day) => add(day, -((read(day).getDay() + 6) % 7));

function monthAfter(day, count) {
  const date = read(day);
  return dayOf(new Date(date.getFullYear(), date.getMonth() + count, 1));
}

// The events between two days, read again from time to time. Without days it reads nothing.
export function useAgenda(first, last) {
  const [found, setFound] = useState(NOTHING);
  useEffect(() => {
    if (!first) return;
    let current = true;
    async function look() {
      const result = await request(`/api/agenda/${first}/${last}`);
      if (current && !result.error) setFound(result);
    }
    look();
    const timer = setInterval(look, INTERVAL);
    window.addEventListener("focus", look);
    return () => {
      current = false;
      clearInterval(timer);
      window.removeEventListener("focus", look);
    };
  }, [first, last]);
  return found;
}

// The calendar next to Orbit, by month or by week. `used` are the events of the last answer: they
// light up, and the calendar goes to the day of the first one.
export default function Agenda({ today, used }) {
  const [view, setView] = useState(() => (recall("agenda-view") === "week" ? "week" : "month"));
  const [chosen, setChosen] = useState(null); // Without a day, it is today.
  const followed = useRef(false);

  useEffect(() => {
    if (used.length) setChosen(used[0].day);
    else if (followed.current) setChosen(null);
    followed.current = used.length > 0;
  }, [used]);

  const day = chosen ?? today;
  const month = monthAfter(day, 0);
  const start = monday(view === "month" ? month : day);
  const weeks = view === "month" ? Math.ceil((read(add(monthAfter(day, 1), -1)) - read(start)) / 864e5 / 7 + 0.01) : 1;
  const end = add(start, weeks * 7 - 1);
  const { days, problem } = useAgenda(start, end);
  const eventsOf = (wanted) => days.find((found) => found.day === wanted)?.events ?? [];
  const lit = new Set(used.map(nameOf));

  function choose(name) {
    remember("agenda-view", name);
    setView(name);
  }

  function move(count) {
    const next = view === "month" ? monthAfter(day, count) : add(day, 7 * count);
    // Coming back to this month or week shows today.
    const back = view === "month" ? monthAfter(today, 0) === next : monday(today) === monday(next);
    setChosen(back ? null : next);
  }

  const title =
    view === "month"
      ? write(read(month), { month: "long", year: "numeric" })
      : `${short(start)} a ${short(end)}`;

  return (
    <aside className="agenda" aria-label="Agenda">
      <div className="views" role="group" aria-label="Vista da agenda">
        {Object.entries(VIEWS).map(([name, label]) => (
          <button key={name} type="button" aria-pressed={view === name} onClick={() => choose(name)}>
            {label}
          </button>
        ))}
        {day !== today && (
          <button type="button" className="back" onClick={() => setChosen(null)}>
            Hoje
          </button>
        )}
      </div>
      <div className="period">
        <h2 aria-live="polite">{title}</h2>
        <button type="button" onClick={() => move(-1)} aria-label={view === "month" ? "Mês anterior" : "Semana anterior"}>
          ‹
        </button>
        <button type="button" onClick={() => move(1)} aria-label={view === "month" ? "Mês seguinte" : "Semana seguinte"}>
          ›
        </button>
      </div>
      {problem && <p className="error">{problem}</p>}
      {view === "month" ? (
        <>
          <div className="month">
            {WEEK.map((n) => (
              <span key={n}>{weekday(add(start, n))}</span>
            ))}
            {Array.from({ length: weeks * 7 }, (_, n) => add(start, n)).map((cell) => {
              const count = eventsOf(cell).length;
              const marks = [cell === today && "now", monthAfter(cell, 0) !== month && "out"].filter(Boolean);
              return (
                <button
                  key={cell}
                  type="button"
                  className={marks.join(" ")}
                  aria-pressed={cell === day}
                  aria-label={`${formatDay(cell)}, ${count === 1 ? "1 evento" : `${count} eventos`}`}
                  onClick={() => setChosen(cell === today ? null : cell)}
                >
                  {read(cell).getDate()}
                  {/* The more events, the bigger the point. */}
                  {count > 0 && <i style={{ "--size": `${Math.min(2 + 1.5 * count, 9)}px` }} />}
                </button>
              );
            })}
          </div>
          <h2>{day === today ? "Hoje" : formatDay(day)}</h2>
          <Events events={eventsOf(day)} lit={lit} />
        </>
      ) : (
        WEEK.map((n) => add(start, n)).map((row) => (
          <section key={row} className={row === today ? "day now" : "day"}>
            <h3 aria-label={formatDay(row)}>
              {weekday(row)} <strong>{read(row).getDate()}</strong>
            </h3>
            <Events events={eventsOf(row)} lit={lit} />
          </section>
        ))
      )}
    </aside>
  );
}

const nameOf = ({ start, title }) => `${start} ${title}`;

// React shows the titles as text, never as HTML: other people may have written them.
export function Events({ events, lit = new Set() }) {
  if (!events.length) return <p className="empty">Nada marcado</p>;
  return (
    <ul>
      {events.map((event, index) => (
        <li key={index}>
          <Event event={event} lit={lit.has(nameOf(event))} />
        </li>
      ))}
    </ul>
  );
}

export function Event({ event: { when, title, place, over }, lit = false }) {
  return (
    <div className={`event ${lit ? "lit" : over ? "over" : ""}`}>
      <time>{when}</time>
      <div>
        {title}
        {place && <small>{place}</small>}
      </div>
    </div>
  );
}
