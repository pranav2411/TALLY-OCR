export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

export async function apiFetch(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(data?.detail || data?.message || `Request failed (${res.status})`);
  }
  return data;
}

export function formatINR(num) {
  const val = Number(num || 0);
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(val);
}

export function formatDateDMY(val) {
  if (!val) return "-";
  const s = String(val).trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return `${m[3]}-${m[2]}-${m[1]}`;
  return s;
}


export function emitToast(message, type = "success") {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("tally-toast", { detail: { message, type } }));
  }
}

export async function triggerFileDownload(pathOrUrl, fallbackFilename = "export.xlsx") {
  const url = pathOrUrl.startsWith("http") ? pathOrUrl : `${API_BASE}${pathOrUrl}`;
  const res = await fetch(url);
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let msg = `Download failed (${res.status})`;
    try {
      const parsed = JSON.parse(text);
      msg = parsed?.detail || parsed?.message || msg;
    } catch {
      if (text) msg = text.slice(0, 200);
    }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const match = cd.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
  const filename = match ? decodeURIComponent(match[1].trim()) : fallbackFilename;
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
  emitToast(`Saved ${filename} to Downloads`);
  return filename;
}

export async function downloadModuleExcel(moduleName) {
  try {
    await triggerFileDownload(
      `/api/reports/export/${encodeURIComponent(moduleName)}`,
      `${moduleName}.xlsx`
    );
  } catch (err) {
    emitToast(err?.message || "Excel download failed", "error");
  }
}
