"use client";

export function TableSkeleton({ rows = 6, cols = 6 }) {
  return (
    <div className="space-y-2 py-3 animate-pulse">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="grid gap-3 border-b border-border/50 py-2.5" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
          {Array.from({ length: cols }).map((__, c) => (
            <div key={c} className="h-3.5 bg-border/60" />
          ))}
        </div>
      ))}
    </div>
  );
}

export function CardGridSkeleton({ count = 4 }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 animate-pulse">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="border border-border bg-surface p-5 space-y-3">
          <div className="h-2.5 w-24 bg-border/70" />
          <div className="h-7 w-20 bg-border/70" />
          <div className="h-3 w-32 bg-border/50" />
        </div>
      ))}
    </div>
  );
}

export function StatementSkeleton({ rows = 8 }) {
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 animate-pulse p-4">
      {[0, 1].map((col) => (
        <div key={col} className="space-y-2.5">
          {Array.from({ length: rows }).map((_, r) => (
            <div key={r} className="flex justify-between gap-4 border-b border-border/50 py-2">
              <div className="h-3.5 w-40 bg-border/60" />
              <div className="h-3.5 w-20 bg-border/60" />
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
