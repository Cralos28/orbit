import { recall, remember } from "./storage.js";

const KEY = "orbit-key";
let key = recall(KEY);

// The link that web.py prints has the key after "#". It is kept for this address and port only, and
// taken out of the address bar.
function takeKey() {
  const given = new URLSearchParams(location.hash.slice(1)).get("key");
  if (!given) return false;
  key = given;
  remember(KEY, key);
  history.replaceState(null, "", location.pathname);
  return true;
}

takeKey();
// Pasting the link in a tab that is already open does not load the page again.
addEventListener("hashchange", () => takeKey() && location.reload());

// A GET without a body, and a POST with one. Every request to the server goes through here.
export function call(path, body) {
  const headers = key ? { Authorization: `Bearer ${key}` } : {};
  if (!body) return fetch(path, { headers });
  headers["Content-Type"] = "application/json";
  return fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
}

// Call the Python server. Failures come back as { error }, never as exceptions.
export async function request(path, body) {
  try {
    return await (await call(path, body)).json();
  } catch {
    return { error: "Não consigo ligar ao Orbit. Confirma que o web.py está a correr." };
  }
}

// Call the server and yield its events, one JSON per line, as they arrive.
export async function* stream(path, body) {
  let finished = false;
  try {
    const response = await call(path, body);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      const lines = (buffer + (value ?? "")).split("\n");
      buffer = done ? "" : lines.pop();
      for (const line of lines.filter(Boolean)) {
        const event = JSON.parse(line);
        finished = Boolean(event.answer ?? event.error ?? event.confirm);
        yield event;
      }
      if (done) break;
    }
  } catch {
    // Reported below.
  }
  if (!finished) yield { error: "Perdi a ligação ao Orbit. Confirma que o web.py está a correr." };
}

const pad = (number) => String(number).padStart(2, "0");
export const dayOf = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;

export function formatDay(day) {
  // Noon avoids the date moving a day because of the time zone.
  return new Date(`${day}T12:00:00`).toLocaleDateString("pt-PT", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}
