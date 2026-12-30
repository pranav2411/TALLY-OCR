"use client";
import { useEffect, useState } from "react";
import { CheckSquare, Download, FileSpreadsheet, FileArchive, RefreshCw, Square, Upload } from "lucide-react";
import { API_BASE, apiFetch, formatDateDMY, formatINR, triggerFileDownload } from "@/lib/api";
import DateInput from "@/components/DateInput";
import { StatementSkeleton } from "@/components/Skeleton";
import { MagneticButton, ProgressButton, SkeletonHandoff } from "@/components/MotionUI";
import { useUiDialog } from "@/components/UiDialogProvider";

function buildFys(startYear = 2018) {
  const now = new Date();
  const cur = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const list = [];
  for (let yr = cur; yr >= startYear; yr -= 1) {
    list.push({
      label: `FY ${yr}-${String(yr + 1).slice(-2)}`,
      from_date: `${yr}-04-01`,
      to_date: `${yr + 1}-03-31`,
    });
  }
  return list;
}

const REPORT_CARDS = [
  {
    key: "gstr1",
    title: "GSTR-1 (Outward Supplies)",
    desc: "B2B invoices, B2C invoices & HSN summary from Sales Invoices.",
  },
  {
    key: "gstr2b_register",
    title: "GSTR-2B / Purchase ITC Register",
    desc: "Inward supplies & eligible ITC register from Purchase / OCR bills (ready to match with GST Portal GSTR-2B).",
  },
  {
    key: "gstr3b",
    title: "GSTR-3B (Return Summary)",
    desc: "3.1 Outward Tax vs 4. Eligible ITC vs 6.1 Net Tax Payable.",
  },
  {
    key: "hsn",
    title: "HSN-Wise Summary",
    desc: "Item HSN code-wise quantity, taxable value & GST summary.",
  },
];

