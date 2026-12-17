"use client";
import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileUp, RefreshCw } from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";

export default function ReportsTab() {
  const today = new Date().toISOString().slice(0, 10);
  const monthStart = `${today.slice(0, 7)}-01`;

  const [fromDate, setFromDate] = useState(monthStart);
  const [toDate, setToDate] = useState(today);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [gstr2b, setGstr2b] = useState(null);
  const [reconciling, setReconciling] = useState(false);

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
  }, []);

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

  function handleDownloadPdf() {
    const base = process.env.NEXT_PUBLIC_API_URL || "";
    window.open(
      `${base}/api/reports/pdf?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
      "_blank"
    );
  }

  function handleDownloadExcel() {
    const base = process.env.NEXT_PUBLIC_API_URL || "";
    window.open(
      `${base}/api/reports/excel?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
      "_blank"
    );
  }

  function handleDownloadGstr1() {
    const base = process.env.NEXT_PUBLIC_API_URL || "";
    window.open(
      `${base}/api/reports/gstr1?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
      "_blank"
    );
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
    } catch (err) {
      alert(err.message);
    } finally {
      setReconciling(false);
    }
  }

  return (
    <div className="space-y-6">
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
              PDF (Report_{fromDate}_to_{toDate}.pdf)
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
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="mt-1 border border-border bg-background px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">To Date</label>
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="mt-1 border border-border bg-background px-3 py-1.5 font-mono text-xs"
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
                        <td className="px-2.5 py-1.5 font-mono text-muted">{v.date}</td>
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
                        <td className="px-2.5 py-1.5 font-mono text-muted">{v.date}</td>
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
    </div>
  );
}
