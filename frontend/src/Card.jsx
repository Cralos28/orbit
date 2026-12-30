// Written by the code, not the model. React shows the strings as text, never as HTML.
export default function Card({ card: { label, text, links = [], events } }) {
  return (
    <div className={events ? "card in-agenda" : "card"}>
      <strong>{label}</strong> {text}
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
