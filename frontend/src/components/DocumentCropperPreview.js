"use client";
import { useRef, useState } from "react";
import { Crop, RotateCw, ScanLine } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";

const DEFAULT_CORNERS = [
  { x: 0.08, y: 0.08 },
  { x: 0.92, y: 0.08 },
  { x: 0.92, y: 0.92 },
  { x: 0.08, y: 0.92 },
];

export default function DocumentCropperPreview({ filePath, croppedFilePath, initialCorners, onTransformed }) {
  const { showAlert } = useUiDialog();
  const containerRef = useRef(null);
  const [previewMode, setPreviewMode] = useState(croppedFilePath ? "cropped" : "original");
  const [cropMode, setCropMode] = useState(false);
  const [corners, setCorners] = useState(initialCorners || DEFAULT_CORNERS);
  const [draggingIdx, setDraggingIdx] = useState(null);
  const [angle, setAngle] = useState(0);
  const [busy, setBusy] = useState(false);

  const apiBase = process.env.NEXT_PUBLIC_API_URL || "";
  const isPdf = filePath.toLowerCase().endsWith(".pdf");
  const activeSrc =
    cropMode || previewMode === "original" || !croppedFilePath
      ? `${apiBase}${filePath}`
      : `${apiBase}${croppedFilePath}`;

  function updateCornerFromPointer(clientX, clientY, idx) {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    const y = Math.min(1, Math.max(0, (clientY - rect.top) / rect.height));
    setCorners((prev) => prev.map((c, i) => (i === idx ? { x, y } : c)));
  }

  async function applyTransform({ nextAngle = angle, useCorners = false, rescan = false }) {
    setBusy(true);
    try {
      const res = await apiFetch("/api/invoices/transform-image", {
        method: "POST",
        body: JSON.stringify({
          file_path: filePath,
          angle: nextAngle,
          corners: useCorners ? corners : null,
          rescan,
        }),
      });
      setCropMode(false);
      setPreviewMode("cropped");
      onTransformed?.(res, rescan);
    } catch (err) {
      await showAlert(err.message, "Image Transform Error");
    } finally {
      setBusy(false);
    }
  }

  async function handleRotate() {
    const nextAngle = (angle + 90) % 360;
    setAngle(nextAngle);
    await applyTransform({ nextAngle, useCorners: false, rescan: false });
  }

  return (
    <div className="border border-border bg-background p-3 lg:col-span-5 flex flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 mb-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Bill Preview</span>
        {!isPdf && (
          <div className="flex flex-wrap items-center gap-1 font-mono text-[10px]">
            {croppedFilePath && !cropMode && (
              <>
                <button
                  type="button"
                  onClick={() => setPreviewMode("cropped")}
                  className={`px-2 py-0.5 ${previewMode === "cropped" ? "bg-foreground text-surface" : "border border-border text-muted"}`}
                >
                  CROPPED
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewMode("original")}
                  className={`px-2 py-0.5 ${previewMode === "original" ? "bg-foreground text-surface" : "border border-border text-muted"}`}
                >
                  ORIGINAL
                </button>
              </>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={handleRotate}
              className="inline-flex items-center gap-1 border border-border bg-surface px-2 py-0.5 text-foreground hover:border-foreground disabled:opacity-50"
              title="Rotate 90°"
            >
              <RotateCw className="h-3 w-3" /> 90°
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setCropMode((m) => !m);
                setCorners(initialCorners || DEFAULT_CORNERS);
              }}
              className={`inline-flex items-center gap-1 px-2 py-0.5 ${
                cropMode ? "bg-accent text-surface" : "border border-border bg-surface text-foreground hover:border-foreground"
              }`}
            >
              <Crop className="h-3 w-3" /> {cropMode ? "CANCEL CROP" : "4-CORNER CROP"}
            </button>
          </div>
        )}
      </div>

      {isPdf ? (
        <iframe src={activeSrc} className="h-[460px] w-full border border-border bg-surface" title="Invoice PDF Preview" />
      ) : (
        <div className="space-y-2 text-center">
          <div
            ref={containerRef}
            className="relative inline-block select-none border border-border bg-surface"
            onPointerMove={(e) => {
              if (draggingIdx !== null) updateCornerFromPointer(e.clientX, e.clientY, draggingIdx);
            }}
            onPointerUp={() => setDraggingIdx(null)}
            onPointerLeave={() => setDraggingIdx(null)}
          >
            <img src={activeSrc} alt="Uploaded Invoice" className="block max-h-[440px] w-auto max-w-full" draggable={false} />
            {cropMode && (
              <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full touch-none">
                <polygon
                  points={corners.map((c) => `${c.x * 100},${c.y * 100}`).join(" ")}
                  fill="rgba(255, 59, 0, 0.12)"
                  stroke="#ff3b00"
                  strokeWidth="0.6"
                />
                {corners.map((c, idx) => (
                  <circle
                    key={idx}
                    cx={c.x * 100}
                    cy={c.y * 100}
                    r="2.8"
                    fill="#ff3b00"
                    stroke="#ffffff"
                    strokeWidth="0.7"
                    className="cursor-grab active:cursor-grabbing"
                    onPointerDown={(e) => {
                      e.preventDefault();
                      setDraggingIdx(idx);
                    }}
                  />
                ))}
              </svg>
            )}
          </div>
          {cropMode && (
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
              <span className="text-muted">Drag the 4 orange corners to the bill edges</span>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => applyTransform({ nextAngle: angle, useCorners: true, rescan: false })}
                  className="border border-foreground bg-surface px-2.5 py-1 text-foreground hover:bg-foreground hover:text-surface disabled:opacity-50"
                >
                  {busy ? "APPLYING..." : "APPLY CROP"}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => applyTransform({ nextAngle: angle, useCorners: true, rescan: true })}
                  className="inline-flex items-center gap-1 bg-foreground px-2.5 py-1 text-surface hover:bg-accent disabled:opacity-50"
                >
                  <ScanLine className="h-3 w-3" /> {busy ? "SCANNING..." : "CROP & RE-SCAN"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
