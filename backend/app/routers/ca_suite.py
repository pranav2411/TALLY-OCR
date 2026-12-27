import csv
import io
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Customer, SalesInvoice, ScannedInvoice, StockItem, TallyConfig, Vendor
from app.services.tally_service import (
    fetch_tally_balance_sheet,
    fetch_tally_companies,
    fetch_tally_group_ledgers,
    fetch_tally_outstanding,
    fetch_tally_pnl,
    fetch_tally_trial_balance,
    fetch_tally_vouchers,
    get_available_fys,
    get_runtime_tally_config,
    get_tally_status,
)

router = APIRouter(prefix="/api/ca", tags=["ca-suite"])


class SwitchCompanyIn(BaseModel):
    company_name: str


def _dmy(val: Optional[str]) -> str:
    if not val:
        return "-"
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}-{s[5:7]}-{s[0:4]}"
    return s


def _parse_date_any(val: str) -> Optional[datetime]:
    s = str(val or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(s[:11].strip(), fmt)
        except Exception:
            pass
    return None


@router.get("/companies")
def list_companies(db: Session = Depends(get_db)):
    _, active_company, _, _ = get_runtime_tally_config(db=db)
    try:
        companies = fetch_tally_companies()
    except Exception:
        companies = []
    if active_company and active_company not in companies:
        companies = [active_company] + companies
    return {"active_company": active_company, "companies": companies}


@router.post("/switch-company")
def switch_company(payload: SwitchCompanyIn, db: Session = Depends(get_db)):
    name = (payload.company_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Company name is required.")
    cfg = db.query(TallyConfig).filter(TallyConfig.id == 1).first()
    if not cfg:
        cfg = TallyConfig(id=1)
        db.add(cfg)
    cfg.tally_company = name
    cfg.updated_at = datetime.utcnow()
    db.commit()
    return {"message": f"Switched active Tally company to '{name}'.", "status": get_tally_status()}


@router.get("/pnl")
def get_pnl(from_date: Optional[str] = None, to_date: Optional[str] = None):
    try:
        return fetch_tally_pnl(from_date=from_date or "", to_date=to_date or "")
    except Exception as e:
        return {
            "company": "",
            "from_date": from_date or "",
            "to_date": to_date or "",
            "expenses": [],
            "incomes": [],
            "expenses_total": 0.0,
            "incomes_total": 0.0,
            "available_fys": get_available_fys(),
            "error": str(e),
        }


@router.get("/trial-balance")
def get_trial_balance(from_date: Optional[str] = None, to_date: Optional[str] = None):
    try:
        return fetch_tally_trial_balance(from_date=from_date or "", to_date=to_date or "")
    except Exception as e:
        return {
            "company": "",
            "from_date": from_date or "",
            "to_date": to_date or "",
            "rows": [],
            "tree": [],
            "total_debit": 0.0,
            "total_credit": 0.0,
            "available_fys": get_available_fys(),
            "error": str(e),
        }


def _flatten_ca_tree(nodes: list, expanded_set: set, expand_all: bool, from_date: str = "", to_date: str = "", depth: int = 0) -> list:
    out = []
    for n in nodes or []:
        out.append({
            "name": ("   " * depth) + n["name"],
            "amount": n.get("amount", 0),
            "debit": n.get("debit", 0),
            "credit": n.get("credit", 0),
            "is_sub": depth > 0,
        })
        children = list(n.get("children") or [])
        if expand_all or n["name"] in expanded_set:
            if not n.get("is_ledger") and n["name"] != "Profit & Loss A/c":
                try:
                    children.extend(fetch_tally_group_ledgers(n["name"], from_date, to_date))
                except Exception:
                    pass
            if children:
                out.extend(_flatten_ca_tree(children, expanded_set, expand_all, from_date, to_date, depth + 1))
    return out


@router.get("/pnl/excel")
def export_pnl_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    expanded: Optional[str] = None,
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    data = fetch_tally_pnl(from_date=from_date or "", to_date=to_date or "")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Profit & Loss"
    bold_font = Font(bold=True)
    header_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    ws.append(["Company", data.get("company") or "", "Period", f"{_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))}"])
    ws.append([])
    ws.append(["Expenses / Debit", "Amount (INR)", "Incomes / Credit", "Amount (INR)"])
    for c in ws[3]:
        c.font = bold_font
        c.fill = header_fill

    expand_all = (expanded or "").strip() == "__ALL__"
    exp_set = {x.strip() for x in (expanded or "").split(",") if x.strip()}
    if data.get("expenses_tree") or data.get("incomes_tree"):
        exps = _flatten_ca_tree(data.get("expenses_tree") or [], exp_set, expand_all, data.get("from_date") or "", data.get("to_date") or "")
        incs = _flatten_ca_tree(data.get("incomes_tree") or [], exp_set, expand_all, data.get("from_date") or "", data.get("to_date") or "")
    else:
        exps = data.get("expenses") or []
        incs = data.get("incomes") or []

    for i in range(max(len(exps), len(incs))):
        e = exps[i] if i < len(exps) else None
        inc = incs[i] if i < len(incs) else None
        ws.append([e["name"] if e else "", e["amount"] if e else "", inc["name"] if inc else "", inc["amount"] if inc else ""])
    ws.append(["TOTAL", data.get("expenses_total", 0), "TOTAL", data.get("incomes_total", 0)])
    for c in ws[ws.max_row]:
        c.font = bold_font

    for col in ws.columns:
        mw = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(max(mw + 3, 14), 44)

    out = io.BytesIO()
    wb.save(out)
    filename = f"Profit_and_Loss_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/trial-balance/excel")
def export_trial_balance_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    expanded: Optional[str] = None,
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    data = fetch_tally_trial_balance(from_date=from_date or "", to_date=to_date or "")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Trial Balance"
    bold_font = Font(bold=True)
    header_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    ws.append(["Company", data.get("company") or "", "Period", f"{_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))}"])
    ws.append([])
    ws.append(["Particulars", "Closing Debit (INR)", "Closing Credit (INR)"])
    for c in ws[3]:
        c.font = bold_font
        c.fill = header_fill

    expand_all = (expanded or "").strip() == "__ALL__"
    exp_set = {x.strip() for x in (expanded or "").split(",") if x.strip()}
    if data.get("tree"):
        rows = _flatten_ca_tree(data.get("tree") or [], exp_set, expand_all, data.get("from_date") or "", data.get("to_date") or "")
    else:
        rows = data.get("rows") or []

    for r in rows:
        ws.append([r["name"], r.get("debit") or 0, r.get("credit") or 0])
    ws.append(["TOTAL", data.get("total_debit", 0), data.get("total_credit", 0)])
    for c in ws[ws.max_row]:
        c.font = bold_font

    for col in ws.columns:
        mw = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(max(mw + 3, 14), 44)

    out = io.BytesIO()
    wb.save(out)
    filename = f"Trial_Balance_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _compute_gst_return_data(db: Session, from_date: str, to_date: str) -> dict:
    _, company_name, _, _ = get_runtime_tally_config(db=db)
    cust_gst_map = {
        (c.name or "").strip().lower(): (c.gstin or "").strip()
        for c in db.query(Customer).all()
    }
    sales_rows = [
        s for s in db.query(SalesInvoice).all()
        if (not from_date or (s.invoice_date or "") >= from_date)
        and (not to_date or (s.invoice_date or "") <= to_date)
    ]
    purchase_rows = [
        p for p in db.query(ScannedInvoice).all()
        if (not from_date or (p.invoice_date or "") >= from_date)
        and (not to_date or (p.invoice_date or "") <= to_date)
    ]

    b2b = []
    b2c = []
    hsn_map = {}
    out_taxable = out_cgst = out_sgst = out_igst = 0.0

    for s in sales_rows:
        gstin = (s.customer_gst or "").strip() or cust_gst_map.get((s.customer_name or "").strip().lower(), "")
        rec = {
            "invoice_number": s.invoice_number,
            "date": s.invoice_date,
            "party_name": s.customer_name,
            "gstin": gstin,
            "taxable": round(float(s.subtotal or 0), 2),
            "cgst": round(float(s.cgst_amount or 0), 2),
            "sgst": round(float(s.sgst_amount or 0), 2),
            "igst": round(float(s.igst_amount or 0), 2),
            "total": round(float(s.grand_total or 0), 2),
        }
        out_taxable = round(out_taxable + rec["taxable"], 2)
        out_cgst = round(out_cgst + rec["cgst"], 2)
        out_sgst = round(out_sgst + rec["sgst"], 2)
        out_igst = round(out_igst + rec["igst"], 2)
        if len(gstin) >= 15:
            b2b.append(rec)
        else:
            b2c.append(rec)

        for it in s.items or []:
            hsn = (it.hsn_code or "UNSPECIFIED").strip() or "UNSPECIFIED"
            bucket = hsn_map.setdefault(hsn, {"hsn": hsn, "qty": 0.0, "taxable": 0.0, "tax": 0.0})
            amt = float(it.amount or 0)
            rate = float(it.gst_percent or s.gst_percent or 0)
            bucket["qty"] = round(bucket["qty"] + float(it.quantity or 0), 2)
            bucket["taxable"] = round(bucket["taxable"] + amt, 2)
            bucket["tax"] = round(bucket["tax"] + round(amt * rate / 100.0, 2), 2)

    in_taxable = in_cgst = in_sgst = in_igst = 0.0
    for p in purchase_rows:
        in_taxable = round(in_taxable + float(p.subtotal or 0), 2)
        in_cgst = round(in_cgst + float(p.cgst_amount or 0), 2)
        in_sgst = round(in_sgst + float(p.sgst_amount or 0), 2)
        in_igst = round(in_igst + float(p.igst_amount or 0), 2)

    net_cgst = round(out_cgst - in_cgst, 2)
    net_sgst = round(out_sgst - in_sgst, 2)
    net_igst = round(out_igst - in_igst, 2)

    return {
        "company": company_name,
        "from_date": from_date,
        "to_date": to_date,
        "gstr1": {
            "b2b_count": len(b2b),
            "b2c_count": len(b2c),
            "b2b": b2b,
            "b2c": b2c,
            "hsn_summary": list(hsn_map.values()),
        },
        "gstr3b": {
            "outward_taxable": out_taxable,
            "output_cgst": out_cgst,
            "output_sgst": out_sgst,
            "output_igst": out_igst,
            "inward_taxable": in_taxable,
            "itc_cgst": in_cgst,
            "itc_sgst": in_sgst,
            "itc_igst": in_igst,
            "net_payable_cgst": net_cgst,
            "net_payable_sgst": net_sgst,
            "net_payable_igst": net_igst,
            "net_total_payable": round(net_cgst + net_sgst + net_igst, 2),
        },
    }


@router.get("/gst-return")
def get_gst_return(from_date: Optional[str] = None, to_date: Optional[str] = None, db: Session = Depends(get_db)):
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    return _compute_gst_return_data(db, f_date, t_date)


@router.get("/tds-summary")
def get_tds_summary(from_date: Optional[str] = None, to_date: Optional[str] = None, db: Session = Depends(get_db)):
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()

    vendor_totals = {}
    rows = []
    # Merge local scanned invoices + live Tally purchases if online
    local_purchases = [
        {
            "invoice_number": p.invoice_number,
            "date": p.invoice_date,
            "vendor_name": p.vendor_name,
            "amount": float(p.subtotal or p.total_amount or 0),
        }
        for p in db.query(ScannedInvoice).all()
        if (not f_date or (p.invoice_date or "") >= f_date) and (not t_date or (p.invoice_date or "") <= t_date)
    ]
    tally_purchases = []
    try:
        for v in fetch_tally_vouchers("Purchase", from_date=f_date, to_date=t_date, limit=1000):
            if "order" not in (v.get("voucher_type") or "").lower():
                tally_purchases.append({
                    "invoice_number": v.get("voucher_number") or "-",
                    "date": v.get("date") or "",
                    "vendor_name": v.get("party_name") or "",
                    "amount": float(v.get("subtotal") or v.get("grand_total") or 0),
                })
    except Exception:
        pass

    combined = tally_purchases if tally_purchases else local_purchases
    for r in combined:
        vname = (r["vendor_name"] or "Unknown").strip()
        vendor_totals[vname] = round(vendor_totals.get(vname, 0.0) + r["amount"], 2)

    for vname, total_amt in sorted(vendor_totals.items(), key=lambda kv: -kv[1]):
        flags = []
        est_tds = 0.0
        if total_amt >= 5000000:
            flags.append("194Q (Goods > 50L @ 0.1%)")
            est_tds = round((total_amt - 5000000) * 0.001, 2)
        elif total_amt >= 100000:
            flags.append("194C Aggregate (> 1L @ 1%/2%)")
            est_tds = round(total_amt * 0.02, 2)
        elif total_amt >= 30000:
            flags.append("194C/194J Single/Threshold (> 30k)")
            est_tds = round(total_amt * 0.02, 2)
        elif total_amt >= 15000:
            flags.append("194H Commission Check (> 15k)")
        if flags:
            rows.append({
                "vendor_name": vname,
                "total_value": total_amt,
                "applicable_sections": ", ".join(flags),
                "estimated_tds": est_tds,
            })

    return {
        "from_date": f_date,
        "to_date": t_date,
        "flagged_vendors": rows,
        "total_estimated_tds": round(sum(r["estimated_tds"] for r in rows), 2),
    }


@router.post("/brs/reconcile")
async def reconcile_bank_statement(
    file: UploadFile = File(...),
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    raw_bytes = await file.read()
    fname = (file.filename or "").lower()
    bank_rows = []

    if fname.endswith(".xlsx") or fname.endswith(".xls"):
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            raise HTTPException(status_code=400, detail="Excel file is empty.")
        headers = [str(h or "").strip().lower() for h in all_rows[0]]
        for r in all_rows[1:]:
            if not any(r):
                continue
            row_dict = {headers[i]: r[i] for i in range(min(len(headers), len(r)))}
            bank_rows.append(row_dict)
    else:
        text = raw_bytes.decode("utf-8-sig", errors="ignore")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            bank_rows.append({(k or "").strip().lower(): v for k, v in r.items()})

    parsed_bank = []
    for idx, r in enumerate(bank_rows, start=1):
        date_val = next((str(v) for k, v in r.items() if "date" in k and v), "")
        desc_val = next((str(v) for k, v in r.items() if any(x in k for x in ("desc", "narration", "particular", "remark")) and v), "")
        dr_val = next((v for k, v in r.items() if any(x in k for x in ("debit", "withdraw", "dr")) and v not in (None, "")), 0)
        cr_val = next((v for k, v in r.items() if any(x in k for x in ("credit", "deposit", "cr")) and v not in (None, "")), 0)
        amt_val = next((v for k, v in r.items() if "amount" in k and v not in (None, "")), 0)

        def _num(x) -> float:
            try:
                return abs(float(str(x).replace(",", "").strip() or 0))
            except Exception:
                return 0.0

        dr = _num(dr_val)
        cr = _num(cr_val)
        amt = dr or cr or _num(amt_val)
        if amt <= 0:
            continue
        parsed_bank.append({
            "row_no": idx,
            "date": date_val[:10],
            "description": desc_val[:120],
            "type": "DEBIT" if dr > 0 else ("CREDIT" if cr > 0 else "TXN"),
            "amount": round(amt, 2),
        })

    tally_txns = []
    try:
        for vtype in ("Payment", "Receipt"):
            for v in fetch_tally_vouchers(vtype, from_date=from_date or "", to_date=to_date or "", limit=1000):
                tally_txns.append({
                    "voucher_number": v.get("voucher_number") or "-",
                    "voucher_type": v.get("voucher_type") or vtype,
                    "date": v.get("date") or "",
                    "party_name": v.get("party_name") or "",
                    "amount": round(float(v.get("grand_total") or 0), 2),
                })
    except Exception:
        pass

    matched = []
    unmatched_bank = []
    used_tally = set()

    for b in parsed_bank:
        b_dt = _parse_date_any(b["date"])
        found_idx = None
        for i, t in enumerate(tally_txns):
            if i in used_tally:
                continue
            if abs(t["amount"] - b["amount"]) > 0.5:
                continue
            t_dt = _parse_date_any(t["date"])
            if b_dt and t_dt and abs((b_dt - t_dt).days) > 7:
                continue
            found_idx = i
            break
        if found_idx is not None:
            used_tally.add(found_idx)
            matched.append({"bank": b, "tally": tally_txns[found_idx]})
        else:
            unmatched_bank.append(b)

    unmatched_tally = [t for i, t in enumerate(tally_txns) if i not in used_tally]
    return {
        "bank_count": len(parsed_bank),
        "tally_count": len(tally_txns),
        "matched_count": len(matched),
        "matched": matched,
        "unmatched_bank": unmatched_bank,
        "unmatched_tally": unmatched_tally[:200],
    }


@router.get("/audit-pack")
def download_ca_audit_pack(from_date: Optional[str] = None, to_date: Optional[str] = None, db: Session = Depends(get_db)):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    # 1. Balance Sheet
    ws_bs = wb.active
    ws_bs.title = "Balance Sheet"
    try:
        bs = fetch_tally_balance_sheet(from_date=f_date, to_date=t_date)
    except Exception:
        bs = {"company": "", "liabilities": [], "assets": [], "liabilities_total": 0, "assets_total": 0}
    ws_bs.append(["Balance Sheet", bs.get("company") or "", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws_bs.append(["Liabilities", "Amount (INR)", "Assets", "Amount (INR)"])
    for c in ws_bs[2]:
        c.font = bold
        c.fill = hdr_fill
    liabs, assets = bs.get("liabilities") or [], bs.get("assets") or []
    for i in range(max(len(liabs), len(assets))):
        l = liabs[i] if i < len(liabs) else None
        a = assets[i] if i < len(assets) else None
        ws_bs.append([l["name"] if l else "", l["amount"] if l else "", a["name"] if a else "", a["amount"] if a else ""])
    ws_bs.append(["Total Liabilities", bs.get("liabilities_total", 0), "Total Assets", bs.get("assets_total", 0)])

    # 2. Profit & Loss
    ws_pl = wb.create_sheet("Profit & Loss")
    try:
        pl = fetch_tally_pnl(from_date=f_date, to_date=t_date)
    except Exception:
        pl = {"expenses": [], "incomes": [], "expenses_total": 0, "incomes_total": 0}
    ws_pl.append(["Expenses", "Amount (INR)", "Incomes", "Amount (INR)"])
    for c in ws_pl[1]:
        c.font = bold
        c.fill = hdr_fill
    exps, incs = pl.get("expenses") or [], pl.get("incomes") or []
    for i in range(max(len(exps), len(incs))):
        e = exps[i] if i < len(exps) else None
        inc = incs[i] if i < len(incs) else None
        ws_pl.append([e["name"] if e else "", e["amount"] if e else "", inc["name"] if inc else "", inc["amount"] if inc else ""])
    ws_pl.append(["Total Expenses", pl.get("expenses_total", 0), "Total Incomes", pl.get("incomes_total", 0)])

    # 3. Trial Balance
    ws_tb = wb.create_sheet("Trial Balance")
    try:
        tb = fetch_tally_trial_balance(from_date=f_date, to_date=t_date)
    except Exception:
        tb = {"rows": [], "total_debit": 0, "total_credit": 0}
    ws_tb.append(["Particulars", "Debit (INR)", "Credit (INR)"])
    for c in ws_tb[1]:
        c.font = bold
        c.fill = hdr_fill
    for r in tb.get("rows") or []:
        ws_tb.append([r["name"], r["debit"], r["credit"]])
    ws_tb.append(["TOTAL", tb.get("total_debit", 0), tb.get("total_credit", 0)])

    # 4. Debtors & Creditors
    ws_dc = wb.create_sheet("Debtors & Creditors")
    try:
        out_data = fetch_tally_outstanding(from_date=f_date, to_date=t_date)
    except Exception:
        out_data = {"receivables": [], "payables": []}
    ws_dc.append(["Type", "Party Name", "Due Amount (INR)"])
    for c in ws_dc[1]:
        c.font = bold
        c.fill = hdr_fill
    for r in out_data.get("receivables") or []:
        ws_dc.append(["Receivable (Debtor)", r.get("party_name") or r.get("name") or "", r.get("amount") or r.get("due") or 0])
    for r in out_data.get("payables") or []:
        ws_dc.append(["Payable (Creditor)", r.get("party_name") or r.get("name") or "", r.get("amount") or r.get("due") or 0])

    # 5. Stock Valuation
    ws_st = wb.create_sheet("Stock Valuation")
    ws_st.append(["Item Name", "Group", "Unit", "Qty", "Rate", "Value (INR)"])
    for c in ws_st[1]:
        c.font = bold
        c.fill = hdr_fill
    for st in db.query(StockItem).order_by(StockItem.name.asc()).all():
        qty = float(st.stock_quantity or 0)
        rate = float(st.rate or 0)
        ws_st.append([st.name, st.parent_group or "", st.unit or "NOS", qty, rate, round(qty * rate, 2)])

    # 6. GSTR-1 & 3B Summary
    gst = _compute_gst_return_data(db, f_date, t_date)
    ws_gst = wb.create_sheet("GST Summary")
    ws_gst.append(["Metric", "Amount (INR)"])
    for c in ws_gst[1]:
        c.font = bold
        c.fill = hdr_fill
    for k, v in gst["gstr3b"].items():
        ws_gst.append([k.replace("_", " ").upper(), v])

    for ws in wb.worksheets:
        for col in ws.columns:
            mw = max((len(str(c.value or "")) for c in col), default=12)
            ws.column_dimensions[col[0].column_letter].width = min(max(mw + 3, 14), 42)

    out = io.BytesIO()
    wb.save(out)
    filename = f"CA_Audit_Pack_{_dmy(f_date)}_to_{_dmy(t_date)}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
