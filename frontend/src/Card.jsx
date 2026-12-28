import { formatDue } from "./api.js";

// Written by the code, not the model. React shows the strings as text, never as HTML.
export default function Card({ card: { label, text, due_date, due_time, links = [] } }) {
  return (
    <div className="card">
      <strong>{label}</strong> {text}
      {due_date && <small>{formatDue({ due_date, due_time })}</small>}
      {links.length > 0 && (
        <ul>
          {links.map(({ title, url, site }) => (
            <li key={url}>
              <a href={url} target="_blank" rel="noopener noreferrer">
                {title}
              </a>{" "}
              ({site})
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
