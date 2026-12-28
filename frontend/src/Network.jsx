import { useEffect, useRef } from "react";

import { toolPoints } from "./capabilities.js";
import Drawing from "./drawing.js";

// Fills its parent, behind everything else. The sphere goes to the place of the element in `slot`.
export default function Network({ slot, network, trail, status, theme, enabled }) {
  const canvas = useRef(null);
  const drawing = useRef(null);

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
  }, [status]);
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

  // The lists say the same in text.
  return <canvas ref={canvas} aria-hidden="true" />;
}
