"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Printer, X } from "lucide-react";
import { apiFetch, formatDateDMY, formatINR } from "@/lib/api";

const ONES = [
  "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
  "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
  "Seventeen", "Eighteen", "Nineteen",
];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function twoDigits(n) {
  if (n < 20) return ONES[n];
  return `${TENS[Math.floor(n / 10)]}${n % 10 ? " " + ONES[n % 10] : ""}`;
}

function threeDigits(n) {
  if (n < 100) return twoDigits(n);
  return `${ONES[Math.floor(n / 100)]} Hundred${n % 100 ? " " + twoDigits(n % 100) : ""}`;
}

function amountInWordsINR(amount) {
  const num = Math.max(0, Number(amount || 0));
  const whole = Math.floor(num);
  const paise = Math.round((num - whole) * 100);
  if (whole === 0 && paise === 0) return "INR Zero Only";

  const crore = Math.floor(whole / 10000000);
  const lakh = Math.floor((whole % 10000000) / 100000);
  const thousand = Math.floor((whole % 100000) / 1000);
  const rest = whole % 1000;

  const parts = [];
  if (crore) parts.push(`${threeDigits(crore)} Crore`);
  if (lakh) parts.push(`${twoDigits(lakh)} Lakh`);
  if (thousand) parts.push(`${twoDigits(thousand)} Thousand`);
  if (rest) parts.push(threeDigits(rest));

  let res = `INR ${parts.join(" ") || "Zero"}`;
  if (paise > 0) res += ` and ${twoDigits(paise)} Paise`;
  return `${res} Only`;
}

