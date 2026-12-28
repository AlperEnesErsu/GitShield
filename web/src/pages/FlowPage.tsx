import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Flow, FlowCard, FlowEvent, FlowMerged, FlowStage, InboxKind, RecipeOutcome } from "../api";
import { RefreshIcon } from "../components/icons";
import { RecipeDialog } from "../components/RecipeDialog";
import { RecipeInfo, RECIPES, recipeSummary } from "../components/recipes";
import { ErrorBox, Loading } from "../components/ui";
import { timeAgo, useAsync, useRetryWhileStale } from "../hooks";

const COLUMNS: { key: FlowStage; title: string }[] = [
  { key: "opened", title: "Açıldı" },
  { key: "ci", title: "CI" },
  { key: "review", title: "İnceleme" },
  { key: "approve", title: "Onayın" },
  { key: "merged", title: "Birleşti" },
];
const VISIBLE = 5;
const VISIBLE_EVENTS = 10;

const OUTCOME: Record<RecipeOutcome, string> = {
  done: "Yapıldı", would: "Yapardı", failed: "Olmadı", skipped: "Atladı", waiting: "Bekliyor", running: "Çalışıyor",
};
const REVIEW_NOTE: Partial<Record<InboxKind | "done", string>> = {
  running: "inceleniyor", failed: "inceleme yarıda kaldı", outdated: "yeni commit geldi",
  approve: "review'u onayla", done: "birleştirmeni bekliyor",
};

const short = (repo: string) => repo.split("/")[1];

function cardNote(card: FlowCard): string {
  if (card.draft) return "taslak";
  if (card.ci === "failure") return card.ci_blame ? "CI kırık, PR'ın suçu değil" : "CI kırık";
  if (card.ci === "pending") return "CI çalışıyor";
  return REVIEW_NOTE[card.review] ?? "inceleme bekliyor";
}

function OpenCard({ card }: { card: FlowCard }) {
  return (
    <Link to={`/r/${card.repo}/pull/${card.number}`} className="flow-card">
      <span className="flow-card-repo">{short(card.repo)} #{card.number}</span>
      <span className="flow-card-title">{card.title}</span>
      <span className="flow-card-foot">
        <span className={!card.draft && card.ci === "failure" ? "flow-bad" : undefined}>{cardNote(card)}</span>
        <span>{timeAgo(card.created_at)}</span>
      </span>
      {card.recipe?.detail && <span className="flow-card-recipe">{card.recipe.detail}</span>}
    </Link>
  );
}

function MergedCard({ card }: { card: FlowMerged }) {
  return (
    <Link to={`/r/${card.repo}/pull/${card.number}`} className="flow-card">
      <span className="flow-card-repo">{short(card.repo)} #{card.number}</span>
      <span className="flow-card-title">{card.title}</span>
      <span className="flow-card-foot">
        <span className={card.automatic ? "flow-auto" : undefined}>{card.automatic ? "otomatik" : "elle"}</span>
        <span>{timeAgo(card.merged_at)}</span>
      </span>
    </Link>
  );
}

function Column({ flow, stage, title, share, bottleneck, onRecipe }: {
  flow: Flow;
  stage: FlowStage;
  title: string;
  /** Size of this stage next to the fullest open one, 0 to 1. */
  share: number;
  bottleneck: boolean;
  onRecipe: (r: RecipeInfo) => void;
}) {
  const [all, setAll] = useState(false);
  const count = flow.stages[stage].length;
  const cards = stage === "merged"
    ? flow.stages.merged.map((c) => <MergedCard key={`${c.repo}#${c.number}`} card={c} />)
    : flow.stages[stage].map((c) => <OpenCard key={`${c.repo}#${c.number}`} card={c} />);
  const recipe = RECIPES.find((r) => r.stage === stage);
  return (
    <section className="flow-col" aria-label={title}>
      <header className="flow-col-head">
        <h2>{title}</h2>
        <span className="flow-count">{count}</span>
        <span className="flow-bar" aria-hidden>
          {stage !== "merged" && <span className={bottleneck ? "flow-bar-top" : ""} style={{ width: `${share * 100}%` }} />}
        </span>
        <span className="muted small">
          {stage === "merged" ? `son ${flow.days} gün` : count ? `en eskisi ${timeAgo(flow.stages[stage][0].created_at)}` : "boş"}
        </span>
      </header>
      {recipe && (
        <button className="flow-recipe" onClick={() => onRecipe(recipe)}
                disabled={recipe.key === "local_update" && !flow.local_enabled}
                title={recipe.key === "local_update" && !flow.local_enabled ? "GITSHIELD_PROJECTS_DIR ayarlı değil" : undefined}>
          <span>{recipe.title}</span>
          <span className={recipeSummary(flow, recipe.key) === "Kapalı" ? "muted" : "flow-auto"}>{recipeSummary(flow, recipe.key)}</span>
        </button>
      )}
      <div className="flow-cards">
        {all ? cards : cards.slice(0, VISIBLE)}
        {count > VISIBLE && (
          <button className="link-btn small" onClick={() => setAll((v) => !v)}>
            {all ? "Daha az göster" : `${count - VISIBLE} tane daha`}
          </button>
        )}
      </div>
    </section>
  );
}

