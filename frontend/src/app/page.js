"use client";
import { useEffect, useRef, useState } from "react";
import {
  BarChart3,
  Boxes,
  Building2,
  Calculator,
  ClipboardList,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  Landmark,
  LayoutDashboard,
  Receipt,
  RefreshCw,
  Scale,
  ScanLine,
  Settings,
  ShoppingCart,
  Download,
  Wallet,
} from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";
import { CardGridSkeleton } from "@/components/Skeleton";
import { MagneticButton, ProgressButton } from "@/components/MotionUI";
import TallySettingsModal from "@/components/TallySettingsModal";
import PurchaseOrdersTab from "@/components/PurchaseOrdersTab";
import PurchaseInvoicesTab from "@/components/PurchaseInvoicesTab";
import SalesOrdersTab from "@/components/SalesOrdersTab";
import SalesInvoicesTab from "@/components/SalesInvoicesTab";
import ProformaInvoicesTab from "@/components/ProformaInvoicesTab";
import StockTab from "@/components/StockTab";
import BomCostingTab from "@/components/BomCostingTab";
import OcrInvoicesTab from "@/components/OcrInvoicesTab";
import VendorsTab from "@/components/VendorsTab";
import PaymentsTab from "@/components/PaymentsTab";
import ReportsTab from "@/components/ReportsTab";
import BalanceSheetTab from "@/components/BalanceSheetTab";
import CASuiteTab from "@/components/CASuiteTab";
import GstrReportsTab from "@/components/GstrReportsTab";
import LicenseGate from "@/components/LicenseGate";

const NAV_ITEMS = [
  { id: "dashboard", label: "Overview", icon: LayoutDashboard },
  { id: "po", label: "Purchase Orders", icon: ShoppingCart },
  { id: "purchase_invoices", label: "Purchase Invoices", icon: FileCheck2 },
  { id: "so", label: "Sales Orders", icon: ClipboardList },
  { id: "si", label: "Sales Invoices", icon: Receipt },
  { id: "pi", label: "Proforma Invoices", icon: FileText },
  { id: "stock", label: "Stock", icon: Boxes },
  { id: "bom", label: "BOM & Costing", icon: Calculator },
  { id: "ocr", label: "OCR Invoice -> Tally", icon: ScanLine },
  { id: "vendors", label: "Vendors", icon: Building2 },
  { id: "payments", label: "Payments & Dues", icon: Wallet },
  { id: "reports", label: "Reports", icon: BarChart3 },
  { id: "balance_sheet", label: "Balance Sheet", icon: Scale },
  { id: "ca_suite", label: "CA & Audit Suite", icon: Landmark },
  { id: "gst_reports", label: "GSTR Reports", icon: FileSpreadsheet },
];

const SHORTCUTS = [
  { keys: "Alt + 1", label: "Overview", tab: "dashboard" },
  { keys: "Alt + 2", label: "Purchase Orders", tab: "po" },
  { keys: "Alt + 3", label: "Purchase Invoices", tab: "purchase_invoices" },
  { keys: "Alt + 4", label: "Sales Orders", tab: "so" },
  { keys: "Alt + 5", label: "Sales Invoices", tab: "si" },
  { keys: "Alt + 6", label: "Proforma Invoices", tab: "pi" },
  { keys: "Alt + 7", label: "Stock", tab: "stock" },
  { keys: "Alt + 8", label: "BOM & Costing", tab: "bom" },
  { keys: "Alt + 9", label: "OCR Invoice -> Tally", tab: "ocr" },
  { keys: "Alt + V", label: "Vendors & Customers", tab: "vendors" },
  { keys: "Alt + M", label: "Payments & Dues", tab: "payments" },
  { keys: "Alt + R", label: "Reports & Statements", tab: "reports" },
  { keys: "Alt + B", label: "Balance Sheet", tab: "balance_sheet" },
  { keys: "Alt + C", label: "CA & Audit Suite", tab: "ca_suite" },
  { keys: "Alt + G", label: "GSTR Reports", tab: "gst_reports" },
  { keys: "Alt + S", label: "Sync Stock & BOMs", action: "sync" },
  { keys: "Alt + U", label: "Open Tally URL / Settings", action: "settings" },
  { keys: "Ctrl + P", label: "Print Current View / PDF", action: "noop" },
  { keys: "F5 / Ctrl + R", label: "Reload App", action: "noop" },
  { keys: "Esc", label: "Close Settings Modal", action: "close" },
];