export default function GstrReportsTab() {
  const { showAlert, showToast } = useUiDialog();
  const fys = buildFys();
  const [selectedFy, setSelectedFy] = useState(fys[0].label);
  const [fromDate, setFromDate] = useState(fys[0].from_date);
  const [toDate, setToDate] = useState(fys[0].to_date);
  const [loading, setLoading] = useState(false);
  const [gst, setGst] = useState(null);

  const [selectedReports, setSelectedReports] = useState({
    gstr1: true,
    gstr2b_register: true,
    gstr3b: true,
    hsn: true,
  });
  const [bundleFormat, setBundleFormat] = useState("xlsx");
  const [previewTab, setPreviewTab] = useState("gstr3b");

  const [reconciling, setReconciling] = useState(false);
  const [reconData, setReconData] = useState(null);
  const [reconFilter, setReconFilter] = useState("ALL");
  const [gstStatusData, setGstStatusData] = useState(null);
  const [gstStatusFilter, setGstStatusFilter] = useState("ALL");
  const [gstSearch, setGstSearch] = useState("");
  const [singleGstinInput, setSingleGstinInput] = useState("");
  const [singleGstinResult, setSingleGstinResult] = useState(null);
  const [checkingStatus, setCheckingStatus] = useState(false);

  async function loadGst(f = fromDate, t = toDate) {
    setLoading(true);
    try {
      const qs = `from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`;
      const [res, st] = await Promise.all([
        apiFetch(`/api/ca/gst-return?${qs}`),
        apiFetch(`/api/ca/gst-status?${qs}`),
      ]);
      setGst(res);
      setGstStatusData(st);
      showToast(`Loaded GSTR data (${formatDateDMY(f)} to ${formatDateDMY(t)})`);
    } catch (err) {
      showAlert(err.message, "GSTR Load Error");
    } finally {
      setLoading(false);
    }
  }

  async function checkAllGstStatus() {
    setCheckingStatus(true);
    try {
      const qs = `from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`;
      const st = await apiFetch(`/api/ca/gst-status?${qs}`);
      setGstStatusData(st);
      showToast(`Checked ${st.total || 0} invoices: ${st.valid_count || 0} valid GSTIN`);
    } catch (err) {
      showAlert(err.message, "GST Status Error");
    } finally {
      setCheckingStatus(false);
    }
  }

  async function checkSingleGstin(gstinVal = singleGstinInput) {
    const g = (gstinVal || "").trim();
    if (!g) {
      showAlert("Enter a 15-digit GSTIN to check.", "GSTIN Check");
      return;
    }
    try {
      const res = await apiFetch(`/api/ca/gst-status?gstin=${encodeURIComponent(g)}`);
      setSingleGstinResult(res?.single_check || null);
      showToast(res?.single_check?.valid ? `Valid GSTIN (${res.single_check.state})` : res?.single_check?.reason || "Invalid GSTIN", res?.single_check?.valid ? "success" : "error");
    } catch (err) {
      showAlert(err.message, "GSTIN Check Error");
    }
  }

  async function exportGstStatusExcel() {
    try {
      const qs = `from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}&status_filter=${encodeURIComponent(gstStatusFilter)}`;
      await triggerFileDownload(`/api/ca/gst-status/excel?${qs}`, `GST_Status_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`);
      showToast("GST Status Excel saved to Downloads");
    } catch (err) {
      showAlert(err.message, "Export Failed");
    }
  }

  useEffect(() => {
    loadGst(fromDate, toDate);
  }, []);

  function onFyChange(label) {
    setSelectedFy(label);
    const match = fys.find((x) => x.label === label);
    if (match) {
      setFromDate(match.from_date);
      setToDate(match.to_date);
      loadGst(match.from_date, match.to_date);
    }
  }

  function toggleReport(key) {
    setSelectedReports((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  const chosenKeys = REPORT_CARDS.map((r) => r.key).filter((k) => selectedReports[k]);
  const reconStatusByInv = {};
  if (reconData) {
    for (const r of reconData.matched || []) {
      reconStatusByInv[String(r.invoice_number || "").trim().toLowerCase()] = "RECONCILED";
    }
    for (const r of reconData.amount_mismatch || []) {
      reconStatusByInv[String(r.invoice_number || "").trim().toLowerCase()] = "MISMATCH";
    }
    for (const r of reconData.missing_in_gstr2b || []) {
      reconStatusByInv[String(r.invoice_number || "").trim().toLowerCase()] = "MISSING IN 2B";
    }
  }

  function renderReconBadge(invNo, isPurchase = true) {
    if (!isPurchase) return <span className="text-gray-400">-</span>;
    if (!reconData) {
      return <span className="px-1.5 py-0.5 text-[10px] font-mono border border-gray-200 bg-gray-50 text-gray-500">Unreconciled</span>;
    }
    const st = reconStatusByInv[String(invNo || "").trim().toLowerCase()] || "NOT IN 2B";
    const cls =
      st === "RECONCILED"
        ? "border-emerald-300 bg-emerald-50 text-emerald-800"
        : st === "MISMATCH"
        ? "border-amber-300 bg-amber-50 text-amber-800"
        : "border-blue-300 bg-blue-50 text-blue-800";
    return <span className={`px-1.5 py-0.5 text-[10px] font-mono border ${cls}`}>{st}</span>;
  }

  const allSelected = chosenKeys.length === REPORT_CARDS.length;

  function toggleSelectAll() {
    const next = !allSelected;
    const updated = {};
    for (const r of REPORT_CARDS) updated[r.key] = next;
    setSelectedReports(updated);
  }

  async function downloadSingle(reportKey, fmt) {
    const qs = `report=${encodeURIComponent(reportKey)}&format=${encodeURIComponent(fmt)}&from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`;
    try {
      await triggerFileDownload(`/api/ca/gstr/download?${qs}`, `${reportKey}.${fmt}`);
      showToast(`Saved ${reportKey.toUpperCase()} (${fmt.toUpperCase()}) to Downloads`);
    } catch (err) {
      showAlert("Download Failed", err.message);
    }
  }

  async function downloadBundle() {
    if (chosenKeys.length === 0) {
      showAlert("No Reports Selected", "Please select at least one GSTR report to download.");
      return;
    }
    const qs = `reports=${encodeURIComponent(chosenKeys.join(","))}&format=${encodeURIComponent(bundleFormat)}&from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`;
    try {
      await triggerFileDownload(`/api/ca/gstr/bundle?${qs}`, "GSTR_Reports_Pack.zip");
      showToast(`Saved ${chosenKeys.length} GSTR report(s) (.zip) to Downloads`);
    } catch (err) {
      showAlert("Download Failed", err.message);
    }
  }

  async function handlePortalGstr2bUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setReconciling(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_BASE}/api/reports/gstr2b-reconcile`, {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Reconciliation failed");
      }
      const data = await res.json();
      setReconData(data);
      setPreviewTab("reconcile");
      showToast(`Reconciled ${data.portal_count || 0} GST Portal invoices`);
    } catch (err) {
      showAlert("GSTR-2B Reconciliation Error", err.message);
    } finally {
      setReconciling(false);
      e.target.value = "";
    }
  }

  async function downloadReconcileExcel() {
    if (!reconData) return;
    try {
      const res = await fetch(`${API_BASE}/api/ca/gstr/reconcile-excel`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matched: reconData.matched || [],
          amount_mismatch: reconData.amount_mismatch || [],
          missing_in_books: reconData.missing_in_books || [],
          missing_in_gstr2b: reconData.missing_in_gstr2b || [],
        }),
      });
      if (!res.ok) throw new Error("Failed to export reconciliation Excel");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const d = new Date();
      const dd = String(d.getDate()).padStart(2, "0");
      const mm = String(d.getMonth() + 1).padStart(2, "0");
      a.download = `GSTR2B_Reconciliation_${dd}-${mm}-${d.getFullYear()}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast("GSTR-2B Reconciliation Excel saved to Downloads");
    } catch (err) {
      showAlert("Export Error", err.message);
    }
  }

  function cardMetric(key) {
    if (!gst) return "";
    if (key === "gstr1") {
      const g1 = gst.gstr1 || {};
      return `B2B: ${g1.b2b_count || 0} | B2C: ${g1.b2c_count || 0}`;
    }
    if (key === "gstr2b_register") {
      const g2 = gst.gstr2b_register || {};
      return `${g2.invoice_count || 0} Bills | ITC: ₹${formatINR(g2.total_itc || 0)}`;
    }
    if (key === "gstr3b") {
      const g3 = gst.gstr3b || {};
      return `Net Payable: ₹${formatINR(g3.net_total_payable || 0)}`;
    }
    if (key === "hsn") {
      return `${(gst.gstr1?.hsn_summary || []).length} HSN Codes`;
    }
    return "";
  }

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <div className="bg-white border border-gray-200 p-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-[11px] font-mono uppercase tracking-wider text-[#F97316]">
            GST COMPLIANCE &amp; ONE-CLICK EXPORT
          </div>
          <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2">
            <FileSpreadsheet className="w-5 h-5 text-[#F97316]" /> GSTR Reports Center
          </h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Select any GSTR report or download all in one click. Files are auto-named with date range and saved to Downloads.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="block text-[10px] font-mono text-gray-500 mb-1">FY</label>
            <select
              value={selectedFy}
              onChange={(e) => onFyChange(e.target.value)}
              className="border border-gray-300 px-2.5 py-1.5 text-xs font-mono bg-white"
            >
              {fys.map((f) => (
                <option key={f.label} value={f.label}>
                  {f.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-mono text-gray-500 mb-1">FROM</label>
            <DateInput
              value={fromDate}
              onChange={(e) => {
                setSelectedFy("CUSTOM");
                setFromDate(e.target.value);
              }}
              className="w-32 border border-gray-300 px-2.5 py-1.5 text-xs font-mono bg-white"
            />
          </div>
          <div>
            <label className="block text-[10px] font-mono text-gray-500 mb-1">TO</label>
            <DateInput
              value={toDate}
              onChange={(e) => {
                setSelectedFy("CUSTOM");
                setToDate(e.target.value);
              }}
              className="w-32 border border-gray-300 px-2.5 py-1.5 text-xs font-mono bg-white"
            />
          </div>
          <ProgressButton
            onClick={() => loadGst(fromDate, toDate)}
            loading={loading}
            loadingText="REFRESHING..."
            className="min-w-[118px] bg-black text-white px-3.5 py-1.5 text-xs font-mono flex items-center gap-1.5 hover:bg-gray-800 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            REFRESH
          </ProgressButton>
        </div>
      </div>

      {/* Honest Note about GSTR-2B */}
      <div className="bg-amber-50 border border-amber-200 px-4 py-2.5 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="font-bold">About GSTR-2B:</span> Official GSTR-2B is generated on the{" "}
          <span className="font-semibold">GST Portal</span> (not inside Tally). Here you can download your{" "}
          <span className="font-semibold">Purchase ITC Register (Books 2B)</span> OR upload your GST Portal GSTR-2B{" "}
          <code>.xlsx</code> / <code>.json</code> to auto-reconcile mismatches.
        </div>
        <label className="cursor-pointer bg-amber-900 text-white px-3 py-1.5 text-[11px] font-mono flex items-center gap-1.5 hover:bg-amber-800 shrink-0">
          <Upload className="w-3.5 h-3.5" />
          {reconciling ? "RECONCILING..." : "UPLOAD PORTAL GSTR-2B"}
          <input type="file" accept=".xlsx,.json" onChange={handlePortalGstr2bUpload} className="hidden" />
        </label>
      </div>

      {/* 1-Click Selection & Bundle Download Bar */}
      <div className="bg-white border border-gray-200 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-200 pb-3">
          <div className="flex items-center gap-3">
            <button
              onClick={toggleSelectAll}
              className="border border-gray-300 px-3 py-1.5 text-xs font-mono flex items-center gap-1.5 hover:bg-gray-50"
            >
              {allSelected ? <CheckSquare className="w-3.5 h-3.5 text-[#F97316]" /> : <Square className="w-3.5 h-3.5" />}
              {allSelected ? "DESELECT ALL" : "SELECT ALL"}
            </button>
            <span className="text-xs font-mono text-gray-500">
              {chosenKeys.length} of {REPORT_CARDS.length} selected
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={bundleFormat}
              onChange={(e) => setBundleFormat(e.target.value)}
              className="border border-gray-300 px-2.5 py-1.5 text-xs font-mono bg-white"
            >
              <option value="xlsx">Format: Excel (.xlsx)</option>
              <option value="json">Format: JSON (.json)</option>
              <option value="both">Format: Both (.xlsx + .json)</option>
            </select>
            <button
              onClick={downloadBundle}
              className="bg-emerald-700 text-white px-4 py-1.5 text-xs font-mono flex items-center gap-1.5 hover:bg-emerald-800"
            >
              <FileArchive className="w-3.5 h-3.5" />
              DOWNLOAD ALL SELECTED (.ZIP)
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {REPORT_CARDS.map((card) => {
            const checked = !!selectedReports[card.key];
            return (
              <div
                key={card.key}
                className={`border p-3.5 transition-colors flex flex-col justify-between gap-3 ${
                  checked ? "border-[#F97316] bg-orange-50/30" : "border-gray-200 bg-white"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => toggleReport(card.key)}
                    className="flex items-start gap-2.5 text-left"
                  >
                    {checked ? (
                      <CheckSquare className="w-4 h-4 text-[#F97316] mt-0.5 shrink-0" />
                    ) : (
                      <Square className="w-4 h-4 text-gray-400 mt-0.5 shrink-0" />
                    )}
                    <div>
                      <div className="text-sm font-bold text-gray-900">{card.title}</div>
                      <div className="text-xs text-gray-500 mt-0.5">{card.desc}</div>
                    </div>
                  </button>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-gray-100">
                  <span className="text-[11px] font-mono text-gray-600">{cardMetric(card.key) || "—"}</span>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => downloadSingle(card.key, "xlsx")}
                      className="border border-gray-300 bg-white px-2.5 py-1 text-[11px] font-mono flex items-center gap-1 hover:bg-gray-50"
                    >
                      <Download className="w-3 h-3" /> EXCEL
                    </button>
                    <button
                      onClick={() => downloadSingle(card.key, "json")}
                      className="border border-gray-300 bg-white px-2.5 py-1 text-[11px] font-mono flex items-center gap-1 hover:bg-gray-50"
                    >
                      <Download className="w-3 h-3" /> JSON
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Preview Tabs */}
      <SkeletonHandoff loading={loading && !gst} skeleton={<StatementSkeleton />}>
      {gst ? (
        <div className="bg-white border border-gray-200">
          <div className="flex flex-wrap items-center gap-1 border-b border-gray-200 px-3 pt-2 bg-gray-50">
            {[
              { id: "gstr3b", label: "GSTR-3B Summary" },
              { id: "gstr1", label: `GSTR-1 (${(gst.gstr1?.b2b_count || 0) + (gst.gstr1?.b2c_count || 0)})` },
              { id: "gstr2b_register", label: `Purchase ITC Register (${gst.gstr2b_register?.invoice_count || 0})` },
              { id: "hsn", label: `HSN Summary (${(gst.gstr1?.hsn_summary || []).length})` },
              { id: "gst_status", label: `GST Status (${gstStatusData?.total || 0})` },
              { id: "reconcile", label: "GSTR-2B Reconciliation" },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setPreviewTab(t.id)}
                className={`px-3 py-2 text-xs font-mono border-b-2 transition-colors ${
                  previewTab === t.id
                    ? "border-[#F97316] text-gray-900 font-bold bg-white"
                    : "border-transparent text-gray-500 hover:text-gray-800"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="p-4">
            {previewTab === "gstr3b" && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div className="border border-gray-200 p-3">
                  <div className="font-mono text-gray-500 text-[10px]">3.1 OUTWARD TAX (SALES)</div>
                  <div className="mt-2 space-y-1 font-mono">
                    <div className="flex justify-between"><span>Taxable:</span><span>{formatINR(gst.gstr3b.outward_taxable)}</span></div>
                    <div className="flex justify-between"><span>CGST:</span><span>{formatINR(gst.gstr3b.output_cgst)}</span></div>
                    <div className="flex justify-between"><span>SGST:</span><span>{formatINR(gst.gstr3b.output_sgst)}</span></div>
                    <div className="flex justify-between"><span>IGST:</span><span>{formatINR(gst.gstr3b.output_igst)}</span></div>
                  </div>
                </div>
                <div className="border border-gray-200 p-3">
                  <div className="font-mono text-gray-500 text-[10px]">4. ELIGIBLE ITC (PURCHASES)</div>
                  <div className="mt-2 space-y-1 font-mono">
                    <div className="flex justify-between"><span>Taxable:</span><span>{formatINR(gst.gstr3b.inward_taxable)}</span></div>
                    <div className="flex justify-between"><span>CGST ITC:</span><span>{formatINR(gst.gstr3b.itc_cgst)}</span></div>
                    <div className="flex justify-between"><span>SGST ITC:</span><span>{formatINR(gst.gstr3b.itc_sgst)}</span></div>
                    <div className="flex justify-between"><span>IGST ITC:</span><span>{formatINR(gst.gstr3b.itc_igst)}</span></div>
                  </div>
                </div>
                <div className="border border-gray-200 p-3 bg-gray-50">
                  <div className="font-mono text-gray-500 text-[10px]">6.1 NET GST PAYABLE</div>
                  <div className="mt-2 space-y-1 font-mono">
                    <div className="flex justify-between"><span>CGST:</span><span>{formatINR(gst.gstr3b.net_payable_cgst)}</span></div>
                    <div className="flex justify-between"><span>SGST:</span><span>{formatINR(gst.gstr3b.net_payable_sgst)}</span></div>
                    <div className="flex justify-between"><span>IGST:</span><span>{formatINR(gst.gstr3b.net_payable_igst)}</span></div>
                    <div className="flex justify-between font-bold border-t border-gray-300 pt-1 mt-1">
                      <span>TOTAL PAYABLE:</span><span>{formatINR(gst.gstr3b.net_total_payable)}</span>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {previewTab === "gstr1" && (
              <div className="overflow-x-auto max-h-96 overflow-y-auto">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 font-mono text-[10px] text-gray-500 border-b border-gray-200">
                    <tr>
                      <th className="p-2 text-left">TYPE</th>
                      <th className="p-2 text-left">INVOICE NO</th>
                      <th className="p-2 text-left">DATE</th>
                      <th className="p-2 text-left">PARTY</th>
                      <th className="p-2 text-left">GSTIN</th>
                      <th className="p-2 text-right">TAXABLE</th>
                      <th className="p-2 text-right">TOTAL</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {[
                      ...(gst.gstr1?.b2b || []).map((r) => ({ ...r, _type: "B2B" })),
                      ...(gst.gstr1?.b2c || []).map((r) => ({ ...r, _type: "B2C" })),
                    ].map((r, i) => (
                      <tr key={i}>
                        <td className="p-2 font-mono">{r._type}</td>
                        <td className="p-2 font-mono">{r.invoice_number}</td>
                        <td className="p-2 font-mono">{formatDateDMY(r.date)}</td>
                        <td className="p-2">{r.party_name}</td>
                        <td className="p-2 font-mono text-gray-500">{r.gstin || "-"}</td>
                        <td className="p-2 text-right font-mono">{formatINR(r.taxable)}</td>
                        <td className="p-2 text-right font-mono font-semibold">{formatINR(r.total)}</td>
                      </tr>
                    ))}
                    {(gst.gstr1?.b2b?.length || 0) + (gst.gstr1?.b2c?.length || 0) === 0 && (
                      <tr><td colSpan={7} className="p-6 text-center text-gray-400">No sales invoices in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {previewTab === "gstr2b_register" && (
              <div className="overflow-x-auto max-h-96 overflow-y-auto">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 font-mono text-[10px] text-gray-500 border-b border-gray-200">
                    <tr>
                      <th className="p-2 text-left">INVOICE NO</th>
                      <th className="p-2 text-left">DATE</th>
                      <th className="p-2 text-left">SUPPLIER</th>
                      <th className="p-2 text-left">GSTIN</th>
                      <th className="p-2 text-right">TAXABLE</th>
                      <th className="p-2 text-right">CGST</th>
                      <th className="p-2 text-right">SGST</th>
                      <th className="p-2 text-right">IGST</th>
                      <th className="p-2 text-right">TOTAL</th>
                      <th className="p-2 text-left">2B RECON STATUS</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(gst.gstr2b_register?.rows || []).map((r, i) => (
                      <tr key={i}>
                        <td className="p-2 font-mono">{r.invoice_number}</td>
                        <td className="p-2 font-mono">{formatDateDMY(r.date)}</td>
                        <td className="p-2">{r.party_name}</td>
                        <td className="p-2 font-mono text-gray-500">{r.gstin || "-"}</td>
                        <td className="p-2 text-right font-mono">{formatINR(r.taxable)}</td>
                        <td className="p-2 text-right font-mono">{formatINR(r.cgst)}</td>
                        <td className="p-2 text-right font-mono">{formatINR(r.sgst)}</td>
                        <td className="p-2 text-right font-mono">{formatINR(r.igst)}</td>
                        <td className="p-2 text-right font-mono font-semibold">{formatINR(r.total)}</td>
                        <td className="p-2">{renderReconBadge(r.invoice_number, true)}</td>
                      </tr>
                    ))}
                    {(gst.gstr2b_register?.rows || []).length === 0 && (
                      <tr><td colSpan={10} className="p-6 text-center text-gray-400">No purchase invoices in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {previewTab === "hsn" && (
              <div className="overflow-x-auto max-h-96 overflow-y-auto">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 font-mono text-[10px] text-gray-500 border-b border-gray-200">
                    <tr>
                      <th className="p-2 text-left">HSN CODE</th>
                      <th className="p-2 text-right">TOTAL QTY</th>
                      <th className="p-2 text-right">TAXABLE VALUE</th>
                      <th className="p-2 text-right">TOTAL TAX</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(gst.gstr1?.hsn_summary || []).map((h, i) => (
                      <tr key={i}>
                        <td className="p-2 font-mono font-semibold">{h.hsn}</td>
                        <td className="p-2 text-right font-mono">{h.qty}</td>
                        <td className="p-2 text-right font-mono">{formatINR(h.taxable)}</td>
                        <td className="p-2 text-right font-mono">{formatINR(h.tax)}</td>
                      </tr>
                    ))}
                    {(gst.gstr1?.hsn_summary || []).length === 0 && (
                      <tr><td colSpan={4} className="p-6 text-center text-gray-400">No HSN data in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {previewTab === "gst_status" && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 bg-gray-50 border border-gray-200 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={singleGstinInput}
                      onChange={(e) => setSingleGstinInput(e.target.value.toUpperCase())}
                      placeholder="Check single 15-digit GSTIN..."
                      className="border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-mono w-56"
                    />
                    <button
                      onClick={() => checkSingleGstin(singleGstinInput)}
                      className="bg-black text-white px-3 py-1.5 text-xs font-mono hover:bg-gray-800"
                    >
                      CHECK ONE
                    </button>
                    {singleGstinResult && (
                      <span className={`text-xs font-mono px-2 py-1 border ${singleGstinResult.valid ? "bg-emerald-50 border-emerald-300 text-emerald-800" : "bg-red-50 border-red-300 text-red-800"}`}>
                        {singleGstinResult.status}: {singleGstinResult.reason} {singleGstinResult.state ? `(${singleGstinResult.state})` : ""}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={gstSearch}
                      onChange={(e) => setGstSearch(e.target.value)}
                      placeholder="Search party / invoice..."
                      className="border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-mono w-44"
                    />
                    <select
                      value={gstStatusFilter}
                      onChange={(e) => setGstStatusFilter(e.target.value)}
                      className="border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-mono"
                    >
                      <option value="ALL">All Status ({gstStatusData?.total || 0})</option>
                      <option value="VALID">Valid GSTIN ({gstStatusData?.valid_count || 0})</option>
                      <option value="MISSING">Missing GSTIN ({gstStatusData?.missing_count || 0})</option>
                      <option value="INVALID">Invalid GSTIN ({gstStatusData?.invalid_count || 0})</option>
                      <option value="SYNCED">Tally Synced ({gstStatusData?.synced_count || 0})</option>
                      <option value="PENDING_SYNC">Pending Tally Sync</option>
                    </select>
                    <button
                      onClick={checkAllGstStatus}
                      disabled={checkingStatus}
                      className="border border-gray-300 bg-white px-3 py-1.5 text-xs font-mono hover:bg-gray-100"
                    >
                      {checkingStatus ? "CHECKING..." : "CHECK ALL"}
                    </button>
                    <button
                      onClick={exportGstStatusExcel}
                      className="border border-gray-300 bg-white px-3 py-1.5 text-xs font-mono flex items-center gap-1 hover:bg-gray-100"
                    >
                      <Download className="w-3.5 h-3.5" /> EXCEL
                    </button>
                  </div>
                </div>

                <div className="overflow-x-auto max-h-96 overflow-y-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-gray-50 font-mono text-[10px] text-gray-500 border-b border-gray-200">
                      <tr>
                        <th className="p-2 text-left">TYPE</th>
                        <th className="p-2 text-left">INVOICE</th>
                        <th className="p-2 text-left">DATE</th>
                        <th className="p-2 text-left">PARTY</th>
                        <th className="p-2 text-left">GSTIN</th>
                        <th className="p-2 text-left">GST STATUS</th>
                        <th className="p-2 text-left">2B RECON</th>
                        <th className="p-2 text-left">TALLY</th>
                        <th className="p-2 text-right">TOTAL</th>
                        <th className="p-2 text-right">ACTION</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {(gstStatusData?.rows || [])
                        .filter((r) => {
                          if (gstStatusFilter === "VALID" && !r.gst_valid) return false;
                          if (gstStatusFilter === "MISSING" && r.gst_status !== "MISSING") return false;
                          if (gstStatusFilter === "INVALID" && (r.gst_valid || r.gst_status === "MISSING")) return false;
                          if (gstStatusFilter === "SYNCED" && !r.tally_synced) return false;
                          if (gstStatusFilter === "PENDING_SYNC" && r.tally_synced) return false;
                          const q = gstSearch.trim().toLowerCase();
                          if (q && !r.party_name.toLowerCase().includes(q) && !r.gstin.toLowerCase().includes(q) && !r.invoice_number.toLowerCase().includes(q)) return false;
                          return true;
                        })
                        .map((r, i) => (
                          <tr key={i}>
                            <td className="p-2 font-mono">{r.category}</td>
                            <td className="p-2 font-mono">{r.invoice_number}</td>
                            <td className="p-2 font-mono">{formatDateDMY(r.date)}</td>
                            <td className="p-2">{r.party_name}</td>
                            <td className="p-2 font-mono">{r.gstin || "-"}</td>
                            <td className="p-2 font-mono">
                              <span className={`px-1.5 py-0.5 text-[10px] border ${
                                r.gst_valid ? "bg-emerald-50 border-emerald-300 text-emerald-800" :
                                r.gst_status === "MISSING" ? "bg-amber-50 border-amber-300 text-amber-800" :
                                "bg-red-50 border-red-300 text-red-800"
                              }`}>
                                {r.gst_status}{r.state ? ` (${r.state})` : ""}
                              </span>
                            </td>
                            <td className="p-2">{renderReconBadge(r.invoice_number, r.category === "PURCHASE")}</td>
                            <td className="p-2 font-mono">{r.tally_synced ? "SYNCED" : "PENDING"}</td>
                            <td className="p-2 text-right font-mono">{formatINR(r.total)}</td>
                            <td className="p-2 text-right">
                              <button
                                onClick={() => {
                                  setSingleGstinInput(r.gstin || "");
                                  checkSingleGstin(r.gstin || "");
                                }}
                                className="border border-gray-300 px-2 py-0.5 text-[10px] font-mono hover:bg-gray-100"
                              >
                                CHECK
                              </button>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {previewTab === "reconcile" && (
              !reconData ? (
                <div className="p-8 text-center space-y-2 border border-dashed border-gray-300">
                  <div className="text-sm font-semibold text-gray-800">Upload your GST Portal GSTR-2B file (.xlsx or .json)</div>
                  <div className="text-xs text-gray-500">Compare portal invoices against your Books/Tally purchases to find mismatches and missing ITC.</div>
                  <label className="inline-flex cursor-pointer bg-black text-white px-4 py-2 text-xs font-mono items-center gap-1.5 hover:bg-gray-800 mt-2">
                    <Upload className="w-3.5 h-3.5" />
                    {reconciling ? "RECONCILING..." : "SELECT GSTR-2B FILE"}
                    <input type="file" accept=".xlsx,.json" onChange={handlePortalGstr2bUpload} className="hidden" />
                  </label>
                </div>
              ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5 text-xs font-mono">
                    {[
                      { id: "ALL", label: `All (${(reconData.matched?.length || 0) + (reconData.amount_mismatch?.length || 0) + (reconData.missing_in_books?.length || 0) + (reconData.missing_in_gstr2b?.length || 0)})`, cls: "border-gray-300" },
                      { id: "RECONCILED", label: `Reconciled: ${reconData.matched?.length || 0}`, cls: "border-emerald-300 text-emerald-700 bg-emerald-50" },
                      { id: "MISMATCH", label: `Mismatch: ${reconData.amount_mismatch?.length || 0}`, cls: "border-amber-300 text-amber-700 bg-amber-50" },
                      { id: "MISSING_BOOKS", label: `Missing in Books: ${reconData.missing_in_books?.length || 0}`, cls: "border-red-300 text-red-700 bg-red-50" },
                      { id: "MISSING_2B", label: `Missing in 2B: ${reconData.missing_in_gstr2b?.length || 0}`, cls: "border-blue-300 text-blue-700 bg-blue-50" },
                    ].map((pill) => (
                      <button
                        key={pill.id}
                        type="button"
                        onClick={() => setReconFilter(pill.id)}
                        className={`border px-2.5 py-1 font-bold transition-colors ${pill.cls} ${reconFilter === pill.id ? "ring-1 ring-black" : "opacity-80 hover:opacity-100"}`}
                      >
                        {pill.label}
                      </button>
                    ))}
                  </div>
                  <button
                    onClick={downloadReconcileExcel}
                    className="border border-gray-300 px-3 py-1.5 text-xs font-mono flex items-center gap-1.5 hover:bg-gray-50"
                  >
                    <Download className="w-3.5 h-3.5" /> EXPORT RECONCILIATION EXCEL
                  </button>
                </div>
                <div className="overflow-x-auto max-h-80 overflow-y-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-gray-50 font-mono text-[10px] text-gray-500 border-b border-gray-200">
                      <tr>
                        <th className="p-2 text-left">STATUS</th>
                        <th className="p-2 text-left">INVOICE NO</th>
                        <th className="p-2 text-left">VENDOR</th>
                        <th className="p-2 text-right">PORTAL (₹)</th>
                        <th className="p-2 text-right">BOOKS (₹)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {(reconFilter === "ALL" || reconFilter === "RECONCILED") && (reconData.matched || []).map((r, i) => (
                        <tr key={`ok-${i}`} className="bg-emerald-50/40">
                          <td className="p-2 font-mono text-emerald-700 font-bold">RECONCILED</td>
                          <td className="p-2 font-mono">{r.invoice_number}</td>
                          <td className="p-2">{r.vendor_name}</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.portal_amount)}</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.books_amount)}</td>
                        </tr>
                      ))}
                      {(reconFilter === "ALL" || reconFilter === "MISMATCH") && (reconData.amount_mismatch || []).map((r, i) => (
                        <tr key={`mm-${i}`} className="bg-amber-50/40">
                          <td className="p-2 font-mono text-amber-700 font-bold">MISMATCH</td>
                          <td className="p-2 font-mono">{r.invoice_number}</td>
                          <td className="p-2">{r.vendor_name}</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.portal_amount)}</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.books_amount)}</td>
                        </tr>
                      ))}
                      {(reconFilter === "ALL" || reconFilter === "MISSING_BOOKS") && (reconData.missing_in_books || []).map((r, i) => (
                        <tr key={`mb-${i}`} className="bg-red-50/40">
                          <td className="p-2 font-mono text-red-700 font-bold">MISSING IN BOOKS</td>
                          <td className="p-2 font-mono">{r.invoice_number}</td>
                          <td className="p-2">{r.vendor_name}</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.amount)}</td>
                          <td className="p-2 text-right font-mono">-</td>
                        </tr>
                      ))}
                      {(reconFilter === "ALL" || reconFilter === "MISSING_2B") && (reconData.missing_in_gstr2b || []).map((r, i) => (
                        <tr key={`m2-${i}`} className="bg-blue-50/40">
                          <td className="p-2 font-mono text-blue-700 font-bold">MISSING IN 2B</td>
                          <td className="p-2 font-mono">{r.invoice_number}</td>
                          <td className="p-2">{r.vendor_name}</td>
                          <td className="p-2 text-right font-mono">-</td>
                          <td className="p-2 text-right font-mono">{formatINR(r.books_amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              )
            )}
          </div>
        </div>
      ) : null}
      </SkeletonHandoff>
    </div>
  );
}