export default function TallyDocumentModal({ doc, onClose, companyName = "" }) {
  const [companyInfo, setCompanyInfo] = useState({
    name: companyName || "Tally Live ERP",
    address: "",
    state: "",
    pincode: "",
    email: "",
    phone: "",
    gstin: "",
  });

  useEffect(() => {
    if (!doc) return;
    apiFetch("/api/tally/company-info")
      .then((info) => {
        if (info?.name) {
          setCompanyInfo(info);
        }
      })
      .catch(() => {});
  }, [doc]);

  if (!doc) return null;

  const displayCompany = companyName || companyInfo.name || "Tally Live ERP";
  const items = doc.items || [];
  const totalQty = items.reduce((s, it) => s + Number(it.quantity || 0), 0);
  const subtotal = Number(
    doc.subtotal ||
      items.reduce(
        (s, it) => s + Number(it.amount ?? it.total ?? Number(it.quantity || 0) * Number(it.rate || 0)),
        0
      )
  );
  const cgst = Number(doc.cgst_amount || 0);
  const sgst = Number(doc.sgst_amount || 0);
  const igst = Number(doc.igst_amount || 0);
  const gstFallback = cgst === 0 && sgst === 0 && igst === 0 ? Number(doc.gst_amount || 0) : 0;
  const totalTax = cgst + sgst + igst + gstFallback;
  const freight = Number(doc.freight_charges || 0);
  const packing = Number(doc.packing_charges || 0);
  const installation = Number(doc.installation_charges || 0);
  const other = Number(doc.other_charges || 0);
  const roundOff = Number(doc.round_off || 0);
  const advance = Number(doc.advance_amount || 0);
  const grandTotal = Number(
    doc.grand_total ??
      doc.total_amount ??
      subtotal + totalTax + freight + packing + installation + other + roundOff
  );

  // Group HSN summary
  const hsnMap = {};
  for (const it of items) {
    const hsn = (it.hsn_code || "N/A").trim() || "N/A";
    const amt = Number(it.amount ?? it.total ?? Number(it.quantity || 0) * Number(it.rate || 0));
    hsnMap[hsn] = (hsnMap[hsn] || 0) + amt;
  }
  const hsnRows = Object.entries(hsnMap);

  function handlePrint() {
    document.body.classList.add("printing-tally-doc");
    window.print();
    setTimeout(() => document.body.classList.remove("printing-tally-doc"), 500);
  }

  return (
    <div className="tally-print-portal tally-print-overlay fixed inset-0 z-50 flex items-center justify-center bg-foreground/50 p-3 sm:p-6 backdrop-blur-xs overflow-y-auto">
      <div className="tally-print-sheet w-full max-w-4xl border-2 border-foreground bg-surface shadow-2xl my-auto">
        {/* Top Action Bar (hidden when printing) */}
        <div className="no-print flex items-center justify-between border-b border-border bg-background px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <img src="/logo.svg" alt="Tally Live ERP" className="h-5 w-5 border border-foreground" />
            <span className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
              Tally Voucher / Bill Preview
            </span>
            {doc.tally_synced && (
              <span className="inline-flex items-center gap-1 border border-emerald-300 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] text-emerald-800">
                <CheckCircle2 className="h-3 w-3" /> SYNCED IN TALLY
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handlePrint}
              className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-xs font-medium text-surface hover:bg-accent"
            >
              <Printer className="h-3.5 w-3.5" /> PRINT / SAVE PDF
            </button>
            <button
              type="button"
              onClick={onClose}
              className="border border-border bg-surface p-1.5 text-muted hover:border-foreground hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Classic Tally Prime Voucher Sheet */}
        <div className="p-5 sm:p-7 text-foreground bg-white">
          {/* Title */}
          <div className="text-center border-b-2 border-foreground pb-2">
            <div className="font-mono text-sm font-bold uppercase tracking-[0.2em] text-foreground">
              {doc.docTitle || "TAX INVOICE"}
            </div>
            {doc.voucher_type && (
              <div className="font-mono text-[10px] uppercase text-muted mt-0.5">
                ({doc.voucher_type})
              </div>
            )}
          </div>

          {/* 2-Column Tally Header Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 border-x border-b border-foreground">
            {/* Left: Company + Party */}
            <div className="border-b sm:border-b-0 sm:border-r border-foreground divide-y divide-foreground">
              <div className="p-3">
                <div className="text-sm font-bold uppercase">{displayCompany}</div>
                {companyInfo.address && <div className="text-xs text-muted mt-0.5">{companyInfo.address}</div>}
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px] text-foreground">
                  {companyInfo.gstin && <span>GSTIN/UIN: <strong>{companyInfo.gstin}</strong></span>}
                  {companyInfo.state && <span>State: {companyInfo.state}</span>}
                  {companyInfo.phone && <span>Ph: {companyInfo.phone}</span>}
                  {companyInfo.email && <span>{companyInfo.email}</span>}
                </div>
                {doc.stock_group && (
                  <div className="font-mono text-[11px] text-muted mt-0.5">Godown / Group: {doc.stock_group}</div>
                )}
              </div>
              <div className="p-3">
                <div className="font-mono text-[9px] uppercase tracking-wider text-muted">
                  {doc.partyLabel || "Buyer (Bill To)"}
                </div>
                <div className="text-sm font-bold">{doc.party_name || "-"}</div>
                {doc.party_address && <div className="text-xs text-muted mt-0.5">{doc.party_address}</div>}
                <div className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 font-mono text-[11px] text-foreground">
                  {doc.party_gst && <span>GSTIN/UIN: <strong>{doc.party_gst}</strong></span>}
                  {doc.party_state && <span>State: {doc.party_state}</span>}
                  {doc.party_phone && <span>Ph: {doc.party_phone}</span>}
                </div>
              </div>
            </div>

            {/* Right: Metadata grid */}
            <div className="grid grid-cols-2 divide-x divide-y divide-foreground text-xs">
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">{doc.numberLabel || "Invoice No."}</div>
                <div className="font-mono font-bold text-sm mt-0.5">{doc.number || "-"}</div>
              </div>
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">Dated</div>
                <div className="font-mono font-semibold mt-0.5">{formatDateDMY(doc.date)}</div>
              </div>
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">Reference / Order No.</div>
                <div className="font-mono font-medium mt-0.5">{doc.reference || "-"}</div>
              </div>
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">Status / Tally</div>
                <div className="font-mono font-medium mt-0.5">
                  {doc.status || "RECORDED"} {doc.tally_synced ? "· Synced" : ""}
                </div>
              </div>
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">Mode / Terms of Payment</div>
                <div className="mt-0.5">{doc.payment_terms || "-"}</div>
              </div>
              <div className="p-2.5">
                <div className="font-mono text-[9px] uppercase text-muted">Dispatch / Delivery Terms</div>
                <div className="mt-0.5">{doc.delivery_terms || doc.ordered_for || "-"}</div>
              </div>
            </div>
          </div>

          {/* Particulars Table */}
          <div className="overflow-x-auto border-x border-b border-foreground">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-foreground bg-neutral-100 font-mono text-[10px] uppercase">
                  <th className="border-r border-foreground px-2 py-2 w-10 text-center">Sl</th>
                  <th className="border-r border-foreground px-2.5 py-2">Description of Goods / Particulars</th>
                  <th className="border-r border-foreground px-2 py-2 w-20 text-center">HSN/SAC</th>
                  <th className="border-r border-foreground px-2 py-2 w-20 text-right">Qty</th>
                  <th className="border-r border-foreground px-2 py-2 w-24 text-right">Rate</th>
                  <th className="border-r border-foreground px-2 py-2 w-14 text-center">per</th>
                  <th className="px-2.5 py-2 w-28 text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it, idx) => {
                  const name = it.item_name || it.product_name || it.description || "Item";
                  const qty = Number(it.quantity || 0);
                  const rate = Number(it.rate || 0);
                  const amt = Number(it.amount ?? it.total ?? qty * rate);
                  return (
                    <tr key={idx} className="border-b border-neutral-200">
                      <td className="border-r border-foreground px-2 py-1.5 text-center font-mono text-muted">{idx + 1}</td>
                      <td className="border-r border-foreground px-2.5 py-1.5">
                        <div className="font-semibold text-foreground">{name}</div>
                        {it.description && it.description !== name && (
                          <div className="text-[11px] text-muted">{it.description}</div>
                        )}
                      </td>
                      <td className="border-r border-foreground px-2 py-1.5 text-center font-mono text-muted">{it.hsn_code || "-"}</td>
                      <td className="border-r border-foreground px-2 py-1.5 text-right font-mono font-semibold">{qty}</td>
                      <td className="border-r border-foreground px-2 py-1.5 text-right font-mono">{formatINR(rate)}</td>
                      <td className="border-r border-foreground px-2 py-1.5 text-center font-mono text-muted">{it.unit || "pcs"}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(amt)}</td>
                    </tr>
                  );
                })}
                {!items.length && (
                  <tr>
                    <td colSpan={7} className="px-3 py-6 text-center font-mono text-muted">No line items recorded.</td>
                  </tr>
                )}

                {/* Subtotal */}
                <tr className="border-t border-foreground bg-neutral-50">
                  <td className="border-r border-foreground px-2 py-1.5"></td>
                  <td className="border-r border-foreground px-2.5 py-1.5 text-right font-mono text-[11px] uppercase text-muted" colSpan={5}>
                    Taxable Subtotal
                  </td>
                  <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(subtotal)}</td>
                </tr>

                {packing !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>Packing Charges</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(packing)}</td>
                  </tr>
                )}
                {freight !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>Freight / Cartage Charges</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(freight)}</td>
                  </tr>
                )}
                {installation !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>Installation Charges</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(installation)}</td>
                  </tr>
                )}
                {other !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>{doc.other_charges_label || "Other Charges"}</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(other)}</td>
                  </tr>
                )}
                {cgst !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>CGST</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(cgst)}</td>
                  </tr>
                )}
                {sgst !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>SGST</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(sgst)}</td>
                  </tr>
                )}
                {igst !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>IGST</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(igst)}</td>
                  </tr>
                )}
                {gstFallback !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>GST ({doc.gst_percent ? `${doc.gst_percent}%` : "Tax"})</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(gstFallback)}</td>
                  </tr>
                )}
                {roundOff !== 0 && (
                  <tr className="border-t border-neutral-200">
                    <td className="border-r border-foreground"></td>
                    <td className="border-r border-foreground px-2.5 py-1 text-right font-mono text-[11px]" colSpan={5}>Round Off</td>
                    <td className="px-2.5 py-1 text-right font-mono">{formatINR(roundOff)}</td>
                  </tr>
                )}

                {/* Grand Total Row */}
                <tr className="border-t-2 border-foreground bg-neutral-100 font-bold text-sm">
                  <td className="border-r border-foreground px-2 py-2"></td>
                  <td className="border-r border-foreground px-2.5 py-2 text-right font-mono text-xs uppercase" colSpan={2}>Total</td>
                  <td className="border-r border-foreground px-2 py-2 text-right font-mono text-xs">{totalQty}</td>
                  <td className="border-r border-foreground px-2 py-2" colSpan={2}></td>
                  <td className="px-2.5 py-2 text-right font-mono">{formatINR(grandTotal)}</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Amount in Words */}
          <div className="border-x border-b border-foreground p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div>
              <div className="font-mono text-[9px] uppercase text-muted">Amount Chargeable (in words)</div>
              <div className="font-semibold mt-0.5">{amountInWordsINR(grandTotal)}</div>
            </div>
            {advance > 0 && (
              <div className="text-right font-mono">
                <div>Advance: <strong>{formatINR(advance)}</strong></div>
                <div className="text-accent">Balance Due: <strong>{formatINR(doc.balance_due ?? Math.max(0, grandTotal - advance))}</strong></div>
              </div>
            )}
          </div>

          {/* HSN / Tax Summary Table */}
          {totalTax > 0 && (
            <div className="border-x border-b border-foreground">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead>
                  <tr className="border-b border-foreground bg-neutral-50 font-mono text-[9px] uppercase text-muted">
                    <th className="border-r border-foreground px-2.5 py-1.5">HSN/SAC</th>
                    <th className="border-r border-foreground px-2.5 py-1.5 text-right">Taxable Value</th>
                    <th className="border-r border-foreground px-2.5 py-1.5 text-right">CGST</th>
                    <th className="border-r border-foreground px-2.5 py-1.5 text-right">SGST</th>
                    <th className="border-r border-foreground px-2.5 py-1.5 text-right">IGST</th>
                    <th className="px-2.5 py-1.5 text-right">Total Tax Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {hsnRows.map(([hsn, val]) => {
                    const ratio = subtotal > 0 ? val / subtotal : 1 / Math.max(1, hsnRows.length);
                    return (
                      <tr key={hsn} className="border-b border-neutral-200 font-mono">
                        <td className="border-r border-foreground px-2.5 py-1">{hsn}</td>
                        <td className="border-r border-foreground px-2.5 py-1 text-right">{formatINR(val)}</td>
                        <td className="border-r border-foreground px-2.5 py-1 text-right">{formatINR(cgst * ratio)}</td>
                        <td className="border-r border-foreground px-2.5 py-1 text-right">{formatINR(sgst * ratio)}</td>
                        <td className="border-r border-foreground px-2.5 py-1 text-right">{formatINR((igst + gstFallback) * ratio)}</td>
                        <td className="px-2.5 py-1 text-right font-semibold">{formatINR(totalTax * ratio)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="px-3 py-1.5 text-[11px]">
                <span className="font-mono text-[9px] uppercase text-muted">Tax Amount (in words): </span>
                <span className="font-semibold">{amountInWordsINR(totalTax)}</span>
              </div>
            </div>
          )}

          {/* Narration + Signatory */}
          <div className="grid grid-cols-1 sm:grid-cols-2 border-x border-b border-foreground text-xs">
            <div className="border-b sm:border-b-0 sm:border-r border-foreground p-3">
              <div className="font-mono text-[9px] uppercase text-muted">Declaration / Narration</div>
              <div className="mt-1 text-muted whitespace-pre-line">
                {doc.notes || "We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct."}
              </div>
            </div>
            <div className="p-3 flex flex-col justify-between text-right min-h-[76px]">
              <div className="font-mono text-[10px] font-semibold uppercase">for {displayCompany}</div>
              <div className="font-mono text-[10px] text-muted mt-6">Authorised Signatory</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
