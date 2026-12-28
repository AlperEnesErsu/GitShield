import { CiState, LanguageShare, LocalClone, Repo } from "../api";

export const OTHER_COLOR = "var(--chart-other)";
export const langColor = (l: { color: string | null }) => l.color ?? OTHER_COLOR;

export function formatBytes(bytes: number) {
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  if (bytes >= 1e3) return `${Math.round(bytes / 1e3)} KB`;
  return `${bytes} B`;
}

/** A repository counts as active when something was pushed to it within this many days. */
export const ACTIVE_DAYS = 90;
export const isActive = (r: Repo) =>
  !!r.pushed_at && (Date.now() - new Date(r.pushed_at).getTime()) / 86400000 <= ACTIVE_DAYS;

/** One repository with the clones of it found on this computer. */
export interface Project {
  repo: Repo;
  clones: LocalClone[];
}

export const changesOf = (p: Project) => p.clones.reduce((n, c) => n + c.changes, 0);
export const behindOf = (p: Project) => p.clones.reduce((n, c) => n + c.behind, 0);
export const aheadOf = (p: Project) => p.clones.reduce((n, c) => n + c.ahead, 0);

/** What a summary tile counts, and what the board shows while that tile is selected. */
export type Signal = "ci" | "prs" | "issues" | "changes" | "behind";

export const SIGNALS: Record<Signal, (p: Project) => boolean> = {
  ci: (p) => p.repo.ci === "failure",
  prs: (p) => p.repo.open_prs > 0,
  issues: (p) => p.repo.open_issues > 0,
  changes: (p) => changesOf(p) > 0,
  behind: (p) => behindOf(p) > 0,
};

/** Sorting weight: broken first, then work that can be lost or conflict, then what waits for a decision. */
export function urgency(p: Project): number {
  return (SIGNALS.ci(p) ? 100 : 0) + (SIGNALS.behind(p) ? 30 : 0) + (SIGNALS.changes(p) ? 20 : 0)
    + Math.min(p.repo.open_prs, 5) * 8 + (p.repo.draft_issues ? 5 : 0);
}

export function matchClones(repos: Repo[], clones: LocalClone[]): { projects: Project[]; others: LocalClone[] } {
  const byRepo = new Map<string, LocalClone[]>();
  for (const c of clones) {
    const key = c.repo?.toLowerCase() ?? "";
    byRepo.set(key, [...(byRepo.get(key) ?? []), c]);
  }
  const projects = repos.map((repo) => ({ repo, clones: byRepo.get(repo.full_name.toLowerCase()) ?? [] }));
  const known = new Set(repos.map((r) => r.full_name.toLowerCase()));
  return { projects, others: clones.filter((c) => !c.repo || !known.has(c.repo.toLowerCase())) };
}

export const CI_TEXT: Record<CiState, string> = {
  success: "CI geçti", failure: "CI kırık", pending: "CI sürüyor", none: "CI yok",
};

export type { LanguageShare };
