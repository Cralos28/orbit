import { formatDue } from "./api.js";

export default function Alerts({ alerts, onAnswer }) {
  return (
    <div className="alerts" role="status">
      {alerts.map((task) => (
        <section key={task.id} className="alert">
          <div>
            <strong>{task.title}</strong>
            <small>{formatDue(task)}</small>
          </div>
          <button onClick={() => onAnswer(task.id, false)}>Dispensar</button>
          <button className="primary" onClick={() => onAnswer(task.id, true)}>
            Já fiz
          </button>
        </section>
      ))}
    </div>
  );
}