export default function HomePage() {
  const { showAlert, showToast } = useUiDialog();
  const [activeTab, setActiveTabState] = useState("dashboard");
  const [mountedTabs, setMountedTabs] = useState({ dashboard: true });
  const setActiveTab = (tabId) => {
    setMountedTabs((prev) => (prev[tabId] ? prev : { ...prev, [tabId]: true }));
    setActiveTabState(tabId);
  };
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const navRef = useRef(null);
  const [pillStyle, setPillStyle] = useState({ top: 12, height: 36, opacity: 0 });
  const [tallyStatus, setTallyStatus] = useState({
    connected: false,
    url: "http://127.0.0.1:9000",
    company: "",
    status: "Checking...",
  });
  const [stockItems, setStockItems] = useState([]);
  const [totalStockValue, setTotalStockValue] = useState(0);
  const [boms, setBoms] = useState([]);
  const [poCount, setPoCount] = useState(0);
  const [tallyPoCount, setTallyPoCount] = useState(0);
  const [piCount, setPiCount] = useState(0);
  const [invCount, setInvCount] = useState(0);
  const [syncingAll, setSyncingAll] = useState(false);
  const [overviewReady, setOverviewReady] = useState(false);
  const [reorderItem, setReorderItem] = useState(null);
  const [enabledTabs, setEnabledTabs] = useState({});
  const [companies, setCompanies] = useState([]);
  const [switchingCompany, setSwitchingCompany] = useState(false);
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false);
  const [autoSyncIntervalMin, setAutoSyncIntervalMin] = useState(15);
  const [lastAutoSyncAt, setLastAutoSyncAt] = useState("");
  const [isDesktopApp, setIsDesktopApp] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  async function refreshAll() {
    try {
      const [st, cfgRes, stockRes, bomRes, poRes, tallyPoRes, piRes, invRes] = await Promise.all([
        apiFetch("/api/tally/status").catch((e) => ({ connected: false, url: "http://127.0.0.1:9000", status: e.message })),
        apiFetch("/api/tally/settings").catch(() => ({})),
        apiFetch("/api/stock").catch(() => ({ items: [], total_stock_value: 0 })),
        apiFetch("/api/boms").catch(() => ({ boms: [] })),
        apiFetch("/api/purchase-orders").catch(() => ({ purchase_orders: [] })),
        apiFetch("/api/purchase-orders/tally").catch(() => ({ purchase_orders: [] })),
        apiFetch("/api/proforma").catch(() => ({ proforma_invoices: [] })),
        apiFetch("/api/invoices").catch(() => ({ invoices: [] })),
      ]);
      setTallyStatus(st);
      apiFetch("/api/ca/companies")
        .then((cRes) => setCompanies(cRes?.companies || []))
        .catch(() => {});
      if (cfgRes?.enabled_tabs) {
        setEnabledTabs(cfgRes.enabled_tabs);
        if (activeTab !== "dashboard" && cfgRes.enabled_tabs[activeTab] === false) {
          setActiveTab("dashboard");
        }
      }
      setAutoSyncEnabled(Boolean(cfgRes?.auto_sync_enabled));
      setAutoSyncIntervalMin(Number(cfgRes?.auto_sync_interval_minutes || 15));
      setStockItems(stockRes.items || []);
      setTotalStockValue(stockRes.total_stock_value || 0);
      setBoms(bomRes.boms || []);
      setPoCount((poRes.purchase_orders || []).length);
      setTallyPoCount((tallyPoRes.purchase_orders || []).length);
      setPiCount((piRes.proforma_invoices || []).length);
      setInvCount((invRes.invoices || []).length);
    } catch {
      // handled per call
    } finally {
      setOverviewReady(true);
    }
  }

  useEffect(() => {
    setIsDesktopApp(Boolean(typeof window !== "undefined" && window.tallyDesktop?.isDesktop));
    refreshAll();
    const timer = setInterval(() => {
      apiFetch("/api/tally/status")
        .then((st) => setTallyStatus(st))
        .catch(() => {});
    }, 25000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const navEl = navRef.current;
    if (!navEl) return;
    const activeBtn = navEl.querySelector(`[data-tab-id="${activeTab}"]`);
    if (activeBtn) {
      setPillStyle({
        top: activeBtn.offsetTop,
        height: activeBtn.offsetHeight,
        opacity: 1,
      });
    }
  }, [activeTab, enabledTabs, sidebarOpen]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === "Escape" && settingsOpen) {
        setSettingsOpen(false);
        return;
      }
      if (!e.altKey || e.ctrlKey || e.metaKey) return;
      const k = e.key.toLowerCase();
      const keyMap = {
        "1": "dashboard",
        "2": "po",
        "3": "purchase_invoices",
        "4": "so",
        "5": "si",
        "6": "pi",
        "7": "stock",
        "8": "bom",
        "9": "ocr",
        v: "vendors",
        m: "payments",
        r: "reports",
        b: "balance_sheet",
        c: "ca_suite",
        g: "gst_reports",
      };
      if (keyMap[k]) {
        const target = keyMap[k];
        if (target === "dashboard" || enabledTabs[target] !== false) {
          e.preventDefault();
          setActiveTab(target);
        }
      } else if (k === "s") {
        e.preventDefault();
        handleQuickSyncAll();
      } else if (k === "u") {
        e.preventDefault();
        setSettingsOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [settingsOpen, enabledTabs]);

  useEffect(() => {
    if (!autoSyncEnabled || !tallyStatus.connected) return;
    const ms = Math.max(1, autoSyncIntervalMin) * 60 * 1000;
    const syncOnce = async () => {
      try {
        await apiFetch("/api/tally/sync-stock", { method: "POST" }).catch(() => {});
        await apiFetch("/api/tally/sync-boms", { method: "POST" }).catch(() => {});
        await apiFetch("/api/vendors/sync-from-tally", { method: "POST" }).catch(() => {});
        await apiFetch("/api/customers/sync-from-tally", { method: "POST" }).catch(() => {});
        await apiFetch("/api/sales-invoices/sync-from-tally", { method: "POST" }).catch(() => {});
        const now = new Date();
        setLastAutoSyncAt(now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
        await refreshAll();
      } catch {
        // silent background sync
      }
    };
    const timer = setInterval(syncOnce, ms);
    return () => clearInterval(timer);
  }, [autoSyncEnabled, autoSyncIntervalMin, tallyStatus.connected]);

  async function handleQuickSyncAll() {
    setSyncingAll(true);
    try {
      const sRes = await apiFetch("/api/tally/sync-stock", { method: "POST" });
      const bRes = await apiFetch("/api/tally/sync-boms", { method: "POST" });
      showToast(`${sRes.message} · ${bRes.message}`);
      await refreshAll();
    } catch (err) {
      await showAlert(err.message, "Sync Error");
    } finally {
      setSyncingAll(false);
    }
  }

  return (
    <LicenseGate>
    <div className="min-h-screen flex flex-col">
      {/* Swiss Sticky Header */}
      <header className="no-print sticky top-0 z-40 border-b border-border bg-surface/95 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <img src="/logo.svg" alt="Tally Live ERP" className="h-7 w-7 border border-foreground" />
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-semibold tracking-tight text-foreground">
                Tally Live ERP
              </span>
              <span
                className={`border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${
                  tallyStatus.connected
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                    : "border-accent/40 bg-accent/10 text-accent"
                }`}
              >
                {tallyStatus.connected ? `ONLINE · ${tallyStatus.company}` : "TALLY OFFLINE"}
              </span>
              {tallyStatus.connected && companies.length > 1 && (
                <select
                  value={tallyStatus.company || ""}
                  disabled={switchingCompany}
                  onChange={async (e) => {
                    const nextCo = e.target.value;
                    if (!nextCo) return;
                    setSwitchingCompany(true);
                    try {
                      await apiFetch("/api/ca/switch-company", {
                        method: "POST",
                        body: JSON.stringify({ company_name: nextCo }),
                      });
                      await refreshAll();
                    } finally {
                      setSwitchingCompany(false);
                    }
                  }}
                  title="Switch active Tally Company"
                  className="border border-border bg-background px-1.5 py-0.5 font-mono text-[10px] text-foreground"
                >
                  {companies.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              )}
              {autoSyncEnabled && (
                <span className="hidden sm:inline-block border border-border bg-background px-1.5 py-0.5 font-mono text-[10px] text-muted" title={`Auto-sync every ${autoSyncIntervalMin} min`}>
                  AUTO-SYNC {autoSyncIntervalMin}M{lastAutoSyncAt ? ` · ${lastAutoSyncAt}` : ""}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {isDesktopApp && (
              <ProgressButton
                type="button"
                loading={checkingUpdate}
                loadingText="CHECKING..."
                onClick={async () => {
                  setCheckingUpdate(true);
                  try {
                    await window.tallyDesktop.checkForUpdates();
                  } finally {
                    setCheckingUpdate(false);
                  }
                }}
                className="inline-flex h-8 items-center gap-1.5 border border-border bg-surface px-2.5 font-mono text-[11px] text-muted transition-colors hover:border-foreground hover:text-foreground disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">UPDATE APP</span>
              </ProgressButton>
            )}
            <MagneticButton
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="inline-flex h-8 items-center gap-1.5 border border-border bg-surface px-2.5 font-mono text-[11px] text-muted transition-colors hover:border-foreground hover:text-foreground"
            >
              <Settings className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">TALLY URL</span>
            </MagneticButton>
            <ProgressButton
              type="button"
              onClick={handleQuickSyncAll}
              loading={syncingAll}
              loadingText="SYNCING..."
              className="min-w-[114px] inline-flex h-8 items-center gap-1.5 bg-foreground px-3 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingAll ? "animate-spin" : ""}`} />
              <span>SYNC TALLY</span>
            </ProgressButton>
          </div>
        </div>
      </header>

      {/* Left Collapsible Hover Vertical Sidebar */}
      <aside
        onMouseEnter={() => setSidebarOpen(true)}
        onMouseLeave={() => setSidebarOpen(false)}
        className={`no-print fixed left-0 top-14 bottom-0 z-30 flex flex-col border-r border-border bg-surface/95 backdrop-blur-md transition-all duration-200 ease-in-out ${
          sidebarOpen ? "w-64 shadow-xl" : "w-14"
        }`}
      >
        <nav ref={navRef} className="relative flex-1 space-y-1 overflow-y-auto overflow-x-hidden py-3">
          {/* Gliding Active Tab Pill */}
          <div
            aria-hidden="true"
            style={{
              transform: `translateY(${pillStyle.top}px)`,
              height: `${pillStyle.height}px`,
              opacity: pillStyle.opacity,
            }}
            className="pointer-events-none absolute left-0 right-0 top-0 border-l-2 border-accent bg-background transition-all duration-250 ease-[cubic-bezier(0.22,1,0.36,1)]"
          />
          {NAV_ITEMS.filter((item) => item.id === "dashboard" || enabledTabs[item.id] !== false).map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            const sc = SHORTCUTS.find((s) => s.tab === item.id);
            return (
              <button
                key={item.id}
                data-tab-id={item.id}
                type="button"
                title={`${item.label}${sc ? ` (${sc.keys})` : ""}`}
                onClick={() => setActiveTab(item.id)}
                className={`relative z-10 flex w-full items-center gap-3 px-4 py-2.5 text-left font-mono text-[11px] uppercase tracking-wide transition-colors ${
                  active
                    ? "font-semibold text-foreground"
                    : "text-muted hover:text-foreground"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 transition-transform duration-200 ${active ? "text-accent scale-110" : ""}`} />
                <span
                  className={`whitespace-nowrap transition-opacity duration-150 ${
                    sidebarOpen ? "opacity-100" : "pointer-events-none opacity-0"
                  }`}
                >
                  {item.label}
                </span>
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Main Workspace */}
      <div className="pl-14 flex-1 flex flex-col">
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        <div className={activeTab === "dashboard" ? "" : "hidden"}>
          <div className="space-y-6">
            {/* Focus Banner */}
            <div className="border border-border bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <span className="font-mono text-[10px] uppercase tracking-wider text-accent">
                    Active Gateway
                  </span>
                  <h2 className="mt-0.5 text-lg font-semibold tracking-tight text-foreground">
                    {tallyStatus.url} <span className="font-mono text-xs font-normal text-muted">({tallyStatus.company || "No Company"})</span>
                  </h2>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => setSettingsOpen(true)}
                    className="border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
                  >
                    CONFIGURE PUBLIC LINK / PORT 9000
                  </button>
                  <button
                    onClick={handleQuickSyncAll}
                    disabled={syncingAll}
                    className="bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
                  >
                    {syncingAll ? "SYNCING..." : "SYNC STOCK & BOMS"}
                  </button>
                </div>
              </div>
            </div>

            {/* KPI Grid */}
            {!overviewReady ? (
              <CardGridSkeleton count={4} />
            ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {enabledTabs.stock !== false && (
                <button
                  onClick={() => setActiveTab("stock")}
                  className="border border-border bg-surface p-5 text-left transition-colors hover:border-foreground"
                >
                  <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Stock Items</div>
                  <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{stockItems.length}</div>
                  <div className="mt-1 font-mono text-xs text-muted">Val: {formatINR(totalStockValue)}</div>
                </button>
              )}
              {enabledTabs.po !== false && (
                <button
                  onClick={() => setActiveTab("po")}
                  className="border border-border bg-surface p-5 text-left transition-colors hover:border-foreground"
                >
                  <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Purchase Orders</div>
                  <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{poCount + tallyPoCount}</div>
                  <div className="mt-1 font-mono text-xs text-muted">{poCount} app · {tallyPoCount} Tally</div>
                </button>
              )}
              {enabledTabs.bom !== false && (
                <button
                  onClick={() => setActiveTab("bom")}
                  className="border border-border bg-surface p-5 text-left transition-colors hover:border-foreground"
                >
                  <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Product BOMs</div>
                  <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{boms.length}</div>
                  <div className="mt-1 font-mono text-xs text-muted">Material &amp; total costing</div>
                </button>
              )}
              {(enabledTabs.ocr !== false || enabledTabs.purchase_invoices !== false) && (
                <button
                  onClick={() => setActiveTab(enabledTabs.ocr !== false ? "ocr" : "purchase_invoices")}
                  className="border border-border bg-surface p-5 text-left transition-colors hover:border-foreground"
                >
                  <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Purchase / OCR Invoices</div>
                  <div className="mt-2 font-mono text-2xl font-semibold text-foreground">{invCount}</div>
                  <div className="mt-1 font-mono text-xs text-muted">Scan, link PO &amp; post to Tally</div>
                </button>
              )}
            </div>
            )}

            {/* Workflow + Quick Action */}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="border border-border bg-surface p-5">
                <div className="font-mono text-[10px] uppercase tracking-wider text-accent">Workflow</div>
                <h3 className="mt-1 text-sm font-semibold text-foreground">Tally Operations Sequence</h3>
                <ol className="mt-3 space-y-2 text-xs text-muted list-decimal list-inside">
                  <li>Set Tally URL (<code className="border border-border bg-background px-1 font-mono">127.0.0.1:9000</code> or public link) in <strong>TALLY URL</strong>.</li>
                  <li>Click <strong>SYNC TALLY</strong> to pull Stock, Closing Rates, and BOMs.</li>
                  {enabledTabs.po !== false && <li>Create <strong>Purchase Orders (PO)</strong> &amp; sync from Tally.</li>}
                  {enabledTabs.ocr !== false && <li>Scan supplier bills in <strong>OCR Invoice &rarr; Tally</strong>, link to PO, and post Purchase Voucher.</li>}
                  {enabledTabs.reports !== false && <li>View live <strong>Reports &amp; GST</strong> with PDF / Excel / GSTR-2B export.</li>}
                </ol>
              </div>
              {enabledTabs.pi !== false ? (
                <div className="border border-border bg-surface p-5 flex flex-col justify-between">
                  <div>
                    <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Sales / Quotations</div>
                    <h3 className="mt-1 text-sm font-semibold text-foreground">Proforma Invoices (PI)</h3>
                    <p className="mt-2 font-mono text-xs text-muted">Total PIs created: <strong className="text-foreground">{piCount}</strong></p>
                  </div>
                  <button
                    onClick={() => setActiveTab("pi")}
                    className="mt-4 w-fit bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent"
                  >
                    OPEN PROFORMA INVOICES
                  </button>
                </div>
              ) : enabledTabs.reports !== false ? (
                <div className="border border-border bg-surface p-5 flex flex-col justify-between">
                  <div>
                    <div className="font-mono text-[10px] uppercase tracking-wider text-muted">Analytics &amp; GST</div>
                    <h3 className="mt-1 text-sm font-semibold text-foreground">Tally Reports &amp; GST</h3>
                    <p className="mt-2 font-mono text-xs text-muted">Download PDF / Excel reports &amp; reconcile GSTR-2B.</p>
                  </div>
                  <button
                    onClick={() => setActiveTab("reports")}
                    className="mt-4 w-fit bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent"
                  >
                    OPEN REPORTS
                  </button>
                </div>
              ) : null}
            </div>

            {/* Keyboard Shortcuts + What This App Can Do */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="border border-border bg-surface p-5">
                <div className="font-mono text-[10px] uppercase tracking-wider text-accent">Fast Navigation</div>
                <h3 className="mt-1 text-sm font-semibold text-foreground">Keyboard Shortcuts (Work Like Tally)</h3>
                <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                  {SHORTCUTS.map((sc) => (
                    <button
                      key={sc.keys}
                      type="button"
                      onClick={() => {
                        if (sc.tab && (sc.tab === "dashboard" || enabledTabs[sc.tab] !== false)) setActiveTab(sc.tab);
                        else if (sc.action === "sync") handleQuickSyncAll();
                        else if (sc.action === "settings") setSettingsOpen(true);
                      }}
                      className="flex items-center justify-between border border-border/70 bg-background/60 px-2.5 py-1.5 text-left text-xs hover:border-foreground"
                    >
                      <span className="text-foreground">{sc.label}</span>
                      <kbd className="border border-border bg-surface px-1.5 py-0.5 font-mono text-[10px] text-accent">
                        {sc.keys}
                      </kbd>
                    </button>
                  ))}
                </div>
              </div>

              <div className="border border-border bg-surface p-5">
                <div className="font-mono text-[10px] uppercase tracking-wider text-accent">Capabilities</div>
                <h3 className="mt-1 text-sm font-semibold text-foreground">What Tally Live ERP Can Do</h3>
                <ul className="mt-3 space-y-2 text-xs text-muted">
                  <li><strong className="text-foreground">Live Tally Sync &amp; Auto-Launch:</strong> Auto-start TallyPrime, switch open companies, and auto-sync masters &amp; vouchers on schedule.</li>
                  <li><strong className="text-foreground">Orders, Billing &amp; 1-Click Share:</strong> Create, edit, and push PO, SO, PI, and Sales Invoices to Tally; share Tally-format PDF bills via WhatsApp or Email.</li>
                  <li><strong className="text-foreground">AI OCR Bill Scanning:</strong> Scan supplier invoices (PDF/image), match against POs, auto-calculate GST, and post Purchase Vouchers to Tally.</li>
                  <li><strong className="text-foreground">Stock, BOM &amp; Manufacturing Costing:</strong> Track live closing stock, low-stock alerts, raw material BOMs, and post Manufacturing Stock Journals.</li>
                  <li><strong className="text-foreground">Payments &amp; Dues:</strong> Track live Receivables/Payables and record Payment/Receipt vouchers directly into Tally.</li>
                  <li><strong className="text-foreground">CA &amp; Audit Suite:</strong> Expandable Balance Sheet, Profit &amp; Loss, and Trial Balance with expanded-only Excel export, GSTR-1/3B/2B, TDS alerts, Bank Reconciliation (BRS), and 1-Click CA Audit Pack — all auto-saved to Downloads.</li>
                </ul>
              </div>
            </div>
          </div>
        </div>

        {mountedTabs.po && enabledTabs.po !== false && (
          <div className={activeTab === "po" ? "" : "hidden"}>
            <PurchaseOrdersTab stockItems={stockItems} prefillItem={reorderItem} />
          </div>
        )}
        {mountedTabs.purchase_invoices && enabledTabs.purchase_invoices !== false && (
          <div className={activeTab === "purchase_invoices" ? "" : "hidden"}>
            <PurchaseInvoicesTab onChanged={refreshAll} />
          </div>
        )}
        {mountedTabs.so && enabledTabs.so !== false && (
          <div className={activeTab === "so" ? "" : "hidden"}>
            <SalesOrdersTab stockItems={stockItems} boms={boms} onChanged={refreshAll} />
          </div>
        )}
        {mountedTabs.si && (
          <div className={activeTab === "si" ? "" : "hidden"}>
            <SalesInvoicesTab stockItems={stockItems} boms={boms} onChanged={refreshAll} />
          </div>
        )}
        {mountedTabs.pi && (
          <div className={activeTab === "pi" ? "" : "hidden"}>
            <ProformaInvoicesTab boms={boms} />
          </div>
        )}
        {mountedTabs.stock && (
          <div className={activeTab === "stock" ? "" : "hidden"}>
            <StockTab
              onStockChanged={refreshAll}
              onReorderItem={(item) => {
                setReorderItem({ ...item });
                setActiveTab("po");
              }}
            />
          </div>
        )}
        {mountedTabs.bom && (
          <div className={activeTab === "bom" ? "" : "hidden"}>
            <BomCostingTab boms={boms} stockItems={stockItems} onRefresh={refreshAll} />
          </div>
        )}
        {mountedTabs.ocr && (
          <div className={activeTab === "ocr" ? "" : "hidden"}>
            <OcrInvoicesTab stockItems={stockItems} onChanged={refreshAll} />
          </div>
        )}
        {mountedTabs.vendors && enabledTabs.vendors !== false && (
          <div className={activeTab === "vendors" ? "" : "hidden"}>
            <VendorsTab onVendorsChanged={refreshAll} />
          </div>
        )}
        {mountedTabs.payments && enabledTabs.payments !== false && (
          <div className={activeTab === "payments" ? "" : "hidden"}>
            <PaymentsTab />
          </div>
        )}
        {mountedTabs.reports && enabledTabs.reports !== false && (
          <div className={activeTab === "reports" ? "" : "hidden"}>
            <ReportsTab />
          </div>
        )}
        {mountedTabs.balance_sheet && enabledTabs.balance_sheet !== false && (
          <div className={activeTab === "balance_sheet" ? "" : "hidden"}>
            <BalanceSheetTab />
          </div>
        )}
        {mountedTabs.ca_suite && enabledTabs.ca_suite !== false && (
          <div className={activeTab === "ca_suite" ? "" : "hidden"}>
            <CASuiteTab />
          </div>
        )}
        {mountedTabs.gst_reports && enabledTabs.gst_reports !== false && (
          <div className={activeTab === "gst_reports" ? "" : "hidden"}>
            <GstrReportsTab />
          </div>
        )}
      </main>
      </div>

      <TallySettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={refreshAll}
      />
    </div>
    </LicenseGate>
  );
}
