import { useEffect, useRef, useState } from "react";
import { api, MergeMethod, PullDetail } from "../api";
import { useAsync } from "../hooks";
import { CiBadge, RiskBadge } from "./insights";
import { Modal } from "./Modal";
import { ErrorBox, Loading, VerdictBadge } from "./ui";

const METHODS: Record<MergeMethod, [string, string]> = {
  squash: ["Squash", "Tüm commit'ler tek commit olur"],
  merge: ["Merge commit", "Commit'ler olduğu gibi kalır, birleştirme commit'i eklenir"],
  rebase: ["Rebase", "Commit'ler ana dalın ucuna tek tek dizilir"],
};

/** Why GitHub would refuse this merge, or null when nothing blocks it. */
function blocker(p: PullDetail): string | null {
  if (p.merged) return "Bu PR zaten birleştirilmiş.";
  if (p.state !== "open") return "Bu PR kapalı.";
  if (p.draft) return "Bu PR taslak. Önce GitHub'da incelemeye hazır olarak işaretle.";
  if (p.mergeable === false) return "Çakışma var. Dal, hedef dalla çakışan değişiklikler içeriyor.";
  if (p.mergeable_state === "blocked") return "Repo kuralları engelliyor: eksik onay ya da zorunlu bir kontrol var.";
  return null;
}

/** Shows what will be merged and in which state, then merges exactly the commit shown. */
export function MergeDialog({ repo, number, onClose, onMerged }: {
  repo: string;
  number: number;
  onClose: () => void;
  onMerged: () => void;
}) {
  const pr = useAsync(() => api.pull(repo, number), [repo, number]);
  const options = useAsync(() => api.repoOptions(repo), [repo], `options:${repo}`);
  const [method, setMethod] = useState<MergeMethod | null>(null);
  const [deleteBranch, setDeleteBranch] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ branch_deleted: boolean; branch_error: string | null } | null>(null);

  // GitHub computes mergeability on demand and first answers "not known yet".
  const tries = useRef(0);
  const p = pr.data;
  const computing = !!p && p.state === "open" && p.mergeable === null;
  useEffect(() => {
    if (!computing || pr.loading || tries.current >= 5) return;
    const t = setTimeout(() => { tries.current++; pr.reload(); }, 1500);
    return () => clearTimeout(t);
  }, [computing, pr.loading, pr.reload]);

  const methods = options.data?.merge_methods ?? [];
  const chosen = method ?? methods[0];
  const blocked = p ? blocker(p) : null;

  const merge = async () => {
    if (!p || !chosen) return;
    setBusy(true);
    setError(null);
    try {
      setDone(await api.mergePull(repo, number, { sha: p.head_sha, method: chosen, delete_branch: deleteBranch }));
      onMerged();
    } catch (e) {
      setError((e as Error).message);
      pr.reload();
    } finally {
      setBusy(false);
    }
  };

  const failure = pr.error ?? options.error;
  return (
    <Modal eyebrow="PR'ı birleştir" title={p?.title ?? `#${number}`} busy={busy} narrow onClose={onClose}
           sub={<span className="mono">{repo} #{number}</span>}>
      {failure && <ErrorBox error={failure} onRetry={() => { pr.reload(); options.reload(); }} />}
      {error && <ErrorBox error={error} />}
      {done ? (
        <div className="next-action next-success">
          <div className="next-text">
            <div className="next-title">Birleştirildi</div>
            <div className="next-body">
              {done.branch_deleted ? "Dal da silindi." : done.branch_error ? `Dal silinemedi: ${done.branch_error}` : "Dal duruyor."}
            </div>
          </div>
          <button className="btn" onClick={onClose} autoFocus>Kapat</button>
        </div>
      ) : !p || !options.data ? !failure && <Loading label="PR durumu getiriliyor" rows={2} /> : (
        <>
          <p className="merge-route">
            <span className="mono">{p.head_ref}</span> <span aria-hidden>→</span> <span className="mono">{p.base_ref}</span>
          </p>
          <div className="chips">
            <CiBadge ci={p.ci} blame={p.ci_blame} />
            <RiskBadge risk={p.risk} />
            {p.latest_review && p.latest_review.status !== "running" && p.latest_review.status !== "failed" && (
              <VerdictBadge verdict={p.latest_review.verdict} />
            )}
            <span className="muted small">
              {p.changed_files} dosya · <span className="add">+{p.additions}</span> <span className="del">−{p.deletions}</span>
            </span>
          </div>
          {blocked && <div className="banner-warn">{blocked}</div>}
          {!blocked && p.ci === "failure" && <div className="banner-warn">CI kırık. Birleştirirsen {p.base_ref} dalı da bozulabilir.</div>}
          {!blocked && p.ci === "pending" && <div className="banner-warn">CI henüz bitmedi.</div>}
          {!blocked && (
            <>
              <fieldset className="merge-methods">
                <legend>Yöntem</legend>
                {methods.map((m) => (
                  <label key={m} className={chosen === m ? "on" : ""}>
                    <input type="radio" name="merge-method" checked={chosen === m} onChange={() => setMethod(m)} />
                    <span><strong>{METHODS[m][0]}</strong><small>{METHODS[m][1]}</small></span>
                  </label>
                ))}
              </fieldset>
              <label className="check">
                <input type="checkbox" checked={deleteBranch} onChange={(e) => setDeleteBranch(e.target.checked)} />
                Birleştirince <span className="mono">{p.head_ref}</span> dalını GitHub'dan sil
              </label>
            </>
          )}
          <div className="dialog-foot">
            <button className="btn btn-ghost" onClick={onClose} disabled={busy}>Vazgeç</button>
            <button className="btn btn-primary" onClick={merge} disabled={busy || !!blocked || !chosen || computing}>
              {busy ? <><span className="spinner" /> Birleştiriliyor</> : computing ? "Çakışma kontrol ediliyor…"
                : p.ci === "failure" ? "CI kırıkken birleştir" : "Birleştir"}
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
