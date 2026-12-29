"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * Theme-matched searchable autocomplete input.
 * Renders the suggestion list directly below the input via portal so table overflow never clips it.
 */
export default function SearchableInput({
  value = "",
  onChange,
  onSelect,
  options = [],
  placeholder = "Search or type...",
  required = false,
  className = "w-full border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-foreground focus:outline-none",
  maxResults = 60,
}) {
  const inputRef = useRef(null);
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const [rect, setRect] = useState(null);

  const normalizedOptions = useMemo(
    () =>
      options.map((opt) =>
        typeof opt === "string"
          ? { value: opt, label: opt, meta: "" }
          : { value: opt.value ?? opt.label ?? "", label: opt.label ?? opt.value ?? "", meta: opt.meta ?? opt.sublabel ?? "" }
      ),
    [options]
  );

  const filtered = useMemo(() => {
    const q = String(value || "").trim().toLowerCase();
    if (!q) return normalizedOptions.slice(0, maxResults);
    const starts = [];
    const contains = [];
    for (const opt of normalizedOptions) {
      const hay = `${opt.label} ${opt.meta}`.toLowerCase();
      if (opt.label.toLowerCase().startsWith(q)) {
        starts.push(opt);
      } else if (hay.includes(q)) {
        contains.push(opt);
      }
      if (starts.length + contains.length >= maxResults) break;
    }
    return [...starts, ...contains].slice(0, maxResults);
  }, [normalizedOptions, value, maxResults]);

  function updatePosition() {
    if (!inputRef.current) return;
    const r = inputRef.current.getBoundingClientRect();
    const desiredWidth = Math.max(r.width, 320);
    const maxWidth = Math.max(220, window.innerWidth - r.left - 12);
    setRect({
      top: r.bottom + 2,
      left: r.left,
      width: Math.min(desiredWidth, maxWidth),
    });
  }

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const onScrollOrResize = () => updatePosition();
    window.addEventListener("scroll", onScrollOrResize, true);
    window.addEventListener("resize", onScrollOrResize);
    return () => {
      window.removeEventListener("scroll", onScrollOrResize, true);
      window.removeEventListener("resize", onScrollOrResize);
    };
  }, [open, value]);

  function selectOption(opt) {
    onChange(opt.value);
    if (onSelect) onSelect(opt);
    setOpen(false);
    setActiveIdx(-1);
  }

  function handleKeyDown(e) {
    if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      setOpen(true);
      return;
    }
    if (!open || !filtered.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIdx((prev) => (prev + 1) % filtered.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIdx((prev) => (prev <= 0 ? filtered.length - 1 : prev - 1));
    } else if (e.key === "Enter" && activeIdx >= 0 && filtered[activeIdx]) {
      e.preventDefault();
      selectOption(filtered[activeIdx]);
    } else if (e.key === "Escape") {
      setOpen(false);
      setActiveIdx(-1);
    }
  }

  return (
    <>
      <input
        ref={inputRef}
        type="text"
        autoComplete="off"
        value={value}
        required={required}
        placeholder={placeholder}
        onFocus={() => {
          updatePosition();
          setOpen(true);
        }}
        onBlur={() => {
          setTimeout(() => {
            setOpen(false);
            setActiveIdx(-1);
          }, 120);
        }}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
          setActiveIdx(-1);
        }}
        onKeyDown={handleKeyDown}
        className={className}
      />
      {open &&
        rect &&
        filtered.length > 0 &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            style={{
              position: "fixed",
              top: `${rect.top}px`,
              left: `${rect.left}px`,
              width: `${rect.width}px`,
              zIndex: 9999,
            }}
            className="origin-menu origin-top max-h-60 overflow-y-auto overflow-x-hidden border border-foreground bg-surface shadow-lg"
          >
            {filtered.map((opt, idx) => {
              const isActive = idx === activeIdx;
              return (
                <button
                  key={`${opt.value}-${idx}`}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    selectOption(opt);
                  }}
                  className={`flex w-full items-center justify-between gap-2.5 border-b border-border/60 px-2.5 py-2 text-left text-xs transition-colors last:border-b-0 ${
                    isActive ? "bg-foreground text-surface" : "text-foreground hover:bg-background"
                  }`}
                >
                  <span className={opt.meta ? "shrink-0 max-w-[55%] truncate font-mono text-[11px] font-semibold" : "min-w-0 flex-1 truncate font-medium"}>
                    {opt.label}
                  </span>
                  {opt.meta ? (
                    <span className={`min-w-0 flex-1 truncate text-right font-mono text-[10px] ${isActive ? "text-surface/80" : "text-muted"}`}>
                      {opt.meta}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>,
          document.body
        )}
    </>
  );
}
