// What Orbit can use, with the names shown to the user.
const NAMES = {
  tasks: "Tarefas",
  memories: "Memórias",
  conversations: "Conversas",
  weather: "Meteorologia",
  sums: "Contas",
  web: "Pesquisa",
  news: "Notícias",
};
// These save nothing in the database, so each one is a point itself, with the id 0.
const TOOLS = ["weather", "sums", "web"];

export const nameOf = (id) => NAMES[id];

export const toolPoints = (enabled) =>
  TOOLS.filter((id) => enabled.includes(id)).map((id) => ({ kind: id, id: 0, label: nameOf(id) }));
