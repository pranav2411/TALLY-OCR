"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Globe, Server, X, XCircle } from "lucide-react";
import { apiFetch, formatDateDMY } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";

export default function TallySettingsModal({ open, onClose, onSaved }) {
  const { showAlert } = useUiDialog();
  const [tallyUrl, setTallyUrl] = useState("http://127.0.0.1:9000");
  const [tallyCompany, setTallyCompany] = useState("");
  const [purchaseLedger, setPurchaseLedger] = useState("Purchase Ledger");
  const [salesLedger, setSalesLedger] = useState("Sales");
  const [companyStateCode, setCompanyStateCode] = useState("08");
  const [cgstLedger, setCgstLedger] = useState("CGST");
  const [sgstLedger, setSgstLedger] = useState("SGST");
  const [igstLedger, setIgstLedger] = useState("IGST");
  const [freightLedger, setFreightLedger] = useState("Freight Charges");
  const [packingLedger, setPackingLedger] = useState("Packing Charges");
  const [otherLedger, setOtherLedger] = useState("Other Charges");
  const [roundOffLedger, setRoundOffLedger] = useState("Round Off");
  const [geminiKey, setGeminiKey] = useState("");
  const [hasGeminiKey, setHasGeminiKey] = useState(false);
  const [enabledTabs, setEnabledTabs] = useState({
    po: true,
    purchase_invoices: true,
    so: true,
    si: true,
    pi: true,
    stock: true,
    bom: true,
    ocr: true,
    vendors: true,
    payments: true,
    reports: true,
    balance_sheet: true,
    ca_suite: true,
    gst_reports: true,
  });
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [launchMsg, setLaunchMsg] = useState("");
  const [tallyExePath, setTallyExePath] = useState("");
  const [tallyDataPath, setTallyDataPath] = useState("");
  const [tallyUsername, setTallyUsername] = useState("");
  const [tallyPassword, setTallyPassword] = useState("");
  const [hasTallyPassword, setHasTallyPassword] = useState(false);
  const [tallyAutoLaunch, setTallyAutoLaunch] = useState(false);
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false);
  const [autoSyncIntervalMin, setAutoSyncIntervalMin] = useState(15);
  const [testResult, setTestResult] = useState(null);
  const [tallyLedgers, setTallyLedgers] = useState([]);
  const [logsText, setLogsText] = useState("");
  const [showLogs, setShowLogs] = useState(false);
  const [copiedLogs, setCopiedLogs] = useState(false);
  const [licenseInfo, setLicenseInfo] = useState(null);

  useEffect(() => {
    if (!open) return;
    apiFetch("/api/tally/settings")
      .then((d) => {
        setTallyUrl(d.tally_url || "http://127.0.0.1:9000");
        setTallyCompany(d.tally_company || "");
        setPurchaseLedger(d.purchase_ledger || "Purchase Ledger");
        setSalesLedger(d.sales_ledger || "Sales");
        setCompanyStateCode(d.company_state_code || "08");
        setCgstLedger(d.cgst_ledger || "CGST");
        setSgstLedger(d.sgst_ledger || "SGST");
        setIgstLedger(d.igst_ledger || "IGST");
        setFreightLedger(d.freight_ledger || "Freight Charges");
        setPackingLedger(d.packing_ledger || "Packing Charges");
        setOtherLedger(d.other_ledger || "Other Charges");
        setRoundOffLedger(d.round_off_ledger || "Round Off");
        if (d.enabled_tabs) setEnabledTabs((prev) => ({ ...prev, ...d.enabled_tabs }));
        setTallyExePath(d.tally_exe_path || "");
        setTallyDataPath(d.tally_data_path || "");
        setTallyUsername(d.tally_username || "");
        setHasTallyPassword(Boolean(d.has_tally_password));
        setTallyAutoLaunch(Boolean(d.tally_auto_launch));
        setAutoSyncEnabled(Boolean(d.auto_sync_enabled));
        setAutoSyncIntervalMin(Number(d.auto_sync_interval_minutes || 15));
        setLaunchMsg("");
        setHasGeminiKey(Boolean(d.has_gemini_key));
        setTestResult(null);
      })
      .catch(() => {});
    apiFetch("/api/license/status")
      .then((lic) => setLicenseInfo(lic))
      .catch(() => {});
    apiFetch("/api/tally/ledgers")
      .then((res) => setTallyLedgers((res?.ledgers || []).map((l) => l.name).filter(Boolean)))
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await apiFetch("/api/tally/test-connection", {
        method: "POST",
        body: JSON.stringify({ tally_url: tallyUrl, tally_company: tallyCompany }),
      });
      setTestResult(res);
      if (res.connected && res.companies?.length && !res.companies.includes(tallyCompany)) {
        setTallyCompany(res.companies[0]);
      }
    } catch (e) {
      setTestResult({ connected: false, status: e.message });
    } finally {
      setTesting(false);
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch("/api/tally/settings", {
        method: "PUT",
        body: JSON.stringify({
          tally_url: tallyUrl,
          tally_company: tallyCompany,
          purchase_ledger: purchaseLedger,
          sales_ledger: salesLedger,
          company_state_code: companyStateCode,
          cgst_ledger: cgstLedger,
          sgst_ledger: sgstLedger,
          igst_ledger: igstLedger,
          freight_ledger: freightLedger,
          packing_ledger: packingLedger,
          other_ledger: otherLedger,
          round_off_ledger: roundOffLedger,
          gemini_api_key: geminiKey.trim() || undefined,
          enabled_tabs: enabledTabs,
          tally_exe_path: tallyExePath,
          tally_data_path: tallyDataPath,
          tally_username: tallyUsername,
          tally_password: tallyPassword.trim() || undefined,
          tally_auto_launch: tallyAutoLaunch,
          auto_sync_enabled: autoSyncEnabled,
          auto_sync_interval_minutes: Number(autoSyncIntervalMin || 15),
        }),
      });
      onSaved?.();
      onClose();
    } catch (e) {
      await showAlert(e.message, "Settings Error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/40 p-4 backdrop-blur-xs">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto border border-foreground bg-surface p-6 shadow-xl">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Connection</span>
            <h2 className="text-base font-semibold tracking-tight text-foreground">Tally Prime &amp; OCR Settings</h2>
          </div>
          <button onClick={onClose} className="border border-border p-1.5 text-muted hover:border-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>

        <datalist id="tally-ledger-options">
          {tallyLedgers.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>

        <form onSubmit={handleSave} className="mt-4 space-y-4">
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
              Tally XML Gateway URL (Local :9000 or Public Link)
            </label>
            <input
              type="text"
              required
              value={tallyUrl}
              onChange={(e) => setTallyUrl(e.target.value)}
              placeholder="http://127.0.0.1:9000 or https://tally.yourdomain.com"
              className="mt-1.5 w-full border border-border bg-background px-3 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
            <div className="mt-2 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setTallyUrl("http://127.0.0.1:9000")}
                className="inline-flex items-center gap-1.5 border border-border bg-background px-2.5 py-1 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground"
              >
                <Server className="h-3 w-3" /> Local (127.0.0.1:9000)
              </button>
              <button
                type="button"
                onClick={() => setTallyUrl("https://")}
                className="inline-flex items-center gap-1.5 border border-accent/40 bg-accent/5 px-2.5 py-1 font-mono text-[11px] text-accent hover:bg-accent/10"
              >
                <Globe className="h-3 w-3" /> Public Tunnel URL
              </button>
            </div>
          </div>

          {licenseInfo && (
            <div className="border border-border bg-background p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="font-mono">
                <span className="text-[10px] uppercase text-accent block">License (1-PC Bound)</span>
                <span className="text-foreground font-semibold">{licenseInfo.customer || "Active"}</span>
                <span className="text-muted"> · {licenseInfo.machine_id} · Expires: </span>
                <strong>{formatDateDMY(licenseInfo.expires_at)}</strong>
                {licenseInfo.days_left != null && <span className="text-muted"> ({licenseInfo.days_left}d left)</span>}
              </div>
              <button
                type="button"
                onClick={async () => {
                  await apiFetch("/api/license/deactivate", { method: "POST" });
                  window.location.reload();
                }}
                className="border border-accent/40 bg-accent/10 px-2.5 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface"
              >
                DEACTIVATE KEY
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
                Tally Company Name
              </label>
              <input
                type="text"
                required
                value={tallyCompany}
                onChange={(e) => setTallyCompany(e.target.value)}
                className="mt-1.5 w-full border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-foreground focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
                Purchase Ledger Name
              </label>
              <input
                type="text"
                list="tally-ledger-options"
                required
                value={purchaseLedger}
                onChange={(e) => setPurchaseLedger(e.target.value)}
                className="mt-1.5 w-full border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-foreground focus:outline-none"
              />
            </div>
          </div>

          <div className="border border-border bg-background p-3 space-y-2.5">
            <div className="font-mono text-[10px] uppercase tracking-wider text-accent">
              Tally Ledger Mapping &amp; GST State Code
            </div>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Company State Code</label>
                <input value={companyStateCode} onChange={(e) => setCompanyStateCode(e.target.value)} placeholder="08" className="mt-1 w-full border border-border bg-surface px-2 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Sales Ledger</label>
                <input list="tally-ledger-options" value={salesLedger} onChange={(e) => setSalesLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">CGST Ledger</label>
                <input list="tally-ledger-options" value={cgstLedger} onChange={(e) => setCgstLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">SGST Ledger</label>
                <input list="tally-ledger-options" value={sgstLedger} onChange={(e) => setSgstLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">IGST Ledger</label>
                <input list="tally-ledger-options" value={igstLedger} onChange={(e) => setIgstLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Freight Ledger</label>
                <input list="tally-ledger-options" value={freightLedger} onChange={(e) => setFreightLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Packing Ledger</label>
                <input value={packingLedger} onChange={(e) => setPackingLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Round Off Ledger</label>
                <input value={roundOffLedger} onChange={(e) => setRoundOffLedger(e.target.value)} className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs" />
              </div>
            </div>
          </div>

          <div className="border border-border bg-background p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-mono text-[10px] uppercase tracking-wider text-accent">
                Tally Auto-Launch (No Need to Open Tally Manually)
              </div>
              <button
                type="button"
                disabled={launching}
                onClick={async () => {
                  setLaunching(true);
                  setLaunchMsg("");
                  try {
                    const res = await apiFetch("/api/tally/launch", { method: "POST" });
                    setLaunchMsg(res.message || "TallyPrime launched.");
                  } catch (err) {
                    setLaunchMsg(err.message);
                  } finally {
                    setLaunching(false);
                  }
                }}
                className="border border-foreground bg-surface px-2.5 py-1 font-mono text-[10px] font-medium text-foreground hover:bg-foreground hover:text-surface disabled:opacity-50"
              >
                {launching ? "LAUNCHING..." : "LAUNCH TALLY NOW"}
              </button>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Tally.exe Path</label>
                <input
                  value={tallyExePath}
                  onChange={(e) => setTallyExePath(e.target.value)}
                  placeholder="C:\Program Files\TallyPrime\tally.exe"
                  className="mt-1 w-full border border-border bg-surface px-2 py-1.5 font-mono text-xs"
                />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Tally Data Folder (Optional)</label>
                <input
                  value={tallyDataPath}
                  onChange={(e) => setTallyDataPath(e.target.value)}
                  placeholder="e.g. D:\TallyPrime\Data"
                  className="mt-1 w-full border border-border bg-surface px-2 py-1.5 font-mono text-xs"
                />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">Tally Username (Optional)</label>
                <input
                  value={tallyUsername}
                  onChange={(e) => setTallyUsername(e.target.value)}
                  placeholder="If Tally security enabled"
                  className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block font-mono text-[10px] uppercase text-muted">
                  Tally Password (Optional) {hasTallyPassword ? <span className="text-emerald-700">[SAVED]</span> : ""}
                </label>
                <input
                  type="password"
                  value={tallyPassword}
                  onChange={(e) => setTallyPassword(e.target.value)}
                  placeholder={hasTallyPassword ? "Leave blank to keep existing" : "Optional"}
                  className="mt-1 w-full border border-border bg-surface px-2 py-1.5 text-xs"
                />
              </div>
            </div>
            <label className="inline-flex items-center gap-2 font-mono text-[11px] text-foreground cursor-pointer">
              <input
                type="checkbox"
                checked={tallyAutoLaunch}
                onChange={(e) => setTallyAutoLaunch(e.target.checked)}
                className="h-3.5 w-3.5 accent-foreground"
              />
              <span>Auto-open TallyPrime when app starts (if Tally is offline)</span>
            </label>
            {launchMsg && (
              <div className="font-mono text-[11px] text-accent">{launchMsg}</div>
            )}
          </div>

          <div className="border border-border bg-background p-3 space-y-2">
            <div className="font-mono text-[10px] uppercase tracking-wider text-accent">
              Background Auto-Sync (When Tally is Online)
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 font-mono text-[11px] text-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoSyncEnabled}
                  onChange={(e) => setAutoSyncEnabled(e.target.checked)}
                  className="h-3.5 w-3.5 accent-foreground"
                />
                <span>Auto-sync Stock, BOMs, Vendors, Customers &amp; Invoices</span>
              </label>
              <select
                value={autoSyncIntervalMin}
                onChange={(e) => setAutoSyncIntervalMin(Number(e.target.value))}
                disabled={!autoSyncEnabled}
                className="border border-border bg-surface px-2 py-1 font-mono text-[11px] text-foreground disabled:opacity-50"
              >
                <option value={5}>Every 5 min</option>
                <option value={10}>Every 10 min</option>
                <option value={15}>Every 15 min</option>
                <option value={30}>Every 30 min</option>
                <option value={60}>Every 60 min</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
              Gemini API Key (AI OCR) {hasGeminiKey ? <span className="text-emerald-700">[CONFIGURED]</span> : ""}
            </label>
            <input
              type="password"
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
              placeholder={hasGeminiKey ? "Leave blank to keep existing key" : "AIza... (optional)"}
              className="mt-1.5 w-full border border-border bg-background px-3 py-2 font-mono text-xs text-foreground focus:border-foreground focus:outline-none"
            />
          </div>

          <div className="border border-border bg-background p-3 space-y-2">
            <div className="font-mono text-[10px] uppercase tracking-wider text-accent">
              Visible Modules / Tabs (Turn Off to Hide)
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {[
                { key: "po", label: "Purchase Orders" },
                { key: "purchase_invoices", label: "Purchase Invoices" },
                { key: "so", label: "Sales Orders" },
                { key: "si", label: "Sales Invoices" },
                { key: "pi", label: "Proforma Invoices" },
                { key: "stock", label: "Stock" },
                { key: "bom", label: "BOM & Costing" },
                { key: "ocr", label: "OCR Invoice" },
                { key: "vendors", label: "Vendors" },
                { key: "payments", label: "Payments & Dues" },
                { key: "reports", label: "Reports" },
                { key: "balance_sheet", label: "Balance Sheet" },
                { key: "ca_suite", label: "CA & Audit Suite" },
                { key: "gst_reports", label: "GSTR Reports" },
              ].map((t) => (
                <label key={t.key} className="inline-flex items-center gap-2 font-mono text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={enabledTabs[t.key] !== false}
                    onChange={(e) =>
                      setEnabledTabs((prev) => ({ ...prev, [t.key]: e.target.checked }))
                    }
                    className="h-3.5 w-3.5 accent-foreground"
                  />
                  <span>{t.label}</span>
                </label>
              ))}
            </div>
          </div>

          {testResult && (
            <div
              className={`flex items-start gap-2 border p-3 text-xs ${
                testResult.connected
                  ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                  : "border-accent/40 bg-accent/5 text-foreground"
              }`}
            >
              {testResult.connected ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-accent" />}
              <div>
                <div className="font-mono text-[11px] font-semibold uppercase">
                  {testResult.connected ? "Connected to Tally Prime" : "Connection Failed"}
                </div>
                <div className="mt-0.5 font-mono text-[11px] text-muted">{testResult.status}</div>
                {testResult.companies?.length > 0 && (
                  <div className="mt-1 font-mono text-[11px]">Companies: {testResult.companies.join(", ")}</div>
                )}
              </div>
            </div>
          )}

          <div className="flex items-center justify-between border-t border-border pt-4">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleTest}
                disabled={testing}
                className="border border-border bg-surface px-3 py-2 font-mono text-xs font-medium text-foreground hover:border-foreground disabled:opacity-50"
              >
                {testing ? "TESTING..." : "TEST CONNECTION"}
              </button>
              <button
                type="button"
                onClick={async () => {
                  if (showLogs) return setShowLogs(false);
                  const res = await apiFetch("/api/tally/logs?lines=500").catch((e) => ({ lines: [e.message] }));
                  setLogsText((res.lines || []).join("\n"));
                  setShowLogs(true);
                }}
                className="border border-border bg-background px-3 py-2 font-mono text-xs text-muted hover:border-foreground hover:text-foreground"
              >
                {showLogs ? "HIDE LOGS" : "VIEW LOGS"}
              </button>
              {showLogs && (
                <button
                  type="button"
                  onClick={async () => {
                    const res = await apiFetch("/api/tally/logs?lines=2000").catch(() => null);
                    const fullText = res?.lines ? res.lines.join("\n") : logsText;
                    if (res?.lines) setLogsText(fullText);
                    try {
                      await navigator.clipboard.writeText(fullText || "");
                      setCopiedLogs(true);
                      setTimeout(() => setCopiedLogs(false), 2000);
                    } catch {
                      // fallback
                    }
                  }}
                  className="border border-accent bg-accent/10 px-3 py-2 font-mono text-xs font-medium text-accent hover:bg-accent hover:text-surface"
                >
                  {copiedLogs ? "COPIED!" : "COPY ALL LOGS"}
                </button>
              )}
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={onClose}
                className="border border-border bg-background px-3 py-2 font-mono text-xs text-muted hover:border-foreground hover:text-foreground"
              >
                CANCEL
              </button>
              <button
                type="submit"
                disabled={saving}
                className="bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
              >
                {saving ? "SAVING..." : "SAVE SETTINGS"}
              </button>
            </div>
          </div>

          {showLogs && (
            <pre className="max-h-48 overflow-auto border border-border bg-foreground p-3 font-mono text-[11px] text-surface whitespace-pre-wrap">
              {logsText || "No logs yet."}
            </pre>
          )}
        </form>
      </div>
    </div>
  );
}
