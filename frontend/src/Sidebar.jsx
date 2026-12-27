import { formatDate } from "./api.js";

export default function Sidebar({ tasks, memories, model, onClose }) {
  return (
    <aside>
      <div className="brand">
        <h1>Orbit</h1>
        <button onClick={onClose}>Esconder</button>
      </div>

      <section>
        <h2>Tarefas</h2>
        {tasks.length === 0 && <p className="empty">Não tens tarefas por fazer.</p>}
        <ul>
          {tasks.map((task) => (
            <li key={task.id}>
              {task.title}
              <small>{task.due_date ? formatDate(task.due_date) : "sem prazo"}</small>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Memórias</h2>
        {memories.length === 0 && <p className="empty">Ainda não guardei nada sobre ti.</p>}
        <ul>
          {memories.map((memory) => (
            <li key={memory.id}>{memory.content}</li>
          ))}
        </ul>
      </section>

      {model && <p className="model">{model}</p>}
    </aside>
  );
}
