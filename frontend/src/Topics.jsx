import { useState } from "react";

// What Orbit learned from the marked news. Each topic can be forgotten.
export default function Topics({ topics, onForget }) {
  const [asking, setAsking] = useState(null); // The topic waiting for a yes or a no.
  if (!topics.length) return null;

  function forget(topic) {
    setAsking(null);
    onForget(topic);
  }

  const list = (title, liked) => {
    const some = topics.filter((topic) => topic.liked === liked);
    return (
      some.length > 0 && (
        <>
          <h3>{title}</h3>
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
        </>
      )
    );
  };

  return (
    <details className="topics">
      <summary>O que aprendi com as tuas escolhas</summary>
      {list("Interessa-te", true)}
      {list("Não te interessa", false)}
    </details>
  );
}
