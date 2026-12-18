"use client";
import { useState } from "react";
import { Factory, FileSpreadsheet, Plus, RefreshCw, Trash2 } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatINR } from "@/lib/api";
import SearchableInput from "@/components/SearchableInput";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function BomCostingTab({ boms, stockItems, onRefresh }) {
  const { showAlert } = useUiDialog();
  const [syncing, setSyncing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedBom, setSelectedBom] = useState(null);
  const [produceQty, setProduceQty] = useState(1);

  const [productName, setProductName] = useState("");
  const [baseQty, setBaseQty] = useState(1);
  const [baseUnit, setBaseUnit] = useState("pcs");
  const [labourCost, setLabourCost] = useState(0);
  const [packingCost, setPackingCost] = useState(0);
  const [otherCost, setOtherCost] = useState(0);
  const [overheadPct, setOverheadPct] = useState(10);
  const [marginPct, setMarginPct] = useState(20);
  const [components, setComponents] = useState([{ item_name: "", quantity: 1, unit: "pcs", wastage_percent: 0 }]);

  function updateComp(idx, field, val) {
    const next = [...components];
    next[idx] = { ...next[idx], [field]: val };
    if (field === "item_name") {
      const m = stockItems.find((s) => s.name.toLowerCase() === String(val).toLowerCase());
      if (m) next[idx].unit = m.unit || "pcs";
    }
    setComponents(next);
  }

  function loadIntoEditor(bom) {
    setProductName(bom.product_name);
    setBaseQty(bom.base_quantity);
    setBaseUnit(bom.base_unit);
    setLabourCost(bom.labour_cost);
    setPackingCost(bom.packing_cost);
    setOtherCost(bom.other_cost);
    setOverheadPct(bom.overhead_percent);
    setMarginPct(bom.target_margin_percent);
    setComponents(
      bom.materials.length
        ? bom.materials.map((m) => ({
            item_name: m.item_name,
            quantity: m.quantity,
            unit: m.unit,
            wastage_percent: m.wastage_percent || 0,
          }))
        : [{ item_name: "", quantity: 1, unit: "pcs", wastage_percent: 0 }]
    );
  }

  async function handleSyncBoms() {
    setSyncing(true);
    try {
      const res = await apiFetch("/api/tally/sync-boms", { method: "POST" });
      await showAlert(res.message, "BOM Sync");
      await onRefresh();
    } catch (err) {
      await showAlert(err.message, "Sync Error");
    } finally {
      setSyncing(false);
    }
  }

  async function handleSaveBom(e) {
    e.preventDefault();
    setSaving(true);
    try {
      const saved = await apiFetch("/api/boms", {
        method: "POST",
        body: JSON.stringify({
          product_name: productName,
          base_quantity: Number(baseQty || 1),
          base_unit: baseUnit,
          labour_cost: Number(labourCost || 0),
          packing_cost: Number(packingCost || 0),
          other_cost: Number(otherCost || 0),
          overhead_percent: Number(overheadPct || 0),
          target_margin_percent: Number(marginPct || 0),
          components: components
            .filter((c) => c.item_name.trim())
            .map((c) => ({
              item_name: c.item_name,
              quantity: Number(c.quantity || 0),
              unit: c.unit || "pcs",
              wastage_percent: Number(c.wastage_percent || 0),
            })),
        }),
      });
      setSelectedBom(saved);
      await onRefresh();
    } catch (err) {
      await showAlert(err.message, "Save Error");
    } finally {
      setSaving(false);
    }
  }

  async function handleProduce(bom) {
    const qty = Number(produceQty || 1);
    if (qty <= 0) return;
    try {
      const res = await apiFetch(`/api/boms/${bom.bom_id}/produce`, {
        method: "POST",
        body: JSON.stringify({ quantity: qty, push_to_tally: true }),
      });
      await showAlert(
        `Produced ${qty} ${bom.base_unit} of ${bom.product_name}.\nTotal Batch Cost: ${formatINR(res.total_batch_cost)}\nTally: ${res.tally_result?.message || "Local only"}`,
        "Production Recorded"
      );
      await onRefresh();
    } catch (err) {
      await showAlert(err.message, "Production Error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Manufacturing &amp; Costing</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">Product BOM, Materials &amp; Total Product Costing</h3>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => downloadModuleExcel("boms")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button
              onClick={handleSyncBoms}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "SYNCING..." : "SYNC BOMS FROM TALLY"}
            </button>
          </div>
        </div>

        <form onSubmit={handleSaveBom} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div className="sm:col-span-2">
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Product Name</label>
              <input value={productName} onChange={(e) => setProductName(e.target.value)} required placeholder="e.g. Teak Dining Chair" className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Base Qty</label>
              <input type="number" step="any" value={baseQty} onChange={(e) => setBaseQty(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Unit</label>
              <input value={baseUnit} onChange={(e) => setBaseUnit(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
          </div>

          <div className="overflow-x-auto border border-border">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Raw Material / Component</th>
                  <th className="px-3 py-2 w-24">Qty</th>
                  <th className="px-3 py-2 w-24">Unit</th>
                  <th className="px-3 py-2 w-28">Wastage %</th>
                  <th className="px-3 py-2 w-10"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {components.map((c, idx) => (
                  <tr key={idx}>
                    <td className="p-2">
                      <SearchableInput
                        value={c.item_name}
                        onChange={(val) => updateComp(idx, "item_name", val)}
                        options={stockItems.map((s) => ({
                          value: s.name,
                          label: s.name,
                          meta: `${s.stock_quantity} ${s.unit || "pcs"}`,
                        }))}
                        placeholder="Select raw material..."
                        className="w-full border border-border bg-background px-2.5 py-1.5 text-sm focus:border-foreground focus:outline-none"
                      />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={c.quantity} onChange={(e) => updateComp(idx, "quantity", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input value={c.unit} onChange={(e) => updateComp(idx, "unit", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={c.wastage_percent} onChange={(e) => updateComp(idx, "wastage_percent", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2 text-center">
                      {components.length > 1 && (
                        <button type="button" onClick={() => setComponents(components.filter((_, i) => i !== idx))} className="text-muted hover:text-accent">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Labour (₹)</label>
              <input type="number" step="any" value={labourCost} onChange={(e) => setLabourCost(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Packing (₹)</label>
              <input type="number" step="any" value={packingCost} onChange={(e) => setPackingCost(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Other (₹)</label>
              <input type="number" step="any" value={otherCost} onChange={(e) => setOtherCost(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Overhead %</label>
              <input type="number" step="any" value={overheadPct} onChange={(e) => setOverheadPct(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Margin %</label>
              <input type="number" step="any" value={marginPct} onChange={(e) => setMarginPct(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-border pt-4">
            <button
              type="button"
              onClick={() => setComponents([...components, { item_name: "", quantity: 1, unit: "pcs", wastage_percent: 0 }])}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:border-foreground"
            >
              <Plus className="h-3.5 w-3.5" /> ADD MATERIAL
            </button>
            <button
              type="submit"
              disabled={saving}
              className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              {saving ? "SAVING..." : "SAVE BOM & CALCULATE COST"}
            </button>
          </div>
        </form>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {boms.map((b) => (
          <div key={b.bom_id} className="border border-border bg-surface p-5">
            <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
              <div>
                <h4 className="text-base font-semibold text-foreground">{b.product_name}</h4>
                <span className="font-mono text-[11px] text-muted">BASE: {b.base_quantity} {b.base_unit} · SRC: {b.source}</span>
              </div>
              <button
                onClick={() => loadIntoEditor(b)}
                className="border border-border bg-background px-2.5 py-1 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground"
              >
                EDIT
              </button>
            </div>

            <div className="mt-3 overflow-x-auto border border-border">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-2.5 py-1.5">Material</th>
                    <th className="px-2.5 py-1.5 text-right">Eff. Qty</th>
                    <th className="px-2.5 py-1.5 text-right">Rate</th>
                    <th className="px-2.5 py-1.5 text-right">Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {b.materials.map((m) => (
                    <tr key={m.id}>
                      <td className="px-2.5 py-1.5 font-medium">{m.item_name}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono">{m.effective_quantity} {m.unit}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono">{formatINR(m.unit_rate)}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(m.line_cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-2 border border-border bg-background p-3 font-mono text-[11px] sm:grid-cols-4">
              <div><span className="text-muted block text-[10px]">MATERIAL</span><strong className="text-foreground">{formatINR(b.material_cost)}</strong></div>
              <div><span className="text-muted block text-[10px]">LABOUR+PACK</span><strong className="text-foreground">{formatINR(b.labour_cost + b.packing_cost + b.other_cost)}</strong></div>
              <div><span className="text-muted block text-[10px]">OVHD ({b.overhead_percent}%)</span><strong className="text-foreground">{formatINR(b.overhead_amount)}</strong></div>
              <div><span className="text-muted block text-[10px]">UNIT COST</span><strong className="text-accent text-xs">{formatINR(b.unit_cost)}</strong></div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="font-mono text-[11px] text-muted">
                SELL ({b.target_margin_percent}%): <strong className="text-foreground">{formatINR(b.suggested_selling_price)}</strong>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min="1"
                  value={selectedBom?.bom_id === b.bom_id ? produceQty : 1}
                  onChange={(e) => {
                    setSelectedBom(b);
                    setProduceQty(e.target.value);
                  }}
                  className="w-16 border border-border bg-background px-2 py-1 font-mono text-xs"
                />
                <button
                  onClick={() => handleProduce(b)}
                  className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-[11px] font-medium text-surface transition-colors hover:bg-accent"
                >
                  <Factory className="h-3.5 w-3.5" /> PRODUCE &amp; POST
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
