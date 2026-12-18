"use client";
import { useEffect, useState } from "react";
import { AlertTriangle, ArrowDownUp, FileSpreadsheet, Loader2, RefreshCw, Search, ShoppingCart } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatINR } from "@/lib/api";
import SearchableInput from "@/components/SearchableInput";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function StockTab({ onStockChanged, onReorderItem }) {
  const { showAlert } = useUiDialog();
  const [items, setItems] = useState([]);
  const [totalValue, setTotalValue] = useState(0);
  const [lowStockCount, setLowStockCount] = useState(0);
  const [movements, setMovements] = useState([]);
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("all");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [visibleCount, setVisibleCount] = useState(100);

  const [adjName, setAdjName] = useState("");
  const [adjType, setAdjType] = useState("IN");
  const [adjQty, setAdjQty] = useState(1);
  const [adjUnit, setAdjUnit] = useState("pcs");
  const [adjRate, setAdjRate] = useState(0);

  async function loadStock() {
    setLoading(true);
    try {
      const lowOnly = group === "low";
      const [stRes, mvRes] = await Promise.all([
        apiFetch(`/api/stock?search=${encodeURIComponent(search)}&group=${encodeURIComponent(group)}&low_only=${lowOnly}`),
        apiFetch("/api/stock/movements?limit=30"),
      ]);
      setItems(stRes.items || []);
      setTotalValue(stRes.total_stock_value || 0);
      setLowStockCount(stRes.low_stock_count || 0);
      setMovements(mvRes.movements || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setVisibleCount(100);
    loadStock();
  }, [search, group]);

  async function handleSyncTally() {
    setSyncing(true);
    try {
      const res = await apiFetch("/api/tally/sync-stock", { method: "POST" });
      await showAlert(res.message, "Stock Sync");
      await loadStock();
      onStockChanged?.();
    } catch (err) {
      await showAlert(err.message, "Sync Error");
    } finally {
      setSyncing(false);
    }
  }

  async function handleAdjust(e) {
    e.preventDefault();
    try {
      await apiFetch("/api/stock/adjust", {
        method: "POST",
        body: JSON.stringify({
          item_name: adjName,
          movement_type: adjType,
          quantity: Number(adjQty),
          unit: adjUnit,
          rate: Number(adjRate || 0),
        }),
      });
      setAdjName("");
      setAdjQty(1);
      setAdjRate(0);
      await loadStock();
      onStockChanged?.();
    } catch (err) {
      await showAlert(err.message, "Stock Adjustment Error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Inventory</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">Stock Maintenance &amp; Tally Sync</h3>
            <p className="font-mono text-xs text-muted">Total Valuation: <strong className="text-foreground">{formatINR(totalValue)}</strong></p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => downloadModuleExcel("stock")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button
              onClick={handleSyncTally}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "SYNCING..." : "SYNC STOCK FROM TALLY"}
            </button>
          </div>
        </div>

        <form onSubmit={handleAdjust} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-6">
          <div className="sm:col-span-2">
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Item Name</label>
            <SearchableInput
              value={adjName}
              onChange={setAdjName}
              options={items.map((i) => ({
                value: i.name,
                label: i.name,
                meta: `${i.stock_quantity} ${i.unit || "pcs"}`,
              }))}
              required
              placeholder="Existing or new item..."
              className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Action</label>
            <select value={adjType} onChange={(e) => setAdjType(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-2 font-mono text-xs">
              <option value="IN">STOCK IN (+)</option>
              <option value="OUT">ISSUE (-)</option>
              <option value="ADJUST">SET EXACT</option>
            </select>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Qty &amp; Unit</label>
            <div className="mt-1 flex gap-1">
              <input type="number" step="any" value={adjQty} onChange={(e) => setAdjQty(e.target.value)} required className="w-20 border border-border bg-background px-2 py-2 font-mono text-xs" />
              <input value={adjUnit} onChange={(e) => setAdjUnit(e.target.value)} className="w-16 border border-border bg-background px-2 py-2 font-mono text-xs" />
            </div>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Rate (₹)</label>
            <input type="number" step="any" value={adjRate} onChange={(e) => setAdjRate(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-2 font-mono text-xs" />
          </div>
          <div className="flex items-end">
            <button type="submit" className="w-full inline-flex items-center justify-center gap-1.5 bg-foreground px-3 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent">
              <ArrowDownUp className="h-3.5 w-3.5" /> UPDATE
            </button>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search stock items..." className="w-full border border-border bg-background pl-9 pr-3 py-2 text-sm focus:border-foreground focus:outline-none" />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {["all", "store", "wood", "parts", "finished"].map((g) => (
              <button
                key={g}
                onClick={() => setGroup(g)}
                className={`px-3 py-1.5 font-mono text-[11px] uppercase ${group === g ? "bg-foreground text-surface" : "border border-border bg-background text-muted hover:text-foreground"}`}
              >
                {g}
              </button>
            ))}
            <button
              onClick={() => setGroup("low")}
              className={`inline-flex items-center gap-1 px-3 py-1.5 font-mono text-[11px] uppercase ${group === "low" ? "bg-accent text-surface" : "border border-accent/40 bg-accent/10 text-accent hover:bg-accent hover:text-surface"}`}
            >
              <AlertTriangle className="h-3 w-3" /> LOW STOCK ({lowStockCount})
            </button>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto max-h-[420px]">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">Item Name</th>
                <th className="px-3 py-2">Group</th>
                <th className="px-3 py-2 text-right">Stock Qty</th>
                <th className="px-3 py-2 text-right w-24">Min Level</th>
                <th className="px-3 py-2 text-right">Valuation Rate</th>
                <th className="px-3 py-2 text-right">Total Value</th>
                <th className="px-3 py-2">Rate Source</th>
                <th className="px-3 py-2 text-right">Reorder</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading && !items.length ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center font-mono text-xs text-muted">
                    <Loader2 className="mx-auto mb-2 h-5 w-5 animate-spin text-accent" />
                    LOADING STOCK ITEMS...
                  </td>
                </tr>
              ) : (
                items.slice(0, visibleCount).map((it) => (
                  <tr key={it.id} className={`hover:bg-background ${it.is_low_stock ? "bg-accent/5" : ""}`}>
                    <td className="px-3 py-2 font-medium text-foreground">
                      {it.name}
                      {it.is_low_stock && (
                        <span className="ml-2 inline-flex items-center gap-0.5 bg-accent/15 px-1.5 py-0.5 font-mono text-[9px] uppercase text-accent">
                          LOW
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-muted">{it.tally_parent}</td>
                    <td className="px-3 py-2 text-right font-mono text-xs font-semibold">{it.stock_quantity} {it.unit}</td>
                    <td className="px-3 py-2 text-right">
                      <input
                        type="number"
                        step="any"
                        defaultValue={it.min_stock_level || 0}
                        onBlur={async (e) => {
                          const val = Number(e.target.value || 0);
                          if (val === Number(it.min_stock_level || 0)) return;
                          await apiFetch(`/api/stock/${it.id}/min-level`, {
                            method: "PUT",
                            body: JSON.stringify({ min_stock_level: val }),
                          });
                          loadStock();
                        }}
                        className="w-20 border border-border bg-background px-1.5 py-0.5 text-right font-mono text-xs focus:border-foreground focus:outline-none"
                      />
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-xs">{formatINR(it.valuation_rate)}</td>
                    <td className="px-3 py-2 text-right font-mono text-xs font-semibold text-foreground">{formatINR(it.total_value)}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-muted">{it.rate_source}</td>
                    <td className="px-3 py-2 text-right">
                      {onReorderItem && (
                        <button
                          type="button"
                          onClick={() => onReorderItem(it)}
                          className="inline-flex items-center gap-1 border border-border bg-surface px-2 py-0.5 font-mono text-[10px] text-foreground hover:border-foreground hover:bg-foreground hover:text-surface"
                        >
                          <ShoppingCart className="h-3 w-3" /> PO
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
              {!loading && !items.length && (
                <tr>
                  <td colSpan={8} className="py-8 text-center font-mono text-xs text-muted">No stock items found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {items.length > visibleCount && (
          <div className="mt-3 flex items-center justify-between border-t border-border pt-3 font-mono text-xs text-muted">
            <span>Showing {visibleCount} of {items.length} items</span>
            <button
              type="button"
              onClick={() => setVisibleCount((c) => c + 100)}
              className="border border-border bg-background px-3 py-1.5 text-[11px] font-medium text-foreground hover:border-foreground"
            >
              LOAD 100 MORE
            </button>
          </div>
        )}
      </div>

      {movements.length > 0 && (
        <div className="border border-border bg-surface p-5">
          <h4 className="font-mono text-xs uppercase tracking-wider text-foreground">Recent Stock Movements</h4>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead className="border-b border-border bg-background text-[10px] uppercase text-muted">
                <tr>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Item</th>
                  <th className="px-3 py-2 text-right">Qty</th>
                  <th className="px-3 py-2">Ref</th>
                  <th className="px-3 py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {movements.slice(0, 12).map((m) => (
                  <tr key={m.id}>
                    <td className="px-3 py-1.5 font-semibold">{m.movement_type}</td>
                    <td className="px-3 py-1.5 font-sans">{m.item_name}</td>
                    <td className="px-3 py-1.5 text-right">{m.quantity} {m.unit}</td>
                    <td className="px-3 py-1.5 text-muted">{m.reference_type} {m.reference_no}</td>
                    <td className="px-3 py-1.5 font-sans text-muted">{m.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
