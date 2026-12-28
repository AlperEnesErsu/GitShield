import type { LanguageShare } from "../api";
import { formatNumber } from "../components/charts";
import type { Column } from "../components/DataTable";
import { LockIcon } from "../components/icons";
import { CiBadge } from "../components/insights";
import { ACTIVE_DAYS, isActive, langColor, Project } from "../components/projects";
import { Badge } from "../components/ui";
import { timeAgo } from "../hooks";

function LangBar({ languages }: { languages: LanguageShare[] }) {
  if (!languages.length) return null;
  return (
    <div className="mini-lang" title={languages.map((l) => `${l.name} ${Math.round(l.share * 100)}%`).join(" · ")}>
      {languages.map((l) => (
        <span key={l.name} style={{ flexGrow: l.bytes, background: langColor(l) }} />
      ))}
    </div>
  );
}

export const REPO_COLUMNS: Column<Project>[] = [
  {
    key: "name",
    header: "Repo",
    sortValue: ({ repo: r }) => r.full_name.toLowerCase(),
    render: ({ repo: r }) => (
      <div className="cell-main repo-cell">
        <div className="cell-title">
          <span className="muted">{r.owner} /</span>
          <strong>{r.name}</strong>
          {r.private && <Badge tone="muted"><LockIcon size={11} /> private</Badge>}
          {r.archived && <Badge tone="muted">arşiv</Badge>}
          {r.fork && <Badge tone="muted">fork</Badge>}
          {!isActive(r) && <Badge tone="muted" title={`${ACTIVE_DAYS} günden uzun süredir push yok`}>pasif</Badge>}
        </div>
        {r.description && <div className="cell-sub clamp">{r.description}</div>}
        <LangBar languages={r.languages} />
      </div>
    ),
  },
  {
    key: "language",
    header: "Dil",
    secondary: true,
    sortValue: ({ repo: r }) => r.language?.name ?? null,
    render: ({ repo: r }) =>
      r.language ? (
        <span className="lang">
          <span className="label-dot" style={{ background: r.language.color }} />
          {r.language.name}
        </span>
      ) : (
        <span className="muted">—</span>
      ),
  },
  {
    key: "ci",
    header: "CI",
    sortValue: ({ repo: r }) => ({ failure: 3, pending: 2, success: 1, none: null })[r.ci],
    render: ({ repo: r }) => (r.ci === "none" ? <span className="muted">—</span> : <CiBadge ci={r.ci} compact />),
  },
  {
    key: "prs",
    header: "Açık PR",
    align: "right",
    sortValue: ({ repo: r }) => r.open_prs,
    render: ({ repo: r }) => <span className={r.open_prs ? "num strong" : "num faint"}>{r.open_prs}</span>,
  },
  {
    key: "merged",
    header: "Merge",
    align: "right",
    secondary: true,
    sortValue: ({ repo: r }) => r.merged_prs,
    render: ({ repo: r }) => <span className={r.merged_prs ? "num" : "num faint"}>{formatNumber(r.merged_prs)}</span>,
  },
  {
    key: "issues",
    header: "Açık issue",
    align: "right",
    sortValue: ({ repo: r }) => r.open_issues,
    render: ({ repo: r }) => <span className={r.open_issues ? "num" : "num faint"}>{r.open_issues}</span>,
  },
  {
    key: "drafts",
    header: "Taslak",
    align: "right",
    sortValue: ({ repo: r }) => r.draft_issues,
    render: ({ repo: r }) =>
      r.draft_issues ? <Badge tone="high">{r.draft_issues}</Badge> : <span className="num faint">0</span>,
  },
  {
    key: "pushed",
    header: "Son push",
    secondary: true,
    sortValue: ({ repo: r }) => r.pushed_at,
    render: ({ repo: r }) => <span className="muted nowrap">{timeAgo(r.pushed_at)}</span>,
  },
  {
    key: "permission",
    header: "Yetki",
    secondary: true,
    sortValue: ({ repo: r }) => r.permission,
    render: ({ repo: r }) => <span className="perm">{r.permission?.toLowerCase()}</span>,
  },
];
