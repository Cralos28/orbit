import { useCallback, useEffect, useRef, useState } from "react";

import { request } from "./api.js";
import Routines from "./Routines.jsx";

const LOADING = { devices: [], most: 0, problem: null, loading: true };
// So that "escritorio" finds "Escritório".
const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const TABS = { status: "Estado", devices: "Dispositivos", routines: "Rotinas", reports: "Respostas erradas" };

// One subject at a time. In "Dispositivos" the user chooses which ones Orbit may know, and the name of each one.
export default function Settings({ onClose }) {
  const [tab, setTab] = useState("status");
  const [house, setHouse] = useState(LOADING);
  const [showAll, setShowAll] = useState(false);
  const [search, setSearch] = useState("");
  const dialog = useRef(null);
  const last = useRef(Promise.resolve()); // The last choice sent.

  const load = useCallback(async () => {
    const result = await request("/api/house");
    setHouse(result.error ? { ...LOADING, loading: false, problem: result.error } : result);
  }, []);

  useEffect(() => {
    dialog.current.showModal();
    load();
  }, [load]);

  // One choice at a time: a new name that arrived after "no access" would give the access back.
  function choose(device, name) {
    last.current = last.current.then(() => send(device, name));
    return last.current;
  }

  // Return what went wrong, or null.
  async function send(device, name) {
    const result = await request("/api/house", { device, name });
    if (result.error) return result.error;
    setHouse((current) => ({
      ...current,
      devices: current.devices.map((item) => (item.device === device ? { ...item, name: result.name } : item)),
    }));
    return null;
  }

  const { devices, most, problem, loading } = house;
  const known = devices.filter(({ name }) => name).length;
  const wanted = plain(search.trim());
  const listed = devices.filter((item) =>
    wanted
      ? plain(`${item.title} ${item.name ?? ""} ${item.device}`).includes(wanted)
      : showAll || item.useful || item.name
  );

  return (
    <dialog className="settings" ref={dialog} onClose={onClose} aria-labelledby="settings-title">
      <div className="top">
        <h2 id="settings-title">Definições</h2>
        <button type="button" onClick={() => dialog.current.close()}>
          Fechar
        </button>
        <nav aria-label="Temas">
          {Object.entries(TABS).map(([key, title]) => (
            <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)}>
              {title}
            </button>
          ))}
        </nav>
      </div>
      {tab === "status" && <Status />}
      {tab === "routines" && <Routines />}
      {tab === "reports" && <Reports />}
      {tab === "devices" && (
        <>
          {loading && <p className="empty">A ler o Home Assistant…</p>}
          {problem && (
            <p className="error" role="alert">
              {problem}{" "}
              <button type="button" onClick={load}>
                Tentar outra vez
              </button>
            </p>
          )}
          {!loading && !problem && (
            <>
              <p className="empty">
                O Orbit só conhece os que ligares aqui, pelo nome que lhes deres. Conhece {known} de {most} possíveis.
              </p>
              <div className="find">
                <input
                  type="search"
                  aria-label="Procurar um dispositivo"
                  placeholder="Procurar"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
                <button type="button" aria-pressed={showAll} onClick={() => setShowAll(!showAll)}>
                  Mostrar tudo ({devices.length})
                </button>
              </div>
              <ul>
                {listed.map((item) => (
                  <Device key={item.device} item={item} onChoose={choose} />
                ))}
              </ul>
              {!listed.length && <p className="empty">Não encontrei nenhum dispositivo.</p>}
            </>
          )}
        </>
      )}
    </dialog>
  );
}

const STATES = { on: "ligado", off: "desligado", down: "sem resposta" };

// What of Orbit is on. Asked each time the settings are opened.
function Status() {
  const [parts, setParts] = useState(null);
  const [problem, setProblem] = useState(null);

  useEffect(() => {
    request("/api/status").then((result) => (result.error ? setProblem(result.error) : setParts(result.parts)));
  }, []);

  return (
    <>
      {!parts && <p className={problem ? "error" : "empty"}>{problem ?? "A verificar…"}</p>}
      <ul>
        {parts?.map(({ name, state, detail }) => (
          <li key={name}>
            <div className="names">
              <strong>{name}</strong>
              {detail && <small>{detail}</small>}
            </div>
            <span className={`state ${state}`}>{STATES[state]}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

// The answers that the user marked as wrong, to turn into tests later.
function Reports() {
  const [reports, setReports] = useState([]);

  async function load(path, body) {
    const result = await request(path, body);
    if (!result.error) setReports(result.reports);
  }

  useEffect(() => {
    load("/api/reports");
  }, []);

  return (
    <>
      {!reports.length && <p className="empty">Ainda não marcaste nenhuma.</p>}
      <ul>
        {reports.map(({ id, day, question, answer, calls }) => (
          <li key={id}>
            <div className="names">
              <strong>{question}</strong>
              <span>{answer}</span>
              <small>
                {day}
                {calls.length > 0 && ` · ${calls.map(({ tool }) => tool).join(", ")}`}
              </small>
            </div>
            <button type="button" onClick={() => load("/api/reports/delete", { id })}>
              Apagar
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

function Device({ item, onChoose }) {
  const { device, title, name, state, controlled } = item;
  const [written, setWritten] = useState(name ?? title);
  const [error, setError] = useState(null);

  async function save(next) {
    setError(await onChoose(device, next));
  }

  // The name of a device that Orbit does not know is only saved when it is turned on.
  function rename() {
    if (name && written.trim() !== name) save(written);
    else setError(null);
  }

  return (
    <li>
      <div className="names">
        <input
          aria-label={`Nome de ${title}`}
          value={written}
          maxLength={60}
          onChange={(event) => setWritten(event.target.value)}
          onBlur={rename}
          onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        />
        <small title={device}>
          {title} · {state} · {controlled ? "ver e controlar" : "só ver"}
        </small>
        {error && (
          <small className="error" role="alert">
            {error}
          </small>
        )}
      </div>
      <input
        type="checkbox"
        role="switch"
        aria-label={`Acesso a ${title}`}
        checked={Boolean(name)}
        onChange={(event) => save(event.target.checked ? written : null)}
      />
    </li>
  );
}
