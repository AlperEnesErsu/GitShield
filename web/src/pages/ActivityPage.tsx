import { useMemo } from "react";
import { Activity, api, Repo } from "../api";
import { ActivityPanel } from "../components/ActivityPanel";
import { BarRow, ChartCard, CompositionBar, Part, Series, StackedBarList } from "../components/charts";
import { formatBytes, OTHER_COLOR } from "../components/projects";
import { TodayPanel } from "../components/TodayPanel";
import { useAsync } from "../hooks";

const ACTIVITY_SERIES: Series[] = [{ key: "repos", label: "Repo", color: "var(--series-1)" }];
const BUCKETS: [string, number][] = [
  ["Son 7 gün", 7],
  ["Son 30 gün", 30],
  ["Son 90 gün", 90],
  ["Son 1 yıl", 365],
  ["Daha eski", Infinity],
];

/** The user's own year on GitHub: contributions, rhythm, languages. Project state lives on the home page. */
export function ActivityPage() {
  const repos = useAsync(() => api.repos(), [], "repos");
  const activity = useAsync<Activity>(() => api.activity(), [], "activity");
  const all: Repo[] = useMemo(() => repos.data?.repos ?? [], [repos.data]);

  const languages = useMemo(() => {
    const bytes = new Map<string, { color: string | null; bytes: number }>();
    for (const r of all) {
      if (r.archived) continue;
      for (const l of r.languages) {
        const cur = bytes.get(l.name) ?? { color: l.color, bytes: 0 };
        cur.bytes += l.bytes;
        bytes.set(l.name, cur);
      }
    }
    const ranked = [...bytes.entries()].sort((a, b) => b[1].bytes - a[1].bytes);
    const parts: Part[] = ranked.slice(0, 6).map(([name, v]) => ({
      key: name, label: name, value: v.bytes, color: v.color ?? OTHER_COLOR,
    }));
    const rest = ranked.slice(6).reduce((n, [, v]) => n + v.bytes, 0);
    if (rest) parts.push({ key: "other", label: "Diğer", value: rest, color: OTHER_COLOR });
    return parts;
  }, [all]);

  const pushes: BarRow[] = useMemo(() => {
    const counts = BUCKETS.map(() => 0);
    for (const r of all) {
      if (!r.pushed_at) continue;
      const days = (Date.now() - new Date(r.pushed_at).getTime()) / 86400000;
      counts[BUCKETS.findIndex(([, limit]) => days <= limit)]++;
    }
    return BUCKETS.map(([label], i) => ({ key: label, label, values: { repos: counts[i] } }));
  }, [all]);

  return (
    <div className="page">
      <TodayPanel login={repos.data?.login} />
      <ActivityPanel activity={activity} />
      {all.length > 0 && (
        <div className="chart-grid chart-grid-2">
          <ChartCard title="Dil dağılımı" subtitle="Arşivlenmemiş repolardaki kod hacmi">
            <CompositionBar parts={languages} unit={formatBytes} />
          </ChartCard>
          <ChartCard title="Push aktivitesi" subtitle="Son push zamanına göre repo sayısı">
            <StackedBarList rows={pushes} series={ACTIVITY_SERIES} />
          </ChartCard>
        </div>
      )}
    </div>
  );
}
