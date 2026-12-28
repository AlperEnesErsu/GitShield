import { useMemo } from "react";
import { Link } from "react-router-dom";
import { formatNumber, TipRow, useTooltip } from "./charts";
import type { Pulse } from "../api";
import type { Project } from "./projects";

/** Projects × weeks: which projects are moving, which went quiet. Darker = more commits. */
export function PulseMatrix({ projects, pulse, labels, ticks }: {
  projects: Project[];
  pulse: Pulse;
  /** Full label of each week, for the tooltip. */
  labels: string[];
  /** Short axis label of each week. */
  ticks: string[];
}) {
  const tip = useTooltip();
  const rows = useMemo(() => projects
    .filter((p) => pulse.repos[p.repo.full_name])
    .map((p) => ({ p, values: pulse.repos[p.repo.full_name] }))
    .map((r) => ({ ...r, total: r.values.reduce((n, v) => n + v, 0) }))
    .sort((a, b) => b.total - a.total || (b.p.repo.pushed_at ?? "").localeCompare(a.p.repo.pushed_at ?? "")),
  [projects, pulse]);
  const unknown = projects.filter((p) => !pulse.repos[p.repo.full_name]);
  const moving = rows.filter((r) => r.total > 0);
  const quiet = rows.filter((r) => r.total === 0);

  // Quartiles of the non-empty weeks, so one very busy week does not flatten the rest.
  const cuts = useMemo(() => {
    const v = moving.flatMap((r) => r.values).filter((n) => n > 0).sort((a, b) => a - b);
    const at = (q: number) => v[Math.min(v.length - 1, Math.floor(v.length * q))] ?? 1;
    return [at(0.25), at(0.5), at(0.75)];
  }, [moving]);
  const level = (n: number) => (n === 0 ? 0 : 1 + cuts.filter((c) => n > c).length);

  const names = (list: Project[]) => list.map((p, i) => (
    <span key={p.repo.full_name}>{i > 0 && ", "}<Link to={`/r/${p.repo.full_name}`}>{p.repo.name}</Link></span>
  ));

  if (!moving.length && !unknown.length) return <div className="empty">Bu projelerde son 12 haftada commit yok.</div>;
  return (
    <div className="viz">
      <div className="pulse-scroll">
        <table className="pulse" onMouseLeave={tip.hide}>
          <thead>
            <tr>
              <th scope="col">Proje</th>
              {ticks.map((t, i) => <th key={i} scope="col"><span className={i % 2 ? "sr-only" : ""}>{t}</span></th>)}
              <th scope="col" className="pulse-total">Toplam</th>
            </tr>
          </thead>
          <tbody>
            {moving.map(({ p, values, total }) => (
              <tr key={p.repo.full_name}>
                <th scope="row"><Link to={`/r/${p.repo.full_name}`}>{p.repo.name}</Link></th>
                {values.map((v, i) => (
                  <td key={i} onMouseMove={(e) => tip.show(e, (
                    <>
                      <div className="tip-title">{p.repo.name} · {labels[i]}</div>
                      <TipRow color="var(--series-1)" label="Commit" value={formatNumber(v)} />
                    </>
                  ))}>
                    <span className={`pulse-cell cal-${level(v)}`}><span className="sr-only">{v}</span></span>
                  </td>
                ))}
                <td className="pulse-total">{formatNumber(total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="cal-legend" aria-hidden>
        <span>az</span>
        {[0, 1, 2, 3, 4].map((l) => <span key={l} className={`cal-cell cal-${l}`} />)}
        <span>çok</span>
      </div>
      {quiet.length > 0 && (
        <p className="muted small pulse-quiet">
          Ana dalda 12 haftadır commit yok: {names(quiet.map((r) => r.p))}
        </p>
      )}
      {unknown.length > 0 && (
        <p className="muted small pulse-quiet">GitHub'dan sayısı alınamayanlar: {names(unknown)}</p>
      )}
      {tip.node}
    </div>
  );
}
