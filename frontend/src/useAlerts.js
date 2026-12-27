import { useCallback, useEffect, useRef, useState } from "react";

import { formatDue, request } from "./api.js";

const INTERVAL = 15_000;
const supported = "Notification" in window;

// Ask the server for due tasks, and show each one once as a browser notification.
export default function useAlerts() {
  const [alerts, setAlerts] = useState([]);
  const [permission, setPermission] = useState(
    supported ? Notification.permission : "unsupported"
  );
  const notified = useRef(new Set());

  const show = useCallback((result) => {
    if (result.error) return;
    setAlerts(result.alerts);
    if (!supported || Notification.permission !== "granted") return;
    for (const task of result.alerts) {
      if (notified.current.has(task.id)) continue;
      notified.current.add(task.id);
      const notification = new Notification(task.title, {
        body: formatDue(task),
        tag: `orbit-${task.id}`,
        lang: "pt-PT",
      });
      notification.onclick = () => window.focus();
    }
  }, []);

  const check = useCallback(async () => show(await request("/api/alerts")), [show]);

  useEffect(() => {
    check();
    const timer = setInterval(check, INTERVAL);
    window.addEventListener("focus", check);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [check]);

  async function answer(id, done) {
    show(await request("/api/alerts", { id, done }));
  }

  // Browsers only show the permission question after a click.
  async function allowNotifications() {
    setPermission(await Notification.requestPermission());
    check();
  }

  return { alerts, check, answer, permission, allowNotifications };
}
