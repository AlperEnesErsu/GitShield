import { useState } from "react";
import { api, RepoOverview } from "../api";
import { Modal } from "./Modal";
import { ErrorBox } from "./ui";

/** Description, website and the archive switch of a repository. */
export function RepoSettingsDialog({ overview, onClose, onSaved }: {
  overview: RepoOverview;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [description, setDescription] = useState(overview.description ?? "");
  const [homepage, setHomepage] = useState(overview.homepage ?? "");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const repo = overview.full_name;

  const save = async (patch: { description?: string; homepage?: string; archived?: boolean }) => {
    setBusy(true);
    setError(null);
    try {
      await api.patchRepo(repo, patch);
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal eyebrow="Repo ayarları" title={repo} busy={busy} narrow onClose={onClose}>
      {error && <ErrorBox error={error} />}
      {overview.archived ? (
        <p>Bu repo arşivde: salt okunur. Düzenlemek için önce arşivden çıkar.</p>
      ) : (
        <form className="dialog-form" onSubmit={(e) => { e.preventDefault(); save({ description, homepage }); }}>
          <label className="field">
            <span>Açıklama</span>
            <input className="input" value={description} maxLength={350} autoFocus onChange={(e) => setDescription(e.target.value)} />
          </label>
          <label className="field">
            <span>Web sitesi</span>
            <input className="input" type="url" value={homepage} placeholder="https://" onChange={(e) => setHomepage(e.target.value)} />
          </label>
          <div className="dialog-foot">
            <button className="btn btn-primary" disabled={busy}>{busy ? <span className="spinner" /> : "Kaydet"}</button>
          </div>
        </form>
      )}
      <div className="archive-row">
        {overview.archived ? (
          <button className="btn" disabled={busy} onClick={() => save({ archived: false })}>Arşivden çıkar</button>
        ) : confirming ? (
          <>
            <span className="small">Repo herkes için salt okunur olur: push, PR ve issue kapanır. Sonradan geri alabilirsin.</span>
            <button className="btn btn-ghost" disabled={busy} onClick={() => setConfirming(false)}>Vazgeç</button>
            <button className="btn btn-danger" disabled={busy} onClick={() => save({ archived: true })}>Arşivle</button>
          </>
        ) : (
          <button className="link-btn" onClick={() => setConfirming(true)}>Bu repoyu arşivle…</button>
        )}
      </div>
    </Modal>
  );
}
