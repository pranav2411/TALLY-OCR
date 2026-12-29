"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

const UiDialogContext = createContext({
  showAlert: async () => {},
  showConfirm: async () => false,
  showToast: () => {},
});

export function useUiDialog() {
  return useContext(UiDialogContext);
}

export default function UiDialogProvider({ children }) {
  const [dialog, setDialog] = useState(null);
  const [toasts, setToasts] = useState([]);
  const resolverRef = useRef(null);

  const showToast = useCallback((message, type = "success") => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, message: String(message ?? ""), type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3500);
  }, []);

  useEffect(() => {
    const onToast = (e) => {
      const detail = e?.detail || {};
      if (detail.message) showToast(detail.message, detail.type || "success");
    };
    window.addEventListener("tally-toast", onToast);
    return () => window.removeEventListener("tally-toast", onToast);
  }, [showToast]);

  const closeWith = useCallback((result) => {
    const resolve = resolverRef.current;
    resolverRef.current = null;
    setDialog(null);
    if (resolve) resolve(result);
  }, []);

  const showAlert = useCallback((message, title = "System Notice") => {
    return new Promise((resolve) => {
      resolverRef.current = resolve;
      setDialog({ type: "alert", title, message: String(message ?? "") });
    });
  }, []);

  const showConfirm = useCallback((message, title = "Confirm Action") => {
    return new Promise((resolve) => {
      resolverRef.current = resolve;
      setDialog({ type: "confirm", title, message: String(message ?? "") });
    });
  }, []);

  useEffect(() => {
    if (!dialog) return;
    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        closeWith(dialog.type === "confirm" ? false : undefined);
      } else if (e.key === "Enter") {
        e.preventDefault();
        closeWith(dialog.type === "confirm" ? true : undefined);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [dialog, closeWith]);

  return (
    <UiDialogContext.Provider value={{ showAlert, showConfirm, showToast }}>
      {children}
      {toasts.length > 0 && (
        <div className="fixed bottom-4 right-4 z-[9999] flex flex-col gap-2 no-print">
          {toasts.map((t) => (
            <div
              key={t.id}
              className={`border px-4 py-2.5 font-mono text-xs shadow-lg ${
                t.type === "error"
                  ? "border-accent bg-accent text-surface"
                  : "border-emerald-700 bg-foreground text-surface"
              }`}
            >
              {t.message}
            </div>
          ))}
        </div>
      )}
      {dialog && (
        <div
          className="fixed inset-0 z-[10000] flex items-center justify-center bg-foreground/40 p-4 backdrop-blur-[1px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) {
              closeWith(dialog.type === "confirm" ? false : undefined);
            }
          }}
        >
          <div className="origin-menu origin-center w-full max-w-md border border-foreground bg-surface p-5 shadow-xl">
            <div className="flex items-center gap-2.5 border-b border-border pb-2.5">
              <img src="/logo.svg" alt="Tally Live ERP" className="h-6 w-6 border border-foreground" />
              <div>
                <span className="font-mono text-[10px] uppercase tracking-wider text-accent">
                  Tally Live ERP
                </span>
                <h3 className="mt-0.5 text-sm font-semibold tracking-tight text-foreground">
                  {dialog.title}
                </h3>
              </div>
            </div>
            <div className="mt-3 whitespace-pre-line font-mono text-xs leading-relaxed text-foreground">
              {dialog.message}
            </div>
            <div className="mt-5 flex justify-end gap-2 border-t border-border pt-3">
              {dialog.type === "confirm" && (
                <button
                  type="button"
                  onClick={() => closeWith(false)}
                  className="border border-border bg-background px-4 py-1.5 font-mono text-xs text-foreground hover:border-foreground"
                >
                  CANCEL
                </button>
              )}
              <button
                type="button"
                autoFocus
                onClick={() => closeWith(dialog.type === "confirm" ? true : undefined)}
                className="bg-foreground px-4 py-1.5 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent"
              >
                {dialog.type === "confirm" ? "CONFIRM" : "OK"}
              </button>
            </div>
          </div>
        </div>
      )}
    </UiDialogContext.Provider>
  );
}
