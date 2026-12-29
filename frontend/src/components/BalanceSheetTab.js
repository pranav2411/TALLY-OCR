"use client";
import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, FileSpreadsheet, Printer, RefreshCw, Scale } from "lucide-react";
import { apiFetch, formatDateDMY, formatINR, triggerFileDownload } from "@/lib/api";
import DateInput from "@/components/DateInput";
import { StatementSkeleton } from "@/components/Skeleton";
import { MagneticButton, ProgressButton, SkeletonHandoff } from "@/components/MotionUI";
import { useUiDialog } from "@/components/UiDialogProvider";

function buildDynamicFys(startYear = 2018) {
  const now = new Date();
  const curStart = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const list = [];
  for (let yr = curStart; yr >= startYear; yr -= 1) {
    list.push({
      label: `FY ${yr}-${String(yr + 1).slice(-2)}`,
      from_date: `${yr}-04-01`,
      to_date: `${yr + 1}-03-31`,
    });
  }
  return list;
}

function TreeNodeList({ nodes, expanded, groupLedgers, onToggle, depth = 0 }) {
  return (nodes || []).map((node, idx) => {
    const extraLedgers = !node.is_ledger ? (groupLedgers[node.name] || []) : [];
    const childList = [...(node.children || []), ...extraLedgers];
    const hasChildren = !node.is_ledger && (childList.length > 0 || node.can_expand);
    if (Number(node.amount || 0) === 0 && childList.length === 0) return null;
    const isOpen = Boolean(expanded[node.name]);
    return (
      <div key={`${node.name}-${depth}-${idx}`}>
        <div
          onClick={() => hasChildren && onToggle(node.name)}
          style={{ paddingLeft: `${16 + depth * 18}px` }}
          className={`flex items-center justify-between pr-4 py-2 text-xs ${
            hasChildren ? "cursor-pointer hover:bg-orange-100/70" : ""
          } ${
            depth === 0
              ? "bg-orange-50/90 border-l-2 border-l-[#F97316] font-semibold text-foreground"
              : "bg-orange-50/40 border-l-2 border-l-orange-200 text-foreground/90"
          }`}
        >
          <span className="inline-flex items-center gap-1.5">
            {hasChildren ? (
              isOpen ? <ChevronDown className="h-3.5 w-3.5 text-accent" /> : <ChevronRight className="h-3.5 w-3.5 text-muted" />
            ) : (
              <span className="inline-block w-3.5" />
            )}
            <span>{node.name}</span>
          </span>
          <span className="font-mono">{Number(node.amount || 0) !== 0 ? formatINR(node.amount) : ""}</span>
        </div>
        {hasChildren && isOpen && (
          <div className="divide-y divide-border/40">
            <TreeNodeList nodes={childList} expanded={expanded} groupLedgers={groupLedgers} onToggle={onToggle} depth={depth + 1} />
          </div>
        )}
      </div>
    );
  });
}

function collectGroupNames(nodes, acc = {}) {
  for (const n of nodes || []) {
    if (!n.is_ledger && n.name !== "Profit & Loss A/c") {
      acc[n.name] = true;
      collectGroupNames(n.children, acc);
    }
  }
  return acc;
}

