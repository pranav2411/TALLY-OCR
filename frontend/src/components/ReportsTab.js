"use client";
import { useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";

export default function ReportsTab() {
  const today = new Date().toISOString().slice(0, 10);
  const monthStart = `${today.slice(0, 7)}-01`;

  const [fromDate, setFromDate] = useState(monthStart);
  const [toDate, setToDate] = useState(today);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);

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

          <button
            onClick={handleDownloadPdf}
            className="inline-flex items-center gap-2 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent"
          >
            <Download className="h-3.5 w-3.5" />
            DOWNLOAD PDF (Report_{fromDate}_to_{toDate}.pdf)
          </button>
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
    </div>
  );
}
