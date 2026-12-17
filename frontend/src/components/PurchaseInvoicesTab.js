"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Eye, RefreshCw, Search, Send, Trash2, X } from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function PurchaseInvoicesTab({ onChanged }) {
  const { showAlert, showConfirm } = useUiDialog();
  const [invoices, setInvoices] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [syncing, setSyncing] = useState(false);
  const [viewInv, setViewInv] = useState(null);

  async function loadInvoices() {
    const res = await apiFetch("/api/invoices");
    setInvoices(res.invoices || []);
  }

  useEffect(() => {
    loadInvoices();
  }, []);

  async function handleSyncFromTally() {
    setSyncing(true);
    try {
      const res = await apiFetch("/api/invoices/sync-from-tally", { method: "POST" });
      await showAlert(res.message, "Tally Sync");
      await loadInvoices();
      onChanged?.();
    } catch (err) {
      await showAlert(err.message, "Sync Error");
    } finally {
      setSyncing(false);
    }
  }

  async function handlePush(id) {
    try {
      const res = await apiFetch(`/api/invoices/${id}/push-to-tally`, { method: "POST" });
      await showAlert(res.message, "Tally Push");
      await loadInvoices();
    } catch (err) {
      await showAlert(err.message, "Error");
    }
  }

  async function handleDelete(id) {
    const ok = await showConfirm("Delete this Purchase Invoice?", "Delete Purchase Invoice");
    if (!ok) return;
    await apiFetch(`/api/invoices/${id}`, { method: "DELETE" });
    await loadInvoices();
    onChanged?.();
  }

  const filtered = invoices.filter((inv) => {
    const q = search.trim().toLowerCase();
    if (
      q &&
      !(inv.invoice_number || "").toLowerCase().includes(q) &&
      !(inv.vendor_name || "").toLowerCase().includes(q) &&
      !(inv.po_number || "").toLowerCase().includes(q)
    ) {
      return false;
    }
    if (statusFilter === "synced" && !inv.tally_synced) return false;
    if (statusFilter === "pending" && inv.tally_synced) return false;
    return true;
  });

  const totalSum = filtered.reduce((s, i) => s + Number(i.total_amount || 0), 0);

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Purchases</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">
              All Purchase Invoices ({filtered.length})
            </h3>
            <p className="font-mono text-xs text-muted">
              Filtered Total: <strong className="text-foreground">{formatINR(totalSum)}</strong>
            </p>
          </div>
          <button
            onClick={handleSyncFromTally}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "SYNCING..." : "SYNC PURCHASE INVOICES FROM TALLY"}
          </button>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by invoice #, vendor, or PO #..."
              className="w-full border border-border bg-background pl-9 pr-3 py-2 text-sm focus:border-foreground focus:outline-none"
            />
          </div>
          <div className="flex gap-1.5">
            {[
              { id: "all", label: "All" },
              { id: "synced", label: "Synced" },
              { id: "pending", label: "Pending" },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => setStatusFilter(f.id)}
                className={`px-3 py-1.5 font-mono text-[11px] uppercase ${
                  statusFilter === f.id
                    ? "bg-foreground text-surface"
                    : "border border-border bg-background text-muted hover:text-foreground"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">Invoice #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Vendor</th>
                <th className="px-3 py-2">Linked PO</th>
                <th className="px-3 py-2 text-right">Subtotal</th>
                <th className="px-3 py-2 text-right">GST</th>
                <th className="px-3 py-2 text-right">Total</th>
                <th className="px-3 py-2">Tally</th>
                <th className="px-3 py-2"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((inv) => (
                <tr key={inv.id} className="hover:bg-background">
                  <td className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground">{inv.invoice_number}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-muted">{inv.invoice_date}</td>
                  <td className="px-3 py-2.5 font-medium">{inv.vendor_name}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-accent">{inv.po_number || "-"}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs">{formatINR(inv.subtotal)}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs text-muted">{formatINR(inv.gst_amount)}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold">{formatINR(inv.total_amount)}</td>
                  <td className="px-3 py-2.5">
                    {inv.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                      </span>
                    ) : (
                      <button
                        onClick={() => handlePush(inv.id)}
                        title={inv.tally_error || "Push to Tally"}
                        className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface"
                      >
                        <Send className="h-3 w-3" /> PUSH
                      </button>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button onClick={() => setViewInv(inv)} title="View items" className="text-muted hover:text-foreground">
                        <Eye className="h-4 w-4" />
                      </button>
                      <button onClick={() => handleDelete(inv.id)} title="Delete" className="text-muted hover:text-accent">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {!filtered.length && (
                <tr>
                  <td colSpan={9} className="py-8 text-center font-mono text-xs text-muted">
                    No Purchase Invoices found. Click &quot;SYNC PURCHASE INVOICES FROM TALLY&quot; or scan one in OCR Invoice.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {viewInv && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/40 p-4 backdrop-blur-xs">
          <div className="w-full max-w-2xl border border-foreground bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Purchase Invoice</span>
                <h3 className="text-base font-semibold text-foreground">
                  {viewInv.invoice_number} — {viewInv.vendor_name}
                </h3>
              </div>
              <button onClick={() => setViewInv(null)} className="border border-border p-1.5 text-muted hover:border-foreground hover:text-foreground">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 overflow-x-auto border border-border">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-3 py-2">Item</th>
                    <th className="px-3 py-2 text-right">Qty</th>
                    <th className="px-3 py-2 text-right">Rate</th>
                    <th className="px-3 py-2 text-right">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(viewInv.items || []).map((it, idx) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 font-medium">{it.item_name}</td>
                      <td className="px-3 py-2 text-right font-mono">{it.quantity} {it.unit}</td>
                      <td className="px-3 py-2 text-right font-mono">{formatINR(it.rate)}</td>
                      <td className="px-3 py-2 text-right font-mono font-semibold">{formatINR(it.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex justify-between font-mono text-xs">
              <span className="text-muted">Date: {viewInv.invoice_date} · PO: {viewInv.po_number || "-"}</span>
              <span className="font-semibold text-foreground">Grand Total: {formatINR(viewInv.total_amount)}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
