import { ReactNode, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, LocalClone } from "../api";
import { ChartCard, formatNumber, Sparkline } from "../components/charts";
import { Column, DataTable } from "../components/DataTable";
import { RefreshIcon, SearchIcon } from "../components/icons";
import { CloneLine } from "../components/LocalClones";
import { ProjectCard } from "../components/ProjectCard";
import {
  ACTIVE_DAYS, aheadOf, behindOf, changesOf, isActive, matchClones, Project, Signal, SIGNALS, urgency,
} from "../components/projects";
import { PulseMatrix } from "../components/PulseMatrix";
import { Collapsible, ErrorBox, Loading } from "../components/ui";
import { useAsync, useRetryWhileStale } from "../hooks";
import { REPO_COLUMNS } from "./repoColumns";

type View = "cards" | "pulse" | "table";
type Status = "active" | "inactive" | "archived" | "all";

const VIEWS: [View, string][] = [["cards", "Kartlar"], ["pulse", "Nabız"], ["table", "Tablo"]];
const NO_WEEKS: Record<string, number[]> = {};
const VIEW_KEY = "gitshield-projects-view";
const tickFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short" });

function savedView(): View {
  try {
    const v = localStorage.getItem(VIEW_KEY);
    return VIEWS.some(([k]) => k === v) ? (v as View) : "cards";
  } catch {
    return "cards";
  }
}

const inStatus: Record<Status, (p: Project) => boolean> = {
  active: (p) => !p.repo.archived && isActive(p.repo),
  inactive: (p) => !p.repo.archived && !isActive(p.repo),
  archived: (p) => p.repo.archived,
  all: () => true,
};

