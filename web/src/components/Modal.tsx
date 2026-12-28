import { ReactNode, useEffect, useRef } from "react";
import { createPortal } from "react-dom";

const FOCUSABLE = "a[href], button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled)";

/** Dialog shell: closes on Escape and outside click (unless busy), keeps focus inside, gives it back. */
export function Modal({ eyebrow, title, sub, busy = false, narrow = false, onClose, children }: {
  eyebrow: string;
  title: ReactNode;
  sub?: ReactNode;
  busy?: boolean;
  narrow?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const live = useRef({ busy, onClose });
  live.current = { busy, onClose };

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const el = box.current!;
    if (!el.contains(document.activeElement)) el.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !live.current.busy) live.current.onClose();
      if (e.key !== "Tab") return;
      const items = [...el.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (!items.length) return;
      const [first, last] = [items[0], items[items.length - 1]];
      const at = document.activeElement;
      if (e.shiftKey && (at === first || at === el)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      before?.focus?.();
    };
  }, []);

  // On <body>: inside the page, its fade-in animation would trap the dialog under the top bar.
  return createPortal(
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className={`modal ${narrow ? "modal-narrow" : ""}`} role="dialog" aria-modal="true" aria-label={eyebrow}
           tabIndex={-1} ref={box}>
        <header className="modal-head">
          <div>
            <p className="eyebrow">{eyebrow}</p>
            <h3>{title}</h3>
            {sub && <p className="muted small">{sub}</p>}
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose} disabled={busy} aria-label="Kapat">✕</button>
        </header>
        {children}
      </div>
    </div>,
    document.body,
  );
}
