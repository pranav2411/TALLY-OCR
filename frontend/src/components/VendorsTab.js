"use client";
import { useEffect, useState } from "react";
import { Building2, CheckCircle2, Edit3, FileSpreadsheet, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { apiFetch, downloadModuleExcel } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";
import { TableSkeleton } from "@/components/Skeleton";

export default function VendorsTab({ onVendorsChanged }) {
  const { showAlert, showConfirm } = useUiDialog();
  const [partyMode, setPartyMode] = useState("vendors"); // "vendors" | "customers"
  const [vendors, setVendors] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [saving, setSaving] = useState(false);

  const [editingId, setEditingId] = useState(null);
  const [name, setName] = useState("");
  const [gstin, setGstin] = useState("");
  const [state, setState] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [paymentTerms, setPaymentTerms] = useState("");
  const [address, setAddress] = useState("");
  const [pushToTally, setPushToTally] = useState(true);
  const [visibleCount, setVisibleCount] = useState(100);

  const isCust = partyMode === "customers";
  const singular = isCust ? "Customer" : "Vendor";
  const plural = isCust ? "Customers" : "Vendors";
  const apiBase = isCust ? "/api/customers" : "/api/vendors";

  async function loadVendors() {
    setLoading(true);
    try {
      const res = await apiFetch(`${apiBase}?search=${encodeURIComponent(search)}`);
      setVendors((isCust ? res.customers : res.vendors) || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setVisibleCount(100);
    loadVendors();
  }, [search, partyMode]);

  function resetForm() {
    setEditingId(null);
    setName("");
    setGstin("");
    setState("");
    setPhone("");
    setEmail("");
    setPaymentTerms("");
    setAddress("");
    setPushToTally(true);
  }

  function startEdit(v) {
    setEditingId(v.id);
    setName(v.name || "");
    setGstin(v.gstin || "");
    setState(v.state || "");
    setPhone(v.phone || "");
    setEmail(v.email || "");
    setPaymentTerms(v.payment_terms || "");
    setAddress(v.address || "");
  }

  async function handleSyncFromTally() {
    setSyncing(true);
    try {
      const res = await apiFetch(`${apiBase}/sync-from-tally`, { method: "POST" });
      await showAlert(res.message, `${singular} Sync`);
      await loadVendors();
      onVendorsChanged?.();
    } catch (err) {
      await showAlert(err.message, "Sync Error");
    } finally {
      setSyncing(false);
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        name,
        gstin,
        state,
        phone,
        email,
        payment_terms: paymentTerms,
        address,
        push_to_tally: pushToTally,
      };
      if (editingId) {
        await apiFetch(`${apiBase}/${editingId}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await apiFetch(apiBase, { method: "POST", body: JSON.stringify(payload) });
      }
      resetForm();
      await loadVendors();
      onVendorsChanged?.();
    } catch (err) {
      await showAlert(err.message, "Save Error");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id) {
    if (!(await showConfirm(`Delete this ${singular.toLowerCase()} from local master?`, `Delete ${singular}`))) return;
    await apiFetch(`${apiBase}/${id}`, { method: "DELETE" });
    await loadVendors();
    onVendorsChanged?.();
  }

  return (
    <div className="space-y-6">
      {/* Vendors / Customers Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 border border-border bg-surface p-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => {
              resetForm();
              setPartyMode("vendors");
            }}
            className={`px-4 py-2 font-mono text-xs font-medium transition-colors ${
              !isCust
                ? "bg-foreground text-surface"
                : "border border-border bg-background text-muted hover:border-foreground hover:text-foreground"
            }`}
          >
            VENDORS (SUNDRY CREDITORS)
          </button>
          <button
            type="button"
            onClick={() => {
              resetForm();
              setPartyMode("customers");
            }}
            className={`px-4 py-2 font-mono text-xs font-medium transition-colors ${
              isCust
                ? "bg-foreground text-surface"
                : "border border-border bg-background text-muted hover:border-foreground hover:text-foreground"
            }`}
          >
            CUSTOMERS (SUNDRY DEBTORS)
          </button>
        </div>
        <span className="font-mono text-[11px] text-muted">
          Showing {plural} ({vendors.length})
        </span>
      </div>

      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">
              {isCust ? "Customer Master" : "Supplier Master"}
            </span>
            <h3 className="text-base font-semibold tracking-tight text-foreground">
              {editingId ? `Edit ${singular}` : `Add ${singular} (${isCust ? "Sundry Debtor" : "Sundry Creditor"})`}
            </h3>
          </div>
          <div className="flex flex-wrap gap-2">
            {!isCust && (
              <button
                type="button"
                onClick={() => downloadModuleExcel("vendors")}
                className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-2 font-mono text-xs text-foreground hover:border-foreground"
              >
                <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
              </button>
            )}
            <button
              type="button"
              onClick={handleSyncFromTally}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "SYNCING..." : `SYNC ${plural.toUpperCase()} FROM TALLY`}
            </button>
          </div>
        </div>

        <form onSubmit={handleSave} className="mt-4 space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">{singular} Name *</label>
              <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Ledger name..." className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">GSTIN</label>
              <input value={gstin} onChange={(e) => setGstin(e.target.value.toUpperCase())} placeholder="e.g. 08AAAAA0000A1Z5" className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">State</label>
              <input value={state} onChange={(e) => setState(e.target.value)} placeholder="e.g. Rajasthan" className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Phone</label>
              <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone / Mobile" className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Email</label>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Optional" className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Payment Terms</label>
              <input value={paymentTerms} onChange={(e) => setPaymentTerms(e.target.value)} placeholder="e.g. 30 Days Credit" className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
            <div className="sm:col-span-2">
              <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">Address</label>
              <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Full address..." className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-3">
            <label className="inline-flex items-center gap-2 font-mono text-xs text-foreground">
              <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
              Create / Update Ledger in Tally Prime ({isCust ? "Sundry Debtors" : "Sundry Creditors"})
            </label>
            <div className="flex gap-2">
              {editingId && (
                <button type="button" onClick={resetForm} className="border border-border bg-background px-4 py-2 font-mono text-xs text-foreground hover:border-foreground">
                  CANCEL
                </button>
              )}
              <button type="submit" disabled={saving} className="inline-flex items-center gap-1.5 bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50">
                <Plus className="h-3.5 w-3.5" />
                {saving ? "SAVING..." : editingId ? `UPDATE ${singular.toUpperCase()}` : `SAVE ${singular.toUpperCase()}`}
              </button>
            </div>
          </div>
        </form>
      </div>

      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-accent" />
            <h4 className="font-mono text-xs uppercase tracking-wider text-foreground">Saved {plural} ({vendors.length})</h4>
          </div>
          <div className="relative min-w-[240px]">
            <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-muted" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={`Search ${singular.toLowerCase()}, GSTIN, state...`} className="w-full border border-border bg-background pl-8 pr-3 py-1.5 text-xs focus:border-foreground focus:outline-none" />
          </div>
        </div>

        <div className="mt-3 overflow-x-auto max-h-[420px]">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 border-b border-border bg-background font-mono text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">{singular} Name</th>
                <th className="px-3 py-2">GSTIN</th>
                <th className="px-3 py-2">State</th>
                <th className="px-3 py-2">Phone</th>
                <th className="px-3 py-2">Email / Gmail</th>
                <th className="px-3 py-2">Tally</th>
                <th className="px-3 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading && !vendors.length ? (
                <tr><td colSpan={7}><TableSkeleton rows={6} cols={7} /></td></tr>
              ) : null}
              {vendors.slice(0, visibleCount).map((v) => (
                <tr key={v.id} className="hover:bg-background">
                  <td className="px-3 py-2 font-medium text-foreground">{v.name}</td>
                  <td className="px-3 py-2 font-mono text-xs text-muted">{v.gstin || "-"}</td>
                  <td className="px-3 py-2 text-xs text-muted">{v.state || "-"}</td>
                  <td className="px-3 py-2 font-mono text-xs text-muted">{v.phone || "-"}</td>
                  <td className="px-3 py-2 font-mono text-xs text-muted">{v.email || "-"}</td>
                  <td className="px-3 py-2">
                    {v.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Synced
                      </span>
                    ) : (
                      <span className="font-mono text-[11px] text-muted">Local</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button type="button" onClick={() => startEdit(v)} className="text-muted hover:text-foreground">
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => handleDelete(v.id)} className="text-muted hover:text-accent">
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {!loading && !vendors.length && (
                <tr>
                  <td colSpan={7} className="py-8 text-center font-mono text-xs text-muted">
                    No vendors yet. Click &ldquo;SYNC VENDORS FROM TALLY&rdquo; or add one above.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {vendors.length > visibleCount && (
          <div className="mt-3 flex items-center justify-between border-t border-border pt-3 font-mono text-xs text-muted">
            <span>Showing {visibleCount} of {vendors.length} vendors</span>
            <button type="button" onClick={() => setVisibleCount((c) => c + 100)} className="border border-border bg-background px-3 py-1.5 text-[11px] font-medium text-foreground hover:border-foreground">
              LOAD 100 MORE
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
