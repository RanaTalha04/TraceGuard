export function EventIdChip({ id, onSelect }: { id: string; onSelect?: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onSelect?.(id)}
      className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-xs hover:border-accent hover:text-accent"
      title="Show in timeline"
    >
      {id}
    </button>
  );
}

/** Render text, turning "(id, id)" citations into clickable chips. Text is
 * rendered as React text nodes, never as HTML. */
export function CitedText({ text, known, onSelect }: { text: string; known: Set<string>; onSelect: (id: string) => void }) {
  const parts = text.split(/(\([^()]+\))/g);
  return (
    <>
      {parts.map((part, i) => {
        const m = part.match(/^\(([^()]+)\)$/);
        if (m) {
          const ids = m[1].split(/,\s*/);
          if (ids.every((id) => known.has(id))) {
            return (
              <span key={i} className="inline-flex flex-wrap gap-1 align-baseline">
                {ids.map((id) => <EventIdChip key={id} id={id} onSelect={onSelect} />)}
              </span>
            );
          }
        }
        return <span key={i}>{part}</span>;
      })}
    </>
  );
}
