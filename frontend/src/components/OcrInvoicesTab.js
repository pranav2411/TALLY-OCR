"use client";
import { useEffect, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, FileUp, Link2, Plus, Send, Trash2 } from "lucide-react";
import { apiFetch, formatDateDMY, formatINR } from "@/lib/api";
import DateInput from "@/components/DateInput";
import SearchableInput from "@/components/SearchableInput";
import DocumentCropperPreview from "@/components/DocumentCropperPreview";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function OcrInvoicesTab({ stockItems = [], onChanged }) {
  const { showAlert } = useUiDialog();
  const [invoices, setInvoices] = useState([]);
  const [pos, setPos] = useState([]);
  const [tallyPos, setTallyPos] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [companyStateCode, setCompanyStateCode] = useState("08");
  const [stockGroups, setStockGroups] = useState([]);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState(false);

  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [vendorName, setVendorName] = useState("");
  const [vendorGst, setVendorGst] = useState("");
  const [poId, setPoId] = useState("");
  const [poNumber, setPoNumber] = useState("");
  const [poSearch, setPoSearch] = useState("");
  const [stockGroup, setStockGroup] = useState("");
  const [gstType, setGstType] = useState("CGST_SGST");
  const [gstPercent, setGstPercent] = useState(18);
  const [freightCharges, setFreightCharges] = useState(0);
  const [packingCharges, setPackingCharges] = useState(0);
  const [otherCharges, setOtherCharges] = useState(0);
  const [otherChargesLabel, setOtherChargesLabel] = useState("");
  const [roundOff, setRoundOff] = useState(0);
  const [subtotal, setSubtotal] = useState(0);
  const [gstAmount, setGstAmount] = useState(0);
  const [totalAmount, setTotalAmount] = useState(0);
  const [filePath, setFilePath] = useState("");
  const [croppedFilePath, setCroppedFilePath] = useState("");
  const [autoCorners, setAutoCorners] = useState(null);
  const [ocrSource, setOcrSource] = useState("");
  const [updateStock, setUpdateStock] = useState(true);
  const [pushToTally, setPushToTally] = useState(true);
  const [items, setItems] = useState([{ item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: 18, total: 0 }]);

  async function loadData() {
    const [invRes, poRes, tallyPoRes, sgRes, supRes, vRes, cfgRes] = await Promise.all([
      apiFetch("/api/invoices"),
      apiFetch("/api/purchase-orders"),
      apiFetch("/api/purchase-orders/tally").catch(() => ({ purchase_orders: [] })),
      apiFetch("/api/tally/stock-groups").catch(() => ({ groups: [] })),
      apiFetch("/api/tally/suppliers").catch(() => ({ suppliers: [] })),
      apiFetch("/api/vendors").catch(() => ({ vendors: [] })),
      apiFetch("/api/tally/settings").catch(() => ({ company_state_code: "08" })),
    ]);
    setInvoices(invRes.invoices || []);
    setPos(poRes.purchase_orders || []);
    setTallyPos(tallyPoRes.purchase_orders || []);
    if (cfgRes.company_state_code) setCompanyStateCode(cfgRes.company_state_code);
    const mergedMap = new Map();
    for (const v of vRes.vendors || []) {
      mergedMap.set(v.name.toLowerCase(), { name: v.name, gst: v.gstin || "" });
    }
    for (const s of supRes.suppliers || []) {
      if (!mergedMap.has(s.name.toLowerCase())) {
        mergedMap.set(s.name.toLowerCase(), { name: s.name, gst: s.gst || "" });
      }
    }
    setVendors(Array.from(mergedMap.values()));
    const groups = sgRes.groups || [];
    setStockGroups(groups);
    if (groups.length && !stockGroup) {
      setStockGroup(groups.includes("STORE") ? "STORE" : groups[0]);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  function recomputeTotals(nextItems, nextGstType = gstType, nextGstPct = gstPercent, nextFreight = freightCharges, nextPacking = packingCharges, nextOther = otherCharges, nextRound = roundOff) {
    const sub = nextItems.reduce((s, i) => s + Number(i.total || 0), 0);
    const extra = Number(nextFreight || 0) + Number(nextPacking || 0) + Number(nextOther || 0);
    const itemGst =
      nextGstType === "NONE"
        ? 0
        : nextItems.reduce((s, i) => s + (Number(i.total || 0) * Number(i.gst_percent ?? nextGstPct ?? 0)) / 100, 0);
    const extraGst = nextGstType === "NONE" ? 0 : (extra * Number(nextGstPct || 0)) / 100;
    const gAmt = Number((itemGst + extraGst).toFixed(2));
    setSubtotal(Number(sub.toFixed(2)));
    setGstAmount(gAmt);
    setTotalAmount(Number((sub + extra + gAmt + Number(nextRound || 0)).toFixed(2)));
  }

  async function handleFileUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setScanning(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const data = await apiFetch("/api/invoices/scan", { method: "POST", body: fd });
      setVendorName(data.vendor_name || "");
      setVendorGst(data.vendor_gst || "");
      setInvoiceNumber(data.invoice_number || "");
      if (data.invoice_date) setInvoiceDate(data.invoice_date);
      const scannedGstType = data.gst_type || (Number(data.igst_amount || 0) > 0 ? "IGST" : "CGST_SGST");
      const scannedGstPct = data.gst_percent ?? 18;
      setGstType(scannedGstType);
      setGstPercent(scannedGstPct);
      setFreightCharges(data.freight_charges || 0);
      setPackingCharges(data.packing_charges || 0);
      setOtherCharges(data.other_charges || 0);
      setOtherChargesLabel(data.other_charges_label || "");
      setRoundOff(data.round_off || 0);
      setSubtotal(data.subtotal || 0);
      setGstAmount(data.gst_amount || 0);
      setTotalAmount(data.total_amount || 0);
      setFilePath(data.file_path || "");
      setCroppedFilePath(data.cropped_file_path || "");
      setAutoCorners(data.auto_corners || null);
      setOcrSource(data.ocr_source || "");
      if (data.suggested_po?.id) {
        setPoId(data.suggested_po.id);
        setPoNumber(data.suggested_po.po_number || "");
        setPoSearch(data.suggested_po.po_number || "");
      }
      if (data.items?.length) {
        setItems(data.items.map((it) => ({ ...it, gst_percent: it.gst_percent ?? scannedGstPct })));
      }
    } catch (err) {
      await showAlert(err.message, "Scan Error");
    } finally {
      setScanning(false);
    }
  }

  function updateItem(idx, field, val) {
    const next = [...items];
    next[idx] = { ...next[idx], [field]: val };
    if (field === "quantity" || field === "rate") {
      next[idx].total = Number(next[idx].quantity || 0) * Number(next[idx].rate || 0);
    }
    setItems(next);
    recomputeTotals(next);
  }

  const extraCharges = Number(freightCharges || 0) + Number(packingCharges || 0) + Number(otherCharges || 0);
  const cgstAmount = gstType === "CGST_SGST" ? Number((Number(gstAmount || 0) / 2).toFixed(2)) : 0;
  const sgstAmount = gstType === "CGST_SGST" ? Number((Number(gstAmount || 0) - cgstAmount).toFixed(2)) : 0;
  const igstAmount = gstType === "IGST" ? Number(gstAmount || 0) : 0;

  async function handleSave(e) {
    e.preventDefault();
    const valid = items.filter((i) => i.item_name.trim());
    if (!valid.length) return showAlert("Add at least one line item.", "Missing Items");
    setSaving(true);
    try {
      const selectedPo = pos.find((p) => p.id === poId);
      await apiFetch("/api/invoices", {
        method: "POST",
        body: JSON.stringify({
          invoice_number: invoiceNumber,
          invoice_date: invoiceDate,
          vendor_name: vendorName,
          vendor_gst: vendorGst,
          po_id: poId || null,
          po_number: poNumber || selectedPo?.po_number || "",
          stock_group: stockGroup,
          gst_type: gstType,
          gst_percent: Number(gstPercent || 0),
          cgst_amount: cgstAmount,
          sgst_amount: sgstAmount,
          igst_amount: igstAmount,
          freight_charges: Number(freightCharges || 0),
          packing_charges: Number(packingCharges || 0),
          other_charges: Number(otherCharges || 0),
          other_charges_label: otherChargesLabel,
          round_off: Number(roundOff || 0),
          subtotal: Number(subtotal || 0),
          gst_amount: Number(gstAmount || 0),
          total_amount: Number(totalAmount || 0),
          file_path: filePath || null,
          update_stock: updateStock,
          push_to_tally: pushToTally,
          items: valid.map((i) => ({
            item_name: i.item_name,
            quantity: Number(i.quantity || 0),
            unit: i.unit || "pcs",
            rate: Number(i.rate || 0),
            gst_percent: gstType === "NONE" ? 0 : Number(i.gst_percent ?? gstPercent ?? 0),
            total: Number(i.total || 0),
          })),
        }),
      });
      setInvoiceNumber("");
      setVendorName("");
      setVendorGst("");
      setPoId("");
      setPoNumber("");
      setPoSearch("");
      setFreightCharges(0);
      setPackingCharges(0);
      setOtherCharges(0);
      setOtherChargesLabel("");
      setRoundOff(0);
      setSubtotal(0);
      setGstAmount(0);
      setTotalAmount(0);
      setFilePath("");
      setCroppedFilePath("");
      setAutoCorners(null);
      setItems([{ item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0), total: 0 }]);
      await loadData();
      onChanged?.();
    } catch (err) {
      await showAlert(err.message, "Save Error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePush(id) {
    const res = await apiFetch(`/api/invoices/${id}/push-to-tally`, { method: "POST" });
    await showAlert(res.message, "Tally Prime");
    loadData();
  }

  const linkedLocalPo = pos.find((p) => p.id === poId);
  const linkedTallyPo = !linkedLocalPo && poNumber ? tallyPos.find((p) => p.po_number === poNumber) : null;
  const linkedPo = linkedLocalPo || linkedTallyPo;

  const poOptions = [
    ...pos.map((p) => ({
      value: p.po_number,
      label: p.po_number,
      meta: `${p.supplier_name} · ${formatINR(p.grand_total)}`,
      _source: "local",
      _po: p,
    })),
    ...tallyPos.map((p) => ({
      value: p.po_number,
      label: p.po_number,
      meta: `${p.supplier_name} · ${formatINR(p.total_amount)}`,
      _source: "tally",
      _po: p,
    })),
  ];

  function applyPoToForm(foundPo) {
    if (!foundPo) return;
    if (!vendorName && foundPo.supplier_name) setVendorName(foundPo.supplier_name);
    if (!vendorGst && foundPo.supplier_gst) setVendorGst(foundPo.supplier_gst);
    const hasEmptyItems = items.length === 1 && !items[0].item_name.trim();
    if (hasEmptyItems && foundPo.items?.length) {
      const mapped = foundPo.items.map((it) => {
        const pendingQty = Math.max(0, Number(it.quantity || 0) - Number(it.received_quantity || 0)) || Number(it.quantity || 1);
        const rate = Number(it.rate || 0);
        const gPct = Number(it.gst_percent ?? gstPercent ?? 18);
        return {
          item_name: it.item_name,
          quantity: pendingQty,
          unit: it.unit || "pcs",
          rate,
          gst_percent: gPct,
          total: Number((pendingQty * rate).toFixed(2)),
        };
      });
      setItems(mapped);
      recomputeTotals(mapped);
    }
  }

  function loadPoItemsExplicit(foundPo) {
    if (!foundPo?.items?.length) return;
    const mapped = foundPo.items.map((it) => {
      const pendingQty = Math.max(0, Number(it.quantity || 0) - Number(it.received_quantity || 0)) || Number(it.quantity || 1);
      const rate = Number(it.rate || 0);
      const gPct = Number(it.gst_percent ?? gstPercent ?? 18);
      return {
        item_name: it.item_name,
        quantity: pendingQty,
        unit: it.unit || "pcs",
        rate,
        gst_percent: gPct,
        total: Number((pendingQty * rate).toFixed(2)),
      };
    });
    setItems(mapped);
    recomputeTotals(mapped);
  }

  function handlePoInput(val) {
    setPoSearch(val);
    const trimmed = String(val || "").trim();
    if (!trimmed) {
      setPoId("");
      setPoNumber("");
      return;
    }
    const localMatch = pos.find((p) => p.po_number.toLowerCase() === trimmed.toLowerCase());
    if (localMatch) {
      setPoId(localMatch.id);
      setPoNumber(localMatch.po_number);
      applyPoToForm(localMatch);
      return;
    }
    const tallyMatch = tallyPos.find((p) => p.po_number.toLowerCase() === trimmed.toLowerCase());
    if (tallyMatch) {
      setPoId("");
      setPoNumber(tallyMatch.po_number);
      applyPoToForm(tallyMatch);
      return;
    }
    setPoId("");
    setPoNumber(trimmed);
  }

  function handleVendorPick(val) {
    setVendorName(val);
    const match = vendors.find((v) => v.name.toLowerCase() === String(val).trim().toLowerCase());
    if (match?.gst) {
      setVendorGst(match.gst);
      if (match.gst.length >= 2 && companyStateCode) {
        const nextType = match.gst.slice(0, 2) === companyStateCode ? "CGST_SGST" : "IGST";
        setGstType(nextType);
        recomputeTotals(items, nextType);
      }
    }
  }

  function findBestStockMatch(name) {
    const q = String(name || "").trim().toLowerCase();
    if (!q || !stockItems.length) return { exact: false, suggestion: null };
    const exact = stockItems.find((s) => s.name.toLowerCase() === q);
    if (exact) return { exact: true, suggestion: exact };
    const qTokens = new Set(q.split(/[^a-z0-9]+/).filter((t) => t.length >= 2));
    if (!qTokens.size) return { exact: false, suggestion: null };
    let best = null;
    let bestScore = 0;
    for (const s of stockItems) {
      const sLow = s.name.toLowerCase();
      const sTokens = new Set(sLow.split(/[^a-z0-9]+/).filter((t) => t.length >= 2));
      if (!sTokens.size) continue;
      let overlap = 0;
      for (const t of qTokens) {
        if (sTokens.has(t)) overlap += 1;
      }
      const score = overlap / Math.max(qTokens.size, sTokens.size);
      if (score > bestScore) {
        bestScore = score;
        best = s;
      }
    }
    return { exact: false, suggestion: bestScore >= 0.35 ? best : null };
  }

  const duplicateInvoice =
    invoiceNumber.trim() && vendorName.trim()
      ? invoices.find(
          (i) =>
            i.invoice_number?.trim().toLowerCase() === invoiceNumber.trim().toLowerCase() &&
            i.vendor_name?.trim().toLowerCase() === vendorName.trim().toLowerCase()
        )
      : null;

  const expectedTotal = Number((Number(subtotal || 0) + extraCharges + Number(gstAmount || 0) + Number(roundOff || 0)).toFixed(2));
  const totalDiff = Number((Number(totalAmount || 0) - expectedTotal).toFixed(2));
  const hasTotalMismatch = Number(totalAmount || 0) > 0 && Math.abs(totalDiff) > 1;

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">OCR &amp; Voucher Sync</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">OCR Invoice Scanning &rarr; Link PO &rarr; Push to Tally</h3>
          </div>
          <div className="flex flex-wrap gap-2">
            <label className="inline-flex cursor-pointer items-center gap-2 border border-border bg-background px-3.5 py-2 font-mono text-xs font-medium text-foreground transition-colors hover:border-foreground">
              <Camera className="h-3.5 w-3.5 text-accent" />
              CAMERA PHOTO
              <input type="file" accept="image/*" capture="environment" onChange={handleFileUpload} className="hidden" />
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent">
              <FileUp className="h-3.5 w-3.5" />
              {scanning ? "SCANNING..." : "UPLOAD & SCAN INVOICE"}
              <input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" onChange={handleFileUpload} className="hidden" />
            </label>
          </div>
        </div>

        {ocrSource && (
          <div className="mt-3 border border-accent/40 bg-accent/5 px-3 py-2 font-mono text-xs text-foreground">
            OCR MODE: <strong>{ocrSource}</strong> {croppedFilePath ? "· AUTO-CROPPED" : filePath ? "· FILE SAVED" : ""}
            {ocrSource === "manual_entry_required" && (
              <span className="ml-2 text-accent">
                — Add your <strong>Gemini API Key</strong> in <strong>TALLY URL / Settings</strong> to enable automatic AI image scanning.
              </span>
            )}
          </div>
        )}

        <div className={filePath ? "mt-4 grid grid-cols-1 gap-5 lg:grid-cols-12" : "mt-4"}>
          {filePath && (
            <DocumentCropperPreview
              filePath={filePath}
              croppedFilePath={croppedFilePath}
              initialCorners={autoCorners}
              onTransformed={(res, didRescan) => {
                if (res.cropped_file_path) setCroppedFilePath(res.cropped_file_path);
                if (didRescan) {
                  if (res.vendor_name) setVendorName(res.vendor_name);
                  if (res.vendor_gst) setVendorGst(res.vendor_gst);
                  if (res.invoice_number) setInvoiceNumber(res.invoice_number);
                  if (res.invoice_date) setInvoiceDate(res.invoice_date);
                  if (res.subtotal) setSubtotal(res.subtotal);
                  if (res.gst_amount) setGstAmount(res.gst_amount);
                  if (res.total_amount) setTotalAmount(res.total_amount);
                  if (res.items?.length) setItems(res.items.map((it) => ({ ...it, gst_percent: it.gst_percent ?? gstPercent })));
                  if (res.ocr_source) setOcrSource(res.ocr_source);
                }
              }}
            />
          )}

          <form onSubmit={handleSave} className={filePath ? "space-y-4 lg:col-span-7" : "space-y-4"}>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Invoice Number</label>
              <input value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Invoice Date</label>
              <DateInput value={invoiceDate} onChange={(e) => setInvoiceDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Vendor Name</label>
              <SearchableInput
                value={vendorName}
                onChange={handleVendorPick}
                options={vendors.map((v) => ({ value: v.name, label: v.name, meta: v.gst || "" }))}
                required
                placeholder="Search or enter vendor..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Link to Purchase Order</label>
              <SearchableInput
                value={poSearch}
                onChange={handlePoInput}
                options={poOptions}
                placeholder="Type PO number or supplier..."
                className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none"
              />
            </div>
          </div>

          {duplicateInvoice && (
            <div className="border border-rose-500/50 bg-rose-500/10 p-3 font-mono text-xs text-rose-800">
              <AlertTriangle className="mr-1.5 inline h-3.5 w-3.5" />
              DUPLICATE BILL DETECTED: Invoice <strong>{duplicateInvoice.invoice_number}</strong> from{" "}
              <strong>{duplicateInvoice.vendor_name}</strong> was already saved on {formatDateDMY(duplicateInvoice.invoice_date)}.
            </div>
          )}

          {hasTotalMismatch && (
            <div className="flex flex-wrap items-center justify-between gap-2 border border-amber-500/50 bg-amber-500/10 p-3 font-mono text-xs text-amber-900">
              <span>
                <AlertTriangle className="mr-1.5 inline h-3.5 w-3.5" />
                TOTAL MISMATCH: Computed ({formatINR(expectedTotal)}) differs from Total ({formatINR(totalAmount)}) by{" "}
                <strong>{formatINR(Math.abs(totalDiff))}</strong>.
              </span>
              <button
                type="button"
                onClick={() => setTotalAmount(expectedTotal)}
                className="border border-amber-800 bg-surface px-2.5 py-1 text-[10px] font-semibold text-amber-900 hover:bg-amber-800 hover:text-surface"
              >
                SYNC TOTAL TO {formatINR(expectedTotal)}
              </button>
            </div>
          )}

          {linkedPo && (
            <div className="border border-accent/40 bg-accent/5 p-3 font-mono text-xs text-foreground">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-semibold">
                  <Link2 className="h-3.5 w-3.5 text-accent" /> LINKED PO: {linkedPo.po_number} ({linkedPo.supplier_name})
                </div>
                {linkedPo.items?.length > 0 && (
                  <button
                    type="button"
                    onClick={() => loadPoItemsExplicit(linkedPo)}
                    className="border border-foreground bg-surface px-2.5 py-1 text-[10px] font-medium text-foreground hover:bg-foreground hover:text-surface"
                  >
                    LOAD PO ITEMS
                  </button>
                )}
              </div>
              <div className="mt-1 text-[11px] text-muted">
                Ordered: {(linkedPo.items || []).map((i) => `${i.item_name} (${i.received_quantity != null ? `${i.received_quantity}/` : ""}${i.quantity} ${i.unit} @ ${formatINR(i.rate)})`).join(" | ")}
              </div>
            </div>
          )}

          <div className="overflow-x-auto border border-border">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Item Name</th>
                  <th className="px-3 py-2 w-24">Qty</th>
                  <th className="px-3 py-2 w-24">Unit</th>
                  <th className="px-3 py-2 w-28">Rate (₹)</th>
                  <th className="px-3 py-2 w-20">GST %</th>
                  <th className="px-3 py-2 w-32 text-right">Line Total</th>
                  <th className="px-3 py-2 w-10"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((it, idx) => {
                  const poIt = linkedPo?.items?.find(
                    (pi) => pi.item_name?.trim().toLowerCase() === (it.item_name || "").trim().toLowerCase()
                  );
                  const pendingQty = poIt ? Math.max(0, Number(poIt.quantity || 0) - Number(poIt.received_quantity || 0)) : null;
                  const qtyWarn = poIt && Number(it.quantity || 0) > pendingQty && pendingQty > 0;
                  const rateWarn = poIt && Number(poIt.rate || 0) > 0 && Number(it.rate || 0) > Number(poIt.rate || 0);
                  const stockMatch = findBestStockMatch(it.item_name);
                  return (
                  <tr key={idx}>
                    <td className="p-2">
                      <SearchableInput
                        value={it.item_name}
                        onChange={(val) => {
                          const next = [...items];
                          next[idx] = { ...next[idx], item_name: val };
                          const exact = stockItems.find((s) => s.name.toLowerCase() === String(val).trim().toLowerCase());
                          if (exact) {
                            next[idx].unit = exact.unit || next[idx].unit || "pcs";
                            if (!Number(next[idx].rate) && exact.valuation_rate) {
                              next[idx].rate = exact.valuation_rate;
                              next[idx].total = Number(next[idx].quantity || 0) * Number(exact.valuation_rate);
                            }
                          }
                          setItems(next);
                          recomputeTotals(next);
                        }}
                        options={stockItems.map((s) => ({
                          value: s.name,
                          label: s.name,
                          meta: `${s.stock_quantity} ${s.unit || "pcs"}`,
                        }))}
                        placeholder="Select or type Tally stock item..."
                        className="w-full border border-border bg-background px-2.5 py-1.5 text-sm focus:border-foreground focus:outline-none"
                      />
                      {it.item_name?.trim() && (
                        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10px]">
                          {stockMatch.exact ? (
                            <span className="text-emerald-700">✓ Matched in Tally Stock</span>
                          ) : stockMatch.suggestion ? (
                            <button
                              type="button"
                              onClick={() => updateItem(idx, "item_name", stockMatch.suggestion.name)}
                              className="border border-accent/40 bg-accent/10 px-1.5 py-0.5 text-accent hover:bg-accent hover:text-surface"
                            >
                              Map to Tally: {stockMatch.suggestion.name}
                            </button>
                          ) : (
                            <span className="text-muted">New stock item (will be created in Tally)</span>
                          )}
                        </div>
                      )}
                      {(qtyWarn || rateWarn) && (
                        <div className="mt-1 inline-flex items-center gap-1 font-mono text-[10px] text-amber-700">
                          <AlertTriangle className="h-3 w-3" />
                          {qtyWarn ? `Qty > PO pending (${pendingQty})` : ""}
                          {qtyWarn && rateWarn ? " · " : ""}
                          {rateWarn ? `Rate > PO (${formatINR(poIt.rate)})` : ""}
                        </div>
                      )}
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
                    <td className="p-2 text-right font-mono text-xs font-semibold">{formatINR(it.total)}</td>
                    <td className="p-2 text-center">
                      {items.length > 1 && (
                        <button type="button" onClick={() => setItems(items.filter((_, i) => i !== idx))} className="text-muted hover:text-accent">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <button
              type="button"
              onClick={() => setItems([...items, { item_name: "", quantity: 1, unit: "pcs", rate: 0, gst_percent: Number(gstPercent || 0), total: 0 }])}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:border-foreground"
            >
              <Plus className="h-3.5 w-3.5" /> ADD ITEM
            </button>
            <div className="flex flex-wrap items-center gap-3 font-mono text-xs">
              <div>
                <span className="text-muted">GROUP: </span>
                <select value={stockGroup} onChange={(e) => setStockGroup(e.target.value)} className="border border-border bg-background px-2 py-1 text-xs">
                  {stockGroups.length === 0 ? (
                    <option value="">No Tally groups loaded</option>
                  ) : (
                    stockGroups.map((g) => (
                      <option key={g} value={g}>
                        {g}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 border border-border bg-background p-3 sm:grid-cols-6">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">GST Type</label>
              <select
                value={gstType}
                onChange={(e) => {
                  const nextType = e.target.value;
                  setGstType(nextType);
                  recomputeTotals(items, nextType);
                }}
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
                  const nextItems = items.map((it) => ({ ...it, gst_percent: Number(v || 0) }));
                  setItems(nextItems);
                  recomputeTotals(nextItems, gstType, v);
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none disabled:opacity-50"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Freight (₹)</label>
              <input
                type="number"
                step="any"
                value={freightCharges}
                onChange={(e) => {
                  setFreightCharges(e.target.value);
                  recomputeTotals(items, gstType, gstPercent, e.target.value, packingCharges, otherCharges, roundOff);
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Packing (₹)</label>
              <input
                type="number"
                step="any"
                value={packingCharges}
                onChange={(e) => {
                  setPackingCharges(e.target.value);
                  recomputeTotals(items, gstType, gstPercent, freightCharges, e.target.value, otherCharges, roundOff);
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Other Charges (₹)</label>
              <div className="mt-1 flex gap-1">
                <input type="text" placeholder="Label" value={otherChargesLabel} onChange={(e) => setOtherChargesLabel(e.target.value)} className="w-1/2 border border-border bg-surface px-2 py-1.5 text-xs focus:border-foreground focus:outline-none" />
                <input
                  type="number"
                  step="any"
                  value={otherCharges}
                  onChange={(e) => {
                    setOtherCharges(e.target.value);
                    recomputeTotals(items, gstType, gstPercent, freightCharges, packingCharges, e.target.value, roundOff);
                  }}
                  className="w-1/2 border border-border bg-surface px-2 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none"
                />
              </div>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Round Off (₹)</label>
              <input
                type="number"
                step="any"
                value={roundOff}
                onChange={(e) => {
                  setRoundOff(e.target.value);
                  recomputeTotals(items, gstType, gstPercent, freightCharges, packingCharges, otherCharges, e.target.value);
                }}
                className="mt-1 w-full border border-border bg-surface px-2.5 py-1.5 font-mono text-xs focus:border-foreground focus:outline-none"
              />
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
            <div className="flex items-center gap-1.5">
              <span className="text-muted">TOTAL (₹):</span>
              <input type="number" step="any" value={totalAmount} onChange={(e) => setTotalAmount(e.target.value)} className="w-28 border border-border bg-background px-2 py-1 text-xs font-semibold text-accent" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
            <div className="flex flex-wrap gap-4 font-mono text-xs">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={updateStock} onChange={(e) => setUpdateStock(e.target.checked)} className="h-4 w-4 accent-foreground" />
                Update Stock &amp; Costing
              </label>
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
                Push Purchase Voucher to Tally
              </label>
            </div>
            <button
              type="submit"
              disabled={saving}
              className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              {saving ? "PROCESSING..." : "SAVE INVOICE & SYNC"}
            </button>
          </div>
        </form>
        </div>
      </div>

      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <h3 className="text-base font-semibold text-foreground">Processed Purchase Invoices ({invoices.length})</h3>
          {invoices.some((i) => !i.tally_synced) && (
            <button
              type="button"
              onClick={async () => {
                const res = await apiFetch("/api/invoices/retry-pending", { method: "POST" });
                await showAlert(res.message, "Retry Tally Sync");
                loadData();
              }}
              className="inline-flex items-center gap-1.5 border border-accent/40 bg-accent/10 px-3 py-1.5 font-mono text-[11px] text-accent hover:bg-accent hover:text-surface"
            >
              <Send className="h-3 w-3" /> RETRY PENDING
            </button>
          )}
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">Invoice #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Vendor</th>
                <th className="px-3 py-2">Linked PO</th>
                <th className="px-3 py-2 text-right">Amount</th>
                <th className="px-3 py-2">Tally</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {invoices.map((inv) => (
                <tr key={inv.id} className="hover:bg-background">
                  <td className="px-3 py-2.5 font-mono text-xs font-semibold">{inv.invoice_number}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-muted">{formatDateDMY(inv.invoice_date)}</td>
                  <td className="px-3 py-2.5">{inv.vendor_name}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-accent">{inv.po_number || "-"}</td>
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
                </tr>
              ))}
              {!invoices.length && (
                <tr>
                  <td colSpan={6} className="py-8 text-center font-mono text-xs text-muted">No invoices scanned or saved yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
