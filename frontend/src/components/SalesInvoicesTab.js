"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileSpreadsheet, Mail, MessageCircle, Pencil, Plus, Printer, RefreshCw, Search, Send, Trash2, X } from "lucide-react";
import { apiFetch, API_BASE, downloadModuleExcel, formatDateDMY, formatINR } from "@/lib/api";
import DateInput from "@/components/DateInput";
import SearchableInput from "@/components/SearchableInput";
import { useUiDialog } from "@/components/UiDialogProvider";
import { TableSkeleton } from "@/components/Skeleton";
import TallyDocumentModal from "@/components/TallyDocumentModal";

export default function SalesInvoicesTab({ stockItems = [], boms = [], onChanged }) {
  const { showAlert, showConfirm, showToast } = useUiDialog();
  const [invoices, setInvoices] = useState([]);
  const [salesOrders, setSalesOrders] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [salesVoucherTypes, setSalesVoucherTypes] = useState(["Sales", "Retail", "Wholesale", "Project"]);
  const [voucherType, setVoucherType] = useState("Sales");
  const [companyStateCode, setCompanyStateCode] = useState("08");
  const [companyName, setCompanyName] = useState("Our Company");
  const [billSearch, setBillSearch] = useState("");
  const [pendingOnly, setPendingOnly] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [printInv, setPrintInv] = useState(null);
  const [commStatus, setCommStatus] = useState(null);
  const [editingId, setEditingId] = useState(null);

  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [customerName, setCustomerName] = useState("");
  const [customerGst, setCustomerGst] = useState("");
  const [soId, setSoId] = useState("");
  const [soSearch, setSoSearch] = useState("");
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
      const [siRes, nextRes, soRes, custRes, vtRes, cfgRes] = await Promise.all([
        apiFetch("/api/sales-invoices"),
        apiFetch("/api/sales-invoices/next-number"),
        apiFetch("/api/sales-orders").catch(() => ({ sales_orders: [] })),
        apiFetch("/api/tally/customers").catch(() => ({ customers: [] })),
        apiFetch("/api/tally/sales-voucher-types").catch(() => ({ voucher_types: [] })),
        apiFetch("/api/tally/settings").catch(() => ({ company_state_code: "08" })),
      ]);
      setInvoices(siRes.sales_invoices || []);
      setInvoiceNumber(nextRes.invoice_number || "");
      setSalesOrders(soRes.sales_orders || []);
      setCustomers(custRes.customers || []);
      if (vtRes.voucher_types?.length) {
        setSalesVoucherTypes(vtRes.voucher_types);
        if (!vtRes.voucher_types.includes(voucherType)) setVoucherType(vtRes.voucher_types[0]);
      }
      if (cfgRes.company_state_code) setCompanyStateCode(cfgRes.company_state_code);
      if (cfgRes.tally_company) setCompanyName(cfgRes.tally_company);
      apiFetch("/api/tally/comm-status").then(setCommStatus).catch(() => {});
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

  function handleSoPick(val) {
    setSoSearch(val);
    const match = salesOrders.find((s) => s.so_number.toLowerCase() === String(val).trim().toLowerCase());
    if (!match) {
      setSoId("");
      return;
    }
    setSoId(match.id);
    setCustomerName(match.customer_name || "");
    setCustomerGst(match.customer_gst || "");
    setGstType(match.gst_type || "CGST_SGST");
    setGstPercent(match.gst_percent ?? 18);
    setFreightCharges(match.freight_charges || 0);
    setPackingCharges(match.packing_charges || 0);
    setOtherCharges(match.other_charges || 0);
    setOtherChargesLabel(match.other_charges_label || "");
    if (match.items?.length) {
      setItems(
        match.items.map((it) => ({
          item_name: it.item_name,
          hsn_code: it.hsn_code || "",
          quantity: it.quantity,
          unit: it.unit || "pcs",
          rate: it.rate,
          gst_percent: it.gst_percent ?? match.gst_percent ?? 18,
        }))
      );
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

  function startEdit(inv) {
    setEditingId(inv.id);
    setInvoiceNumber(inv.invoice_number || "");
    setInvoiceDate(inv.invoice_date || new Date().toISOString().slice(0, 10));
    setCustomerName(inv.customer_name || "");
    setCustomerGst(inv.customer_gst || "");
    setSoId(inv.so_id || "");
    setSoSearch(inv.so_number || "");
    setGstPercent(Number(inv.gst_percent ?? 18));
    setGstType(inv.gst_type || "CGST_SGST");
    setFreightCharges(Number(inv.freight_charges || 0));
    setPackingCharges(Number(inv.packing_charges || 0));
    setOtherCharges(Number(inv.other_charges || 0));
    setOtherChargesLabel(inv.other_charges_label || "");
    setRoundOff(Number(inv.round_off || 0));
    setRemarks(inv.remarks || "");
    setVoucherType(inv.voucher_type || "Sales");
    setPushToTally(false);
    setItems(
      (inv.items && inv.items.length
        ? inv.items
        : [{ item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: 18 }]
      ).map((i) => ({
        item_name: i.item_name || "",
        hsn_code: i.hsn_code || "",
        quantity: Number(i.quantity || 1),
        unit: i.unit || "pcs",
        rate: Number(i.rate || 0),
        gst_percent: Number(i.gst_percent ?? inv.gst_percent ?? 18),
      }))
    );
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function cancelEdit() {
    setEditingId(null);
    setCustomerName("");
    setCustomerGst("");
    setSoId("");
    setSoSearch("");
    setFreightCharges(0);
    setPackingCharges(0);
    setOtherCharges(0);
    setOtherChargesLabel("");
    setRoundOff(0);
    setRemarks("");
    setPushToTally(true);
    setItems([{ item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
    loadData();
  }

  async function handleCreate(e) {
    e.preventDefault();
    const valid = items.filter((i) => i.item_name.trim());
    if (!valid.length) return showAlert("Add at least one item.", "Missing Items");
    setSaving(true);
    try {
      const url = editingId ? `/api/sales-invoices/${editingId}` : "/api/sales-invoices";
      const method = editingId ? "PUT" : "POST";
      await apiFetch(url, {
        method,
        body: JSON.stringify({
          invoice_number: invoiceNumber,
          invoice_date: invoiceDate,
          customer_name: customerName,
          customer_gst: customerGst,
          so_id: soId || null,
          so_number: soSearch || "",
          gst_percent: Number(gstPercent || 0),
          gst_type: gstType,
          freight_charges: Number(freightCharges || 0),
          packing_charges: Number(packingCharges || 0),
          other_charges: Number(otherCharges || 0),
          other_charges_label: otherChargesLabel,
          round_off: Number(roundOff || 0),
          remarks,
          voucher_type: voucherType,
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
      setEditingId(null);
      setCustomerName("");
      setCustomerGst("");
      setSoId("");
      setSoSearch("");
      setFreightCharges(0);
      setPackingCharges(0);
      setOtherCharges(0);
      setOtherChargesLabel("");
      setRoundOff(0);
      setRemarks("");
      setPushToTally(true);
      setItems([{ item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
      await loadData();
      showToast(editingId ? `Updated ${invoiceNumber}` : `Saved ${invoiceNumber}`);
      onChanged?.();
    } catch (err) {
      await showAlert(err.message, "Error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePush(id) {
    try {
      const res = await apiFetch(`/api/sales-invoices/${id}/push-to-tally`, { method: "POST" });
      await showAlert(res.message, "Tally Prime");
      loadData();
    } catch (err) {
      await showAlert(err.message, "Tally Error");
    }
  }

  async function handleDelete(id) {
    if (!(await showConfirm("Delete this Sales Invoice?", "Delete Invoice"))) return;
    await apiFetch(`/api/sales-invoices/${id}`, { method: "DELETE" });
    loadData();
    onChanged?.();
  }

  function findCustomerContact(name) {
    const key = String(name || "").trim().toLowerCase();
    return customers.find((c) => (c.name || "").trim().toLowerCase() === key) || {};
  }

  function buildInvoiceShareText(inv) {
    const itemLines = (inv.items || [])
      .slice(0, 8)
      .map((i) => `- ${i.item_name}: ${i.quantity} ${i.unit} = ${formatINR(i.amount)}`)
      .join("\n");
    return (
      `Dear ${inv.customer_name},\n\n` +
      `Please find your Sales Invoice details from ${companyName}:\n` +
      `Invoice No.: ${inv.invoice_number}\n` +
      `Date: ${formatDateDMY(inv.invoice_date)}\n` +
      (itemLines ? `\nItems:\n${itemLines}\n` : "") +
      `\nTotal Amount: ${formatINR(inv.grand_total)}\n\n` +
      `Thank you for your business!\n${companyName}`
    );
  }

  function downloadInvoicePdf(inv) {
    const base = API_BASE || "";
    const url = `${base}/api/sales-invoices/${encodeURIComponent(inv.id)}/pdf`;
    const a = document.createElement("a");
    a.href = url;
    a.download = `Invoice_${inv.invoice_number || "bill"}.pdf`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  function handleSendWhatsApp(inv) {
    downloadInvoicePdf(inv);
    const c = findCustomerContact(inv.customer_name);
    const digits = String(c.phone || "").replace(/\D/g, "");
    const phoneParam = digits.length === 10 ? `91${digits}` : digits;
    const msg =
      buildInvoiceShareText(inv) +
      `\n\n(Tally Tax Invoice PDF "Invoice_${inv.invoice_number}.pdf" has been downloaded — please attach it here.)`;
    const url = phoneParam
      ? `https://wa.me/${phoneParam}?text=${encodeURIComponent(msg)}`
      : `https://wa.me/?text=${encodeURIComponent(msg)}`;
    window.open(url, "_blank");
  }

  function handleSendEmail(inv) {
    downloadInvoicePdf(inv);
    const c = findCustomerContact(inv.customer_name);
    const to = (c.email || "").trim();
    const subject = `Tax Invoice ${inv.invoice_number} (${formatDateDMY(inv.invoice_date)}) — ${formatINR(inv.grand_total)} | ${companyName}`;
    const body =
      buildInvoiceShareText(inv) +
      `\n\nNote: Tally Tax Invoice PDF (Invoice_${inv.invoice_number}.pdf) has been downloaded to your Downloads folder — please attach it before sending.`;
    window.open(`mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`, "_blank");
  }

  const filteredInvoices = invoices.filter((inv) => {
    if (pendingOnly && inv.tally_synced) return false;
    const q = billSearch.trim().toLowerCase();
    if (!q) return true;
    const itemStr = (inv.items || []).map((i) => i.item_name).join(" ").toLowerCase();
    return (
      (inv.invoice_number || "").toLowerCase().includes(q) ||
      (inv.customer_name || "").toLowerCase().includes(q) ||
      formatDateDMY(inv.invoice_date).toLowerCase().includes(q) ||
      itemStr.includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="border-b border-border pb-3">
          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Sales Billing</span>
          <h3 className="text-base font-semibold tracking-tight text-foreground">
            {editingId ? `Edit Sales Invoice (${invoiceNumber})` : "Create Sales Invoice"}
          </h3>
        </div>

        <form onSubmit={handleCreate} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-5">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Invoice Number</label>
              <input value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Invoice Date</label>
              <DateInput value={invoiceDate} onChange={(e) => setInvoiceDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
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
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Link Sales Order</label>
              <SearchableInput
                value={soSearch}
                onChange={handleSoPick}
                options={salesOrders.map((s) => ({ value: s.so_number, label: s.so_number, meta: `${s.customer_name} · ${formatINR(s.grand_total)}` }))}
                placeholder="Optional SO #..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none"
              />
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
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && idx === items.length - 1) {
                            e.preventDefault();
                            setItems([...items, { item_name: "", hsn_code: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0) }]);
                          }
                        }}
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
            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-2 font-mono text-xs text-foreground">
                <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
                Push Sales Invoice directly to Tally Prime
              </label>
              <div className="flex items-center gap-2 font-mono text-xs">
                <span className="text-muted">VOUCHER TYPE:</span>
                <select value={voucherType} onChange={(e) => setVoucherType(e.target.value)} className="border border-border bg-background px-2 py-1 text-xs">
                  {salesVoucherTypes.map((vt) => (
                    <option key={vt} value={vt}>{vt}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {editingId && (
                <button type="button" onClick={cancelEdit} className="border border-border bg-background px-4 py-2 font-mono text-xs text-foreground hover:border-foreground">
                  CANCEL EDIT
                </button>
              )}
              <button type="submit" disabled={saving} className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50">
                {saving ? "SAVING INVOICE..." : editingId ? "UPDATE SALES INVOICE" : "SAVE SALES INVOICE"}
              </button>
            </div>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5 no-print">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <h3 className="text-base font-semibold text-foreground">
            Sales Invoices ({filteredInvoices.length}{billSearch.trim() ? ` of ${invoices.length}` : ""})
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[220px]">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted" />
              <input
                type="text"
                value={billSearch}
                onChange={(e) => setBillSearch(e.target.value)}
                placeholder="Search bill #, customer, item..."
                className="w-full border border-border bg-background pl-8 pr-2.5 py-1.5 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
              />
            </div>
            <label className="inline-flex items-center gap-1.5 border border-border bg-background px-2.5 py-1.5 font-mono text-[11px] text-foreground cursor-pointer">
              <input type="checkbox" checked={pendingOnly} onChange={(e) => setPendingOnly(e.target.checked)} className="h-3 w-3 accent-foreground" />
              <span>Pending Only</span>
            </label>
            {invoices.some((i) => !i.tally_synced) && (
              <button
                type="button"
                onClick={async () => {
                  const res = await apiFetch("/api/sales-invoices/retry-pending", { method: "POST" });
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
                  const res = await apiFetch("/api/sales-invoices/sync-from-tally", { method: "POST" });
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
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> {loading ? "SYNCING..." : "SYNC SALES INVOICES FROM TALLY"}
            </button>
            <button
              type="button"
              onClick={() => downloadModuleExcel("sales_invoices")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
            <button onClick={loadData} disabled={loading} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground disabled:opacity-50">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin text-accent" : ""}`} /> {loading ? "REFRESHING..." : "REFRESH"}
            </button>
          </div>
        </div>

        {commStatus && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border border-border bg-background px-3 py-2 font-mono text-[11px]">
            <div className="flex flex-wrap items-center gap-4">
              <span>
                <span className="text-muted">DEFAULT MAIL:</span>{" "}
                <span className={commStatus.mail?.configured ? "font-semibold text-emerald-700" : "font-semibold text-accent"}>
                  {commStatus.mail?.app_name || "Unknown"}
                </span>
              </span>
              <span>
                <span className="text-muted">WHATSAPP:</span>{" "}
                <span className={commStatus.whatsapp?.desktop_running ? "font-semibold text-emerald-700" : "text-foreground"}>
                  {commStatus.whatsapp?.note || "WhatsApp Web"}
                </span>
              </span>
            </div>
            <button
              type="button"
              onClick={() => window.open("https://web.whatsapp.com", "_blank")}
              className="border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-[10px] text-emerald-800 hover:bg-emerald-700 hover:text-white"
            >
              CHECK / OPEN WHATSAPP WEB
            </button>
          </div>
        )}

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">Invoice #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Customer</th>
                <th className="px-3 py-2">SO Ref</th>
                <th className="px-3 py-2">Items</th>
                <th className="px-3 py-2 text-right">Total</th>
                <th className="px-3 py-2">Tally</th>
                <th className="px-3 py-2"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading && !invoices.length ? (
                <tr><td colSpan={8}><TableSkeleton rows={6} cols={8} /></td></tr>
              ) : null}
              {filteredInvoices.map((inv) => (
                <tr key={inv.id} className="hover:bg-background">
                  <td className="px-3 py-2.5 font-mono text-xs font-semibold text-foreground">{inv.invoice_number}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-muted">{formatDateDMY(inv.invoice_date)}</td>
                  <td className="px-3 py-2.5 font-medium">{inv.customer_name}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-accent">{inv.so_number || "-"}</td>
                  <td className="px-3 py-2.5 text-xs text-muted">{inv.items.map((i) => `${i.item_name} (${i.quantity} ${i.unit})`).join(", ")}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-xs font-semibold">{formatINR(inv.grand_total)}</td>
                  <td className="px-3 py-2.5">
                    {inv.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                      </span>
                    ) : (
                      <button type="button" onClick={() => handlePush(inv.id)} title={inv.tally_error || "Push to Tally"} className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface">
                        <Send className="h-3 w-3" /> PUSH
                      </button>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleSendWhatsApp(inv)}
                        title="Send Bill on WhatsApp"
                        className="inline-flex items-center gap-0.5 border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 font-mono text-[10px] text-emerald-800 hover:bg-emerald-700 hover:text-white"
                      >
                        <MessageCircle className="h-3 w-3" /> WA
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendEmail(inv)}
                        title="Send Bill via Email"
                        className="inline-flex items-center gap-0.5 border border-border bg-background px-1.5 py-0.5 font-mono text-[10px] text-foreground hover:border-foreground"
                      >
                        <Mail className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => startEdit(inv)}
                        title="Edit Sales Invoice"
                        className="text-muted hover:text-foreground"
                      >
                        <Pencil className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => downloadInvoicePdf(inv)}
                        title="Download Tally Tax Invoice PDF"
                        className="text-muted hover:text-foreground"
                      >
                        <Download className="h-4 w-4" />
                      </button>
                      <button type="button" onClick={() => setPrintInv(inv)} title="Print / View Tally Bill" className="text-muted hover:text-foreground">
                        <Printer className="h-4 w-4" />
                      </button>
                      <button type="button" onClick={() => handleDelete(inv.id)} className="text-muted hover:text-accent">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {!filteredInvoices.length && (
                <tr>
                  <td colSpan={8} className="py-8 text-center font-mono text-xs text-muted">No Sales Invoices yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {printInv && (
        <TallyDocumentModal
          doc={{
            docTitle: "TAX INVOICE",
            voucher_type: printInv.voucher_type || "Sales",
            numberLabel: "Invoice No.",
            number: printInv.invoice_number,
            date: printInv.invoice_date,
            reference: printInv.so_number || "",
            status: printInv.status,
            tally_synced: printInv.tally_synced,
            partyLabel: "Buyer (Bill To)",
            party_name: printInv.customer_name,
            party_gst: printInv.customer_gst,
            party_address: printInv.customer_address,
            party_phone: printInv.customer_phone,
            party_state: printInv.customer_state,
            subtotal: printInv.subtotal,
            cgst_amount: printInv.cgst_amount,
            sgst_amount: printInv.sgst_amount,
            igst_amount: printInv.igst_amount,
            gst_amount: printInv.gst_amount,
            gst_percent: printInv.gst_percent,
            freight_charges: printInv.freight_charges,
            packing_charges: printInv.packing_charges,
            other_charges: printInv.other_charges,
            other_charges_label: printInv.other_charges_label,
            round_off: printInv.round_off,
            grand_total: printInv.grand_total,
            notes: printInv.notes,
            items: printInv.items,
          }}
          onClose={() => setPrintInv(null)}
        />
      )}
    </div>
  );
}
