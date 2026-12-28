import { formatDue } from "./api.js";

const CHOICES = [
  [true, "Interessa"],
  [false, "Não interessa"],
];

// The news of the day. React shows the texts as text, never as HTML.
export default function Brief({ news, working, notes, onRate }) {
  const areas = [...new Set(news.map(({ area }) => area))];
  return (
    <div className="brief">
      {areas.map((area) => (
        <section key={area} aria-label={area}>
          <h2>{area}</h2>
          <ul>
            {news
              .filter((item) => item.area === area)
              .map(({ id, site, title, summary, url, published, interesting }) => (
                <li key={id}>
                  {summary && <p>{summary}</p>}
                  <a href={url} target="_blank" rel="noopener noreferrer" lang="en">
                    {title}
                  </a>
                  <div className="rate">
                    <small>
                      {site}, {formatDue({ due_date: published })}
                    </small>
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
                </li>
              ))}
          </ul>
        </section>
      ))}
      {working && <p className="empty">A preparar as notícias…</p>}
      {notes.map((note) => (
        <p key={note} className="empty">
          {note}
        </p>
      ))}
    </div>
  );
}
