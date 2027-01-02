import { useEffect, useState } from "react";

import { request } from "./api.js";

// A name, such as "modo cinema", that turns several lights and sockets on or off.
export default function Routines() {
  const [data, setData] = useState(null); // { routines, devices }
  const [name, setName] = useState("");
  const [steps, setSteps] = useState({}); // The action of each chosen device.
  const [error, setError] = useState(null);

  useEffect(() => {
    load("/api/routines");
  }, []);

  async function load(path, body) {
    const result = await request(path, body);
    if (result.error) setError(result.error);
    else {
      setData(result);
      setError(null);
    }
    return !result.error;
  }

  async function save(event) {
    event.preventDefault();
    const chosen = Object.entries(steps)
      .filter(([, action]) => action)
      .map(([device, action]) => ({ device, action }));
    if (await load("/api/routines", { name, steps: chosen })) {
      setName("");
      setSteps({});
    }
  }

  function edit(routine) {
    setName(routine.name);
    setSteps(Object.fromEntries(routine.steps.map(({ device, action }) => [device, action])));
    setError(null);
  }

  if (!data) return <p className={error ? "error" : "empty"}>{error ?? "A carregar…"}</p>;
  const called = Object.fromEntries(data.devices.map(({ device, name }) => [device, name]));
  return (
    <>
      <p className="empty">Diz o nome, como “ativa o modo cinema”, e o Orbit faz tudo de uma vez.</p>
      <ul>
        {data.routines.map((routine) => (
          <li key={routine.id}>
            <div className="names">
              <strong>{routine.name}</strong>
              <small>
                {routine.steps
                  .map(({ device, action }) => `${action} ${called[device] ?? "um aparelho que já não conheço"}`)
                  .join(" · ")}
              </small>
            </div>
            <button type="button" onClick={() => edit(routine)}>
              Mudar
            </button>
            <button type="button" onClick={() => load("/api/routines/delete", { id: routine.id })}>
              Apagar
            </button>
          </li>
        ))}
      </ul>
      {!data.devices.length ? (
        <p className="empty">Primeiro liga, em “Dispositivos”, uma luz ou uma tomada.</p>
      ) : (
        <form onSubmit={save}>
          <div className="find">
            <input
              aria-label="Nome da rotina"
              placeholder="Nome, como “modo cinema”"
              value={name}
              maxLength={40}
              onChange={(event) => setName(event.target.value)}
            />
            <button>Guardar</button>
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <ul>
            {data.devices.map(({ device, name }) => (
              <li key={device}>
                <span className="names">{name}</span>
                <select
                  aria-label={`O que fazer a ${name}`}
                  value={steps[device] ?? ""}
                  onChange={(event) => setSteps({ ...steps, [device]: event.target.value })}
                >
                  <option value="">não mexer</option>
                  <option value="ligar">ligar</option>
                  <option value="desligar">desligar</option>
                </select>
              </li>
            ))}
          </ul>
        </form>
      )}
    </>
  );
}
