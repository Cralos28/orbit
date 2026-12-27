"use strict";

// Text from the model or the user is always shown with textContent, never as HTML.
const element = (id) => document.getElementById(id);
let confirmation = null;
let confirmationTimer = null;

function addMessage(kind, text) {
  const message = document.createElement("div");
  message.className = `message ${kind}`;
  message.textContent = text;
  element("messages").append(message);
  message.scrollIntoView({ block: "end" });
  return message;
}

function showTasks(tasks) {
  const items = tasks.map((task) => {
    const item = document.createElement("li");
    item.textContent = task.title;
    if (task.due_date) {
      const due = document.createElement("small");
      // Noon avoids the date moving a day because of the time zone.
      due.textContent = new Date(`${task.due_date}T12:00:00`).toLocaleDateString("pt-PT", {
        weekday: "long", day: "numeric", month: "long",
      });
      item.append(due);
    }
    return item;
  });
  if (!items.length) {
    const empty = document.createElement("li");
    empty.textContent = "Não tens tarefas por fazer.";
    items.push(empty);
  }
  element("tasks").replaceChildren(...items);
}

async function request(path, body) {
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

function setBusy(busy) {
  element("send").disabled = busy;
  element("messages").setAttribute("aria-busy", busy);
}

function hideConfirmation() {
  clearTimeout(confirmationTimer);
  confirmation = null;
  element("confirm").hidden = true;
}

function showConfirmation(data) {
  confirmation = data.id;
  element("question").textContent = data.question;
  element("confirm").hidden = false;
  element("cancel").focus();
  // Answer "no" shortly before the server gives up waiting.
  confirmationTimer = setTimeout(() => answerConfirmation(false), (data.seconds - 3) * 1000);
}

// Send a request and show what comes back: an answer, an error or a confirmation.
async function exchange(path, body) {
  setBusy(true);
  const waiting = addMessage("waiting", "A pensar…");
  const result = await request(path, body);
  waiting.remove();

  if (result.confirm) {
    showConfirmation(result.confirm);
    return;
  }
  if (result.error) addMessage("error", result.error);
  else addMessage("assistant", result.answer);

  const state = await request("/api/state");
  if (state.tasks) showTasks(state.tasks);
  setBusy(false);
  element("text").focus();
}

function answerConfirmation(accepted) {
  if (!confirmation) return;
  const id = confirmation;
  hideConfirmation();
  exchange("/api/confirm", { id, accepted });
}

element("form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = element("text").value.trim();
  if (!text || element("send").disabled) return;
  element("text").value = "";
  addMessage("user", text);
  exchange("/api/messages", { text });
});
element("accept").addEventListener("click", () => answerConfirmation(true));
element("cancel").addEventListener("click", () => answerConfirmation(false));

(async () => {
  const state = await request("/api/state");
  if (state.error) {
    addMessage("error", state.error);
    return;
  }
  state.messages.forEach((message) => addMessage(message.role, message.content));
  showTasks(state.tasks);
  element("text").focus();
})();