/** Home: every project with the state of its GitHub repository and of its clone on this computer. */
export function ReposPage() {
  const navigate = useNavigate();
  // Set by the "Yenile" button; the next load asks GitHub directly instead of the server cache.
  const force = useRef(false);
  const repos = useAsync(() => {
    const refresh = force.current;
    force.current = false;
    return api.repos(refresh);
  }, [], "repos");
  const stale = repos.data?.stale === true;
  useRetryWhileStale(stale, repos);
  const pulse = useAsync(() => api.pulse(), [], "pulse");
  // GitHub computes commit counts on demand; ask again for the ones that were not ready.
  useRetryWhileStale((pulse.data?.missing.length ?? 0) > 0, pulse);
  const local = useAsync(() => api.local(), [], "local");

  const [query, setQuery] = useState("");
  const [signal, setSignal] = useState<Signal | null>(null);
  const [status, setStatus] = useState<Status>("active");
  const [view, setViewState] = useState<View>(savedView);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);

  const setView = (v: View) => {
    setViewState(v);
    try { localStorage.setItem(VIEW_KEY, v); } catch { /* private mode: not remembered */ }
  };

  const { projects, others } = useMemo(
    () => matchClones(repos.data?.repos ?? [], local.data?.clones ?? []), [repos.data, local.data]);

  /** GitHub list and clones together: "Yenile" means everything on this page. */
  const refresh = async () => {
    force.current = true;
    repos.reload();
    if (!local.data?.enabled) return;
    setChecking(true);
    setCheckError(null);
    try {
      const next = await api.fetchLocal();
      local.setData(() => next);
    } catch (e) {
      setCheckError((e as Error).message);
    } finally {
      setChecking(false);
    }
  };
  const updateClone = (clone: LocalClone) =>
    local.setData((prev) => prev && { ...prev, clones: prev.clones.map((c) => (c.folder === clone.folder ? clone : c)) });

  // Tiles count every project that is not archived, whichever tab is open.
  const open = useMemo(() => projects.filter((p) => !p.repo.archived), [projects]);
  const tiles = useMemo(() => {
    const having = (s: Signal) => open.filter(SIGNALS[s]);
    const sum = (list: Project[], f: (p: Project) => number) => list.reduce((n, p) => n + f(p), 0);
    const [ci, prs, issues, changes, behind] =
      (["ci", "prs", "issues", "changes", "behind"] as Signal[]).map(having);
    const unpushed = open.filter((p) => aheadOf(p) > 0).length;
    const list: { key: Signal; label: string; value: number; sub: ReactNode; tone?: string }[] = [
      { key: "ci", label: "CI kırık", value: ci.length, tone: "critical",
        sub: ci.length ? ci.map((p) => p.repo.name).slice(0, 3).join(", ") + (ci.length > 3 ? "…" : "") : "ana dallar sağlam" },
      { key: "prs", label: "Açık PR", value: sum(prs, (p) => p.repo.open_prs), sub: `${prs.length} projede` },
      { key: "issues", label: "Açık issue", value: sum(issues, (p) => p.repo.open_issues), sub: `${issues.length} projede` },
    ];
    if (local.data?.enabled) {
      list.push(
        { key: "changes", label: "Commit edilmemiş", value: changes.length, tone: "high",
          sub: changes.length ? `proje, toplam ${formatNumber(sum(changes, changesOf))} dosya` : "her şey commit edilmiş" },
        { key: "behind", label: "GitHub'dan geride", value: behind.length, tone: "low",
          sub: behind.length ? `proje, toplam ${formatNumber(sum(behind, behindOf))} commit`
            : unpushed ? `${unpushed} projede push bekliyor` : "kopyalar güncel" },
      );
    }
    return list;
  }, [open, local.data?.enabled]);

  const rows = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("tr");
    const matches = (p: Project) => !q || `${p.repo.full_name} ${p.repo.description ?? ""}`.toLocaleLowerCase("tr").includes(q);
    return projects
      // A selected tile or a search looks everywhere, so its count always matches what is listed.
      .filter((p) => (signal ? !p.repo.archived && SIGNALS[signal](p) : q ? true : inStatus[status](p)) && matches(p))
      .sort((a, b) => urgency(b) - urgency(a) || (b.repo.pushed_at ?? "").localeCompare(a.repo.pushed_at ?? ""));
  }, [projects, query, signal, status]);

  const weeks = pulse.data?.repos ?? NO_WEEKS;
  const ticks = useMemo(
    () => (pulse.data?.weeks ?? []).map((w) => tickFmt.format(new Date(`${w}T00:00:00`))), [pulse.data]);
  const labels = useMemo(() => ticks.map((t) => `${t} ile başlayan hafta`), [ticks]);

  const columns = useMemo(() => {
    if (!labels.length) return REPO_COLUMNS;
    const total = (p: Project) => (weeks[p.repo.full_name] ?? []).reduce((n, v) => n + v, 0);
    const trend: Column<Project> = {
      key: "trend",
      header: "Commit · 12 hafta",
      secondary: true,
      sortValue: (p) => total(p) || null,
      render: (p) => total(p) ? (
        <Sparkline unit="commit" width={80} height={22}
                   values={weeks[p.repo.full_name]} labels={labels} />
      ) : <span className="muted small">—</span>,
    };
    const at = REPO_COLUMNS.findIndex((c) => c.key === "pushed");
    return [...REPO_COLUMNS.slice(0, at), trend, ...REPO_COLUMNS.slice(at)];
  }, [weeks, labels]);

  const busy = repos.loading || stale || checking;
  const count = (s: Status) => projects.filter(inStatus[s]).length;
  const tabs = ([["active", "Aktif"], ["inactive", "Pasif"], ["archived", "Arşiv"], ["all", "Tümü"]] as [Status, string][])
    .filter(([s]) => s !== "archived" || count("archived") > 0);

  return (
    <div className="page">
      <div className="page-head projects-head">
        <div>
          <h1>Projeler</h1>
          <p className="muted">
            {repos.data ? `${open.length} proje · ${open.filter((p) => isActive(p.repo)).length} aktif` : "Projeler getiriliyor"}
            {local.data?.enabled && ` · ${open.filter((p) => p.clones.length).length} tanesi bu bilgisayarda`}
          </p>
        </div>
        <button className="btn" onClick={refresh} disabled={repos.loading || checking}
                title={local.data?.enabled ? "GitHub'ı ve bu bilgisayardaki kopyaları denetle (git fetch)" : "GitHub'dan yeniden getir"}>
          <RefreshIcon size={14} className={busy ? "spin" : undefined} /> {checking ? "Denetleniyor" : "Yenile"}
        </button>
      </div>

      {repos.error && <ErrorBox error={repos.error} onRetry={repos.reload} />}
      {local.error && <ErrorBox error={`Yerel klasörler okunamadı: ${local.error}`} onRetry={local.reload} />}
      {checkError && <ErrorBox error={`Yerel kopyalar denetlenemedi: ${checkError}`} />}

      {!repos.data ? !repos.error && <Loading label="Projeler getiriliyor" /> : (
        <>
          <div className="signals" role="group" aria-label="Duruma göre süz">
            {tiles.map((t) => (
              <button key={t.key} className={`signal ${t.value ? `signal-${t.tone ?? "plain"}` : "signal-zero"}`}
                      aria-pressed={signal === t.key} disabled={!t.value && signal !== t.key}
                      onClick={() => setSignal((s) => (s === t.key ? null : t.key))}>
                <span className="signal-label">{t.label}</span>
                <span className="signal-value">{formatNumber(t.value)}</span>
                <span className="signal-sub">{t.sub}</span>
              </button>
            ))}
          </div>

          <div className="toolbar projects-toolbar">
            {signal ? (
              <button className="btn btn-sm" onClick={() => setSignal(null)}>
                {tiles.find((t) => t.key === signal)?.label}: {rows.length} proje ✕
              </button>
            ) : (
              <div className="view-toggle" role="radiogroup" aria-label="Proje durumu"
                   title={`Aktif: son ${ACTIVE_DAYS} günde push almış`}>
                {tabs.map(([s, text]) => (
                  <button key={s} role="radio" aria-checked={status === s} className={status === s ? "on" : ""}
                          onClick={() => setStatus(s)}>{text} <span className="muted">{count(s)}</span></button>
                ))}
              </div>
            )}
            <label className="search">
              <SearchIcon size={15} />
              <input type="search" placeholder="Tüm projelerde ara…" aria-label="Proje ara" value={query}
                     onChange={(e) => setQuery(e.target.value)} />
            </label>
            <div className="view-toggle projects-views" role="radiogroup" aria-label="Görünüm">
              {VIEWS.map(([v, text]) => (
                <button key={v} role="radio" aria-checked={view === v} className={view === v ? "on" : ""}
                        onClick={() => setView(v)}>{text}</button>
              ))}
            </div>
          </div>

          {rows.length === 0 ? (
            <div className="empty">Süzgece uyan proje yok.</div>
          ) : view === "cards" ? (
            <div className="projects">
              {rows.map((p) => (
                <ProjectCard key={p.repo.full_name} project={p} login={repos.data?.login}
                             weeks={weeks[p.repo.full_name]} labels={labels} onClone={updateClone} />
              ))}
            </div>
          ) : view === "pulse" ? (
            <ChartCard title="Proje nabzı" subtitle="Ana daldaki haftalık commit sayısı, herkesin commit'leri · son 12 hafta">
              {pulse.error ? <ErrorBox error={pulse.error} onRetry={pulse.reload} />
                : !pulse.data ? <Loading label="Commit geçmişi getiriliyor" />
                : <PulseMatrix projects={rows} pulse={pulse.data} labels={labels} ticks={ticks} />}
            </ChartCard>
          ) : (
            <DataTable rows={rows} columns={columns} rowKey={(p) => p.repo.full_name}
                       onRowClick={(p) => navigate(`/r/${p.repo.full_name}`)} />
          )}

          {others.length > 0 && !signal && !query && (
            <Collapsible title="GitHub listende olmayan klasörler" count={others.length}
                         hint="Başkalarının repoları ya da hiç yüklenmemiş projeler">
              {others.map((c) => (
                <div key={c.folder} className="other-clone">
                  <strong>{c.folder}</strong>
                  <span className="muted small">{c.repo ?? "GitHub bağlantısı yok"}</span>
                  <CloneLine clone={c} onUpdated={updateClone} />
                </div>
              ))}
            </Collapsible>
          )}
        </>
      )}
    </div>
  );
}
