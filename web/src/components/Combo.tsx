import { useEffect, useMemo, useRef, useState } from "react";

export interface ComboItem { id: string; label: string; hint?: string; tone?: "good" | "bad" }

/** A searchable drop-down: click to see the whole list, type to narrow it, arrow keys and Enter to choose, × to clear. */
export function Combo({ items, value, onChange, placeholder, label, clearLabel }: { items: ComboItem[]; value: string; onChange(id: string): void; placeholder: string; label: string; clearLabel?: string }) {
  const chosen = items.find((i) => i.id === value);
  const [text, setText] = useState(chosen?.label ?? "");
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { setText(chosen?.label ?? ""); setTyped(false); }, [chosen?.label]);
  useEffect(() => {
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) { setOpen(false); setText(chosen?.label ?? ""); setTyped(false); } };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [chosen?.label]);
  const shown = useMemo(() => { const q = typed ? text.trim().toLowerCase() : ""; return q ? items.filter((i) => i.label.toLowerCase().includes(q)) : items; }, [items, text, typed]);
  const pick = (id: string) => { onChange(id); setOpen(false); setTyped(false); setText(items.find((i) => i.id === id)?.label ?? ""); };
  return (
    <div className="combo" ref={box}>
      <div className="combo-in">
        <span className="combo-ico" aria-hidden="true">⌕</span>
        <input role="combobox" aria-expanded={open} aria-controls="combo-list" aria-autocomplete="list" aria-label={label} autoComplete="off" value={text} placeholder={placeholder}
          onFocus={(e) => { setOpen(true); e.currentTarget.select(); }}
          onClick={() => setOpen(true)}
          onChange={(e) => { setText(e.target.value); setTyped(true); setOpen(true); setActive(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((a) => Math.min(shown.length - 1, a + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
            else if (e.key === "Enter") { e.preventDefault(); if (open && shown[active]) pick(shown[active].id); }
            else if (e.key === "Escape") { setOpen(false); setText(chosen?.label ?? ""); setTyped(false); }
          }} />
        {value && clearLabel !== undefined && <button className="combo-x" aria-label={clearLabel || "Clear"} onMouseDown={(e) => { e.preventDefault(); pick(""); }}>×</button>}
        <button className="combo-caret" tabIndex={-1} aria-label={open ? "Close the list" : "Open the list"} onMouseDown={(e) => { e.preventDefault(); setOpen((o) => !o); }}>{open ? "▴" : "▾"}</button>
      </div>
      {open && (
        <div className="combo-list" id="combo-list" role="listbox" aria-label={label}>
          {shown.length === 0 && <div className="combo-empty">Nothing matches “{text}”.</div>}
          {shown.map((i, n) => (
            <div key={i.id || "_all"} role="option" aria-selected={i.id === value} className={`combo-opt${n === active ? " act" : ""}${i.id === value ? " sel" : ""}`}
              onMouseEnter={() => setActive(n)} onMouseDown={(e) => { e.preventDefault(); pick(i.id); }}>
              <span>{i.label}</span>{i.hint && <span className={`combo-h ${i.tone ?? ""}`}>{i.hint}</span>}
            </div>))}
        </div>)}
    </div>
  );
}
