import { useState } from "react";
import { api, Issue, IssueDetail, IssuePatch, Label, RepoOptions } from "../api";
import { timeAgo, useAsync } from "../hooks";
import { ExternalIcon } from "./icons";
import { Markdown } from "./Markdown";
import { Modal } from "./Modal";
import { Badge, ErrorBox, LabelChip, Loading } from "./ui";

const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

function Picker({ legend, options, value, onChange, disabled }: {
  legend: string;
  options: { name: string; color?: string }[];
  value: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}) {
  if (!options.length) return null;
  return (
    <fieldset className="picker" disabled={disabled}>
      <legend>{legend}</legend>
      {options.map((o) => (
        <button key={o.name} type="button" aria-pressed={value.includes(o.name)}
                className={`pick ${value.includes(o.name) ? "on" : ""}`} onClick={() => onChange(toggle(value, o.name))}>
          {o.color && <span className="label-dot" style={{ background: `#${o.color}` }} />}
          {o.name}
        </button>
      ))}
    </fieldset>
  );
}

const people = (options: RepoOptions | undefined) => (options?.assignees ?? []).map((name) => ({ name }));

export function NewIssueDialog({ repo, options, onClose, onCreated }: {
  repo: string;
  options: RepoOptions | undefined;
  onClose: () => void;
  onCreated: (issue: Issue) => void;
}) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [labels, setLabels] = useState<string[]>([]);
  const [assignees, setAssignees] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      onCreated(await api.createIssue(repo, { title: title.trim(), body, labels, assignees }));
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal eyebrow="Yeni issue" title={repo} busy={busy} narrow onClose={onClose}>
      <form className="dialog-form" onSubmit={(e) => { e.preventDefault(); create(); }}>
        {error && <ErrorBox error={error} />}
        <label className="field">
          <span>Başlık</span>
          <input className="input" value={title} maxLength={256} required autoFocus onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span>Açıklama</span>
          <textarea className="input textarea" rows={7} value={body} onChange={(e) => setBody(e.target.value)}
                    placeholder="Markdown yazabilirsin" />
        </label>
        <Picker legend="Etiketler" options={options?.labels ?? []} value={labels} onChange={setLabels} />
        <Picker legend="Atanan" options={people(options)} value={assignees} onChange={setAssignees} />
        <div className="dialog-foot">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>Vazgeç</button>
          <button className="btn btn-primary" disabled={busy || !title.trim()}>
            {busy ? <span className="spinner" /> : "Issue aç"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Read an issue and act on it: comment, close or reopen, change labels and assignees. */
export function IssueDialog({ repo, number, options, onClose, onChanged }: {
  repo: string;
  number: number;
  options: RepoOptions | undefined;
  onClose: () => void;
  onChanged: () => void;
}) {
  const issue = useAsync(() => api.issue(repo, number), [repo, number]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const i = issue.data;
  const editable = options?.can_triage ?? false;

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const merge = (next: Partial<IssueDetail>) => issue.setData((prev) => (prev ? { ...prev, ...next } : prev));
  const send = async () => {
    const text = comment.trim();
    if (!text) return;
    const added = await api.commentIssue(repo, number, text);
    setComment("");
    issue.setData((prev) => (prev ? { ...prev, thread: [...prev.thread, added] } : prev));
  };
  const patch = async (change: IssuePatch) => {
    merge(await api.patchIssue(repo, number, change));
    onChanged();
  };

  return (
    <Modal eyebrow={`${repo} #${number}`} title={i?.title ?? "Issue"} busy={busy} onClose={onClose}>
      {issue.error && <ErrorBox error={issue.error} onRetry={issue.reload} />}
      {error && <ErrorBox error={error} />}
      {!i ? !issue.error && <Loading label="Issue getiriliyor" /> : (
        <>
          <div className="chips">
            <Badge tone={i.state === "open" ? "success" : "muted"}>{i.state === "open" ? "Açık" : "Kapalı"}</Badge>
            <span className="muted small">{i.author} · {timeAgo(i.created_at)} açtı</span>
            {!editable && i.labels.map((l: Label) => <LabelChip key={l.name} label={l} />)}
            <a className="small" href={i.url} target="_blank" rel="noreferrer">GitHub'da aç <ExternalIcon size={12} /></a>
          </div>
          {editable && (
            <>
              <Picker legend="Etiketler" options={options?.labels ?? []} value={i.labels.map((l) => l.name)} disabled={busy}
                      onChange={(labels) => run(() => patch({ labels }))} />
              <Picker legend="Atanan" options={people(options)} value={i.assignees} disabled={busy}
                      onChange={(assignees) => run(() => patch({ assignees }))} />
            </>
          )}
          {i.body ? <Markdown text={i.body} /> : <p className="muted">Açıklama yok.</p>}
          {i.thread.map((c) => (
            <article key={c.id} className="issue-comment">
              <header>
                {c.author_avatar && <img src={c.author_avatar} alt="" width={18} height={18} />}
                <strong>{c.author}</strong> <span className="muted small">{timeAgo(c.created_at)}</span>
              </header>
              <Markdown text={c.body} />
            </article>
          ))}
          {!options?.archived && (
            <label className="field">
              <span>Yorum</span>
              <textarea className="input textarea" rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
            </label>
          )}
          <div className="dialog-foot">
            {editable && (i.state === "open" ? (
              <>
                <button className="btn" disabled={busy}
                        onClick={() => run(async () => { await send(); await patch({ state: "closed", state_reason: "not_planned" }); })}>
                  Yapılmayacak
                </button>
                <button className="btn" disabled={busy}
                        onClick={() => run(async () => { await send(); await patch({ state: "closed", state_reason: "completed" }); })}>
                  {comment.trim() ? "Yorumla ve kapat" : "Tamamlandı, kapat"}
                </button>
              </>
            ) : (
              <button className="btn" disabled={busy} onClick={() => run(() => patch({ state: "open", state_reason: "reopened" }))}>
                Yeniden aç
              </button>
            ))}
            {!options?.archived && (
              <button className="btn btn-primary" disabled={busy || !comment.trim()}
                      onClick={() => run(async () => { await send(); onChanged(); })}>
                {busy ? <span className="spinner" /> : "Yorum gönder"}
              </button>
            )}
          </div>
        </>
      )}
    </Modal>
  );
}