function EventRow({ event }: { event: FlowEvent }) {
  const recipe = RECIPES.find((r) => r.key === event.recipe);
  return (
    <li className="flow-event">
      <span className={`flow-outcome ${event.outcome === "failed" ? "flow-bad" : event.outcome === "done" ? "flow-good" : ""}`}>
        {OUTCOME[event.outcome]}
      </span>
      <span className="flow-event-main">
        {event.pr_number
          ? <Link to={`/r/${event.repo}/pull/${event.pr_number}`}>{short(event.repo)} #{event.pr_number}: {event.title}</Link>
          : <Link to={`/r/${event.repo}`}>{event.title}</Link>}
        <span className="muted small">{recipe?.title}{event.mode === "dry" && " (deneme)"}. {event.detail}</span>
      </span>
      <time className="muted small" dateTime={event.at}>{timeAgo(event.at)}</time>
    </li>
  );
}

function headline(flow: Flow, top: FlowStage | null): string {
  const open = COLUMNS.reduce((n, c) => n + (c.key === "merged" ? 0 : flow.stages[c.key].length), 0);
  if (!open || !top) return "Yolda PR yok.";
  const n = flow.stages[top].length;
  const where: Record<string, string> = {
    opened: "henüz incelenmedi", ci: "CI'da takılı", review: "inceleme adımında", approve: "senin onayını bekliyor",
  };
  return n === open ? `Hepsi ${where[top]}.` : `En çok birikme burada: ${n} PR ${where[top]}.`;
}

function runnerLine({ runner }: Flow): string {
  if (!runner.enabled) return "Otomasyonlar kapalı (GITSHIELD_AUTO_REVIEW_INTERVAL=0).";
  if (runner.busy) return "Otomasyonlar şu an çalışıyor.";
  const every = `GitShield açıkken ${Math.max(1, Math.round(runner.interval_sec / 60))} dakikada bir çalışır`;
  return runner.last_run_at ? `${every}, son tur ${timeAgo(runner.last_run_at)}.` : `${every}.`;
}

export function FlowPage() {
  const flow = useAsync(() => api.flow(), [], "flow");
  const [recipe, setRecipe] = useState<RecipeInfo | null>(null);
  const [starting, setStarting] = useState(false);
  const [allEvents, setAllEvents] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const data = flow.data;
  const { reload } = flow;
  useRetryWhileStale(!!data?.stale, flow);

  const busy = !!data?.runner.busy;
  useEffect(() => {
    if (!busy || flow.loading) return;
    const t = setTimeout(reload, 3000);
    return () => clearTimeout(t);
  }, [busy, flow.loading, reload]);

  const runNow = async () => {
    setStarting(true);
    setError(null);
    try {
      await api.runAutomation();
      reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  };

  if (!data) {
    return (
      <div className="page">
        <div className="page-head"><h1>Akış</h1></div>
        {flow.error ? <ErrorBox error={flow.error} onRetry={reload} /> : <Loading label="PR'lar toplanıyor" />}
      </div>
    );
  }

  const open = COLUMNS.filter((c) => c.key !== "merged");
  const top = open.reduce((a, b) => (data.stages[b.key].length > data.stages[a.key].length ? b : a)).key;
  const most = Math.max(1, ...open.map((c) => data.stages[c.key].length));
  const total = open.reduce((n, c) => n + data.stages[c.key].length, 0);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{total ? `${total} PR yolda` : "Akış"}</h1>
          <p className="inbox-summary">{headline(data, total ? top : null)}</p>
        </div>
        <button className="btn" onClick={runNow} disabled={starting || busy || !data.runner.enabled}>
          <RefreshIcon size={15} className={starting || busy ? "spin" : undefined} /> Şimdi kontrol et
        </button>
      </div>
      {(error || flow.error) && <ErrorBox error={(error || flow.error)!} onRetry={reload} />}

      <div className="flow">
        {COLUMNS.map((c) => (
          <Column key={c.key} flow={data} stage={c.key} title={c.title} onRecipe={setRecipe}
                  share={data.stages[c.key].length / most} bottleneck={total > 0 && c.key === top} />
        ))}
      </div>
      {data.errors.length > 0 && (
        <p className="small muted">Okunamayan repolar: {[...new Set(data.errors.map((e) => e.repo))].join(", ")}</p>
      )}

      <div className="section-head">
        <h2>Otomasyon geçmişi</h2>
        <span className="muted small">{runnerLine(data)}</span>
      </div>
      {data.runner.errors.map((e) => (
        <ErrorBox key={`${e.repo}-${e.recipe}`}
                  error={`${e.repo}, ${RECIPES.find((r) => r.key === e.recipe)?.title ?? e.recipe}: ${e.error}`} />
      ))}
      {data.events.length ? (
        <>
          <ul className="flow-events">
            {(allEvents ? data.events : data.events.slice(0, VISIBLE_EVENTS)).map((e) => <EventRow key={e.id} event={e} />)}
          </ul>
          {data.events.length > VISIBLE_EVENTS && (
            <button className="link-btn small" onClick={() => setAllEvents((v) => !v)}>
              {allEvents ? "Daha az göster" : `Önceki ${data.events.length - VISIBLE_EVENTS} kayıt`}
            </button>
          )}
        </>
      ) : (
        <div className="empty">Henüz bir şey yapılmadı. Yukarıdaki bir otomasyona basıp bir repo için deneme modunu seç.</div>
      )}

      {recipe && <RecipeDialog recipe={recipe} flow={data} onClose={() => setRecipe(null)} onChanged={reload} />}
    </div>
  );
}
