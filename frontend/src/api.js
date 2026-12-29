// Call the Python server. Failures come back as { error }, never as exceptions.
export async function request(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  try {
    return await (await fetch(path, options)).json();
  } catch {
    return { error: "Não consigo ligar ao Orbit. Confirma que o web.py está a correr." };
  }
}

// Call the server and yield its events, one JSON per line, as they arrive.
export async function* stream(path, body) {
  let finished = false;
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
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
