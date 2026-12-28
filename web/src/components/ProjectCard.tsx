import { Link } from "react-router-dom";
import type { LocalClone } from "../api";
import { timeAgo } from "../hooks";
import { Sparkline } from "./charts";
import { DraftIcon, IssueIcon, LockIcon, PullIcon } from "./icons";
import { CloneLine } from "./LocalClones";
import { CI_TEXT, isActive, langColor, Project } from "./projects";
import { Badge } from "./ui";

const CI_MARK = { success: "✓", failure: "✕", pending: "◌", none: "–" };

export function ProjectCard({ project, login, weeks, labels, onClone }: {
  project: Project;
  login?: string;
  /** Commits per week; left out when GitHub has no numbers. */
  weeks?: number[];
  labels: string[];
  onClone: (clone: LocalClone) => void;
}) {
  const { repo: r, clones } = project;
  const ciUrl = `${r.url}/actions${r.default_branch ? `?query=${encodeURIComponent(`branch:${r.default_branch}`)}` : ""}`;
  const counts = [
    { n: r.open_prs, icon: <PullIcon size={14} />, label: "açık PR" },
    { n: r.open_issues, icon: <IssueIcon size={14} />, label: "açık issue" },
    { n: r.draft_issues, icon: <DraftIcon size={14} />, label: "taslak issue" },
  ].filter((c) => c.n > 0);

  return (
    <article className={`project ${r.ci === "failure" ? "project-broken" : ""}`}>
      <header className="project-head">
        <div className="project-name">
          {r.owner !== login && <span className="muted small">{r.owner}</span>}
          <h3><Link to={`/r/${r.full_name}`} className="project-link">{r.name}</Link></h3>
        </div>
        <div className="project-tags">
          {r.private && <span className="project-lock" title="Private"><LockIcon size={13} /><span className="sr-only">private</span></span>}
          {r.archived ? <Badge tone="muted">arşiv</Badge> : !isActive(r) && <Badge tone="muted">pasif</Badge>}
          {r.ci !== "none" && (
            <a className={`badge badge-${{ success: "success", failure: "critical", pending: "info" }[r.ci]}`}
               href={ciUrl} target="_blank" rel="noreferrer" title={`${r.default_branch} dalında ${CI_TEXT[r.ci]}. GitHub Actions'ı aç`}>
              {CI_MARK[r.ci]} {CI_TEXT[r.ci]}
            </a>
          )}
        </div>
      </header>

      {r.description && <p className="project-desc">{r.description}</p>}

      <div className="project-pulse">
        <div className="project-commit">
          {r.last_commit && <span className="project-message" title={r.last_commit.message}>{r.last_commit.message}</span>}
          <span className="muted small">
            {r.language && <><span className="label-dot" style={{ background: langColor(r.language) }} /> {r.language.name} · </>}
            {r.pushed_at ? timeAgo(r.pushed_at) : "hiç push yok"}
          </span>
        </div>
        {weeks && weeks.some(Boolean) && (
          <Sparkline values={weeks} labels={labels} unit="commit" width={92} height={30} />
        )}
      </div>

      {(counts.length > 0 || clones.length > 0) && (
        <footer className="project-foot">
          {counts.length > 0 && (
            <div className="project-counts">
              {counts.map((c) => <span key={c.label}>{c.icon} <strong>{c.n}</strong> {c.label}</span>)}
            </div>
          )}
          {clones.map((c) => <CloneLine key={c.folder} clone={c} onUpdated={onClone} />)}
        </footer>
      )}
    </article>
  );
}
