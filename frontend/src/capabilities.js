// What Orbit can use. `doing` is shown while it works.
const DOING = {
  memories: "a ver o que sei de ti",
  conversations: "a procurar em conversas antigas",
  weather: "a ver a meteorologia",
  calendar: "a ver a tua agenda",
  sums: "a fazer as contas",
  web: "a pesquisar na web",
  home: "a ver a tua casa",
};
// These save nothing in the database, so each one is a point itself, with the id 0.
const TOOLS = { weather: "Meteorologia", calendar: "Agenda", sums: "Contas", web: "Pesquisa", home: "Casa" };

export const doingOf = (id) => DOING[id];

export const toolPoints = (enabled) =>
  Object.keys(TOOLS)
    .filter((id) => enabled.includes(id))
    .map((id) => ({ kind: id, id: 0, label: TOOLS[id], words: 1 }));
