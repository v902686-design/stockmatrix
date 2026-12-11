import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useDebounced } from "../hooks";

interface Hit { symbol: string; name: string }

/** Company-name or symbol search. `value` is the opened stock: the box always shows "SYMBOL — Company name" for it, never a previous search. */
export function StockSearch({ value, name, onPick, placeholder = "Search by company name or symbol, e.g. Tata Motors or NTPC", autoFocus, id }:
  { value?: string; name?: string; onPick(symbol: string): void; placeholder?: string; autoFocus?: boolean; id?: string }) {
  const label = value ? (name ? `${value} — ${name}` : value) : "";
  const [text, setText] = useState(label);
  const [hits, setHits] = useState<Hit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const dq = useDebounced(text, 200);
  const typing = useRef(false);
  useEffect(() => { setText(label); typing.current = false; }, [label]);                    // follow the opened stock
  useEffect(() => {
    const q = dq.split(" — ")[0].trim();
    if (!typing.current || q.length < 2) { setHits([]); return; }
    let live = true;
    api.get<{ results: Hit[] }>("/search", { q, limit: 8 }).then((r) => live && setHits(r.results)).catch(() => live && setHits([]));
    return () => { live = false; };
  }, [dq]);
  const pick = (s: string) => { setOpen(false); typing.current = false; onPick(s); };
  return (
    <div className="searchbox grow">
      <input id={id} style={{ width: "100%" }} role="combobox" aria-expanded={open && hits.length > 0} aria-autocomplete="list" autoComplete="off" autoFocus={autoFocus}
        value={text} placeholder={placeholder} aria-label="Search for a stock"
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => { typing.current = true; setText(e.target.value); setOpen(true); setActive(-1); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(hits.length - 1, a + 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(-1, a - 1)); }
          else if (e.key === "Escape") setOpen(false);
          else if (e.key === "Enter") { e.preventDefault(); const s = active >= 0 ? hits[active].symbol : text.split(" — ")[0].trim(); if (s) pick(s); }
        }} />
      {open && hits.length > 0 && (
        <div className="suggest" role="listbox">
          {hits.map((h, i) => <button key={h.symbol} role="option" aria-selected={i === active} onMouseDown={(e) => { e.preventDefault(); pick(h.symbol); }}><span style={{ fontWeight: 600 }}>{h.symbol}</span><span className="mu">{h.name}</span></button>)}
        </div>
      )}
    </div>
  );
}
