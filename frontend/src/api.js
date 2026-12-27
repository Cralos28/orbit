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

export function formatDate(isoDate) {
  // Noon avoids the date moving a day because of the time zone.
  return new Date(`${isoDate}T12:00:00`).toLocaleDateString("pt-PT", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}
