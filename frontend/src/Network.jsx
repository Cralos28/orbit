import { useEffect, useRef } from "react";

import { toolPoints } from "./capabilities.js";
import Drawing from "./drawing.js";

// Fills its parent, behind everything else. Orbit goes to the place of the element in `slot`.
// `written` is how many letters of the answer are already on the page. It sleeps until it is `awake`.
export default function Network({ slot, network, trail, status, awake, written, theme, enabled }) {
  const canvas = useRef(null);
  const drawing = useRef(null);
  const before = useRef(0);

  useEffect(() => {
    drawing.current = new Drawing(canvas.current, slot);
    return () => drawing.current.destroy();
  }, [slot]);
  useEffect(() => {
    // The tools go last, because the links use the position of each point.
    const points = [...network.points, ...toolPoints(enabled)];
    drawing.current.setNetwork({ points, links: network.links });
  }, [network, enabled]);
  useEffect(() => drawing.current.setTrail(trail), [trail]);
  useEffect(() => {
    drawing.current.status = status;
    drawing.current.awake = awake;
  }, [status, awake]);
  useEffect(() => {
    if (written > before.current) drawing.current.speak(written - before.current);
    before.current = written;
  }, [written]);
  useEffect(() => drawing.current.readColours(), [theme]);

  useEffect(() => {
    function point(event) {
      const box = canvas.current.getBoundingClientRect();
      drawing.current.pointer = { x: event.clientX - box.left, y: event.clientY - box.top };
    }
    window.addEventListener("pointermove", point);
    window.addEventListener("pointerdown", point);
    return () => {
      window.removeEventListener("pointermove", point);
      window.removeEventListener("pointerdown", point);
    };
  }, []);

  return <canvas ref={canvas} aria-hidden="true" />;
}
