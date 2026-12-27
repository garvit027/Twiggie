import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlertCircle, Check, RefreshCw, Timer, X } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { useUI } from "./api";
export function Logo() {
  return (
    <div className="logo" aria-label="Twiggy Genie">
      <span>
        Twiggy
        <img src="/mark.svg" alt="" />
      </span>
      <small>Genie</small>
    </div>
  );
}
export function Loading() {
  return (
    <div role="status" aria-label="Loading" className="skeleton">
      <div />
      <div />
      <div />
    </div>
  );
}
export function RequestTimer({ startedAt }: { startedAt: number }) {
  const [seconds, setSeconds] = useState(() =>
    Math.floor((performance.now() - startedAt) / 1000),
  );
  useEffect(() => {
    // Read elapsed time from the original send even after background-tab throttling.
    const id = window.setInterval(() => {
      setSeconds(Math.floor((performance.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(id);
  }, [startedAt]);
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  const remainder = String(seconds % 60).padStart(2, "0");
  return (
    <p
      className="request-timer"
      role="timer"
      aria-label="Elapsed time"
      aria-live="off"
    >
      <Timer size={18} aria-hidden="true" />
      {`${minutes}:${remainder}`}
    </p>
  );
}
export function Failure({
  error,
  retry,
}: {
  error: Error | null;
  retry: () => void;
}) {
  return (
    <div className="failure" role="alert">
      <AlertCircle size={18} />
      <span>{error?.message || "The service is unavailable."}</span>
      <button onClick={retry}>
        <RefreshCw size={15} />
        Try again
      </button>
    </div>
  );
}
export function Modal({
  label,
  children,
  close,
  kind = "",
}: {
  label: string;
  children: ReactNode;
  close: () => void;
  kind?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={label}
      className={"modal " + kind}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="modal-inner">
        <button
          type="button"
          aria-label="Close"
          className="icon-btn close"
          onClick={close}
        >
          <X />
        </button>
        {children}
      </div>
    </dialog>
  );
}
export function Notice() {
  const notice = useUI((s) => s.notice);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(
      () => useUI.setState({ notice: null }),
      notice.error ? 6500 : 3200,
    );
    return () => clearTimeout(t);
  }, [notice]);
  return (
    <AnimatePresence>
      {notice && (
        <motion.div
          key={notice.text}
          className={"notice " + (notice.error ? "bad" : "")}
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 12 }}
          role={notice.error ? "alert" : "status"}
        >
          {notice.error ? <AlertCircle /> : <Check />}
          <span>{notice.text}</span>
          <button
            className="icon-btn"
            aria-label="Dismiss"
            onClick={() => useUI.setState({ notice: null })}
          >
            <X size={17} />
          </button>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
