"use client";
import { useEffect, useState } from "react";
import { Check, Copy, KeyRound, ShieldAlert } from "lucide-react";
import { apiFetch } from "@/lib/api";

function formatKeyInput(raw) {
  const clean = (raw || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 32);
  return clean.match(/.{1,4}/g)?.join("-") || "";
}

export default function LicenseGate({ children }) {
  const [status, setStatus] = useState(null);
  const [licenseKey, setLicenseKey] = useState("");
  const [customer, setCustomer] = useState("");
  const [error, setError] = useState("");
  const [activating, setActivating] = useState(false);
  const [copied, setCopied] = useState(false);

  async function checkLicense() {
    try {
      const res = await apiFetch("/api/license/status");
      setStatus(res);
      if (!res.valid && res.error && res.error !== "Application is not activated.") {
        setError(res.error);
      }
    } catch (e) {
      setStatus({ valid: false, machine_id: "UNKNOWN", error: e.message });
    }
  }

  useEffect(() => {
    checkLicense();
  }, []);

  if (!status) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background font-mono text-xs uppercase tracking-wider text-muted">
        Verifying Tally Live ERP License...
      </div>
    );
  }

  if (status.valid) {
    return children;
  }

  async function handleActivate(e) {
    e.preventDefault();
    setError("");
    setActivating(true);
    try {
      const res = await apiFetch("/api/license/activate", {
        method: "POST",
        body: JSON.stringify({ license_key: licenseKey, customer }),
      });
      setStatus(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivating(false);
    }
  }

  function handleCopyId() {
    if (!status.machine_id) return;
    navigator.clipboard?.writeText(status.machine_id);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-background bg-swiss-grid p-4">
      <div className="w-full max-w-lg border-2 border-foreground bg-surface p-6 sm:p-8 shadow-2xl">
        <div className="flex items-center gap-3 border-b border-border pb-4">
          <img src="/logo.svg" alt="Tally Live ERP" className="h-9 w-9 border border-foreground" />
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-accent">1-PC License Lock</span>
            <h1 className="text-lg font-bold tracking-tight text-foreground">Activate Tally Live ERP</h1>
          </div>
        </div>

        <div className="mt-4 border border-border bg-background p-3.5">
          <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
            This PC&apos;s Device ID (Share with Admin to get your key)
          </div>
          <div className="mt-1.5 flex items-center justify-between gap-2">
            <code className="font-mono text-sm font-bold tracking-wider text-foreground">
              {status.machine_id}
            </code>
            <button
              type="button"
              onClick={handleCopyId}
              className="inline-flex items-center gap-1.5 border border-border bg-surface px-2.5 py-1 font-mono text-[11px] text-foreground hover:border-foreground"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-700" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "COPIED" : "COPY"}
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-4 flex items-start gap-2 border border-accent/40 bg-accent/5 p-3 font-mono text-xs text-accent">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleActivate} className="mt-5 space-y-4">
          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
              Company / User Name (Optional)
            </label>
            <input
              type="text"
              value={customer}
              onChange={(e) => setCustomer(e.target.value)}
              placeholder="e.g. The Lotus Infosys"
              className="mt-1 w-full border border-border bg-background px-3 py-2 text-sm focus:border-foreground focus:outline-none"
            />
          </div>

          <div>
            <label className="block font-mono text-[10px] uppercase tracking-wider text-muted">
              32-Character License Key
            </label>
            <input
              type="text"
              required
              value={licenseKey}
              onChange={(e) => setLicenseKey(formatKeyInput(e.target.value))}
              placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX"
              className="mt-1 w-full border border-border bg-background px-3 py-2.5 font-mono text-xs tracking-widest uppercase focus:border-foreground focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={activating}
            className="w-full inline-flex items-center justify-center gap-2 bg-foreground px-4 py-2.5 font-mono text-xs font-medium text-surface transition-colors hover:bg-accent disabled:opacity-50"
          >
            <KeyRound className="h-4 w-4" />
            {activating ? "VERIFYING LICENSE..." : "ACTIVATE LICENSE"}
          </button>
        </form>
      </div>
    </div>
  );
}
