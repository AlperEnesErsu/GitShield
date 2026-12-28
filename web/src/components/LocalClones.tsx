import { useState } from "react";
import { api, LocalClone } from "../api";
import { timeAgo } from "../hooks";
import { BranchIcon, DownloadIcon } from "./icons";

/** One clone on this computer: branch, uncommitted files, distance to GitHub, and a safe update button. */
export function CloneLine({ clone, showFolder, onUpdated }: {
  clone: LocalClone;
  showFolder?: boolean;
  onUpdated: (clone: LocalClone) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const problem = error ?? clone.error;

  const pull = async () => {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.pullLocal(clone.folder));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const clean = !clone.changes && !clone.behind && !clone.ahead && clone.upstream;
  return (
    <div className="clone">
      <div className="clone-line" title={`${clone.path}${clone.fetched_at ? ` · GitHub'a son bakış ${timeAgo(clone.fetched_at)}` : ""}`}>
        <span className="clone-branch"><BranchIcon size={13} /> <span className="mono">{clone.branch ?? "dalsız"}</span></span>
        {showFolder && <span className="muted mono">{clone.path}</span>}
        {clone.changes > 0 && <span className="clone-fact warn">{clone.changes} dosya commit edilmemiş</span>}
        {clone.ahead > 0 && <span className="clone-fact warn">{clone.ahead} commit push edilmemiş</span>}
        {clone.behind > 0 && <span className="clone-fact info">{clone.behind} commit geride</span>}
        {!clone.upstream && !clone.error && <span className="clone-fact">GitHub'da karşılığı yok</span>}
        {clean && <span className="clone-fact">güncel</span>}
        {clone.behind > 0 && (
          <button className="btn btn-sm" onClick={pull} disabled={busy}
                  title="git pull --ff-only: commit edilmemiş işin üzerine yazmaz">
            {busy ? <span className="spinner" /> : <DownloadIcon size={13} />} Güncelle
          </button>
        )}
      </div>
      {problem && <p className="clone-error" role="alert">{problem}</p>}
    </div>
  );
}
