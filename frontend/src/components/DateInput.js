"use client";
import { useEffect, useRef, useState } from "react";
import { Calendar } from "lucide-react";

function isoToDmy(iso) {
  if (!iso || typeof iso !== "string") return "";
  const m = iso.trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}-${m[2]}-${m[1]}` : iso;
}

function dmyToIso(dmy) {
  const s = String(dmy || "").trim();
  const m = s.match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
  if (m) {
    const [, dd, mm, yyyy] = m;
    const d = Number(dd);
    const mo = Number(mm);
    if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) return `${yyyy}-${mm}-${dd}`;
  }
  const isoM = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (isoM) return s;
  const compact = s.match(/^(\d{2})(\d{2})(\d{4})$/);
  if (compact) {
    const [, dd, mm, yyyy] = compact;
    const d = Number(dd);
    const mo = Number(mm);
    if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) return `${yyyy}-${mm}-${dd}`;
  }
  return null;
}

/**
 * Drop-in date input that displays and accepts DD-MM-YYYY while emitting YYYY-MM-DD.
 */
export default function DateInput({
  value = "",
  onChange,
  className = "mt-1 border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none",
  placeholder = "DD-MM-YYYY",
}) {
  const safeValue = typeof value === "string" ? value : "";
  const [text, setText] = useState(() => isoToDmy(safeValue));
  const pickerRef = useRef(null);

  useEffect(() => {
    setText(isoToDmy(safeValue));
  }, [safeValue]);

  function emitIso(iso) {
    onChange?.({ target: { value: iso } });
  }

  function handleTextChange(e) {
    const val = e.target.value;
    setText(val);
    if (!val.trim()) {
      emitIso("");
      return;
    }
    const iso = dmyToIso(val);
    if (iso) {
      emitIso(iso);
    }
  }

  function commitText() {
    if (!text.trim()) {
      emitIso("");
      return;
    }
    const iso = dmyToIso(text);
    if (iso) {
      setText(isoToDmy(iso));
      emitIso(iso);
    } else {
      setText(isoToDmy(safeValue));
    }
  }

  return (
    <div className="relative inline-flex w-full items-center">
      <input
        type="text"
        value={text}
        placeholder={placeholder}
        onChange={handleTextChange}
        onBlur={commitText}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            commitText();
          }
        }}
        className={`${className} pr-8`}
      />
      <Calendar className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
      <input
        ref={pickerRef}
        type="date"
        tabIndex={-1}
        value={safeValue}
        onChange={(e) => {
          setText(isoToDmy(e.target.value));
          onChange?.(e);
        }}
        onClick={() => {
          try {
            pickerRef.current?.showPicker?.();
          } catch {
            // native click opens picker automatically
          }
        }}
        title="Pick date"
        className="absolute right-0 top-0 h-full w-7 cursor-pointer opacity-0"
      />
    </div>
  );
}
