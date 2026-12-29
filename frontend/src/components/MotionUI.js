"use client";
import { useRef, useState } from "react";
import { Search, X } from "lucide-react";

/**
 * Expandable Search Bar: starts compact and smoothly expands on focus/click.
 */
export function ExpandableSearch({
  value,
  onChange,
  placeholder = "Search...",
  className = "",
}) {
  const [expanded, setExpanded] = useState(Boolean(value));
  const inputRef = useRef(null);
  const isOpen = expanded || Boolean(value);

  return (
    <div
      className={`relative inline-flex items-center border border-border bg-background transition-all duration-250 ease-[cubic-bezier(0.22,1,0.36,1)] ${
        isOpen ? "w-64 sm:w-72 border-foreground" : "w-28 hover:border-foreground cursor-pointer"
      } ${className}`}
      onClick={() => {
        setExpanded(true);
        setTimeout(() => inputRef.current?.focus(), 20);
      }}
    >
      <Search className="ml-2.5 h-3.5 w-3.5 shrink-0 text-muted" />
      <input
        ref={inputRef}
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setExpanded(true)}
        onBlur={() => {
          if (!value) setExpanded(false);
        }}
        placeholder={isOpen ? placeholder : "Search"}
        className="w-full bg-transparent px-2 py-1.5 font-mono text-xs text-foreground placeholder:text-muted focus:outline-none"
      />
      {value && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onChange("");
            inputRef.current?.focus();
          }}
          className="mr-2 text-muted hover:text-foreground"
          title="Clear search"
        >
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}

/**
 * Magnetic Button: subtly attracts toward cursor on hover and springs back.
 */
export function MagneticButton({
  children,
  className = "",
  strength = 0.22,
  disabled = false,
  ...props
}) {
  const btnRef = useRef(null);
  const [offset, setOffset] = useState({ x: 0, y: 0 });

  function handleMove(e) {
    if (disabled || !btnRef.current) return;
    const rect = btnRef.current.getBoundingClientRect();
    const dx = (e.clientX - (rect.left + rect.width / 2)) * strength;
    const dy = (e.clientY - (rect.top + rect.height / 2)) * strength;
    setOffset({
      x: Math.max(-6, Math.min(6, dx)),
      y: Math.max(-4, Math.min(4, dy)),
    });
  }

  return (
    <button
      ref={btnRef}
      disabled={disabled}
      onMouseMove={handleMove}
      onMouseLeave={() => setOffset({ x: 0, y: 0 })}
      style={{
        transform: `translate3d(${offset.x}px, ${offset.y}px, 0)`,
        transition: offset.x === 0 && offset.y === 0 ? "transform 240ms cubic-bezier(0.22,1,0.36,1)" : "transform 60ms linear",
      }}
      className={`toggle-squish ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

/**
 * Button-to-Progress: morphs into an animated progress bar while loading.
 */
export function ProgressButton({
  loading = false,
  loadingText = "PROCESSING...",
  children,
  className = "",
  disabled = false,
  ...props
}) {
  return (
    <MagneticButton
      disabled={disabled || loading}
      className={`relative overflow-hidden whitespace-nowrap justify-center shrink-0 ${loading ? "cursor-wait" : ""} ${className}`}
      {...props}
    >
      {loading && (
        <span className="pointer-events-none absolute inset-0 bg-foreground/15">
          <span className="btn-progress-sweep block h-full w-1/2 bg-accent/40" />
        </span>
      )}
      <span className="relative z-10 inline-flex items-center gap-1.5">
        {loading ? loadingText : children}
      </span>
    </MagneticButton>
  );
}

/**
 * Squish Toggle Pill: tactile springy switch for boolean options.
 */
export function SquishToggle({ checked, onChange, label, className = "" }) {
  return (
    <label className={`inline-flex cursor-pointer items-center gap-2 select-none ${className}`}>
      <button
        type="button"
        role="switch"
        aria-checked={Boolean(checked)}
        onClick={() => onChange(!checked)}
        className={`toggle-squish relative inline-flex h-5 w-9 shrink-0 items-center border p-0.5 ${
          checked ? "border-foreground bg-foreground" : "border-border bg-background"
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 transition-transform duration-200 ease-[cubic-bezier(0.34,1.56,0.64,1)] ${
            checked ? "translate-x-4 bg-surface" : "translate-x-0 bg-muted"
          }`}
        />
      </button>
      {label && <span className="font-mono text-[11px] text-foreground">{label}</span>}
    </label>
  );
}

/**
 * Skeleton Handoff: smoothly fades real content in when skeleton loading ends.
 */
export function SkeletonHandoff({ loading, skeleton, children }) {
  if (loading) return skeleton;
  return <div className="skeleton-handoff">{children}</div>;
}
