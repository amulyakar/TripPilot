/**
 * The dotted, flowing connectors of the pipeline diagram.
 *
 * Plain CSS dots on a moving background: cheap, crisp at any zoom, and the
 * app-wide reduced-motion rule (animation-duration 0.001ms, one iteration)
 * leaves them parked on a frame that looks identical to rest.
 * Rendered once by the diagram.
 */
export function FlowStyles() {
  return (
    <style>{`
      .flow-dots-x, .flow-dots-y {
        background-repeat: repeat;
        background-image: radial-gradient(circle at center, currentColor 1.6px, transparent 2.1px);
      }
      .flow-dots-x { background-size: 12px 4px; height: 4px; }
      .flow-dots-y { background-size: 4px 12px; width: 4px; }
      .flow-run-x { animation: flow-x 0.9s linear infinite; }
      .flow-run-x-rev { animation: flow-x-rev 0.9s linear infinite; }
      .flow-run-y { animation: flow-y 0.9s linear infinite; }
      @keyframes flow-x { to { background-position: 12px 0; } }
      @keyframes flow-x-rev { to { background-position: -12px 0; } }
      @keyframes flow-y { to { background-position: 0 12px; } }
    `}</style>
  );
}
