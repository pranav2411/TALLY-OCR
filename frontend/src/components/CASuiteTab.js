"use client";
import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Download, FileSpreadsheet, Landmark, RefreshCw, ShieldAlert, Upload } from "lucide-react";
import { apiFetch, API_BASE, formatDateDMY, formatINR, triggerFileDownload } from "@/lib/api";
import DateInput from "@/components/DateInput";
import { StatementSkeleton, TableSkeleton } from "@/components/Skeleton";
import { ProgressButton } from "@/components/MotionUI";
import { useUiDialog } from "@/components/UiDialogProvider";

function buildFys(startYear = 2018) {
  const now = new Date();
  const cur = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const list = [];
  for (let yr = cur; yr >= startYear; yr -= 1) {
    list.push({ label: `FY ${yr}-${String(yr + 1).slice(-2)}`, from_date: `${yr}-04-01`, to_date: `${yr + 1}-03-31` });
  }
  return list;
}

export default function CASuiteTab() {
  const { showAlert, showToast } = useUiDialog();
  const fys = buildFys();
  const [subTab, setSubTab] = useState("pnl_tb");
  const [selectedFy, setSelectedFy] = useState(fys[0].label);
  const [fromDate, setFromDate] = useState(fys[0].from_date);
  const [toDate, setToDate] = useState(fys[0].to_date);
  const [loading, setLoading] = useState(false);

  const [pnl, setPnl] = useState(null);
  const [tb, setTb] = useState(null);
  const [gst, setGst] = useState(null);
  const [tds, setTds] = useState(null);
  const [brs, setBrs] = useState(null);
  const [schedule3, setSchedule3] = useState(null);
  const [ratios, setRatios] = useState(null);
  const [brsUploading, setBrsUploading] = useState(false);
  const [pnlExpanded, setPnlExpanded] = useState({});
  const [tbExpanded, setTbExpanded] = useState({});
  const [s3Expanded, setS3Expanded] = useState({});
  const [groupLedgers, setGroupLedgers] = useState({});

  async function loadSection(tab = subTab, f = fromDate, t = toDate) {
    setLoading(true);
    setGroupLedgers({});
    try {
      const qs = `from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`;
      if (tab === "pnl_tb") {
        const [p, b] = await Promise.all([apiFetch(`/api/ca/pnl?${qs}`), apiFetch(`/api/ca/trial-balance?${qs}`)]);
        setPnl(p);
        setTb(b);
      } else if (tab === "gst") {
        setGst(await apiFetch(`/api/ca/gst-return?${qs}`));
      } else if (tab === "tds") {
        setTds(await apiFetch(`/api/ca/tds-summary?${qs}`));
      } else if (tab === "schedule3") {
        const [s3, rat] = await Promise.all([
          apiFetch(`/api/ca/schedule3?${qs}`),
          apiFetch(`/api/ca/financial-ratios?${qs}`),
        ]);
        setSchedule3(s3);
        setRatios(rat);
      }
      showToast(`Loaded CA data (${formatDateDMY(f)} to ${formatDateDMY(t)})`);
    } catch (e) {
      await showAlert(e.message, "CA Suite Error");
    } finally {
      setLoading(false);
    }
  }

  async function downloadCaFile(ep, fallbackName, label, extraQuery = "") {
    try {
      await triggerFileDownload(
        `${ep}?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}${extraQuery}`,
        fallbackName
      );
      showToast(`Saved ${label} to Downloads`);
    } catch (err) {
      showAlert(err.message, "Download Failed");
    }
  }

  useEffect(() => {
    loadSection(subTab, fromDate, toDate);
  }, [subTab]);

  function handleFyChange(label) {
    setSelectedFy(label);
    const m = fys.find((x) => x.label === label);
    if (m) {
      setFromDate(m.from_date);
      setToDate(m.to_date);
      loadSection(subTab, m.from_date, m.to_date);
    }
  }

  async function downloadAuditPack() {
    try {
      await triggerFileDownload(
        `/api/ca/audit-pack?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
        `CA_Audit_Pack_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`
      );
    } catch (err) {
      showAlert("Download Failed", err.message);
    }
  }

  async function downloadExpandedExcel(kind) {
    const map = kind === "pnl" ? pnlExpanded : tbExpanded;
    const exp = encodeURIComponent(Object.keys(map).filter((k) => map[k]).join(","));
    const ep = kind === "pnl" ? "/api/ca/pnl/excel" : "/api/ca/trial-balance/excel";
    const fname =
      kind === "pnl"
        ? `Profit_and_Loss_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`
        : `Trial_Balance_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`;
    try {
      await triggerFileDownload(
        `${ep}?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}&expanded=${exp}`,
        fname
      );
    } catch (err) {
      showAlert("Download Failed", err.message);
    }
  }

  function collectGroups(nodes, acc = {}) {
    for (const n of nodes || []) {
      if (!n.is_ledger && n.name !== "Profit & Loss A/c") {
        acc[n.name] = true;
        collectGroups(n.children, acc);
      }
    }
    return acc;
  }

  async function fetchLedgersForGroups(names) {
    const missing = names.filter((name) => !groupLedgers[name] && name !== "Profit & Loss A/c");
    for (let i = 0; i < missing.length; i += 5) {
      const batch = missing.slice(i, i + 5);
      const results = await Promise.all(
        batch.map(async (name) => {
          try {
            const res = await apiFetch(
              `/api/reports/group-ledgers?group_name=${encodeURIComponent(name)}&from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`
            );
            return [name, res?.ledgers || []];
          } catch {
            return [name, []];
          }
        })
      );
      setGroupLedgers((prev) => {
        const next = { ...prev };
        for (const [k, v] of results) next[k] = v;
        return next;
      });
    }
  }

  function togglePnlGroup(name) {
    const nextOpen = !pnlExpanded[name];
    setPnlExpanded((p) => ({ ...p, [name]: nextOpen }));
    if (nextOpen) fetchLedgersForGroups([name]);
  }

  function toggleTbGroup(name) {
    const nextOpen = !tbExpanded[name];
    setTbExpanded((p) => ({ ...p, [name]: nextOpen }));
    if (nextOpen) fetchLedgersForGroups([name]);
  }

  function renderAmtTree(nodes, expandedMap, toggleFn, depth = 0) {
    return (nodes || []).map((node, i) => {
      const extraLedgers = !node.is_ledger ? (groupLedgers[node.name] || []) : [];
      const childList = [...(node.children || []), ...extraLedgers];
      const hasKids = !node.is_ledger && (childList.length > 0 || node.can_expand);
      if (Number(node.amount || 0) === 0 && childList.length === 0) return null;
      const isOpen = Boolean(expandedMap[node.name]);
      return (
        <div key={`${node.name}-${depth}-${i}`}>
          <div
            onClick={() => hasKids && toggleFn(node.name)}
            style={{ paddingLeft: `${12 + depth * 16}px` }}
            className={`flex justify-between pr-3 py-1.5 text-xs ${hasKids ? "cursor-pointer hover:bg-orange-100/70" : ""} ${
              depth === 0
                ? "bg-orange-50/90 border-l-2 border-l-[#F97316] font-semibold text-foreground"
                : "bg-orange-50/40 border-l-2 border-l-orange-200 text-foreground/90"
            }`}
          >
            <span className="inline-flex items-center gap-1.5">
              {hasKids ? (isOpen ? <ChevronDown className="h-3.5 w-3.5 text-accent" /> : <ChevronRight className="h-3.5 w-3.5 text-muted" />) : <span className="inline-block w-3.5" />}
              <span>{node.name}</span>
            </span>
            <span className="font-mono">{Number(node.amount || 0) !== 0 ? formatINR(node.amount) : ""}</span>
          </div>
          {hasKids && isOpen && <div className="divide-y divide-border/40">{renderAmtTree(childList, expandedMap, toggleFn, depth + 1)}</div>}
        </div>
      );
    });
  }

  function renderTbRows(nodes, depth = 0) {
    const out = [];
    for (let i = 0; i < (nodes || []).length; i += 1) {
      const n = nodes[i];
      const extraLedgers = !n.is_ledger ? (groupLedgers[n.name] || []) : [];
      const childList = [...(n.children || []), ...extraLedgers];
      const hasKids = !n.is_ledger && (childList.length > 0 || n.can_expand);
      if (Number(n.debit || 0) === 0 && Number(n.credit || 0) === 0 && childList.length === 0) continue;
      const isOpen = Boolean(tbExpanded[n.name]);
      out.push(
        <tr
          key={`${n.name}-${depth}-${i}`}
          onClick={() => hasKids && toggleTbGroup(n.name)}
          className={`${hasKids ? "cursor-pointer hover:bg-orange-100/70" : ""} ${
            depth === 0 ? "bg-orange-50/90 font-semibold text-foreground" : "bg-orange-50/40 text-foreground/90"
          }`}
        >
          <td
            style={{ paddingLeft: `${12 + depth * 16}px` }}
            className={`pr-3 py-1.5 border-l-2 ${depth === 0 ? "border-l-[#F97316]" : "border-l-orange-200"}`}
          >
            <span className="inline-flex items-center gap-1.5">
              {hasKids ? (isOpen ? <ChevronDown className="h-3.5 w-3.5 text-accent" /> : <ChevronRight className="h-3.5 w-3.5 text-muted" />) : <span className="inline-block w-3.5" />}
              <span>{n.name}</span>
            </span>
          </td>
          <td className="px-3 py-1.5 text-right font-mono">{Number(n.debit || 0) !== 0 ? formatINR(n.debit) : ""}</td>
          <td className="px-3 py-1.5 text-right font-mono">{Number(n.credit || 0) !== 0 ? formatINR(n.credit) : ""}</td>
        </tr>
      );
      if (hasKids && isOpen) {
        out.push(...renderTbRows(childList, depth + 1));
      }
    }
    return out;
  }

  function downloadGstJson() {
    if (!gst) return;
    const blob = new Blob([JSON.stringify(gst, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `GSTR_Summary_${fromDate}_to_${toDate}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleBrsUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBrsUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch(
        `/api/ca/brs/reconcile?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
        { method: "POST", body: fd }
      );
      setBrs(res);
    } catch (err) {
      await showAlert(err.message, "BRS Upload Error");
    } finally {
      setBrsUploading(false);
      e.target.value = "";
    }
  }

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
          <div className="flex items-center gap-2">
            <Landmark className="h-5 w-5 text-accent" />
            <div>
              <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Accountant &amp; CA Workspace</span>
              <h3 className="text-base font-semibold tracking-tight text-foreground">CA &amp; Audit Suite</h3>
            </div>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">FY</label>
              <select
                value={selectedFy}
                onChange={(e) => handleFyChange(e.target.value)}
                className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs"
              >
                {fys.map((fy) => (
                  <option key={fy.label} value={fy.label}>{fy.label}</option>
                ))}
                <option value="CUSTOM">Custom</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">From</label>
              <DateInput value={fromDate} onChange={(e) => { setSelectedFy("CUSTOM"); setFromDate(e.target.value); }} className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">To</label>
              <DateInput value={toDate} onChange={(e) => { setSelectedFy("CUSTOM"); setToDate(e.target.value); }} className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs" />
            </div>
            <ProgressButton
              type="button"
              onClick={() => loadSection(subTab, fromDate, toDate)}
              loading={loading}
              loadingText="FETCHING..."
              className="min-w-[110px] inline-flex items-center gap-1.5 bg-foreground px-3.5 py-2 font-mono text-xs text-surface hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> FETCH
            </ProgressButton>
            <button
              type="button"
              onClick={() => downloadCaFile("/api/ca/schedule3/excel", `Schedule_III_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`, "Schedule III Excel")}
              className="inline-flex items-center gap-1.5 border border-foreground bg-background px-3.5 py-2 font-mono text-xs font-medium text-foreground hover:bg-foreground hover:text-surface"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> SCHEDULE III (.XLSX)
            </button>
            <button
              type="button"
              onClick={downloadAuditPack}
              className="inline-flex items-center gap-1.5 border border-emerald-600 bg-emerald-50 px-3.5 py-2 font-mono text-xs font-medium text-emerald-800 hover:bg-emerald-700 hover:text-white"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> 1-CLICK CA AUDIT PACK (.XLSX)
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          {[
            { id: "pnl_tb", label: "P&L & Trial Balance" },
            { id: "schedule3", label: "Schedule III & CA Reports" },
            { id: "gst", label: "GSTR-1 & GSTR-3B" },
            { id: "tds", label: "TDS / 194C / 194Q Tracker" },
            { id: "brs", label: "Bank Reconciliation (BRS)" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`border px-3 py-1.5 font-mono text-xs uppercase transition-colors ${
                subTab === t.id
                  ? "border-foreground bg-foreground text-surface"
                  : "border-border bg-background text-muted hover:border-foreground hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {subTab === "schedule3" && (
        <div className="space-y-6">
          <div className="border border-border bg-surface p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
              <div>
                <h4 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                  CA &amp; Accountant Reports ({formatDateDMY(fromDate)} to {formatDateDMY(toDate)})
                </h4>
                <p className="mt-0.5 font-mono text-[11px] text-muted">
                  One-click Excel exports for statutory audit, Schedule III reporting, financial ratios, TDS &amp; ageing.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => {
                  const exp = encodeURIComponent(Object.keys(s3Expanded).filter((k) => s3Expanded[k]).join(","));
                  downloadCaFile("/api/ca/schedule3/excel", `Schedule_III_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`, "Schedule III Excel", `&expanded=${exp}`);
                }} className="inline-flex items-center gap-1.5 bg-foreground px-3 py-1.5 font-mono text-xs text-surface hover:bg-accent"><Download className="h-3.5 w-3.5" /> SCHEDULE III (.XLSX)</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/schedule3/pdf", `Schedule_III_Official_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.pdf`, "Schedule III Official PDF")} className="inline-flex items-center gap-1.5 border border-foreground bg-background px-3 py-1.5 font-mono text-xs text-foreground hover:bg-foreground hover:text-surface"><Download className="h-3.5 w-3.5" /> OFFICIAL PDF</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/financial-ratios/excel", `Financial_Ratios_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`, "Financial Ratios")} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-xs hover:border-foreground"><Download className="h-3.5 w-3.5" /> RATIOS (.XLSX)</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/tds-summary/excel", `TDS_Summary_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`, "TDS 194C/194Q Report")} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-xs hover:border-foreground"><Download className="h-3.5 w-3.5" /> TDS 194C/194Q (.XLSX)</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/ageing/excel", `Receivables_Payables_Due_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`, "Receivables & Payables Due")} className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-xs hover:border-foreground"><Download className="h-3.5 w-3.5" /> DEBTORS / CREDITORS (.XLSX)</button>
              </div>
            </div>

            {ratios?.ratios?.length > 0 && (
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
                {ratios.ratios.map((r, i) => (
                  <div key={i} className="border border-border bg-background p-3">
                    <div className="font-mono text-[10px] text-muted">{r.metric}</div>
                    <div className="mt-1 font-mono text-sm font-bold text-foreground">
                      {r.unit === "INR" ? formatINR(r.value) : `${r.value}${r.unit}`}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {[
              { title: "Schedule III — Vertical Balance Sheet", rows: schedule3?.balance_sheet || [], empty: "Click FETCH to load Schedule III Balance Sheet." },
              { title: "Schedule III — Statement of Profit & Loss", rows: schedule3?.pnl || [], empty: "Click FETCH to load Schedule III P&L." },
            ].map((panel, pIdx) => (
              <div key={pIdx} className="border border-border bg-surface p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                  <h4 className="font-mono text-xs font-semibold uppercase">{panel.title}</h4>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        const m = { ...s3Expanded };
                        const grpNames = [];
                        for (const r of panel.rows) {
                          if (r.children?.length) {
                            m[r.particulars] = true;
                            Object.assign(m, collectGroups(r.children));
                            grpNames.push(...Object.keys(collectGroups(r.children)));
                          }
                        }
                        setS3Expanded(m);
                        fetchLedgersForGroups(grpNames);
                      }}
                      className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground"
                    >
                      EXPAND ALL
                    </button>
                    <button type="button" onClick={() => setS3Expanded({})} className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground">COLLAPSE</button>
                  </div>
                </div>
                <div className="mt-2 divide-y divide-border/60 text-xs">
                  {panel.rows.map((row, i) => {
                    const hasKids = Array.isArray(row.children) && row.children.length > 0;
                    const isOpen = Boolean(s3Expanded[row.particulars]);
                    return (
                      <div key={i}>
                        <div
                          onClick={() => {
                            if (!hasKids) return;
                            const next = !isOpen;
                            setS3Expanded((p) => ({ ...p, [row.particulars]: next }));
                            if (next) fetchLedgersForGroups(Object.keys(collectGroups(row.children)));
                          }}
                          className={`flex justify-between py-1.5 px-2 ${hasKids ? "cursor-pointer hover:bg-orange-100/70" : ""} ${
                            row.is_header ? "bg-orange-50/90 border-l-2 border-l-[#F97316] font-semibold text-foreground" : "bg-orange-50/40 border-l-2 border-l-orange-200 text-foreground/90"
                          }`}
                        >
                          <span className="inline-flex items-center gap-1.5">
                            {hasKids ? (isOpen ? <ChevronDown className="h-3.5 w-3.5 text-accent" /> : <ChevronRight className="h-3.5 w-3.5 text-muted" />) : <span className="inline-block w-3.5" />}
                            <span>{row.particulars}</span>
                          </span>
                          <span className="font-mono">{row.amount !== null && row.amount !== undefined && row.amount !== 0 ? formatINR(row.amount) : ""}</span>
                        </div>
                        {hasKids && isOpen && (
                          <div className="divide-y divide-border/40 pl-3">
                            {renderAmtTree(row.children, s3Expanded, (nm) => {
                              const nxt = !s3Expanded[nm];
                              setS3Expanded((p) => ({ ...p, [nm]: nxt }));
                              if (nxt) fetchLedgersForGroups([nm]);
                            }, 1)}
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {!panel.rows.length && <div className="py-6 text-center font-mono text-xs text-muted">{panel.empty}</div>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {subTab === "pnl_tb" && (
        <div className="space-y-6">
          {(pnl?.error || tb?.error) && (
            <div className="border border-accent/40 bg-accent/10 px-3 py-2 font-mono text-xs text-accent">
              Tally fetch notice: {pnl?.error || tb?.error}
            </div>
          )}
          {/* Profit & Loss */}
          <div className="border border-border bg-surface p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
              <h4 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                Profit &amp; Loss A/c ({formatDateDMY(fromDate)} to {formatDateDMY(toDate)})
              </h4>
              <div className="flex items-center gap-1.5">
                <button type="button" onClick={() => { const m = { ...collectGroups(pnl?.expenses_tree), ...collectGroups(pnl?.incomes_tree) }; setPnlExpanded(m); fetchLedgersForGroups(Object.keys(m)); }} className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground">EXPAND ALL</button>
                <button type="button" onClick={() => setPnlExpanded({})} className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground">COLLAPSE</button>
                <button type="button" onClick={() => downloadExpandedExcel("pnl")} className="inline-flex items-center gap-1 border border-border bg-background px-2.5 py-0.5 font-mono text-[10px] hover:border-foreground"><FileSpreadsheet className="h-3 w-3" /> EXCEL</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/pnl/pdf", `Profit_and_Loss_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.pdf`, "Profit & Loss PDF")} className="inline-flex items-center gap-1 border border-border bg-background px-2.5 py-0.5 font-mono text-[10px] hover:border-foreground">PDF</button>
              </div>
            </div>
            <div className="mt-3 grid grid-cols-1 border border-border md:grid-cols-2">
              <div className="border-b border-border md:border-b-0 md:border-r">
                <div className="flex justify-between bg-background px-3 py-2 font-mono text-[11px] font-semibold">
                  <span>Expenses / Debit</span><span>Amount (₹)</span>
                </div>
                <div className="divide-y divide-border/60">
                  {loading && !(pnl?.expenses_tree?.length || pnl?.expenses?.length)
                    ? <StatementSkeleton rows={5} />
                    : (pnl?.expenses_tree?.length ? pnl.expenses_tree : pnl?.expenses || []).length
                    ? renderAmtTree(pnl?.expenses_tree?.length ? pnl.expenses_tree : pnl?.expenses, pnlExpanded, togglePnlGroup)
                    : <div className="p-4 text-center font-mono text-xs text-muted">No P&amp;L data loaded.</div>}
                </div>
                <div className="flex justify-between border-t border-foreground bg-background px-3 py-2 font-mono text-xs font-bold">
                  <span>TOTAL</span><span>{formatINR(pnl?.expenses_total || 0)}</span>
                </div>
              </div>
              <div>
                <div className="flex justify-between bg-background px-3 py-2 font-mono text-[11px] font-semibold">
                  <span>Incomes / Credit</span><span>Amount (₹)</span>
                </div>
                <div className="divide-y divide-border/60">
                  {loading && !(pnl?.incomes_tree?.length || pnl?.incomes?.length)
                    ? <StatementSkeleton rows={5} />
                    : (pnl?.incomes_tree?.length ? pnl.incomes_tree : pnl?.incomes || []).length
                    ? renderAmtTree(pnl?.incomes_tree?.length ? pnl.incomes_tree : pnl?.incomes, pnlExpanded, togglePnlGroup)
                    : <div className="p-4 text-center font-mono text-xs text-muted">No P&amp;L data loaded.</div>}
                </div>
                <div className="flex justify-between border-t border-foreground bg-background px-3 py-2 font-mono text-xs font-bold">
                  <span>TOTAL</span><span>{formatINR(pnl?.incomes_total || 0)}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Trial Balance */}
          <div className="border border-border bg-surface p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
              <h4 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                Trial Balance ({(tb?.tree?.length || tb?.rows?.length || 0)} Groups)
              </h4>
              <div className="flex items-center gap-1.5">
                <button type="button" onClick={() => { const m = collectGroups(tb?.tree); setTbExpanded(m); fetchLedgersForGroups(Object.keys(m)); }} className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground">EXPAND ALL</button>
                <button type="button" onClick={() => setTbExpanded({})} className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] hover:border-foreground">COLLAPSE</button>
                <button type="button" onClick={() => downloadExpandedExcel("tb")} className="inline-flex items-center gap-1 border border-border bg-background px-2.5 py-0.5 font-mono text-[10px] hover:border-foreground"><FileSpreadsheet className="h-3 w-3" /> EXCEL</button>
                <button type="button" onClick={() => downloadCaFile("/api/ca/trial-balance/pdf", `Trial_Balance_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.pdf`, "Trial Balance PDF")} className="inline-flex items-center gap-1 border border-border bg-background px-2.5 py-0.5 font-mono text-[10px] hover:border-foreground">PDF</button>
              </div>
            </div>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-3 py-2">Particulars</th>
                    <th className="px-3 py-2 text-right">Closing Debit (₹)</th>
                    <th className="px-3 py-2 text-right">Closing Credit (₹)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {loading && !(tb?.tree?.length || tb?.rows?.length) ? (
                    <tr><td colSpan={3}><TableSkeleton rows={6} cols={3} /></td></tr>
                  ) : (tb?.tree?.length ? tb.tree : tb?.rows || []).length ? (
                    renderTbRows(tb?.tree?.length ? tb.tree : tb?.rows)
                  ) : (
                    <tr><td colSpan={3} className="py-6 text-center font-mono text-muted">No Trial Balance loaded. Ensure Tally is online.</td></tr>
                  )}
                </tbody>
                <tfoot className="border-t border-foreground bg-background font-mono font-bold">
                  <tr>
                    <td className="px-3 py-2">TOTAL</td>
                    <td className="px-3 py-2 text-right">{formatINR(tb?.total_debit || 0)}</td>
                    <td className="px-3 py-2 text-right">{formatINR(tb?.total_credit || 0)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>
        </div>
      )}

      {subTab === "gst" && gst && (
        <div className="space-y-5">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={downloadGstJson}
              className="inline-flex items-center gap-1.5 border border-border bg-surface px-3 py-1.5 font-mono text-xs hover:border-foreground"
            >
              <Download className="h-3.5 w-3.5" /> DOWNLOAD GSTR JSON
            </button>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="border border-border bg-surface p-4">
              <div className="font-mono text-[10px] uppercase text-muted">GSTR-3B Output Tax</div>
              <div className="mt-1 font-mono text-lg font-bold text-foreground">
                {formatINR((gst.gstr3b.output_cgst || 0) + (gst.gstr3b.output_sgst || 0) + (gst.gstr3b.output_igst || 0))}
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted">Taxable Sales: {formatINR(gst.gstr3b.outward_taxable)}</div>
            </div>
            <div className="border border-border bg-surface p-4">
              <div className="font-mono text-[10px] uppercase text-muted">Input Tax Credit (ITC)</div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-700">
                {formatINR((gst.gstr3b.itc_cgst || 0) + (gst.gstr3b.itc_sgst || 0) + (gst.gstr3b.itc_igst || 0))}
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted">Taxable Purchases: {formatINR(gst.gstr3b.inward_taxable)}</div>
            </div>
            <div className="border border-border bg-surface p-4">
              <div className="font-mono text-[10px] uppercase text-muted">Net GST Payable</div>
              <div className="mt-1 font-mono text-lg font-bold text-accent">{formatINR(gst.gstr3b.net_total_payable)}</div>
              <div className="mt-1 font-mono text-[11px] text-muted">B2B: {gst.gstr1.b2b_count} · B2C: {gst.gstr1.b2c_count}</div>
            </div>
          </div>

          <div className="border border-border bg-surface p-5">
            <h4 className="border-b border-border pb-2 font-mono text-xs font-semibold uppercase">GSTR-1 HSN-Wise Summary</h4>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                  <tr>
                    <th className="px-3 py-2">HSN / SAC</th>
                    <th className="px-3 py-2 text-right">Qty</th>
                    <th className="px-3 py-2 text-right">Taxable Value</th>
                    <th className="px-3 py-2 text-right">Total Tax</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(gst.gstr1.hsn_summary || []).map((h, i) => (
                    <tr key={i}>
                      <td className="px-3 py-1.5 font-mono">{h.hsn}</td>
                      <td className="px-3 py-1.5 text-right font-mono">{h.qty}</td>
                      <td className="px-3 py-1.5 text-right font-mono">{formatINR(h.taxable)}</td>
                      <td className="px-3 py-1.5 text-right font-mono">{formatINR(h.tax)}</td>
                    </tr>
                  ))}
                  {!(gst.gstr1.hsn_summary || []).length && (
                    <tr><td colSpan={4} className="py-6 text-center font-mono text-muted">No Sales Invoices in selected period.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {subTab === "tds" && (
        <div className="border border-border bg-surface p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-accent" />
              <h4 className="font-mono text-xs font-semibold uppercase">
                TDS Threshold Alerts (194C / 194J / 194H / 194Q) — Est. TDS: {formatINR(tds?.total_estimated_tds || 0)}
              </h4>
            </div>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                <tr>
                  <th className="px-3 py-2">Vendor / Party</th>
                  <th className="px-3 py-2 text-right">Total Value</th>
                  <th className="px-3 py-2">Applicable Section(s)</th>
                  <th className="px-3 py-2 text-right">Est. TDS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(tds?.flagged_vendors || []).map((v, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-medium">{v.vendor_name}</td>
                    <td className="px-3 py-2 text-right font-mono">{formatINR(v.total_value)}</td>
                    <td className="px-3 py-2 font-mono text-accent">{v.applicable_sections}</td>
                    <td className="px-3 py-2 text-right font-mono font-semibold">{formatINR(v.estimated_tds)}</td>
                  </tr>
                ))}
                {!(tds?.flagged_vendors || []).length && (
                  <tr><td colSpan={4} className="py-6 text-center font-mono text-muted">No vendors crossing TDS thresholds in this period.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "brs" && (
        <div className="border border-border bg-surface p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div>
              <h4 className="font-mono text-xs font-semibold uppercase">Bank Statement Reconciliation (BRS)</h4>
              <p className="mt-0.5 font-mono text-[11px] text-muted">
                Upload Bank Statement (.csv or .xlsx with Date, Description, Debit/Credit/Amount) to auto-match Tally Payment &amp; Receipt vouchers.
              </p>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs text-surface hover:bg-accent">
              <Upload className="h-3.5 w-3.5" /> {brsUploading ? "RECONCILING..." : "UPLOAD BANK STATEMENT"}
              <input type="file" accept=".csv,.xlsx,.xls" onChange={handleBrsUpload} className="hidden" />
            </label>
          </div>

          {brs && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-mono text-xs">
                <div className="border border-border bg-background p-3"><div className="text-muted">BANK TXNS</div><div className="text-base font-bold">{brs.bank_count}</div></div>
                <div className="border border-border bg-background p-3"><div className="text-muted">TALLY VOUCHERS</div><div className="text-base font-bold">{brs.tally_count}</div></div>
                <div className="border border-emerald-300 bg-emerald-50 p-3 text-emerald-800"><div>MATCHED</div><div className="text-base font-bold">{brs.matched_count}</div></div>
                <div className="border border-accent/40 bg-accent/10 p-3 text-accent"><div>UNMATCHED BANK</div><div className="text-base font-bold">{brs.unmatched_bank?.length || 0}</div></div>
              </div>

              {brs.unmatched_bank?.length > 0 && (
                <div>
                  <div className="font-mono text-[11px] font-semibold uppercase text-accent mb-2">Unmatched Bank Entries</div>
                  <div className="max-h-64 overflow-y-auto border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                        <tr><th className="px-3 py-1.5">Date</th><th className="px-3 py-1.5">Description</th><th className="px-3 py-1.5">Type</th><th className="px-3 py-1.5 text-right">Amount</th></tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {brs.unmatched_bank.map((b, i) => (
                          <tr key={i}>
                            <td className="px-3 py-1.5 font-mono">{b.date}</td>
                            <td className="px-3 py-1.5">{b.description}</td>
                            <td className="px-3 py-1.5 font-mono">{b.type}</td>
                            <td className="px-3 py-1.5 text-right font-mono">{formatINR(b.amount)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
