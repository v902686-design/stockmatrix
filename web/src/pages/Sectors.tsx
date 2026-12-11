import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Bars } from "../components/charts";
import { Combo } from "../components/Combo";
import { Card, ErrorNote, Loading, Notice, Pills, Table } from "../components/ui";
import { money, num } from "../format";
import { useLoad, useRemembered } from "../hooks";
import type { Any } from "../types";

const SORTS = ["Market cap", "P/E (low to high)", "Name (A to Z)"] as const;
const key: Record<(typeof SORTS)[number], (a: Any, b: Any) => number> = {
  "Market cap": (a, b) => (b.mcap ?? 0) - (a.mcap ?? 0),
  "P/E (low to high)": (a, b) => (a.pe == null ? 1 : b.pe == null ? -1 : a.pe - b.pe),
  "Name (A to Z)": (a, b) => String(a.name).localeCompare(String(b.name)),
};

export function SectorsPage() {
  const nav = useNavigate();
  const [sector, setSector] = useRemembered<string>("sec_sector", "");            // remembered, so coming back from a company page keeps the selection
  const [ind, setInd] = useRemembered<string>("sec_ind", "");
  const [sort, setSort] = useRemembered<(typeof SORTS)[number]>("sec_sort", "Market cap");
  const [shown, setShown] = useRemembered<number>("sec_shown", 25);
  const all = useLoad(() => api.get<{ sectors: { path: string; title: string; pct: number | null }[]; performance: { name: string; pct: number }[] }>("/sectors"), []);
  const inds = useLoad(() => api.get<{ industries: { path: string; title: string }[] }>("/sectors/industries", { path: sector }), [sector], !!sector);
  const path = sector ? (ind && inds.data?.industries.some((i) => i.path === ind) ? ind : sector) : "";
  const cos = useLoad(() => api.get<{ companies: Any[]; summary: { count: number; median_pe: number | null; total_mcap_cr: number } }>("/sectors/companies", { path }), [path], !!path);

  const perf = all.data?.performance ?? [];
  const half = Math.max(1, Math.floor(perf.length / 2));
  const rows = [...(cos.data?.companies ?? [])].sort(key[sort]);
  const top = Math.max(1, ...rows.map((r) => r.mcap ?? 0));
  return (
    <div className="stack">
      <h1 className="h1">Sectors</h1>
      {perf.length > 0 && <div className="grid g2"><Card title="Leading" sub="Sector performance today"><Bars rows={perf.slice(0, half)} /></Card><Card title="Lagging"><Bars rows={[...perf.slice(half)].reverse()} /></Card></div>}
      <h2 className="h2">Explore a sector</h2>
      {all.loading && !all.data ? <Loading rows={2} /> : all.error ? <ErrorNote error={all.error} retry={all.reload} /> : (
        <div className="stack">
          <div className="sector-pick"><Combo label="Sector" placeholder="Search or pick a sector, e.g. Banks or IT" value={sector} clearLabel="Clear sector"
            onChange={(v) => { setSector(v); setInd(""); setShown(25); }}
            items={all.data!.sectors.map((s) => ({ id: s.path, label: s.title, hint: s.pct == null ? undefined : `${s.pct >= 0 ? "+" : ""}${s.pct.toFixed(1)}% today`, tone: s.pct == null ? undefined : s.pct >= 0 ? "good" : "bad" }))} />
            {sector && (inds.data?.industries.length ?? 0) > 0 && <Combo label="Industry" placeholder="All industries" value={path === sector ? "" : path} clearLabel="All industries"
              onChange={(v) => { setInd(v); setShown(25); }} items={inds.data!.industries.map((i) => ({ id: i.path, label: i.title }))} />}</div>
          {!sector ? <Notice tone="info">Choose a sector to see its companies.</Notice> : (<>
            {cos.loading && !cos.data ? <Loading rows={5} /> : cos.error ? <ErrorNote error={cos.error} retry={cos.reload} /> : cos.data && (
              <Card>
                <div className="grid g3" style={{ marginBottom: 12 }}>
                  <div className="tile"><div className="tl">Companies</div><div className="tv">{cos.data.summary.count}</div></div>
                  <div className="tile"><div className="tl">Median P/E</div><div className="tv">{cos.data.summary.median_pe == null ? "n/a" : num(cos.data.summary.median_pe)}</div></div>
                  <div className="tile"><div className="tl">Combined market cap</div><div className="tv">Rs {Math.round(cos.data.summary.total_mcap_cr).toLocaleString("en-IN")} Cr</div></div>
                </div>
                <div className="row between"><Pills label="Sort by" value={sort} onChange={setSort} items={SORTS.map((s) => ({ id: s, label: s }))} /></div>
                <div style={{ marginTop: 10 }}>
                  <Table head={[{ label: "Company name" }, { label: "PE", num: true }, { label: "Market cap (Cr.)", num: true }]}>
                    {rows.slice(0, shown).map((r) => <tr key={r.symbol}>
                      <td><button className="sym" onClick={() => nav(`/research/${r.symbol}`)} title={`Research ${r.symbol}`}>{r.name}</button><div className="sub">{r.symbol}{r.industry ? ` · ${r.industry}` : ""}</div></td>
                      <td className="num">{r.pe == null ? "-" : num(r.pe)}</td>
                      <td className="num">{r.mcap == null ? "-" : money(r.mcap).replace("Rs ", "").replace(/\.\d+$/, "")}{r.mcap != null && <div className="meter" style={{ marginTop: 4, minWidth: 90 }}><i style={{ width: `${(r.mcap / top) * 100}%` }} /></div>}</td></tr>)}
                  </Table>
                </div>
                <div className="row between" style={{ marginTop: 8 }}><span className="sub">Showing {Math.min(shown, rows.length)} of {rows.length}</span>{shown < rows.length && <button className="btn" onClick={() => setShown(shown + 25)}>Show more</button>}</div>
              </Card>)}
          </>)}
        </div>)}
    </div>
  );
}
