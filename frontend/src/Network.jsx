import { useEffect, useRef } from "react";

import { toolPoints } from "./capabilities.js";
import Drawing from "./drawing.js";

export default function Network({ network, trail, status, theme, enabled }) {
  const canvas = useRef(null);
  const drawing = useRef(null);

  useEffect(() => {
    drawing.current = new Drawing(canvas.current);
    return () => drawing.current.destroy();
  }, []);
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

  function point(event) {
    const box = canvas.current.getBoundingClientRect();
    drawing.current.pointer = { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  return (
    <div className="network">
      {/* The lists at the sides say the same in text. */}
      <canvas
        ref={canvas}
        aria-hidden="true"
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => (drawing.current.pointer = null)}
      />
    </div>
  );
}