export default function BalanceSheetTab() {
  const { showAlert, showToast } = useUiDialog();
  const defaultFys = buildDynamicFys();
  const [fys, setFys] = useState(defaultFys);
  const [selectedFy, setSelectedFy] = useState(defaultFys[0].label);
  const [fromDate, setFromDate] = useState(defaultFys[0].from_date);
  const [toDate, setToDate] = useState(defaultFys[0].to_date);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [expanded, setExpanded] = useState({});
  const [groupLedgers, setGroupLedgers] = useState({});

  async function fetchSheet(f = fromDate, t = toDate) {
    setLoading(true);
    setGroupLedgers({});
    try {
      const res = await apiFetch(
        `/api/reports/balance-sheet?from_date=${encodeURIComponent(f)}&to_date=${encodeURIComponent(t)}`
      );
      setData(res);
      if (Array.isArray(res?.available_fys) && res.available_fys.length) {
        setFys(res.available_fys);
      }
      showToast(`Balance Sheet loaded (${formatDateDMY(f)} to ${formatDateDMY(t)})`);
    } catch (e) {
      setData({ error: e.message, liabilities: [], assets: [], liabilities_tree: [], assets_tree: [], liabilities_total: 0, assets_total: 0 });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchSheet();
  }, []);

  function handleFyChange(label) {
    setSelectedFy(label);
    const match = fys.find((x) => x.label === label);
    if (match) {
      setFromDate(match.from_date);
      setToDate(match.to_date);
      fetchSheet(match.from_date, match.to_date);
    }
  }

  async function toggleGroup(name) {
    const nextOpen = !expanded[name];
    setExpanded((prev) => ({ ...prev, [name]: nextOpen }));
    if (nextOpen && !groupLedgers[name] && name !== "Profit & Loss A/c") {
      try {
        const res = await apiFetch(
          `/api/reports/group-ledgers?group_name=${encodeURIComponent(name)}&from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`
        );
        setGroupLedgers((prev) => ({ ...prev, [name]: res?.ledgers || [] }));
      } catch {
        // ignore per-group fetch error
      }
    }
  }

  async function expandAllGroups() {
    const allMap = { ...collectGroupNames(liabilitiesTree), ...collectGroupNames(assetsTree) };
    setExpanded(allMap);
    const missing = Object.keys(allMap).filter((name) => !groupLedgers[name]);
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

  async function handleDownloadExcel() {
    const expList = Object.keys(expanded).filter((k) => expanded[k]);
    const expParam = encodeURIComponent(expList.join(","));
    const url = `/api/reports/balance-sheet/excel?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}&expanded=${expParam}`;
    try {
      await triggerFileDownload(url, `Balance_Sheet_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.xlsx`);
    } catch (err) {
      showAlert(err?.message || "Excel download failed", "Download Failed");
    }
  }

  const liabilitiesTree = data?.liabilities_tree?.length ? data.liabilities_tree : (data?.liabilities || []);
  const assetsTree = data?.assets_tree?.length ? data.assets_tree : (data?.assets || []);

  return (
    <div className="space-y-6">
      <div className="border border-border bg-surface p-5 no-print">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Live Tally Financial Statement</span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">
              Balance Sheet {data?.company ? `— ${data.company}` : ""}
            </h3>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Financial Year (Auto-Updated)</label>
              <select
                value={selectedFy}
                onChange={(e) => handleFyChange(e.target.value)}
                className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
              >
                {fys.map((fy) => (
                  <option key={fy.label} value={fy.label}>
                    {fy.label} ({formatDateDMY(fy.from_date)} to {formatDateDMY(fy.to_date)})
                  </option>
                ))}
                <option value="CUSTOM">Custom Range</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">From</label>
              <DateInput
                value={fromDate}
                onChange={(e) => {
                  setSelectedFy("CUSTOM");
                  setFromDate(e.target.value);
                }}
                className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">To (As On)</label>
              <DateInput
                value={toDate}
                onChange={(e) => {
                  setSelectedFy("CUSTOM");
                  setToDate(e.target.value);
                }}
                className="mt-1 border border-border bg-background px-2.5 py-1.5 font-mono text-xs"
              />
            </div>
            <ProgressButton
              type="button"
              onClick={() => fetchSheet(fromDate, toDate)}
              loading={loading}
              loadingText="FETCHING..."
              className="min-w-[110px] inline-flex items-center gap-1.5 bg-foreground px-3.5 py-2 font-mono text-xs font-medium text-surface hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> FETCH
            </ProgressButton>
            <MagneticButton
              type="button"
              onClick={handleDownloadExcel}
              title="Downloads currently expanded/collapsed view directly to Downloads"
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </MagneticButton>
            <MagneticButton
              type="button"
              onClick={async () => {
                try {
                  await triggerFileDownload(
                    `/api/reports/balance-sheet/pdf?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}`,
                    `Balance_Sheet_${formatDateDMY(fromDate)}_to_${formatDateDMY(toDate)}.pdf`
                  );
                } catch (err) {
                  showAlert(err?.message || "PDF download failed", "Download Failed");
                }
              }}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
            >
              <Printer className="h-3.5 w-3.5" /> OFFICIAL PDF
            </MagneticButton>
            <MagneticButton
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
            >
              <Printer className="h-3.5 w-3.5" /> PRINT
            </MagneticButton>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted">
          <span>Click any group (e.g. Capital Account, Fixed Assets) to expand/collapse ledgers. Excel exports your exact expanded view.</span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={expandAllGroups}
              className="border border-border bg-background px-2 py-0.5 text-[10px] text-foreground hover:border-foreground"
            >
              EXPAND ALL
            </button>
            <button
              type="button"
              onClick={() => setExpanded({})}
              className="border border-border bg-background px-2 py-0.5 text-[10px] text-foreground hover:border-foreground"
            >
              COLLAPSE ALL
            </button>
          </div>
        </div>

        {data?.error && (
          <div className="mt-3 border border-accent/40 bg-accent/10 px-3 py-2 font-mono text-xs text-accent">
            Could not fetch Balance Sheet from Tally: {data.error}
          </div>
        )}
      </div>

      {/* Tally 2-Column Balance Sheet */}
      <div className="border border-foreground bg-surface p-6">
        <div className="flex items-center justify-between border-b border-foreground pb-3">
          <div className="flex items-center gap-2">
            <Scale className="h-4 w-4 text-accent" />
            <div>
              <div className="text-sm font-bold uppercase tracking-wide text-foreground">
                {data?.company || "Tally Company"} — Balance Sheet
              </div>
              <div className="font-mono text-[11px] text-muted">
                For {formatDateDMY(fromDate)} to {formatDateDMY(toDate)}
              </div>
            </div>
          </div>
          <div className="text-right font-mono text-xs">
            <div className="text-muted">TOTAL BALANCE</div>
            <div className="font-semibold text-foreground">{formatINR(Math.max(data?.liabilities_total || 0, data?.assets_total || 0))}</div>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-0 border border-border md:grid-cols-2">
          {/* Liabilities Column */}
          <div className="border-b border-border md:border-b-0 md:border-r">
            <div className="flex justify-between border-b border-border bg-background px-4 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-foreground">
              <span>Liabilities</span>
              <span>Amount (₹)</span>
            </div>
            <div className="divide-y divide-border/60">
              <SkeletonHandoff
                loading={loading && !liabilitiesTree.length}
                skeleton={<div className="px-4 py-2"><StatementSkeleton rows={6} /></div>}
              >
                {liabilitiesTree.length ? (
                  <TreeNodeList nodes={liabilitiesTree} expanded={expanded} groupLedgers={groupLedgers} onToggle={toggleGroup} />
                ) : (
                  <div className="px-4 py-6 text-center font-mono text-xs text-muted">
                    No liabilities fetched yet. Ensure Tally is online and click FETCH.
                  </div>
                )}
              </SkeletonHandoff>
            </div>
            <div className="flex justify-between border-t border-foreground bg-background px-4 py-2.5 font-mono text-xs font-bold text-foreground">
              <span>TOTAL LIABILITIES</span>
              <span>{formatINR(data?.liabilities_total || 0)}</span>
            </div>
          </div>

          {/* Assets Column */}
          <div>
            <div className="flex justify-between border-b border-border bg-background px-4 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-foreground">
              <span>Assets</span>
              <span>Amount (₹)</span>
            </div>
            <div className="divide-y divide-border/60">
              {loading && !assetsTree.length ? (
                <div className="px-4 py-2"><StatementSkeleton rows={6} /></div>
              ) : assetsTree.length ? (
                <TreeNodeList nodes={assetsTree} expanded={expanded} groupLedgers={groupLedgers} onToggle={toggleGroup} />
              ) : (
                <div className="px-4 py-6 text-center font-mono text-xs text-muted">
                  No assets fetched yet. Ensure Tally is online and click FETCH.
                </div>
              )}
            </div>
            <div className="flex justify-between border-t border-foreground bg-background px-4 py-2.5 font-mono text-xs font-bold text-foreground">
              <span>TOTAL ASSETS</span>
              <span>{formatINR(data?.assets_total || 0)}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
