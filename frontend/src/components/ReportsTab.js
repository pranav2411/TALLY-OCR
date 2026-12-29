"use client";
import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileUp, RefreshCw } from "lucide-react";
import { apiFetch, formatDateDMY, formatINR, triggerFileDownload } from "@/lib/api";
import SearchableInput from "@/components/SearchableInput";
import DateInput from "@/components/DateInput";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function ReportsTab() {
  const { showAlert, showToast } = useUiDialog();
  const today = new Date().toISOString().slice(0, 10);
  const monthStart = `${today.slice(0, 7)}-01`;
  const nowDate = new Date();
  const fyStartYear = nowDate.getMonth() >= 3 ? nowDate.getFullYear() : nowDate.getFullYear() - 1;
  const fyStart = `${fyStartYear}-04-01`;

  const [fromDate, setFromDate] = useState(monthStart);
  const [toDate, setToDate] = useState(today);
  const [ledgerFrom, setLedgerFrom] = useState(fyStart);
  const [ledgerTo, setLedgerTo] = useState(today);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [gstr2b, setGstr2b] = useState(null);
  const [reconciling, setReconciling] = useState(false);

  const [ledgers, setLedgers] = useState([]);
  const [selectedLedger, setSelectedLedger] = useState("");
  const [ledgerGroup, setLedgerGroup] = useState("all");
  const [ledgerData, setLedgerData] = useState(null);
  const [loadingLedger, setLoadingLedger] = useState(false);
  const [downloadingAllLedgers, setDownloadingAllLedgers] = useState(false);
  const [includeEmptyLedgers, setIncludeEmptyLedgers] = useState(false);
  const [ledgerError, setLedgerError] = useState("");

  const [stockItems, setStockItems] = useState([]);
  const [selectedItem, setSelectedItem] = useState("");
  const [itemFrom, setItemFrom] = useState(fyStart);
  const [itemTo, setItemTo] = useState(today);
  const [itemData, setItemData] = useState(null);
  const [loadingItem, setLoadingItem] = useState(false);
  const [downloadingAllItems, setDownloadingAllItems] = useState(false);
  const [includeEmptyItems, setIncludeEmptyItems] = useState(false);
  const [itemError, setItemError] = useState("");

  async function loadReport(f = fromDate, t = toDate) {
    setLoading(true);
    try {
      const res = await apiFetch(
        `/api/reports/summary?from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`
      );
      setReport(res);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadReport();
    apiFetch("/api/tally/ledgers")
      .then((res) => setLedgers(res.ledgers || []))
      .catch(() => {});
    apiFetch("/api/stock?search=&group=all&low_only=false")
      .then((res) => setStockItems(res.items || []))
      .catch(() => {});
  }, []);

  async function loadLedgerStatement(name = selectedLedger, f = ledgerFrom, t = ledgerTo) {
    if (!name.trim()) return;
    setLoadingLedger(true);
    setLedgerError("");
    try {
      const res = await apiFetch(
        `/api/reports/ledger-statement?ledger_name=${encodeURIComponent(name.trim())}&from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`
      );
      setLedgerData(res);
    } catch (err) {
      setLedgerError(err.message);
      setLedgerData(null);
    } finally {
      setLoadingLedger(false);
    }
  }

  async function loadItemStatement(name = selectedItem, f = itemFrom, t = itemTo) {
    if (!name.trim()) return;
    setLoadingItem(true);
    setItemError("");
    try {
      const res = await apiFetch(
        `/api/reports/item-statement?item_name=${encodeURIComponent(name.trim())}&from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`
      );
      setItemData(res);
    } catch (err) {
      setItemError(err.message);
      setItemData(null);
    } finally {
      setLoadingItem(false);
    }
  }

  async function downloadReportFile(path, fallbackName, setErr, setBusy) {
    const base = process.env.NEXT_PUBLIC_API_URL || "";
    if (setErr) setErr("");
    if (setBusy) setBusy(true);
    try {
      const res = await fetch(`${base}${path}`);
      if (!res.ok) {
        let msg = `Download failed (${res.status})`;
        try {
          const j = await res.json();
          msg = j.detail || j.message || msg;
        } catch {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const cd = res.headers.get("content-disposition") || "";
      const m = cd.match(/filename="?([^"]+)"?/i);
      const fname = m ? m[1] : fallbackName;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`Saved ${fname} to Downloads`);
    } catch (err) {
      if (setErr) setErr(err.message);
      else showAlert(err.message, "Download Failed");
    } finally {
      if (setBusy) setBusy(false);
    }
  }

  function applyPreset(preset) {
    const now = new Date();
    let f = monthStart;
    let t = today;
    if (preset === "today") {
      f = today;
      t = today;
    } else if (preset === "last_month") {
      const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1);
      const prevEnd = new Date(now.getFullYear(), now.getMonth(), 0);
      f = prev.toISOString().slice(0, 10);
      t = prevEnd.toISOString().slice(0, 10);
    } else if (preset === "fy") {
      const fyStartYear = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
      f = `${fyStartYear}-04-01`;
      t = today;
    }
    setFromDate(f);
    setToDate(t);
    loadReport(f, t);
  }

  async function handleDownloadPdf() {
    try {
      await triggerFileDownload(
        `/api/reports/pdf?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
        `Summary_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.pdf`
      );
    } catch (err) {
      showAlert(err.message, "Download Failed");
    }
  }

  async function handleDownloadExcel() {
    try {
      await triggerFileDownload(
        `/api/reports/excel?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
        `Summary_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`
      );
    } catch (err) {
      showAlert(err.message, "Download Failed");
    }
  }

  async function handleDownloadGstr1() {
    try {
      await triggerFileDownload(
        `/api/reports/gstr1?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
        `GSTR1_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.json`
      );
    } catch (err) {
      showAlert(err.message, "Download Failed");
    }
  }

  async function handleGstr2bUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setReconciling(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/reports/gstr2b-reconcile", { method: "POST", body: fd });
      setGstr2b(res);
      showToast(`Reconciled ${res.portal_count || 0} GSTR-2B invoices`);
    } catch (err) {
      showAlert(err.message, "GSTR-2B Reconciliation Error");
    } finally {
      setReconciling(false);
    }
  }

  return (
    <div className="space-y-6 pb-16">
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Tally Analytics</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">
              Overall Tally Report (Purchases, Sales, GST &amp; Orders)
            </h3>
            {report && (
              <p className="font-mono text-[11px] text-muted">
                Company: <strong className="text-foreground">{report.company}</strong> · Source:{" "}
                <strong className={report.source === "TALLY_LIVE" ? "text-emerald-700" : "text-accent"}>
                  {report.source}
                </strong>
              </p>
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              onClick={handleDownloadPdf}
              className="inline-flex items-center gap-2 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent"
            >
              <Download className="h-3.5 w-3.5" />
              PDF (Report_{formatDateDMY(fromDate)}_to_{formatDateDMY(toDate)}.pdf)
            </button>
            <button
              onClick={handleDownloadExcel}
              className="inline-flex items-center gap-1.5 border border-foreground bg-surface px-3 py-2 font-mono text-xs font-medium text-foreground hover:bg-foreground hover:text-surface"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL (.xlsx)
            </button>
            <button
              onClick={handleDownloadGstr1}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs font-medium text-foreground hover:border-foreground"
            >
              <Download className="h-3.5 w-3.5" /> GSTR-1 JSON
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">From Date</label>
            <DateInput
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">To Date</label>
            <DateInput
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <button
            onClick={() => loadReport()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 border border-foreground bg-surface px-3 py-1.5 font-mono text-xs font-medium text-foreground hover:bg-foreground hover:text-surface"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "LOADING..." : "FETCH REPORT"}
          </button>

          <div className="flex flex-wrap gap-1.5 ml-auto">
            {[
              { id: "today", label: "Today" },
              { id: "month", label: "This Month" },
              { id: "last_month", label: "Last Month" },
              { id: "fy", label: "This FY" },
            ].map((p) => (
              <button
                key={p.id}
                onClick={() => applyPreset(p.id)}
                className="border border-border bg-background px-2.5 py-1.5 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {report?.warning && (
          <div className="mt-3 border border-accent/40 bg-accent/5 px-3 py-2 font-mono text-xs text-accent">
            {report.warning}
          </div>
        )}
      </div>

      {report && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="border border-border bg-surface p-5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Total Purchases ({report.purchase.count})</div>
              <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{formatINR(report.purchase.grand_total)}</div>
              <div className="mt-1 font-mono text-xs text-muted">Input GST: {formatINR(report.purchase.gst_total)}</div>
            </div>
            <div className="border border-border bg-surface p-5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Total Sales ({report.sales.count})</div>
              <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{formatINR(report.sales.grand_total)}</div>
              <div className="mt-1 font-mono text-xs text-muted">Output GST: {formatINR(report.sales.gst_total)}</div>
            </div>
            <div className="border border-border bg-surface p-5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-accent">Net GST (Output - Input)</div>
              <div className="mt-2 font-mono text-2xl font-semibold text-accent">{formatINR(report.gst_summary.net_gst_payable)}</div>
              <div className="mt-1 font-mono text-xs text-muted">
                Out {formatINR(report.gst_summary.output_gst)} · In {formatINR(report.gst_summary.input_gst)}
              </div>
            </div>
            <div className="border border-border bg-surface p-5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Orders (PO / SO)</div>
              <div className="mt-2 font-mono text-sm font-semibold text-foreground">
                PO: {report.purchase_orders.count} ({formatINR(report.purchase_orders.grand_total)})
              </div>
              <div className="mt-1 font-mono text-sm font-semibold text-foreground">
                SO: {report.sales_orders.count} ({formatINR(report.sales_orders.grand_total)})
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="border border-border bg-surface p-5">
              <h4 className="border-b border-border pb-2 font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                Sales Vouchers ({report.sales.vouchers.length})
              </h4>
              <div className="mt-3 max-h-80 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                    <tr>
                      <th className="px-2.5 py-1.5">Date</th>
                      <th className="px-2.5 py-1.5">No.</th>
                      <th className="px-2.5 py-1.5">Party</th>
                      <th className="px-2.5 py-1.5 text-right">GST</th>
                      <th className="px-2.5 py-1.5 text-right">Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.sales.vouchers.map((v, idx) => (
                      <tr key={idx}>
                        <td className="px-2.5 py-1.5 font-mono text-muted">{formatDateDMY(v.date)}</td>
                        <td className="px-2.5 py-1.5 font-mono font-semibold">{v.voucher_number}</td>
                        <td className="px-2.5 py-1.5">{v.party_name}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono">{formatINR(v.gst_amount)}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(v.grand_total)}</td>
                      </tr>
                    ))}
                    {!report.sales.vouchers.length && (
                      <tr><td colSpan={5} className="py-6 text-center font-mono text-muted">No sales vouchers in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="border border-border bg-surface p-5">
              <h4 className="border-b border-border pb-2 font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                Purchase Vouchers ({report.purchase.vouchers.length})
              </h4>
              <div className="mt-3 max-h-80 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                    <tr>
                      <th className="px-2.5 py-1.5">Date</th>
                      <th className="px-2.5 py-1.5">No.</th>
                      <th className="px-2.5 py-1.5">Party</th>
                      <th className="px-2.5 py-1.5 text-right">GST</th>
                      <th className="px-2.5 py-1.5 text-right">Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.purchase.vouchers.map((v, idx) => (
                      <tr key={idx}>
                        <td className="px-2.5 py-1.5 font-mono text-muted">{formatDateDMY(v.date)}</td>
                        <td className="px-2.5 py-1.5 font-mono font-semibold">{v.voucher_number}</td>
                        <td className="px-2.5 py-1.5">{v.party_name}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono">{formatINR(v.gst_amount)}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(v.grand_total)}</td>
                      </tr>
                    ))}
                    {!report.purchase.vouchers.length && (
                      <tr><td colSpan={5} className="py-6 text-center font-mono text-muted">No purchase vouchers in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* GSTR-2B Reconciliation */}
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">GST Compliance</span>
            <h3 className="text-base font-semibold text-foreground">GSTR-2B Reconciliation (Catch Missing ITC)</h3>
            <p className="font-mono text-xs text-muted">Upload GSTR-2B `.xlsx` or `.json` from the GST Portal to match against your Purchase Invoices.</p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface hover:bg-accent">
            <FileUp className="h-3.5 w-3.5" />
            {reconciling ? "MATCHING..." : "UPLOAD GSTR-2B (.xlsx / .json)"}
            <input type="file" accept=".xlsx,.json" onChange={handleGstr2bUpload} className="hidden" />
          </label>
        </div>

        {gstr2b && (
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-mono text-xs">
              <div className="border border-emerald-300 bg-emerald-50 p-3">
                <div className="text-[10px] text-emerald-800 uppercase">Matched</div>
                <div className="mt-1 text-lg font-bold text-emerald-900">{gstr2b.matched.length}</div>
              </div>
              <div className="border border-amber-300 bg-amber-50 p-3">
                <div className="text-[10px] text-amber-800 uppercase">Amount Mismatch</div>
                <div className="mt-1 text-lg font-bold text-amber-900">{gstr2b.amount_mismatch.length}</div>
              </div>
              <div className="border border-accent/40 bg-accent/5 p-3">
                <div className="text-[10px] text-accent uppercase">Missing in Books</div>
                <div className="mt-1 text-lg font-bold text-accent">{gstr2b.missing_in_books.length}</div>
              </div>
              <div className="border border-border bg-background p-3">
                <div className="text-[10px] text-muted uppercase">Missing in GSTR-2B</div>
                <div className="mt-1 text-lg font-bold text-foreground">{gstr2b.missing_in_gstr2b.length}</div>
              </div>
            </div>

            {(gstr2b.amount_mismatch.length > 0 || gstr2b.missing_in_books.length > 0 || gstr2b.missing_in_gstr2b.length > 0) && (
              <div className="overflow-x-auto border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                    <tr>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Invoice #</th>
                      <th className="px-3 py-2">Vendor</th>
                      <th className="px-3 py-2 text-right">Portal Amt</th>
                      <th className="px-3 py-2 text-right">Books Amt</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {gstr2b.amount_mismatch.map((m, i) => (
                      <tr key={`mm-${i}`}>
                        <td className="px-3 py-2 font-mono text-amber-700 font-semibold">MISMATCH</td>
                        <td className="px-3 py-2 font-mono">{m.invoice_number}</td>
                        <td className="px-3 py-2">{m.vendor_name}</td>
                        <td className="px-3 py-2 text-right font-mono">{formatINR(m.portal_amount)}</td>
                        <td className="px-3 py-2 text-right font-mono">{formatINR(m.books_amount)}</td>
                      </tr>
                    ))}
                    {gstr2b.missing_in_books.map((m, i) => (
                      <tr key={`mb-${i}`}>
                        <td className="px-3 py-2 font-mono text-accent font-semibold">MISSING IN BOOKS</td>
                        <td className="px-3 py-2 font-mono">{m.invoice_number}</td>
                        <td className="px-3 py-2">{m.vendor_name}</td>
                        <td className="px-3 py-2 text-right font-mono">{formatINR(m.amount)}</td>
                        <td className="px-3 py-2 text-right font-mono">-</td>
                      </tr>
                    ))}
                    {gstr2b.missing_in_gstr2b.map((m, i) => (
                      <tr key={`mg-${i}`}>
                        <td className="px-3 py-2 font-mono text-muted font-semibold">NOT IN GSTR-2B</td>
                        <td className="px-3 py-2 font-mono">{m.invoice_number}</td>
                        <td className="px-3 py-2">{m.vendor_name}</td>
                        <td className="px-3 py-2 text-right font-mono">-</td>
                        <td className="px-3 py-2 text-right font-mono">{formatINR(m.books_amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Individual Ledger Account Summary / Statement */}
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Party / Account Ledger</span>
            <h3 className="text-base font-semibold text-foreground">Individual Ledger Summary &amp; Statement</h3>
            <p className="font-mono text-xs text-muted">
              Search any Customer, Vendor, Bank, Cash, or Expense ledger in Tally for {formatDateDMY(ledgerFrom)} to {formatDateDMY(ledgerTo)}.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={ledgerGroup}
              onChange={(e) => setLedgerGroup(e.target.value)}
              className="border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
            >
              <option value="all">All Ledgers</option>
              <option value="Sundry Debtors">Sundry Debtors (Customers)</option>
              <option value="Sundry Creditors">Sundry Creditors (Vendors)</option>
              <option value="Bank Accounts">Bank Accounts</option>
              <option value="Indirect Expenses">Indirect Expenses</option>
            </select>
            <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={includeEmptyLedgers}
                onChange={(e) => setIncludeEmptyLedgers(e.target.checked)}
                className="h-3.5 w-3.5 accent-foreground"
              />
              <span>Include 0-activity</span>
            </label>
            <button
              type="button"
              disabled={downloadingAllLedgers}
              onClick={() =>
                downloadReportFile(
                  `/api/reports/all-ledgers/excel?from_date=${encodeURIComponent(ledgerFrom)}&to_date=${encodeURIComponent(ledgerTo)}&group=${encodeURIComponent(ledgerGroup)}&include_empty=${includeEmptyLedgers}`,
                  `All_Ledgers_${ledgerFrom}_to_${ledgerTo}.xlsx`,
                  setLedgerError,
                  setDownloadingAllLedgers
                )
              }
              className="inline-flex items-center gap-1.5 border border-accent bg-accent/10 px-3 py-1.5 font-mono text-xs font-medium text-accent hover:bg-accent hover:text-surface disabled:opacity-60"
            >
              {downloadingAllLedgers ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FileSpreadsheet className="h-3.5 w-3.5" />
              )}
              {downloadingAllLedgers ? "EXPORTING EXCEL..." : "ALL LEDGERS EXCEL"}
            </button>
            {ledgerData && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    downloadReportFile(
                      `/api/reports/ledger-statement/pdf?ledger_name=${encodeURIComponent(ledgerData.ledger_name)}&from_date=${encodeURIComponent(ledgerFrom)}&to_date=${encodeURIComponent(ledgerTo)}`,
                      `Ledger_${ledgerData.ledger_name}.pdf`,
                      setLedgerError
                    )
                  }
                  className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-xs font-medium text-surface hover:bg-accent"
                >
                  <Download className="h-3.5 w-3.5" /> LEDGER PDF
                </button>
                <button
                  type="button"
                  onClick={() =>
                    downloadReportFile(
                      `/api/reports/ledger-statement/excel?ledger_name=${encodeURIComponent(ledgerData.ledger_name)}&from_date=${encodeURIComponent(ledgerFrom)}&to_date=${encodeURIComponent(ledgerTo)}`,
                      `Ledger_${ledgerData.ledger_name}.xlsx`,
                      setLedgerError
                    )
                  }
                  className="inline-flex items-center gap-1.5 border border-foreground bg-surface px-3 py-1.5 font-mono text-xs font-medium text-foreground hover:bg-foreground hover:text-surface"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" /> LEDGER EXCEL
                </button>
              </>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[240px]">
            <div className="flex items-center justify-between">
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
                Search &amp; Select Tally Ledger ({ledgers.length} loaded)
              </label>
              {ledgers.length === 0 && (
                <button
                  type="button"
                  onClick={() => {
                    apiFetch("/api/tally/ledgers")
                      .then((res) => setLedgers(res.ledgers || []))
                      .catch(() => {});
                  }}
                  className="font-mono text-[10px] uppercase text-accent underline hover:text-foreground"
                >
                  Reload Ledgers
                </button>
              )}
            </div>
            <div className="mt-1">
              <SearchableInput
                value={selectedLedger}
                onChange={(val) => setSelectedLedger(val)}
                onSelect={(opt) => {
                  const name = opt.value || opt.name || "";
                  setSelectedLedger(name);
                  loadLedgerStatement(name, ledgerFrom, ledgerTo);
                }}
                options={ledgers.map((l) => ({
                  value: l.name,
                  label: l.name,
                  meta: l.parent || "Ledger",
                }))}
                placeholder="Type customer, vendor, bank, or expense ledger..."
                className="w-full border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-foreground focus:outline-none"
              />
            </div>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">From</label>
            <DateInput
              value={ledgerFrom}
              onChange={(e) => setLedgerFrom(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">To</label>
            <DateInput
              value={ledgerTo}
              onChange={(e) => setLedgerTo(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
          </div>
          <button
            type="button"
            onClick={() => {
              setLedgerFrom(fyStart);
              setLedgerTo(today);
              if (selectedLedger.trim()) loadLedgerStatement(selectedLedger, fyStart, today);
            }}
            className="border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground hover:border-foreground"
          >
            This FY
          </button>
          <button
            type="button"
            onClick={() => loadLedgerStatement(selectedLedger, ledgerFrom, ledgerTo)}
            disabled={loadingLedger || !selectedLedger.trim()}
            className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface hover:bg-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingLedger ? "animate-spin" : ""}`} />
            {loadingLedger ? "LOADING..." : "FETCH LEDGER REPORT"}
          </button>
        </div>

        {ledgerError && (
          <div className="mt-3 border border-accent/40 bg-accent/5 px-3 py-2 font-mono text-xs text-accent">
            {ledgerError}
          </div>
        )}

        {ledgerData && (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border border-border bg-background px-3 py-2 font-mono text-xs">
              <div>
                <strong className="text-foreground">{ledgerData.ledger_name}</strong>
                {ledgerData.parent && <span className="text-muted"> · {ledgerData.parent}</span>}
                {ledgerData.gstin && <span className="text-muted"> · GSTIN: {ledgerData.gstin}</span>}
                {ledgerData.phone && <span className="text-muted"> · Ph: {ledgerData.phone}</span>}
                {ledgerData.email && <span className="text-muted"> · {ledgerData.email}</span>}
              </div>
              <span className="text-muted">{ledgerData.entries.length} voucher(s)</span>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-mono text-xs">
              <div className="border border-border bg-background p-3">
                <div className="text-[10px] uppercase text-muted">Opening Balance</div>
                <div className="mt-1 text-base font-bold text-foreground">
                  {formatINR(ledgerData.opening_abs)} {ledgerData.opening_type}
                </div>
              </div>
              <div className="border border-border bg-background p-3">
                <div className="text-[10px] uppercase text-muted">Total Debit (Dr)</div>
                <div className="mt-1 text-base font-bold text-foreground">{formatINR(ledgerData.total_debit)}</div>
              </div>
              <div className="border border-border bg-background p-3">
                <div className="text-[10px] uppercase text-muted">Total Credit (Cr)</div>
                <div className="mt-1 text-base font-bold text-foreground">{formatINR(ledgerData.total_credit)}</div>
              </div>
              <div className="border border-accent/40 bg-accent/5 p-3">
                <div className="text-[10px] uppercase text-accent">Closing Balance</div>
                <div className="mt-1 text-base font-bold text-accent">
                  {formatINR(ledgerData.closing_abs)} {ledgerData.closing_type}
                </div>
              </div>
            </div>

            <div className="max-h-96 overflow-auto border border-border">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-2.5 py-2">Date</th>
                    <th className="px-2.5 py-2">Voucher #</th>
                    <th className="px-2.5 py-2">Type</th>
                    <th className="px-2.5 py-2">Particulars</th>
                    <th className="px-2.5 py-2 text-right">Debit (Dr)</th>
                    <th className="px-2.5 py-2 text-right">Credit (Cr)</th>
                    <th className="px-2.5 py-2 text-right">Balance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {ledgerData.entries.map((e, idx) => (
                    <tr key={idx} className="hover:bg-background">
                      <td className="px-2.5 py-1.5 font-mono text-muted">{formatDateDMY(e.date)}</td>
                      <td className="px-2.5 py-1.5 font-mono font-semibold">{e.voucher_number || "-"}</td>
                      <td className="px-2.5 py-1.5 font-mono text-[11px]">{e.voucher_type}</td>
                      <td className="px-2.5 py-1.5">
                        <div>{e.particulars}</div>
                        {e.narration && <div className="text-[10px] text-muted">{e.narration}</div>}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">{e.debit ? formatINR(e.debit) : "-"}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono">{e.credit ? formatINR(e.credit) : "-"}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-semibold">
                        {formatINR(e.balance)} {e.balance_type}
                      </td>
                    </tr>
                  ))}
                  {!ledgerData.entries.length && (
                    <tr>
                      <td colSpan={7} className="py-6 text-center font-mono text-muted">
                        No transactions for {ledgerData.ledger_name} between {formatDateDMY(ledgerFrom)} and {formatDateDMY(ledgerTo)}.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Individual Stock Item Movement & History Report */}
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Inventory / Stock Item</span>
            <h3 className="text-base font-semibold text-foreground">Individual Stock Item Movement &amp; History Report</h3>
            <p className="font-mono text-xs text-muted">
              Track when an item was stocked in (purchased), sold to whom, qty, rate, and running balance for {formatDateDMY(itemFrom)} to {formatDateDMY(itemTo)}.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={includeEmptyItems}
                onChange={(e) => setIncludeEmptyItems(e.target.checked)}
                className="h-3.5 w-3.5 accent-foreground"
              />
              <span>Include 0-movement</span>
            </label>
            <button
              type="button"
              disabled={downloadingAllItems}
              onClick={() =>
                downloadReportFile(
                  `/api/reports/all-items/excel?from_date=${encodeURIComponent(itemFrom)}&to_date=${encodeURIComponent(itemTo)}&include_empty=${includeEmptyItems}`,
                  `All_Stock_Items_${itemFrom}_to_${itemTo}.xlsx`,
                  setItemError,
                  setDownloadingAllItems
                )
              }
              className="inline-flex items-center gap-1.5 border border-accent bg-accent/10 px-3 py-1.5 font-mono text-xs font-medium text-accent hover:bg-accent hover:text-surface disabled:opacity-60"
            >
              {downloadingAllItems ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FileSpreadsheet className="h-3.5 w-3.5" />
              )}
              {downloadingAllItems ? "EXPORTING EXCEL..." : "ALL ITEMS EXCEL"}
            </button>
            {itemData && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    downloadReportFile(
                      `/api/reports/item-statement/pdf?item_name=${encodeURIComponent(itemData.item_name)}&from_date=${encodeURIComponent(itemFrom)}&to_date=${encodeURIComponent(itemTo)}`,
                      `Item_${itemData.item_name}.pdf`,
                      setItemError
                    )
                  }
                  className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-xs font-medium text-surface hover:bg-accent"
                >
                  <Download className="h-3.5 w-3.5" /> ITEM PDF
                </button>
                <button
                  type="button"
                  onClick={() =>
                    downloadReportFile(
                      `/api/reports/item-statement/excel?item_name=${encodeURIComponent(itemData.item_name)}&from_date=${encodeURIComponent(itemFrom)}&to_date=${encodeURIComponent(itemTo)}`,
                      `Item_${itemData.item_name}.xlsx`,
                      setItemError
                    )
                  }
                  className="inline-flex items-center gap-1.5 border border-foreground bg-surface px-3 py-1.5 font-mono text-xs font-medium text-foreground hover:bg-foreground hover:text-surface"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" /> ITEM EXCEL
                </button>
              </>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[240px]">
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
              Search &amp; Select Stock Item ({stockItems.length} loaded)
            </label>
            <div className="mt-1">
              <SearchableInput
                value={selectedItem}
                onChange={(val) => setSelectedItem(val)}
                onSelect={(opt) => {
                  const name = opt.value || opt.name || "";
                  setSelectedItem(name);
                  loadItemStatement(name, itemFrom, itemTo);
                }}
                options={stockItems.map((it) => ({
                  value: it.name,
                  label: it.name,
                  meta: `${(it.stock_group || "Stock").replace(/&#4;\s*/g, "")} · ${it.stock_quantity ?? it.current_qty ?? 0} ${it.unit || "pcs"}`,
                }))}
                placeholder="Type stock item name..."
                className="w-full border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-foreground focus:outline-none"
              />
            </div>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">From</label>
            <DateInput
              value={itemFrom}
              onChange={(e) => setItemFrom(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">To</label>
            <DateInput
              value={itemTo}
              onChange={(e) => setItemTo(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
          </div>
          <button
            type="button"
            onClick={() => {
              setItemFrom(fyStart);
              setItemTo(today);
              if (selectedItem.trim()) loadItemStatement(selectedItem, fyStart, today);
            }}
            className="border border-border bg-background px-2.5 py-2 font-mono text-xs text-foreground hover:border-foreground"
          >
            This FY
          </button>
          <button
            type="button"
            onClick={() => loadItemStatement(selectedItem, itemFrom, itemTo)}
            disabled={loadingItem || !selectedItem.trim()}
            className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface hover:bg-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingItem ? "animate-spin" : ""}`} />
            {loadingItem ? "LOADING..." : "FETCH ITEM REPORT"}
          </button>
        </div>

        {itemError && (
          <div className="mt-3 border border-accent/40 bg-accent/5 px-3 py-2 font-mono text-xs text-accent">
            {itemError}
          </div>
        )}

        {itemData && (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border border-border bg-background px-3 py-2 font-mono text-xs">
              <div>
                <strong className="text-foreground">{itemData.item_name}</strong>
                {itemData.parent && <span className="text-muted"> · {itemData.parent}</span>}
                {itemData.category && <span className="text-muted"> · {itemData.category}</span>}
                <span className="text-muted"> · Unit: {itemData.unit}</span>
              </div>
              <span className="text-muted">{itemData.entries.length} movement(s)</span>
            </div>

            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="border border-border bg-background p-3">
                <div className="font-mono text-[10px] uppercase text-muted">Opening Stock</div>
                <div className="mt-1 text-base font-bold text-foreground">
                  {itemData.opening_qty} {itemData.unit}
                </div>
                {itemData.opening_value > 0 && (
                  <div className="font-mono text-[10px] text-muted">{formatINR(itemData.opening_value)}</div>
                )}
              </div>
              <div className="border border-border bg-background p-3">
                <div className="font-mono text-[10px] uppercase text-emerald-700">Stocked In (Purchase)</div>
                <div className="mt-1 text-base font-bold text-emerald-700">
                  +{itemData.total_inward_qty} {itemData.unit}
                </div>
                <div className="font-mono text-[10px] text-muted">{formatINR(itemData.total_inward_value)}</div>
              </div>
              <div className="border border-border bg-background p-3">
                <div className="font-mono text-[10px] uppercase text-accent">Sold / Outward</div>
                <div className="mt-1 text-base font-bold text-accent">
                  -{itemData.total_outward_qty} {itemData.unit}
                </div>
                <div className="font-mono text-[10px] text-muted">{formatINR(itemData.total_outward_value)}</div>
              </div>
              <div className="border border-accent bg-accent/5 p-3">
                <div className="font-mono text-[10px] uppercase text-accent">Closing Balance</div>
                <div className="mt-1 text-base font-bold text-accent">
                  {itemData.closing_qty} {itemData.unit}
                </div>
                {itemData.tally_closing_value > 0 && (
                  <div className="font-mono text-[10px] text-muted">Tally Val: {formatINR(itemData.tally_closing_value)}</div>
                )}
              </div>
            </div>

            <div className="overflow-x-auto border border-border">
              <table className="w-full text-xs">
                <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-2.5 py-2 text-left">Date</th>
                    <th className="px-2.5 py-2 text-left">Voucher #</th>
                    <th className="px-2.5 py-2 text-left">Type</th>
                    <th className="px-2.5 py-2 text-left">Party (Supplier / Customer)</th>
                    <th className="px-2.5 py-2 text-right">In Qty</th>
                    <th className="px-2.5 py-2 text-right">In Rate / Amt</th>
                    <th className="px-2.5 py-2 text-right">Out Qty</th>
                    <th className="px-2.5 py-2 text-right">Out Rate / Amt</th>
                    <th className="px-2.5 py-2 text-right">Balance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {itemData.entries.map((e, idx) => (
                    <tr key={idx} className="hover:bg-background">
                      <td className="px-2.5 py-1.5 font-mono text-muted">{formatDateDMY(e.date)}</td>
                      <td className="px-2.5 py-1.5 font-mono font-semibold">{e.voucher_number || "-"}</td>
                      <td className="px-2.5 py-1.5 font-mono text-[11px]">{e.voucher_type}</td>
                      <td className="px-2.5 py-1.5">
                        <div className="font-medium text-foreground">{e.party_name}</div>
                        {e.narration && <div className="text-[10px] text-muted">{e.narration}</div>}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-emerald-700">
                        {e.inward_qty ? `+${e.inward_qty}` : "-"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {e.inward_amount ? (
                          <div>
                            <div>{formatINR(e.inward_amount)}</div>
                            <div className="text-[10px] text-muted">@ {formatINR(e.inward_rate)}</div>
                          </div>
                        ) : "-"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-accent">
                        {e.outward_qty ? `-${e.outward_qty}` : "-"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {e.outward_amount ? (
                          <div>
                            <div>{formatINR(e.outward_amount)}</div>
                            <div className="text-[10px] text-muted">@ {formatINR(e.outward_rate)}</div>
                          </div>
                        ) : "-"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-semibold">
                        {e.balance_qty} {itemData.unit}
                      </td>
                    </tr>
                  ))}
                  {!itemData.entries.length && (
                    <tr>
                      <td colSpan={9} className="py-6 text-center font-mono text-muted">
                        No movements for {itemData.item_name} between {formatDateDMY(itemFrom)} and {formatDateDMY(itemTo)}.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
