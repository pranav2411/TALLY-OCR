"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, FileSpreadsheet, Plus, Printer, RefreshCw, Send, Trash2, X } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatDateDMY, formatINR } from "@/lib/api";
import DateInput from "@/components/DateInput";
import SearchableInput from "@/components/SearchableInput";
import { useUiDialog } from "@/components/UiDialogProvider";
import { TableSkeleton } from "@/components/Skeleton";
import TallyDocumentModal from "@/components/TallyDocumentModal";
import { ExpandableSearch } from "@/components/MotionUI";

export default function SalesOrdersTab({ stockItems = [], boms = [], onChanged }) {
  const { showAlert, showConfirm } = useUiDialog();
  const [orders, setOrders] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [customers, setCustomers] = useState([]);
  const [companyStateCode, setCompanyStateCode] = useState("08");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [printSo, setPrintSo] = useState(null);

  const [soNumber, setSoNumber] = useState("");
  const [soDate, setSoDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [deliveryDate, setDeliveryDate] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [customerGst, setCustomerGst] = useState("");
  const [gstPercent, setGstPercent] = useState(18);
  const [gstType, setGstType] = useState("CGST_SGST");
  const [freightCharges, setFreightCharges] = useState(0);
  const [packingCharges, setPackingCharges] = useState(0);
  const [otherCharges, setOtherCharges] = useState(0);
  const [otherChargesLabel, setOtherChargesLabel] = useState("");
  const [roundOff, setRoundOff] = useState(0);
  const [remarks, setRemarks] = useState("");
  const [pushToTally, setPushToTally] = useState(true);
  const [items, setItems] = useState([{ item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: 18 }]);

  async function loadData() {
    setLoading(true);
    try {
      const [soRes, nextRes, custRes, cfgRes] = await Promise.all([
        apiFetch("/api/sales-orders"),
        apiFetch("/api/sales-orders/next-number"),
        apiFetch("/api/tally/customers").catch(() => ({ customers: [] })),
        apiFetch("/api/tally/settings").catch(() => ({ company_state_code: "08" })),
      ]);
      setOrders(soRes.sales_orders || []);
      setSoNumber(nextRes.so_number || "");
      setCustomers(custRes.customers || []);
      if (cfgRes.company_state_code) setCompanyStateCode(cfgRes.company_state_code);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  const itemOptions = [
    ...boms.map((b) => ({ value: b.product_name, label: b.product_name, meta: `BOM · ${b.base_unit || "pcs"}` })),
    ...stockItems.map((s) => ({ value: s.name, label: s.name, meta: `${s.stock_quantity} ${s.unit || "pcs"}` })),
  ];

  function handleCustomerPick(name) {
    setCustomerName(name);
    const match = customers.find((c) => c.name.toLowerCase() === String(name).trim().toLowerCase());
    if (match?.gst) {
      setCustomerGst(match.gst);
      if (match.gst.length >= 2 && companyStateCode) {
        setGstType(match.gst.slice(0, 2) === companyStateCode ? "CGST_SGST" : "IGST");
      }
    }
  }

  function updateItem(idx, field, val) {
    const next = [...items];
    next[idx] = { ...next[idx], [field]: val };
    if (field === "item_name") {
      const bom = boms.find((b) => b.product_name.toLowerCase() === String(val).trim().toLowerCase());
      if (bom) {
        next[idx].unit = bom.base_unit || "pcs";
        if (!Number(next[idx].rate) && bom.suggested_selling_price) next[idx].rate = bom.suggested_selling_price;
      } else {
        const st = stockItems.find((s) => s.name.toLowerCase() === String(val).trim().toLowerCase());
        if (st) {
          next[idx].unit = st.unit || "pcs";
          if (!Number(next[idx].rate) && st.valuation_rate) next[idx].rate = st.valuation_rate;
        }
      }
    }
    setItems(next);
  }

  const subtotal = items.reduce((acc, it) => acc + Number(it.quantity || 0) * Number(it.rate || 0), 0);
  const extraCharges = Number(freightCharges || 0) + Number(packingCharges || 0) + Number(otherCharges || 0);
  const itemsGst =
    gstType === "NONE"
      ? 0
      : items.reduce((acc, it) => acc + (Number(it.quantity || 0) * Number(it.rate || 0) * Number(it.gst_percent ?? gstPercent ?? 0)) / 100, 0);
  const extraGst = gstType === "NONE" ? 0 : (extraCharges * Number(gstPercent || 0)) / 100;
  const gstAmount = itemsGst + extraGst;
  const cgstAmount = gstType === "CGST_SGST" ? gstAmount / 2 : 0;
  const sgstAmount = gstType === "CGST_SGST" ? gstAmount / 2 : 0;
  const igstAmount = gstType === "IGST" ? gstAmount : 0;
  const grandTotal = subtotal + extraCharges + gstAmount + Number(roundOff || 0);

  async function handleCreate(e) {
    e.preventDefault();
    const valid = items.filter((i) => i.item_name.trim());
    if (!valid.length) return showAlert("Add at least one item.", "Missing Items");
    setSaving(true);
    try {
      await apiFetch("/api/sales-orders", {
        method: "POST",
        body: JSON.stringify({
          so_number: soNumber,
          so_date: soDate,
          delivery_date: deliveryDate,
          customer_name: customerName,
          customer_gst: customerGst,
          gst_percent: Number(gstPercent || 0),
          gst_type: gstType,
          freight_charges: Number(freightCharges || 0),
          packing_charges: Number(packingCharges || 0),
          other_charges: Number(otherCharges || 0),
          other_charges_label: otherChargesLabel,
          round_off: Number(roundOff || 0),
          remarks,
          voucher_type: "Sales Order",
          push_to_tally: pushToTally,
          items: valid.map((i) => ({
            item_name: i.item_name,
            hsn_code: i.hsn_code || "",
            quantity: Number(i.quantity || 0),
            unit: i.unit || "pcs",
            rate: Number(i.rate || 0),
            gst_percent: gstType === "NONE" ? 0 : Number(i.gst_percent ?? gstPercent ?? 0),
          })),
        }),
      });
      setCustomerName("");
      setCustomerGst("");
      setDeliveryDate("");
      setFreightCharges(0);
      setPackingCharges(0);
      setOtherCharges(0);
      setOtherChargesLabel("");
      setRoundOff(0);
      setRemarks("");
      setItems([{ item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
      await loadData();
      onChanged?.();
    } catch (err) {
      await showAlert(err.message, "Error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePush(id) {
    try {
      const res = await apiFetch(`/api/sales-orders/${id}/push-to-tally`, { method: "POST" });
      await showAlert(res.message, "Tally Prime");
      loadData();
    } catch (err) {
      await showAlert(err.message, "Tally Error");
    }
  }

  async function handleDelete(id) {
    if (!(await showConfirm("Delete this Sales Order?", "Delete Sales Order"))) return;
    await apiFetch(`/api/sales-orders/${id}`, { method: "DELETE" });
    loadData();
    onChanged?.();
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="border-b border-border pb-3">
          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Sales Pipeline</span>
          <h3 className="text-base font-semibold tracking-tight text-foreground">Create Sales Order (SO)</h3>
        </div>

        <form onSubmit={handleCreate} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-5">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">SO Number</label>
              <input value={soNumber} onChange={(e) => setSoNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">SO Date</label>
              <DateInput value={soDate} onChange={(e) => setSoDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Delivery Date</label>
              <DateInput value={deliveryDate} onChange={(e) => setDeliveryDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Customer (Tally Ledger)</label>
              <SearchableInput
                value={customerName}
                onChange={handleCustomerPick}
                options={customers.map((c) => ({ value: c.name, label: c.name, meta: c.gst || "" }))}
                required
                placeholder="Search or enter customer..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Customer GSTIN</label>
              <input value={customerGst} onChange={(e) => setCustomerGst(e.target.value.toUpperCase())} placeholder="Optional" className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="overflow-x-auto border border-border">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Product / Item</th>
                  <th className="px-3 py-2 w-24">HSN</th>
                  <th className="px-3 py-2 w-20">Qty</th>
                  <th className="px-3 py-2 w-20">Unit</th>
                  <th className="px-3 py-2 w-28">Rate (₹)</th>
                  <th className="px-3 py-2 w-20">GST %</th>
                  <th className="px-3 py-2 w-28 text-right">Amount</th>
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
                        options={itemOptions}
                        placeholder="Select product or item..."
                        className="w-full border border-border bg-background px-2.5 py-1.5 text-sm focus:border-foreground focus:outline-none"
                      />
                    </td>
                    <td className="p-2">
                      <input value={it.hsn_code} onChange={(e) => updateItem(idx, "hsn_code", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={it.quantity} onChange={(e) => updateItem(idx, "quantity", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input value={it.unit} onChange={(e) => updateItem(idx, "unit", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input type="number" step="any" value={it.rate} onChange={(e) => updateItem(idx, "rate", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs" />
                    </td>
                    <td className="p-2">
                      <input
                        type="number"
                        step="any"
                        disabled={gstType === "NONE"}
                        value={gstType === "NONE" ? 0 : it.gst_percent ?? gstPercent}
                        onChange={(e) => updateItem(idx, "gst_percent", e.target.value)}
                        className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs disabled:opacity-50"
                      />
                    </td>
                    <td className="p-2 text-right font-mono text-xs font-semibold">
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
              onClick={() => setItems([...items, { item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }])}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:border-foreground"
            >
              <Plus className="h-3.5 w-3.5" /> ADD ITEM
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 border border-border bg-background p-3 sm:grid-cols-6">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">GST Type</label>
              <select value={gstType} onChange={(e) => setGstType(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs">
                <option value="CGST_SGST">CGST + SGST (Intra-State)</option>
                <option value="IGST">IGST (Inter-State)</option>
                <option value="NONE">No GST (0%)</option>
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
                  setGstPercent(e.target.value);
                  setItems(items.map((it) => ({ ...it, gst_percent: Number(e.target.value || 0) })));
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs disabled:opacity-50"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Freight (₹)</label>
              <input type="number" step="any" value={freightCharges} onChange={(e) => setFreightCharges(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Packing (₹)</label>
              <input type="number" step="any" value={packingCharges} onChange={(e) => setPackingCharges(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Other Charges (₹)</label>
              <div className="mt-1 flex gap-1">
                <input type="text" placeholder="Label" value={otherChargesLabel} onChange={(e) => setOtherChargesLabel(e.target.value)} className="w-1/2 border border-border bg-surface px-2 py-1.5 text-xs" />
                <input type="number" step="any" value={otherCharges} onChange={(e) => setOtherCharges(e.target.value)} className="w-1/2 border border-border bg-surface px-2 py-1.5 font-mono text-xs" />
              </div>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Round Off (₹)</label>
              <input type="number" step="any" value={roundOff} onChange={(e) => setRoundOff(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-5 font-mono text-xs">
            <div className="text-muted">ITEMS: <span className="font-semibold text-foreground">{formatINR(subtotal)}</span></div>
            {extraCharges > 0 && <div className="text-muted">EXTRA: <span className="font-semibold text-foreground">{formatINR(extraCharges)}</span></div>}
            {gstType === "CGST_SGST" && (
              <>
                <div className="text-muted">CGST: <span className="font-semibold text-foreground">{formatINR(cgstAmount)}</span></div>
                <div className="text-muted">SGST: <span className="font-semibold text-foreground">{formatINR(sgstAmount)}</span></div>
              </>
            )}
            {gstType === "IGST" && <div className="text-muted">IGST: <span className="font-semibold text-foreground">{formatINR(igstAmount)}</span></div>}
            <div className="text-muted">GRAND TOTAL: <span className="text-sm font-semibold text-accent">{formatINR(grandTotal)}</span></div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
            <label className="inline-flex items-center gap-2 font-mono text-xs text-foreground">
              <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
              Push Sales Order directly to Tally Prime
            </label>
            <button type="submit" disabled={saving} className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50">
              {saving ? "SAVING SO..." : "SAVE SALES ORDER"}
            </button>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5 no-print">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <h3 className="text-base font-semibold text-foreground">Sales Orders ({orders.length})</h3>
          <div className="flex flex-wrap items-center gap-2">
            <ExpandableSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search SO #, customer, item..." />
            {orders.some((o) => !o.tally_synced) && (
              <button
                type="button"
                onClick={async () => {
                  const res = await apiFetch("/api/sales-orders/retry-pending", { method: "POST" });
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
                  const res = await apiFetch("/api/sales-orders/sync-from-tally", { method: "POST" });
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
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> {loading ? "SYNCING..." : "SYNC SALES ORDERS FROM TALLY"}
            </button>
            <button
              type="button"
              onClick={() => downloadModuleExcel("sales_orders")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button onClick={loadData} disabled={loading} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground disabled:opacity-50">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin text-accent" : ""}`} /> {loading ? "REFRESHING..." : "REFRESH"}
            </button>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">SO #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Customer</th>
                <th className="px-3 py-2">Items</th>
                <th className="px-3 py-2 text-right">Total</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Tally</th>
                <th className="px-3 py-2"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading && !orders.length ? (
                <tr><td colSpan={8}><TableSkeleton rows={5} cols={8} /></td></tr>
              ) : null}
              {orders
                .filter((so) => {
                  const q = searchQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    (so.so_number || "").toLowerCase().includes(q) ||
                    (so.customer_name || "").toLowerCase().includes(q) ||
                    (so.items || []).some((i) => (i.product_name || "").toLowerCase().includes(q))
                  );
                })
                .map((so) => (
                <tr key={so.id} className="hover:bg-background">
                  <td className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground">{so.so_number}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-muted">{formatDateDMY(so.so_date)}</td>
                  <td className="px-3 py-2.5 font-medium">{so.customer_name}</td>
                  <td className="px-3 py-2.5 text-xs text-muted">{so.items.map((i) => `${i.item_name} (${i.quantity} ${i.unit})`).join(", ")}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold">{formatINR(so.grand_total)}</td>
                  <td className="px-3 py-2.5">
                    <span className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase text-muted">{so.status}</span>
                  </td>
                  <td className="px-3 py-2.5">
                    {so.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                      </span>
                    ) : (
                      <button type="button" onClick={() => handlePush(so.id)} title={so.tally_error || "Push to Tally"} className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface">
                        <Send className="h-3 w-3" /> PUSH
                      </button>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button type="button" onClick={() => setPrintSo(so)} title="Print / PDF SO" className="text-muted hover:text-foreground">
                        <Printer className="h-4 w-4" />
                      </button>
                      <button type="button" onClick={() => handleDelete(so.id)} className="text-muted hover:text-accent">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {!orders.length && (
                <tr>
                  <td colSpan={8} className="py-8 text-center font-mono text-xs text-muted">No Sales Orders yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {printSo && (
        <TallyDocumentModal
          doc={{
            docTitle: "SALES ORDER",
            voucher_type: printSo.voucher_type || "Sales Order",
            numberLabel: "SO No.",
            number: printSo.so_number,
            date: printSo.so_date,
            status: printSo.status,
            tally_synced: printSo.tally_synced,
            delivery_terms: printSo.delivery_terms,
            payment_terms: printSo.payment_terms,
            partyLabel: "Buyer (Customer)",
            party_name: printSo.customer_name,
            party_gst: printSo.customer_gst,
            party_address: printSo.customer_address,
            party_phone: printSo.customer_phone,
            party_state: printSo.customer_state,
            subtotal: printSo.subtotal,
            cgst_amount: printSo.cgst_amount,
            sgst_amount: printSo.sgst_amount,
            igst_amount: printSo.igst_amount,
            gst_amount: printSo.gst_amount,
            gst_percent: printSo.gst_percent,
            freight_charges: printSo.freight_charges,
            packing_charges: printSo.packing_charges,
            other_charges: printSo.other_charges,
            other_charges_label: printSo.other_charges_label,
            round_off: printSo.round_off,
            grand_total: printSo.grand_total,
            notes: printSo.remarks,
            items: printSo.items,
          }}
          onClose={() => setPrintSo(null)}
        />
      )}
    </div>
  );
}
