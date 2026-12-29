"use client";
import { useEffect, useState } from "react";
import { FileSpreadsheet, Plus, Printer, RefreshCw, Send, Trash2, CheckCircle2, AlertCircle, X } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatDateDMY, formatINR } from "@/lib/api";
import DateInput from "@/components/DateInput";
import SearchableInput from "@/components/SearchableInput";
import { useUiDialog } from "@/components/UiDialogProvider";
import { TableSkeleton } from "@/components/Skeleton";
import TallyDocumentModal from "@/components/TallyDocumentModal";
import { ExpandableSearch } from "@/components/MotionUI";

export default function PurchaseOrdersTab({ stockItems, prefillItem }) {
  const { showAlert, showConfirm } = useUiDialog();
  const [pos, setPos] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [tallyPos, setTallyPos] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [poVoucherTypes, setPoVoucherTypes] = useState(["Purchase Order (PART)", "Purchase Order (JOB WORK)"]);
  const [voucherType, setVoucherType] = useState("Purchase Order (PART)");
  const [companyStateCode, setCompanyStateCode] = useState("08");
  const [viewMode, setViewMode] = useState("local");
  const [loading, setLoading] = useState(false);
  const [tallyVisibleCount, setTallyVisibleCount] = useState(50);
  const [creating, setCreating] = useState(false);
  const [printPo, setPrintPo] = useState(null);

  const [poNumber, setPoNumber] = useState("");
  const [poDate, setPoDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [supplierName, setSupplierName] = useState("");
  const [supplierGst, setSupplierGst] = useState("");
  const [orderedFor, setOrderedFor] = useState("");
  const [gstPercent, setGstPercent] = useState(18);
  const [gstType, setGstType] = useState("CGST_SGST");
  const [freightCharges, setFreightCharges] = useState(0);
  const [packingCharges, setPackingCharges] = useState(0);
  const [otherCharges, setOtherCharges] = useState(0);
  const [otherChargesLabel, setOtherChargesLabel] = useState("");
  const [roundOff, setRoundOff] = useState(0);
  const [remarks, setRemarks] = useState("");
  const [pushToTally, setPushToTally] = useState(true);
  const [items, setItems] = useState([{ item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: 18 }]);

  async function loadData() {
    setLoading(true);
    try {
      const [poRes, nextRes, supRes, tallyPoRes, vtRes, cfgRes] = await Promise.all([
        apiFetch("/api/purchase-orders"),
        apiFetch("/api/purchase-orders/next-number"),
        apiFetch("/api/tally/suppliers").catch(() => ({ suppliers: [] })),
        apiFetch("/api/purchase-orders/tally").catch(() => ({ purchase_orders: [] })),
        apiFetch("/api/tally/po-voucher-types").catch(() => ({ voucher_types: [] })),
        apiFetch("/api/tally/settings").catch(() => ({ company_state_code: "08" })),
      ]);
      setPos(poRes.purchase_orders || []);
      setPoNumber(nextRes.po_number || "");
      setSuppliers(supRes.suppliers || []);
      setTallyPos(tallyPoRes.purchase_orders || []);
      if (vtRes.voucher_types?.length) {
        setPoVoucherTypes(vtRes.voucher_types);
        if (!vtRes.voucher_types.includes(voucherType)) setVoucherType(vtRes.voucher_types[0]);
      }
      if (cfgRes.company_state_code) setCompanyStateCode(cfgRes.company_state_code);
    } finally {
      setLoading(false);
    }
  }

  async function loadTallyPos() {
    setLoading(true);
    try {
      const res = await apiFetch("/api/purchase-orders/tally?refresh=true");
      setTallyPos(res.purchase_orders || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  useEffect(() => {
    if (!prefillItem?.name) return;
    const qty = Math.max(1, Number(prefillItem.min_stock_level || 0) - Number(prefillItem.stock_quantity || 0));
    setItems([
      {
        item_name: prefillItem.name,
        quantity: qty,
        unit: prefillItem.unit || "pcs",
        rate: Number(prefillItem.valuation_rate || 0),
        gst_percent: Number(gstPercent || 18),
      },
    ]);
  }, [prefillItem]);

  function addItemRow() {
    setItems([...items, { item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
  }

  function updateItem(idx, field, val) {
    const next = [...items];
    next[idx] = { ...next[idx], [field]: val };
    if (field === "item_name") {
      const match = stockItems.find((s) => s.name.toLowerCase() === String(val).toLowerCase());
      if (match) {
        next[idx].unit = match.unit || "pcs";
        if (!next[idx].rate && match.valuation_rate) next[idx].rate = match.valuation_rate;
      }
    }
    setItems(next);
  }

  function handleSupplierPick(name) {
    setSupplierName(name);
    const match = suppliers.find((s) => s.name.toLowerCase() === name.toLowerCase());
    if (match?.gst) {
      setSupplierGst(match.gst);
      if (match.gst.length >= 2 && companyStateCode) {
        setGstType(match.gst.slice(0, 2) === companyStateCode ? "CGST_SGST" : "IGST");
      }
    }
  }

  const subtotal = items.reduce((acc, it) => acc + Number(it.quantity || 0) * Number(it.rate || 0), 0);
  const extraCharges = Number(freightCharges || 0) + Number(packingCharges || 0) + Number(otherCharges || 0);
  const itemsGstAmount =
    gstType === "NONE"
      ? 0
      : items.reduce((acc, it) => {
          const amt = Number(it.quantity || 0) * Number(it.rate || 0);
          const ratePct = Number(it.gst_percent ?? gstPercent ?? 0);
          return acc + (amt * ratePct) / 100;
        }, 0);
  const extraGstAmount = gstType === "NONE" ? 0 : (extraCharges * Number(gstPercent || 0)) / 100;
  const gstAmount = itemsGstAmount + extraGstAmount;
  const cgstAmount = gstType === "CGST_SGST" ? gstAmount / 2 : 0;
  const sgstAmount = gstType === "CGST_SGST" ? gstAmount / 2 : 0;
  const igstAmount = gstType === "IGST" ? gstAmount : 0;
  const grandTotal = subtotal + extraCharges + gstAmount + Number(roundOff || 0);

  async function handleCreatePO(e) {
    e.preventDefault();
    const validItems = items.filter((i) => i.item_name.trim());
    if (!validItems.length) return showAlert("Add at least one item.", "Missing Items");
    setCreating(true);
    try {
      await apiFetch("/api/purchase-orders", {
        method: "POST",
        body: JSON.stringify({
          po_number: poNumber,
          po_date: poDate,
          supplier_name: supplierName,
          supplier_gst: supplierGst,
          ordered_for: orderedFor,
          gst_percent: Number(gstPercent || 0),
          gst_type: gstType,
          freight_charges: Number(freightCharges || 0),
          packing_charges: Number(packingCharges || 0),
          other_charges: Number(otherCharges || 0),
          other_charges_label: otherChargesLabel,
          round_off: Number(roundOff || 0),
          voucher_type: voucherType,
          remarks,
          push_to_tally: pushToTally,
          items: validItems.map((i) => ({
            item_name: i.item_name,
            quantity: Number(i.quantity),
            unit: i.unit,
            rate: Number(i.rate),
            gst_percent: gstType === "NONE" ? 0 : Number(i.gst_percent ?? gstPercent ?? 0),
          })),
        }),
      });
      setSupplierName("");
      setSupplierGst("");
      setOrderedFor("");
      setFreightCharges(0);
      setPackingCharges(0);
      setOtherCharges(0);
      setOtherChargesLabel("");
      setRoundOff(0);
      setRemarks("");
      setItems([{ item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
      await loadData();
    } catch (err) {
      await showAlert(err.message, "Error");
    } finally {
      setCreating(false);
    }
  }

  async function handlePushToTally(poId) {
    try {
      const res = await apiFetch(`/api/purchase-orders/${poId}/push-to-tally`, { method: "POST" });
      await showAlert(res.message, "Tally Prime");
      loadData();
    } catch (err) {
      await showAlert(err.message, "Tally Error");
    }
  }

  async function handleDelete(poId) {
    if (!(await showConfirm("Delete this Purchase Order?", "Delete Purchase Order"))) return;
    await apiFetch(`/api/purchase-orders/${poId}`, { method: "DELETE" });
    loadData();
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="border-b border-border pb-3">
          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Procurement</span>
          <h3 className="text-base font-semibold tracking-tight text-foreground">Create Purchase Order (PO)</h3>
        </div>

        <form onSubmit={handleCreatePO} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">PO Number</label>
              <input value={poNumber} onChange={(e) => setPoNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">PO Date</label>
              <DateInput value={poDate} onChange={(e) => setPoDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Supplier (Tally Ledger)</label>
              <SearchableInput
                value={supplierName}
                onChange={handleSupplierPick}
                options={suppliers.map((s) => ({ value: s.name, label: s.name, meta: s.gst || "" }))}
                required
                placeholder="Search or enter supplier..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Supplier GSTIN</label>
              <input value={supplierGst} onChange={(e) => setSupplierGst(e.target.value)} placeholder="Optional" className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="overflow-x-auto border border-border">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Item (Stock / Tally)</th>
                  <th className="px-3 py-2 w-24">Qty</th>
                  <th className="px-3 py-2 w-24">Unit</th>
                  <th className="px-3 py-2 w-32">Rate (₹)</th>
                  <th className="px-3 py-2 w-24">GST %</th>
                  <th className="px-3 py-2 w-32 text-right">Amount</th>
                  <th className="px-3 py-2 w-10"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((it, idx) => (
                  <tr key={idx}>
                    <td className="p-2">
                      <SearchableInput
                        value={it.item_name}
                        onChange={(val) => updateItem(idx, "item_name", val)}
                        options={stockItems.map((s) => ({
                          value: s.name,
                          label: s.name,
                          meta: `${s.stock_quantity} ${s.unit || "pcs"}`,
                        }))}
                        placeholder="Select or type item..."
                        className="w-full border border-border bg-background px-2.5 py-1.5 text-sm focus:border-foreground focus:outline-none"
                      />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={it.quantity} onChange={(e) => updateItem(idx, "quantity", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
                    </td>
                    <td className="p-2">
                      <input value={it.unit} onChange={(e) => updateItem(idx, "unit", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={it.rate} onChange={(e) => updateItem(idx, "rate", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
                    </td>
                    <td className="p-2">
                      <input
                        type="number"
                        step="any"
                        disabled={gstType === "NONE"}
                        value={gstType === "NONE" ? 0 : it.gst_percent ?? gstPercent}
                        onChange={(e) => updateItem(idx, "gst_percent", e.target.value)}
                        className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none disabled:opacity-50"
                      />
                    </td>
                    <td className="p-2 text-right font-mono text-xs font-semibold text-foreground">
                      {formatINR(Number(it.quantity || 0) * Number(it.rate || 0))}
                    </td>
                    <td className="p-2 text-center">
                      {items.length > 1 && (
                        <button type="button" onClick={() => setItems(items.filter((_, i) => i !== idx))} className="text-muted hover:text-accent">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <button
              type="button"
              onClick={addItemRow}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:border-foreground"
            >
              <Plus className="h-3.5 w-3.5" /> ADD ITEM
            </button>
          </div>

          {/* GST Type & Extra Charges */}
          <div className="grid grid-cols-1 gap-3 border border-border bg-background p-3 sm:grid-cols-6">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">GST Type</label>
              <select
                value={gstType}
                onChange={(e) => setGstType(e.target.value)}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none"
              >
                <option value="CGST_SGST">CGST + SGST (Intra-State)</option>
                <option value="IGST">IGST (Inter-State)</option>
                <option value="NONE">No GST (Exempt / 0%)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Default GST %</label>
              <input
                type="number"
                step="any"
                disabled={gstType === "NONE"}
                value={gstType === "NONE" ? 0 : gstPercent}
                onChange={(e) => {
                  const v = e.target.value;
                  setGstPercent(v);
                  setItems(items.map((it) => ({ ...it, gst_percent: Number(v || 0) })));
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none disabled:opacity-50"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Freight (₹)</label>
              <input type="number" step="any" value={freightCharges} onChange={(e) => setFreightCharges(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Packing (₹)</label>
              <input type="number" step="any" value={packingCharges} onChange={(e) => setPackingCharges(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Other Charges (₹)</label>
              <div className="mt-1 flex gap-1">
                <input type="text" placeholder="Label" value={otherChargesLabel} onChange={(e) => setOtherChargesLabel(e.target.value)} className="w-1/2 border border-border bg-surface px-2 py-1.5 text-xs focus:border-foreground focus:outline-none" />
                <input type="number" step="any" value={otherCharges} onChange={(e) => setOtherCharges(e.target.value)} className="w-1/2 border border-border bg-surface px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
              </div>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Round Off (₹)</label>
              <input type="number" step="any" value={roundOff} onChange={(e) => setRoundOff(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-5 font-mono text-xs">
            <div className="text-muted">ITEMS: <span className="font-semibold text-foreground">{formatINR(subtotal)}</span></div>
            {extraCharges > 0 && (
              <div className="text-muted">EXTRA CHARGES: <span className="font-semibold text-foreground">{formatINR(extraCharges)}</span></div>
            )}
            {gstType === "CGST_SGST" && (
              <>
                <div className="text-muted">CGST: <span className="font-semibold text-foreground">{formatINR(cgstAmount)}</span></div>
                <div className="text-muted">SGST: <span className="font-semibold text-foreground">{formatINR(sgstAmount)}</span></div>
              </>
            )}
            {gstType === "IGST" && (
              <div className="text-muted">IGST: <span className="font-semibold text-foreground">{formatINR(igstAmount)}</span></div>
            )}
            {Number(roundOff || 0) !== 0 && (
              <div className="text-muted">ROUND OFF: <span className="font-semibold text-foreground">{formatINR(Number(roundOff))}</span></div>
            )}
            <div className="text-muted">GRAND TOTAL: <span className="text-sm font-semibold text-accent">{formatINR(grandTotal)}</span></div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-2 font-mono text-xs text-foreground">
                <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
                Push Purchase Order directly to Tally Prime
              </label>
              <div className="flex items-center gap-2 font-mono text-xs">
                <span className="text-muted">VOUCHER TYPE:</span>
                <select value={voucherType} onChange={(e) => setVoucherType(e.target.value)} className="border border-border bg-background px-2 py-1 text-xs">
                  {poVoucherTypes.map((vt) => (
                    <option key={vt} value={vt}>{vt}</option>
                  ))}
                </select>
              </div>
            </div>
            <button
              type="submit"
              disabled={creating}
              className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              {creating ? "CREATING PO..." : "SAVE PURCHASE ORDER"}
            </button>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5 no-print">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <ExpandableSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search PO #, supplier..." />
            <button
              onClick={() => setViewMode("local")}
              className={`px-3 py-1.5 font-mono text-xs uppercase ${viewMode === "local" ? "bg-foreground text-surface" : "border border-border bg-background text-muted hover:text-foreground"}`}
            >
              App POs ({pos.length})
            </button>
            <button
              onClick={() => {
                setViewMode("tally");
                loadTallyPos();
              }}
              className={`px-3 py-1.5 font-mono text-xs uppercase ${viewMode === "tally" ? "bg-foreground text-surface" : "border border-border bg-background text-muted hover:text-foreground"}`}
            >
              Live Tally POs
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <ExpandableSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search PO #, supplier..." />
            {viewMode === "local" && pos.some((p) => !p.tally_synced) && (
              <button
                type="button"
                onClick={async () => {
                  const res = await apiFetch("/api/purchase-orders/retry-pending", { method: "POST" });
                  await showAlert(res.message, "Retry Tally Sync");
                  loadData();
                }}
                className="inline-flex items-center gap-1.5 border border-accent/40 bg-accent/10 px-3 py-1.5 font-mono text-[11px] text-accent hover:bg-accent hover:text-surface"
              >
                <Send className="h-3 w-3" /> RETRY PENDING
              </button>
            )}
            <button
              type="button"
              onClick={async () => {
                setLoading(true);
                try {
                  const res = await apiFetch("/api/purchase-orders/sync-from-tally", { method: "POST" });
                  await showAlert(res.message, "Tally Sync");
                  await loadData();
                } catch (err) {
                  await showAlert(err.message, "Sync Error");
                } finally {
                  setLoading(false);
                }
              }}
              disabled={loading}
              className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-[11px] font-medium text-surface hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> {loading ? "SYNCING..." : "SYNC POS FROM TALLY"}
            </button>
            <button
              type="button"
              onClick={() => downloadModuleExcel("purchase_orders")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button
              onClick={viewMode === "local" ? loadData : loadTallyPos}
              disabled={loading}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin text-accent" : ""}`} /> {loading ? "REFRESHING..." : "REFRESH"}
            </button>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          {viewMode === "local" ? (
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">PO #</th>
                  <th className="px-3 py-2">Date</th>
                  <th className="px-3 py-2">Supplier</th>
                  <th className="px-3 py-2">Items / Received</th>
                  <th className="px-3 py-2 text-right">Total</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Tally</th>
                  <th className="px-3 py-2"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {loading && !pos.length ? (
                  <tr><td colSpan={8}><TableSkeleton rows={5} cols={8} /></td></tr>
                ) : null}
                {pos
                  .filter((po) => {
                    const q = searchQuery.trim().toLowerCase();
                    if (!q) return true;
                    return (
                      (po.po_number || "").toLowerCase().includes(q) ||
                      (po.supplier_name || "").toLowerCase().includes(q) ||
                      (po.items || []).some((i) => (i.product_name || "").toLowerCase().includes(q))
                    );
                  })
                  .map((po) => (
                  <tr key={po.id} className="hover:bg-background">
                    <td className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground">{po.po_number}</td>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted">{formatDateDMY(po.po_date)}</td>
                    <td className="px-3 py-2.5 font-medium text-foreground">{po.supplier_name}</td>
                    <td className="px-3 py-2.5 text-xs text-muted">
                      {po.items.map((i) => `${i.item_name} (${i.received_quantity}/${i.quantity} ${i.unit})`).join(", ")}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold">{formatINR(po.grand_total)}</td>
                    <td className="px-3 py-2.5">
                      <span className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase text-muted">
                        {po.status}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      {po.tally_synced ? (
                        <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                        </span>
                      ) : (
                        <button
                          onClick={() => handlePushToTally(po.id)}
                          title={po.tally_error || "Push to Tally"}
                          className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface"
                        >
                          <Send className="h-3 w-3" /> PUSH
                        </button>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button type="button" onClick={() => setPrintPo(po)} title="Print / PDF PO" className="text-muted hover:text-foreground">
                          <Printer className="h-4 w-4" />
                        </button>
                        <button onClick={() => handleDelete(po.id)} className="text-muted hover:text-accent">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!pos.length && (
                  <tr>
                    <td colSpan={8} className="py-8 text-center font-mono text-xs text-muted">
                      No Purchase Orders yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">PO #</th>
                  <th className="px-3 py-2">Date</th>
                  <th className="px-3 py-2">Supplier</th>
                  <th className="px-3 py-2">Items / Received</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2 text-right">Total</th>
                  <th className="px-3 py-2 w-10"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {tallyPos.slice(0, tallyVisibleCount).map((po, i) => (
                  <tr key={i} className="hover:bg-background">
                    <td className="px-3 py-2 font-mono text-xs font-semibold">{po.po_number}</td>
                    <td className="px-3 py-2 font-mono text-xs text-muted">{formatDateDMY(po.po_date)}</td>
                    <td className="px-3 py-2">{po.supplier_name}</td>
                    <td className="px-3 py-2 text-xs text-muted">
                      {po.items?.map((it) => `${it.item_name} (${it.received_quantity || 0}/${it.quantity} ${it.unit})`).join(", ")}
                    </td>
                    <td className="px-3 py-2">
                      <span className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase text-foreground">
                        {po.status || "OPEN"}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-xs font-semibold">{formatINR(po.total_amount)}</td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" onClick={() => setPrintPo({ ...po, grand_total: po.total_amount })} title="Print / PDF PO" className="text-muted hover:text-foreground">
                        <Printer className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
                {!tallyPos.length && (
                  <tr>
                    <td colSpan={7} className="py-8 text-center font-mono text-xs text-muted">
                      <AlertCircle className="mx-auto mb-1.5 h-4 w-4" />
                      {loading ? "Loading Tally Purchase Orders..." : "No Purchase Orders fetched from Tally."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
          {viewMode === "tally" && tallyPos.length > tallyVisibleCount && (
            <div className="mt-3 flex items-center justify-between border-t border-border pt-3 font-mono text-xs text-muted">
              <span>Showing {tallyVisibleCount} of {tallyPos.length} Tally POs</span>
              <button
                type="button"
                onClick={() => setTallyVisibleCount((c) => c + 50)}
                className="border border-border bg-background px-3 py-1.5 text-[11px] font-medium text-foreground hover:border-foreground"
              >
                LOAD 50 MORE
              </button>
            </div>
          )}
        </div>
      </div>

      {printPo && (
        <TallyDocumentModal
          doc={{
            docTitle: "PURCHASE ORDER",
            voucher_type: printPo.voucher_type || "Purchase Order",
            numberLabel: "PO No.",
            number: printPo.po_number,
            date: printPo.po_date,
            reference: printPo.ordered_for || "",
            status: printPo.status,
            tally_synced: printPo.tally_synced,
            delivery_terms: printPo.delivery_terms,
            payment_terms: printPo.payment_terms,
            ordered_for: printPo.ordered_for,
            partyLabel: "Supplier (Vendor)",
            party_name: printPo.supplier_name,
            party_gst: printPo.supplier_gst,
            party_address: printPo.supplier_address,
            party_phone: printPo.supplier_phone,
            party_state: printPo.supplier_state,
            subtotal: printPo.subtotal,
            cgst_amount: printPo.cgst_amount,
            sgst_amount: printPo.sgst_amount,
            igst_amount: printPo.igst_amount,
            gst_amount: printPo.gst_amount,
            gst_percent: printPo.gst_percent,
            freight_charges: printPo.freight_charges,
            packing_charges: printPo.packing_charges,
            other_charges: printPo.other_charges,
            other_charges_label: printPo.other_charges_label,
            round_off: printPo.round_off,
            grand_total: printPo.grand_total,
            notes: printPo.remarks,
            items: printPo.items,
          }}
          onClose={() => setPrintPo(null)}
        />
      )}
    </div>
  );
}
