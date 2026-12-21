"use client";
import { useEffect, useRef, useState } from "react";
import { Calendar } from "lucide-react";

function isoToDmy(iso) {
  if (!iso) return "";
  const m = String(iso).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}-${m[2]}-${m[1]}` : String(iso);
}

function dmyToIso(dmy) {
  const m = String(dmy || "").trim().match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
  if (!m) return null;
  const [, dd, mm, yyyy] = m;
  const d = Number(dd);
  const mo = Number(mm);
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  return `${yyyy}-${mm}-${dd}`;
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
  const [text, setText] = useState(() => isoToDmy(value));
  const pickerRef = useRef(null);

  useEffect(() => {
    setText(isoToDmy(value));
  }, [value]);

  function handleTextChange(e) {
    const val = e.target.value;
    setText(val);
    if (!val.trim()) {
      onChange?.({ target: { value: "" } });
      return;
    }
    const iso = dmyToIso(val);
    if (iso) {
      onChange?.({ target: { value: iso } });
    }
  }

  function handleBlur() {
    if (!text.trim()) {
      onChange?.({ target: { value: "" } });
      return;
    }
    const iso = dmyToIso(text);
    if (iso) {
      onChange?.({ target: { value: iso } });
    } else {
      setText(isoToDmy(value));
    }
  }

  return (
    <div className="relative inline-flex w-full items-center">
      <input
        type="text"
        value={text}
        placeholder={placeholder}
        onChange={handleTextChange}
        onBlur={handleBlur}
        className={`${className} pr-8`}
      />
      <input
        ref={pickerRef}
        type="date"
        tabIndex={-1}
        value={value || ""}
        onChange={(e) => onChange?.(e)}
        className="pointer-events-none absolute right-0 top-0 h-full w-7 opacity-0"
      />
      <button
        type="button"
        tabIndex={-1}
        onClick={() => {
          if (pickerRef.current?.showPicker) pickerRef.current.showPicker();
          else pickerRef.current?.focus();
        }}
        className="absolute right-2 top-1/2 -translate-y-1/2 text-muted hover:text-foreground"
        title="Pick date"
      >
        <Calendar className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
