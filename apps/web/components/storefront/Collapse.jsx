/**
 * Smooth open/close for accordion panels: the grid row animates 0fr ↔ 1fr, so the
 * panel eases to its real content height (no fixed max-height guess) and fades.
 * Closed content is `inert`, so it can't be tabbed into or read by screen readers.
 * Put spacing inside `children` (padding, not margin) so nothing peeks out when closed.
 */
export default function Collapse({ open, id, children, className = "" }) {
  return (
    <div
      id={id}
      inert={!open}
      className={`grid transition-[grid-template-rows,opacity] duration-300 ease-in-out motion-reduce:transition-none ${
        open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
      } ${className}`.trim()}
    >
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  );
}
