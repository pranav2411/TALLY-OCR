"use client";
import { useEffect, useState } from "react";
import { ArrowDownLeft, ArrowUpRight, CheckCircle2, FileSpreadsheet, Mail, MessageCircle, RefreshCw, Send, Trash2 } from "lucide-react";
import { apiFetch, downloadModuleExcel, formatDateDMY, formatINR } from "@/lib/api";
import { useUiDialog } from "@/components/UiDialogProvider";
import { TableSkeleton } from "@/components/Skeleton";
import DateInput from "@/components/DateInput";
import { ExpandableSearch } from "@/components/MotionUI";

export default function PaymentsTab() {
  const { showAlert, showConfirm } = useUiDialog();
  const today = new Date().toISOString().slice(0, 10);
  const nowDate = new Date();
  const fyStartYear = nowDate.getMonth() >= 3 ? nowDate.getFullYear() : nowDate.getFullYear() - 1;
  const fyStart = `${fyStartYear}-04-01`;

  const [fromDate, setFromDate] = useState(fyStart);
  const [toDate, setToDate] = useState(today);
  const [outstanding, setOutstanding] = useState({
    source: "OFFLINE",
    receivables: [],
    payables: [],
    total_receivable: 0,
    total_payable: 0,
  });
  const [payments, setPayments] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [syncingHistory, setSyncingHistory] = useState(false);
  const [saving, setSaving] = useState(false);
  const [companyName, setCompanyName] = useState("Our Company");

  const [voucherType, setVoucherType] = useState("PAYMENT");
  const [voucherNumber, setVoucherNumber] = useState("");
  const [voucherDate, setVoucherDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [partyName, setPartyName] = useState("");
  const [paymentMode, setPaymentMode] = useState("Bank");
  const [bankLedger, setBankLedger] = useState("Cash");
  const [amount, setAmount] = useState("");
  const [referenceNo, setReferenceNo] = useState("");
  const [narration, setNarration] = useState("");
  const [pushToTally, setPushToTally] = useState(true);

  async function loadAll(vType = voucherType, f = fromDate, t = toDate) {
    setLoading(true);
    const params = new URLSearchParams();
    if (f) params.set("from_date", f);
    if (t) params.set("to_date", t);
    const qs = params.toString() ? `?${params.toString()}` : "";
    try {
      const [outRes, listRes, nextRes] = await Promise.all([
        apiFetch(`/api/payments/outstanding${qs}`).catch(() => ({
          source: "OFFLINE",
          receivables: [],
          payables: [],
          total_receivable: 0,
          total_payable: 0,
        })),
        apiFetch("/api/payments"),
        apiFetch(`/api/payments/next-number?voucher_type=${vType}`),
      ]);
      setOutstanding(outRes);
      setPayments(listRes.payments || []);
      setVoucherNumber(nextRes.voucher_number || "");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
    apiFetch("/api/tally/settings")
      .then((s) => {
        if (s?.tally_company) setCompanyName(s.tally_company);
      })
      .catch(() => {});
  }, []);

  async function handleTypeChange(nextType) {
    setVoucherType(nextType);
    const nextRes = await apiFetch(`/api/payments/next-number?voucher_type=${nextType}`);
    setVoucherNumber(nextRes.voucher_number || "");
  }

  async function handleSyncFromTally() {
    setSyncingHistory(true);
    const params = new URLSearchParams();
    if (fromDate) params.set("from_date", fromDate);
    if (toDate) params.set("to_date", toDate);
    const qs = params.toString() ? `?${params.toString()}` : "";
    try {
      const res = await apiFetch(`/api/payments/sync-from-tally${qs}`, { method: "POST" });
      await loadAll();
      await showAlert(res.message || "Synced payments & receipts from Tally.", { title: "Tally Sync" });
    } catch (err) {
      await showAlert(err.message, { title: "Sync Failed" });
    } finally {
      setSyncingHistory(false);
    }
  }

  function buildReminderText(r) {
    const asOf = formatDateDMY(toDate || today);
    return (
      `Dear ${r.party_name},\n\n` +
      `This is a polite payment reminder from ${companyName}.\n` +
      `Your outstanding balance as on ${asOf} is ${formatINR(r.amount)}.\n\n` +
      `Kindly arrange the payment at the earliest and share the transaction reference.\n\n` +
      `Thank you,\n${companyName}`
    );
  }

  function handleWhatsAppReminder(r) {
    const msg = buildReminderText(r);
    const digits = String(r.phone || "").replace(/\D/g, "");
    const phoneParam = digits.length === 10 ? `91${digits}` : digits;
    const url = phoneParam
      ? `https://wa.me/${phoneParam}?text=${encodeURIComponent(msg)}`
      : `https://wa.me/?text=${encodeURIComponent(msg)}`;
    window.open(url, "_blank");
  }

  function handleEmailReminder(r) {
    const asOf = formatDateDMY(toDate || today);
    const subject = `Payment Reminder: ${formatINR(r.amount)} Outstanding as on ${asOf} — ${companyName}`;
    const body = buildReminderText(r);
    const to = (r.email || "").trim();
    window.open(`mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`, "_blank");
  }

  function prefillFromParty(type, party, amt) {
    handleTypeChange(type);
    setPartyName(party);
    setAmount(String(amt));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!partyName.trim() || Number(amount) <= 0) {
      return showAlert("Enter party name and positive amount.", "Validation");
    }
    setSaving(true);
    try {
      await apiFetch("/api/payments", {
        method: "POST",
        body: JSON.stringify({
          voucher_number: voucherNumber,
          voucher_date: voucherDate,
          voucher_type: voucherType,
          party_name: partyName,
          payment_mode: paymentMode,
          bank_ledger: bankLedger,
          amount: Number(amount),
          reference_no: referenceNo,
          narration,
          push_to_tally: pushToTally,
        }),
      });
      setPartyName("");
      setAmount("");
      setReferenceNo("");
      setNarration("");
      await loadAll(voucherType);
    } catch (err) {
      await showAlert(err.message, "Error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePush(id) {
    const res = await apiFetch(`/api/payments/${id}/push-to-tally`, { method: "POST" });
    await showAlert(res.message, "Tally Push");
    loadAll();
  }

  async function handleDelete(id) {
    const ok = await showConfirm("Delete this Payment/Receipt record?", "Confirm Delete");
    if (!ok) return;
    await apiFetch(`/api/payments/${id}`, { method: "DELETE" });
    loadAll();
  }

  return (
    <div className="space-y-6">
      {/* Date Filter Bar for Receivables & Payables */}
      <div className="flex flex-wrap items-end justify-between gap-3 border border-border bg-surface p-4">
        <div>
          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Tally Outstanding Filter</span>
          <div className="text-xs text-muted">
            Showing Dr balances in Sundry Debtors (To Collect) &amp; Cr balances in Sundry Creditors (To Pay)
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="block font-mono text-[10px] uppercase text-muted">From</label>
            <DateInput
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase text-muted">To (As Of)</label>
            <DateInput
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="mt-1 w-36 border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
            />
          </div>
          <button
            type="button"
            onClick={() => {
              setFromDate(fyStart);
              setToDate(today);
              loadAll(voucherType, fyStart, today);
            }}
            className="border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground hover:border-foreground"
          >
            This FY
          </button>
          <button
            type="button"
            onClick={() => {
              setFromDate("");
              setToDate("");
              loadAll(voucherType, "", "");
            }}
            className="border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground hover:border-foreground"
          >
            All Time
          </button>
          <button
            type="button"
            onClick={() => loadAll(voucherType, fromDate, toDate)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 bg-foreground px-3.5 py-1.5 font-mono text-xs font-medium text-surface hover:bg-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> APPLY
          </button>
        </div>
      </div>

      {/* Tally Outstanding Summary */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="border border-border bg-surface p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div>
              <span className="font-mono text-[10px] uppercase tracking-wider text-emerald-700">Receivables (Debtors)</span>
              <h3 className="text-base font-semibold text-foreground">
                To Collect: {formatINR(outstanding.total_receivable)}
              </h3>
            </div>
            <button onClick={() => loadAll()} disabled={loading} className="inline-flex items-center gap-1 border border-border bg-background px-2.5 py-1 font-mono text-[11px] text-muted hover:border-foreground hover:text-foreground disabled:opacity-50">
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> {loading ? "SYNCING..." : "SYNC TALLY"}
            </button>
          </div>
          <div className="mt-3 max-h-56 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                <tr>
                  <th className="px-2.5 py-1.5">Customer</th>
                  <th className="px-2.5 py-1.5 text-right">Due</th>
                  <th className="px-2.5 py-1.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {loading && !(outstanding.receivables || []).length ? (
                  <tr><td colSpan={3}><TableSkeleton rows={4} cols={3} /></td></tr>
                ) : null}
                {(outstanding.receivables || []).map((r, i) => (
                  <tr key={i}>
                    <td className="px-2.5 py-1.5 font-medium">{r.party_name}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(r.amount)}</td>
                    <td className="px-2.5 py-1.5 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleWhatsAppReminder(r)}
                          title={r.phone ? `WhatsApp ${r.phone}` : "Send WhatsApp Reminder"}
                          className="inline-flex items-center gap-0.5 border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 font-mono text-[10px] text-emerald-800 hover:bg-emerald-700 hover:text-white"
                        >
                          <MessageCircle className="h-3 w-3" /> WA
                        </button>
                        <button
                          type="button"
                          onClick={() => handleEmailReminder(r)}
                          title={r.email ? `Email ${r.email}` : "Send Email Reminder"}
                          className="inline-flex items-center gap-0.5 border border-border bg-background px-1.5 py-0.5 font-mono text-[10px] text-foreground hover:border-foreground"
                        >
                          <Mail className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => prefillFromParty("RECEIPT", r.party_name, r.amount)}
                          className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] text-foreground hover:bg-foreground hover:text-surface"
                        >
                          RECEIVE
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!outstanding.receivables?.length && (
                  <tr><td colSpan={3} className="py-5 text-center font-mono text-muted">No pending receivables fetched.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="border border-border bg-surface p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div>
              <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Payables (Creditors)</span>
              <h3 className="text-base font-semibold text-foreground">
                To Pay: {formatINR(outstanding.total_payable)}
              </h3>
            </div>
            <span className="font-mono text-[10px] uppercase text-muted">{outstanding.source}</span>
          </div>
          <div className="mt-3 max-h-56 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
                <tr>
                  <th className="px-2.5 py-1.5">Vendor</th>
                  <th className="px-2.5 py-1.5 text-right">Due</th>
                  <th className="px-2.5 py-1.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(outstanding.payables || []).map((p, i) => (
                  <tr key={i}>
                    <td className="px-2.5 py-1.5 font-medium">{p.party_name}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono font-semibold">{formatINR(p.amount)}</td>
                    <td className="px-2.5 py-1.5 text-right">
                      <button
                        onClick={() => prefillFromParty("PAYMENT", p.party_name, p.amount)}
                        className="border border-border bg-background px-2 py-0.5 font-mono text-[10px] text-foreground hover:bg-foreground hover:text-surface"
                      >
                        PAY
                      </button>
                    </td>
                  </tr>
                ))}
                {!outstanding.payables?.length && (
                  <tr><td colSpan={3} className="py-5 text-center font-mono text-muted">No pending payables fetched.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Record Payment / Receipt Form */}
      <div className="border border-border bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">Vouchers</span>
            <h3 className="text-base font-semibold text-foreground">Record Payment / Receipt</h3>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => handleTypeChange("PAYMENT")}
              className={`inline-flex items-center gap-1 px-3 py-1.5 font-mono text-xs ${voucherType === "PAYMENT" ? "bg-foreground text-surface" : "border border-border bg-background text-muted"}`}
            >
              <ArrowUpRight className="h-3.5 w-3.5" /> PAYMENT (OUT)
            </button>
            <button
              type="button"
              onClick={() => handleTypeChange("RECEIPT")}
              className={`inline-flex items-center gap-1 px-3 py-1.5 font-mono text-xs ${voucherType === "RECEIPT" ? "bg-foreground text-surface" : "border border-border bg-background text-muted"}`}
            >
              <ArrowDownLeft className="h-3.5 w-3.5" /> RECEIPT (IN)
            </button>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Voucher #</label>
              <input value={voucherNumber} onChange={(e) => setVoucherNumber(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Date</label>
              <DateInput value={voucherDate} onChange={(e) => setVoucherDate(e.target.value)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Party Name</label>
              <input value={partyName} onChange={(e) => setPartyName(e.target.value)} required placeholder="Vendor or Customer..." className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Amount (₹)</label>
              <input type="number" step="any" value={amount} onChange={(e) => setAmount(e.target.value)} required className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs font-semibold" />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Mode</label>
              <select value={paymentMode} onChange={(e) => setPaymentMode(e.target.value)} className="mt-1 w-full border border-border bg-background px-2.5 py-2 font-mono text-xs">
                <option value="Bank">Bank / NEFT / RTGS</option>
                <option value="UPI">UPI</option>
                <option value="Cash">Cash</option>
                <option value="Cheque">Cheque</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Tally Bank / Cash Ledger</label>
              <input value={bankLedger} onChange={(e) => setBankLedger(e.target.value)} placeholder="e.g. Cash or HDFC Bank" className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Bill / Invoice Ref</label>
              <input value={referenceNo} onChange={(e) => setReferenceNo(e.target.value)} placeholder="Optional ref..." className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">Narration</label>
              <input value={narration} onChange={(e) => setNarration(e.target.value)} placeholder="Optional notes..." className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
            <label className="inline-flex items-center gap-2 font-mono text-xs text-foreground">
              <input type="checkbox" checked={pushToTally} onChange={(e) => setPushToTally(e.target.checked)} className="h-4 w-4 accent-foreground" />
              Push {voucherType} Voucher directly to Tally Prime
            </label>
            <button type="submit" disabled={saving} className="bg-foreground px-5 py-2 font-mono text-xs font-medium text-surface hover:bg-accent disabled:opacity-50">
              {saving ? "SAVING..." : `SAVE ${voucherType}`}
            </button>
          </div>
        </form>
      </div>

      {/* Recorded Payments & Receipts */}
      <div className="border border-border bg-surface p-5">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <h3 className="text-base font-semibold text-foreground">
            Payment &amp; Receipt History ({payments.length})
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <ExpandableSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search voucher #, party..." />
            <button
              type="button"
              onClick={handleSyncFromTally}
              disabled={syncingHistory}
              className="inline-flex items-center gap-1.5 border border-foreground bg-surface px-3 py-1.5 font-mono text-[11px] font-medium text-foreground hover:bg-foreground hover:text-surface disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingHistory ? "animate-spin" : ""}`} />
              {syncingHistory ? "SYNCING..." : "SYNC FROM TALLY"}
            </button>
            <button
              type="button"
              onClick={() => downloadModuleExcel("payments")}
              className="inline-flex items-center gap-1.5 border border-border bg-background px-3 py-1.5 font-mono text-[11px] text-foreground hover:border-foreground"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" /> EXCEL
            </button>
          </div>
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-background font-mono text-[10px] uppercase text-muted">
              <tr>
                <th className="px-3 py-2">Voucher #</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Party</th>
                <th className="px-3 py-2">Account</th>
                <th className="px-3 py-2 text-right">Amount</th>
                <th className="px-3 py-2">Tally</th>
                <th className="px-3 py-2"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {payments
                .filter((p) => {
                  const q = searchQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    (p.voucher_number || "").toLowerCase().includes(q) ||
                    (p.party_name || "").toLowerCase().includes(q) ||
                    (p.bank_ledger || "").toLowerCase().includes(q)
                  );
                })
                .map((p) => (
                <tr key={p.id} className="hover:bg-background">
                  <td className="px-3 py-2 font-mono text-xs font-semibold">{p.voucher_number}</td>
                  <td className="px-3 py-2 font-mono text-[10px] uppercase">{p.voucher_type}</td>
                  <td className="px-3 py-2 font-mono text-xs text-muted">{formatDateDMY(p.voucher_date)}</td>
                  <td className="px-3 py-2 font-medium">{p.party_name}</td>
                  <td className="px-3 py-2 font-mono text-xs text-muted">{p.bank_ledger} ({p.payment_mode})</td>
                  <td className="px-3 py-2 text-right font-mono text-xs font-semibold">{formatINR(p.amount)}</td>
                  <td className="px-3 py-2">
                    {p.tally_synced ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> SYNCED
                      </span>
                    ) : (
                      <button
                        onClick={() => handlePush(p.id)}
                        title={p.tally_error || "Push to Tally"}
                        className="inline-flex items-center gap-1 border border-accent/40 bg-accent/10 px-2 py-1 font-mono text-[10px] uppercase text-accent hover:bg-accent hover:text-surface"
                      >
                        <Send className="h-3 w-3" /> PUSH
                      </button>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button onClick={() => handleDelete(p.id)} className="text-muted hover:text-accent">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
              {!payments.length && (
                <tr><td colSpan={8} className="py-6 text-center font-mono text-xs text-muted">No payments or receipts recorded yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
