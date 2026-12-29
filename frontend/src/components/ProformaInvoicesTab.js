"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Eye, FileSpreadsheet, Plus, Printer, Send, Trash2 } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatDateDMY, formatINR } from "@/lib/api";
import DateInput from "@/components/DateInput";
import SearchableInput from "@/components/SearchableInput";
import { ExpandableSearch } from "@/components/MotionUI";
import { useUiDialog } from "@/components/UiDialogProvider";
import TallyDocumentModal from "@/components/TallyDocumentModal";

export default function ProformaInvoicesTab({ boms = [] }) {
  const { showAlert, showConfirm } = useUiDialog();
  const [pis, setPis] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [viewPi, setViewPi] = useState(null);
  const [customers, setCustomers] = useState([]);
  const [piNumber, setPiNumber] = useState("");
  const [piDate, setPiDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [customerName, setCustomerName] = useState("");
  const [customerGst, setCustomerGst] = useState("");
  const [packing, setPacking] = useState(0);
  const [freight, setFreight] = useState(0);
  const [installation, setInstallation] = useState(0);
  const [gstPercent, setGstPercent] = useState(18);
  const [advance, setAdvance] = useState(0);
  const [items, setItems] = useState([{ product_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0 }]);
  const [saving, setSaving] = useState(false);

  async function loadPIs() {
    const [listRes, nextRes, custRes] = await Promise.all([
      apiFetch("/api/proforma"),
      apiFetch("/api/proforma/next-number"),
      apiFetch("/api/tally/customers").catch(() => ({ customers: [] })),
    ]);
    setPis(listRes.proforma_invoices || []);
    setPiNumber(nextRes.pi_number || "");
    setCustomers(custRes.customers || []);
  }

  useEffect(() => {
    loadPIs();
  }, []);

  function updateItem(idx, field, val) {
    const next = [...items];
    next[idx] = { ...next[idx], [field]: val };
    if (field === "product_name") {
      const bom = boms.find((b) => b.product_name.toLowerCase() === String(val).toLowerCase());
      if (bom) {
        next[idx].unit = bom.base_unit || "pcs";
        if (!next[idx].rate && bom.suggested_selling_price) {
          next[idx].rate = bom.suggested_selling_price;
        }
      }
    }
    setItems(next);
  }

  const itemsTotal = items.reduce((s, i) => s + Number(i.quantity || 0) * Number(i.rate || 0), 0);
  const subtotal = itemsTotal + Number(packing || 0) + Number(freight || 0) + Number(installation || 0);
  const gstAmt = (subtotal * Number(gstPercent || 0)) / 100;
  const grandTotal = subtotal + gstAmt;
  const balanceDue = Math.max(0, grandTotal - Number(advance || 0));

  async function handleCreate(e) {
    e.preventDefault();
    const valid = items.filter((i) => i.product_name.trim());
    if (!valid.length) return showAlert("Add at least one product.", "Missing Products");
    setSaving(true);
    try {
      await apiFetch("/api/proforma", {
        method: "POST",
        body: JSON.stringify({
          pi_number: piNumber,
          pi_date: piDate,
          customer_name: customerName,
          customer_gst: customerGst,
          packing_charges: Number(packing || 0),
          freight_charges: Number(freight || 0),
          installation_charges: Number(installation || 0),
          gst_percent: Number(gstPercent || 0),
          advance_amount: Number(advance || 0),
          items: valid.map((i) => ({
            product_name: i.product_name,
            hsn_code: i.hsn_code,
            quantity: Number(i.quantity),
            unit: i.unit,
            rate: Number(i.rate),
          })),
        }),
      });
      setCustomerName("");
      setCustomerGst("");
      setPacking(0);
      setFreight(0);
      setInstallation(0);
      setAdvance(0);
      setItems([{ product_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0 }]);
      await loadPIs();
    } catch (err) {
      await showAlert(err.message, "Error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePushToTally(id) {
    try {
      const res = await apiFetch(`/api/proforma/${id}/push-to-tally`, { method: "POST" });
      await showAlert(res.message, "Tally Prime");
      loadPIs();
    } catch (err) {
      await showAlert(err.message, "Tally Error");
    }
  }

  async function handleDelete(id) {
    if (!(await showConfirm("Delete this Proforma Invoice?", "Delete Proforma Invoice"))) return;
    await apiFetch(`/api/proforma/${id}`, { method: "DELETE" });
    loadPIs();
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="border-b border-border pb-3">
          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Sales Quotation</span>
          <h3 className="text-base font-semibold tracking-tight text-foreground">Create Proforma Invoice (PI)</h3>
        </div>
        <form onSubmit={handleCreate} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">PI Number</label>
              <input value={piNumber} onChange={(e) => setPiNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">PI Date</label>
              <DateInput value={piDate} onChange={(e) => setPiDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Customer / Party</label>
              <SearchableInput
                value={customerName}
                onChange={(val) => {
                  setCustomerName(val);
                  const m = customers.find((c) => c.name.toLowerCase() === String(val).toLowerCase());
                  if (m?.gst) setCustomerGst(m.gst);
                }}
                options={customers.map((c) => ({ value: c.name, label: c.name, meta: c.gst || "" }))}
                required
                placeholder="Search or enter client..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Customer GSTIN</label>
              <input value={customerGst} onChange={(e) => setCustomerGst(e.target.value)} placeholder="Optional" className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="overflow-x-auto border border-border">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Product (Auto-fills from BOM Costing)</th>
                  <th className="px-3 py-2 w-24">HSN</th>
                  <th className="px-3 py-2 w-20">Qty</th>
                  <th className="px-3 py-2 w-20">Unit</th>
                  <th className="px-3 py-2 w-28">Rate (₹)</th>
                  <th className="px-3 py-2 w-28 text-right">Amount</th>
                  <th className="px-3 py-2 w-10"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((it, idx) => (
                  <tr key={idx}>
                    <td className="p-2">
                      <SearchableInput
                        value={it.product_name}
                        onChange={(val) => updateItem(idx, "product_name", val)}
                        options={boms.map((b) => ({
                          value: b.product_name,
                          label: b.product_name,
                          meta: b.base_unit || "pcs",
                        }))}
                        placeholder="Product name..."
                        className="w-full border border-border bg-background px-2.5 py-1.5 text-sm focus:border-foreground focus:outline-none"
                      />
                    </td>
                    <td className="p-2">
                      <input value={it.hsn_code} onChange={(e) => updateItem(idx, "hsn_code", e.target.value)} className="w-full border border-border bg-background px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none" />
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
                    <td className="p-2 text-right font-mono text-xs font-semibold">{formatINR(Number(it.quantity || 0) * Number(it.rate || 0))}</td>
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

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Packing (₹)</label>
              <input type="number" value={packing} onChange={(e) => setPacking(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Freight (₹)</label>
              <input type="number" value={freight} onChange={(e) => setFreight(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Installation (₹)</label>
              <input type="number" value={installation} onChange={(e) => setInstallation(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">GST %</label>
              <input type="number" value={gstPercent} onChange={(e) => setGstPercent(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Advance (₹)</label>
              <input type="number" value={advance} onChange={(e) => setAdvance(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
            <button
              type="button"
              onClick={() => setItems([...items, { product_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0 }])}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:border-foreground"
            >
              <Plus className="h-3.5 w-3.5" /> ADD PRODUCT
            </button>
            <div className="flex flex-wrap items-center gap-4 font-mono text-xs">
              <span>TOTAL: <strong className="text-foreground">{formatINR(grandTotal)}</strong></span>
              <span>DUE: <strong className="text-accent">{formatINR(balanceDue)}</strong></span>
              <button
                type="submit"
                disabled={saving}
                className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
              >
                {saving ? "SAVING..." : "SAVE PROFORMA INVOICE"}
              </button>
            </div>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
          <h3 className="text-base font-semibold text-foreground">Proforma Invoices ({pis.length})</h3>
          <div className="no-print flex flex-wrap items-center gap-2">
            <ExpandableSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search PI #, customer, item..." />
            <button type="button" onClick={() => downloadModuleExcel("proforma_invoices")} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-foreground hover:border-foreground">
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button onClick={() => window.print()} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground">
              <Printer className="h-3.5 w-3.5" /> PRINT
            </button>
          </div>
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">PI #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Customer</th>
                <th className="px-3 py-2">Products</th>
                <th className="px-3 py-2 text-right">Grand Total</th>
                <th className="px-3 py-2 text-right">Balance Due</th>
                <th className="px-3 py-2 no-print">Tally</th>
                <th className="px-3 py-2 no-print"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {pis
                .filter((pi) => {
                  const q = searchQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    (pi.pi_number || "").toLowerCase().includes(q) ||
                    (pi.customer_name || "").toLowerCase().includes(q) ||
                    (pi.items || []).some((i) => (i.product_name || "").toLowerCase().includes(q))
                  );
                })
                .map((pi) => (
                <tr key={pi.id} className="hover:bg-background">
                  <td className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground">{pi.pi_number}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-muted">{formatDateDMY(pi.pi_date)}</td>
                  <td className="px-3 py-2.5 font-medium">{pi.customer_name}</td>
                  <td className="px-3 py-2.5 text-xs text-muted">
                    {pi.items.map((i) => `${i.product_name} (${i.quantity} ${i.unit})`).join(", ")}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold">{formatINR(pi.grand_total)}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold text-accent">{formatINR(pi.balance_due)}</td>
                  <td className="px-3 py-2.5 no-print">
                    {pi.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handlePushToTally(pi.id)}
                        title={pi.tally_error || "Push Sales Voucher to Tally"}
                        className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface"
                      >
                        <Send className="h-3 w-3" /> PUSH
                      </button>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right no-print">
                    <div className="inline-flex items-center gap-2">
                      <button onClick={() => setViewPi(pi)} title="View Tally Format" className="text-muted hover:text-foreground">
                        <Eye className="h-4 w-4" />
                      </button>
                      <button onClick={() => handleDelete(pi.id)} className="text-muted hover:text-accent">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {!pis.length && (
                <tr>
                  <td colSpan={8} className="py-8 text-center font-mono text-xs text-muted">No Proforma Invoices yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {viewPi && (
        <TallyDocumentModal
          doc={{
            docTitle: "PROFORMA INVOICE",
            voucher_type: "Proforma Invoice",
            numberLabel: "PI No.",
            number: viewPi.pi_number,
            date: viewPi.pi_date,
            status: viewPi.status,
            tally_synced: viewPi.tally_synced,
            partyLabel: "Buyer (Customer)",
            party_name: viewPi.customer_name,
            party_gst: viewPi.customer_gst,
            party_address: viewPi.customer_address,
            party_phone: viewPi.customer_phone,
            subtotal: viewPi.subtotal,
            gst_amount: viewPi.gst_amount,
            gst_percent: viewPi.gst_percent,
            packing_charges: viewPi.packing_charges,
            freight_charges: viewPi.freight_charges,
            installation_charges: viewPi.installation_charges,
            round_off: viewPi.round_off,
            advance_amount: viewPi.advance_amount,
            balance_due: viewPi.balance_due,
            grand_total: viewPi.grand_total,
            notes: viewPi.notes,
            items: viewPi.items,
          }}
          onClose={() => setViewPi(null)}
        />
      )}
    </div>
  );
}
