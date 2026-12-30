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
GSTR2B_RECON_CACHE: dict[str, str] = {}
GSTR2B_RECON_HAS_RUN = {"done": False}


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
        amt = float(n.get("amount") or 0)
        dr = float(n.get("debit") or 0)
        cr = float(n.get("credit") or 0)
        children = list(n.get("children") or [])
        if abs(amt) < 0.01 and abs(dr) < 0.01 and abs(cr) < 0.01 and not children:
            continue
        out.append({
            "name": ("   " * depth) + n["name"],
            "amount": amt,
            "debit": dr,
            "credit": cr,
            "is_sub": depth > 0,
            "depth": depth,
            "is_ledger": bool(n.get("is_ledger")),
        })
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
    parent_fill = PatternFill(start_color="FFE8D6", end_color="FFE8D6", fill_type="solid")
    subgroup_fill = PatternFill(start_color="FFF7ED", end_color="FFF7ED", fill_type="solid")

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

    def _nz(val):
        v = float(val or 0)
        return v if abs(v) >= 0.005 else ""

    for i in range(max(len(exps), len(incs))):
        e = exps[i] if i < len(exps) else None
        inc = incs[i] if i < len(incs) else None
        ws.append([e["name"] if e else "", _nz(e["amount"]) if e else "", inc["name"] if inc else "", _nz(inc["amount"]) if inc else ""])
        row_cells = ws[ws.max_row]
        if e and not e.get("is_ledger"):
            f = parent_fill if e.get("depth", 0) == 0 else subgroup_fill
            row_cells[0].font = bold_font
            row_cells[0].fill = f
            row_cells[1].font = bold_font
            row_cells[1].fill = f
        if inc and not inc.get("is_ledger"):
            f = parent_fill if inc.get("depth", 0) == 0 else subgroup_fill
            row_cells[2].font = bold_font
            row_cells[2].fill = f
            row_cells[3].font = bold_font
            row_cells[3].fill = f
    ws.append(["TOTAL", data.get("expenses_total", 0), "TOTAL", data.get("incomes_total", 0)])
    for c in ws[ws.max_row]:
        c.font = bold_font
        c.fill = header_fill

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
    parent_fill = PatternFill(start_color="FFE8D6", end_color="FFE8D6", fill_type="solid")
    subgroup_fill = PatternFill(start_color="FFF7ED", end_color="FFF7ED", fill_type="solid")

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

    def _nz(val):
        v = float(val or 0)
        return v if abs(v) >= 0.005 else ""

    for r in rows:
        dr = float(r.get("debit") or 0)
        cr = float(r.get("credit") or 0)
        if abs(dr) < 0.01 and abs(cr) < 0.01:
            continue
        ws.append([r["name"], _nz(dr), _nz(cr)])
        if not r.get("is_ledger"):
            f = parent_fill if r.get("depth", 0) == 0 else subgroup_fill
            for c in ws[ws.max_row]:
                c.font = bold_font
                c.fill = f
    ws.append(["TOTAL", data.get("total_debit", 0), data.get("total_credit", 0)])
    for c in ws[ws.max_row]:
        c.font = bold_font
        c.fill = header_fill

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


_GSTIN_STATES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar", "36": "Telangana", "37": "Andhra Pradesh",
    "38": "Ladakh", "97": "Other Territory", "99": "Centre Jurisdiction",
}


def _validate_gstin(gstin: Optional[str]) -> dict:
    import re as _re
    g = (gstin or "").strip().upper()
    if not g:
        return {"gstin": "", "valid": False, "status": "MISSING", "state": "", "reason": "No GSTIN (B2C / Unregistered)"}
    if not _re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$", g):
        return {"gstin": g, "valid": False, "status": "INVALID_FORMAT", "state": _GSTIN_STATES.get(g[:2], ""), "reason": "Invalid 15-char GSTIN pattern"}
    state = _GSTIN_STATES.get(g[:2], "")
    if not state:
        return {"gstin": g, "valid": False, "status": "INVALID_STATE", "state": "", "reason": f"Unknown state code {g[:2]}"}
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for idx, ch in enumerate(g[:14]):
        val = chars.index(ch)
        prod = val * (1 if idx % 2 == 0 else 2)
        total += (prod // 36) + (prod % 36)
    expected = chars[(36 - (total % 36)) % 36]
    if g[14] != expected:
        return {"gstin": g, "valid": False, "status": "INVALID_CHECKSUM", "state": state, "reason": f"Checksum mismatch (expected {expected})"}
    return {"gstin": g, "valid": True, "status": "VALID", "state": state, "reason": "Valid 15-digit GSTIN"}


def _compute_gst_return_data(db: Session, from_date: str, to_date: str) -> dict:
    _, company_name, _, _ = get_runtime_tally_config(db=db)
    cust_gst_map = {
        (c.name or "").strip().lower(): (c.gstin or "").strip()
        for c in db.query(Customer).all()
    }
    vend_gst_map = {
        (v.name or "").strip().lower(): (v.gstin or "").strip()
        for v in db.query(Vendor).all()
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

    # Prefer live Tally Sales & Purchase vouchers when Tally is online so synced local rows are never double-counted
    tally_sales = []
    tally_purchases = []
    tally_online = False
    try:
        tally_sales = [
            v for v in fetch_tally_vouchers("Sales", from_date=from_date, to_date=to_date, limit=2000)
            if "order" not in (v.get("voucher_type") or "").lower()
        ]
        tally_purchases = [
            v for v in fetch_tally_vouchers("Purchase", from_date=from_date, to_date=to_date, limit=2000)
            if "order" not in (v.get("voucher_type") or "").lower()
        ]
        tally_online = True
    except Exception:
        tally_online = False

    b2b = []
    b2c = []
    hsn_map = {}
    out_taxable = out_cgst = out_sgst = out_igst = 0.0
    seen_sales = set()

    for tv in tally_sales:
        vnum = str(tv.get("voucher_number") or "").strip()
        vref = str(tv.get("reference") or "").strip()
        if vnum:
            seen_sales.add(vnum.lower())
        if vref:
            seen_sales.add(vref.lower())
        party = (tv.get("party_name") or "").strip()
        gstin = (tv.get("party_gstin") or "").strip() or cust_gst_map.get(party.lower(), "")
        gchk = _validate_gstin(gstin)
        rec = {
            "invoice_number": vnum or "-",
            "date": tv.get("date") or "",
            "party_name": party,
            "gstin": gstin,
            "gst_status": gchk["status"],
            "tally_synced": True,
            "taxable": round(float(tv.get("subtotal") or 0), 2),
            "cgst": round(float(tv.get("cgst_amount") or 0), 2),
            "sgst": round(float(tv.get("sgst_amount") or 0), 2),
            "igst": round(float(tv.get("igst_amount") or 0), 2),
            "total": round(float(tv.get("grand_total") or 0), 2),
        }
        out_taxable = round(out_taxable + rec["taxable"], 2)
        out_cgst = round(out_cgst + rec["cgst"], 2)
        out_sgst = round(out_sgst + rec["sgst"], 2)
        out_igst = round(out_igst + rec["igst"], 2)
        if len(gstin) >= 15:
            b2b.append(rec)
        else:
            b2c.append(rec)

    for s in sales_rows:
        inv_key = (s.invoice_number or "").strip().lower()
        tv_key = (s.tally_voucher_number or "").strip().lower()
        if tally_online and (s.tally_synced or (inv_key and inv_key in seen_sales) or (tv_key and tv_key in seen_sales)):
            # Still extract HSN details from local items if available, without double-counting totals
            for it in s.items or []:
                hsn = (it.hsn_code or "UNSPECIFIED").strip() or "UNSPECIFIED"
                bucket = hsn_map.setdefault(hsn, {"hsn": hsn, "qty": 0.0, "taxable": 0.0, "tax": 0.0})
                amt = float(it.amount or 0)
                rate = float(it.gst_percent or s.gst_percent or 0)
                bucket["qty"] = round(bucket["qty"] + float(it.quantity or 0), 2)
                bucket["taxable"] = round(bucket["taxable"] + amt, 2)
                bucket["tax"] = round(bucket["tax"] + round(amt * rate / 100.0, 2), 2)
            continue
        if inv_key:
            seen_sales.add(inv_key)
        gstin = (s.customer_gst or "").strip() or cust_gst_map.get((s.customer_name or "").strip().lower(), "")
        gchk = _validate_gstin(gstin)
        rec = {
            "invoice_number": s.invoice_number,
            "date": s.invoice_date,
            "party_name": s.customer_name,
            "gstin": gstin,
            "gst_status": gchk["status"],
            "tally_synced": bool(s.tally_synced),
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

    gstr2b_register = []
    in_taxable = in_cgst = in_sgst = in_igst = in_total = 0.0
    seen_purch = set()

    for tv in tally_purchases:
        vnum = str(tv.get("voucher_number") or "").strip()
        vref = str(tv.get("reference") or "").strip()
        if vnum:
            seen_purch.add(vnum.lower())
        if vref:
            seen_purch.add(vref.lower())
        party = (tv.get("party_name") or "").strip()
        vgstin = (tv.get("party_gstin") or "").strip() or vend_gst_map.get(party.lower(), "")
        gchk = _validate_gstin(vgstin)
        taxable = round(float(tv.get("subtotal") or 0), 2)
        cgst = round(float(tv.get("cgst_amount") or 0), 2)
        sgst = round(float(tv.get("sgst_amount") or 0), 2)
        igst = round(float(tv.get("igst_amount") or 0), 2)
        total = round(float(tv.get("grand_total") or 0), 2)
        in_taxable = round(in_taxable + taxable, 2)
        in_cgst = round(in_cgst + cgst, 2)
        in_sgst = round(in_sgst + sgst, 2)
        in_igst = round(in_igst + igst, 2)
        in_total = round(in_total + total, 2)
        gstr2b_register.append({
            "invoice_number": vref or vnum or "-",
            "date": tv.get("date") or "",
            "party_name": party,
            "gstin": vgstin,
            "gst_status": gchk["status"],
            "gst_type": "IGST" if igst > 0 else "CGST_SGST",
            "taxable": taxable,
            "cgst": cgst,
            "sgst": sgst,
            "igst": igst,
            "total": total,
            "tally_synced": True,
        })

    for p in purchase_rows:
        inv_key = (p.invoice_number or "").strip().lower()
        if tally_online and (p.tally_synced or (inv_key and inv_key in seen_purch)):
            continue
        if inv_key:
            seen_purch.add(inv_key)
        vgstin = (p.vendor_gst or "").strip() or vend_gst_map.get((p.vendor_name or "").strip().lower(), "")
        gchk = _validate_gstin(vgstin)
        taxable = round(float(p.subtotal or 0), 2)
        cgst = round(float(p.cgst_amount or 0), 2)
        sgst = round(float(p.sgst_amount or 0), 2)
        igst = round(float(p.igst_amount or 0), 2)
        total = round(float(p.total_amount or 0), 2)
        in_taxable = round(in_taxable + taxable, 2)
        in_cgst = round(in_cgst + cgst, 2)
        in_sgst = round(in_sgst + sgst, 2)
        in_igst = round(in_igst + igst, 2)
        in_total = round(in_total + total, 2)
        gstr2b_register.append({
            "invoice_number": p.invoice_number,
            "date": p.invoice_date,
            "party_name": p.vendor_name,
            "gstin": vgstin,
            "gst_status": gchk["status"],
            "gst_type": p.gst_type or "CGST_SGST",
            "taxable": taxable,
            "cgst": cgst,
            "sgst": sgst,
            "igst": igst,
            "total": total,
            "tally_synced": bool(p.tally_synced),
        })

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
        "gstr2b_register": {
            "invoice_count": len(gstr2b_register),
            "total_taxable": in_taxable,
            "total_cgst": in_cgst,
            "total_sgst": in_sgst,
            "total_igst": in_igst,
            "total_itc": round(in_cgst + in_sgst + in_igst, 2),
            "total_value": in_total,
            "rows": gstr2b_register,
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


def _style_sheet(ws, bold, hdr_fill):
    for c in ws[1]:
        c.font = bold
        c.fill = hdr_fill


def _autofit_wb(wb):
    for ws in wb.worksheets:
        for col in ws.columns:
            mw = max((len(str(c.value or "")) for c in col), default=12)
            ws.column_dimensions[col[0].column_letter].width = min(max(mw + 3, 14), 44)


def _build_gstr_report_bytes(report_key: str, fmt: str, gst: dict) -> tuple[bytes, str, str]:
    import json
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    f_dmy = _dmy(gst.get("from_date"))
    t_dmy = _dmy(gst.get("to_date"))
    key = report_key.strip().lower()
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    name_map = {
        "gstr1": f"GSTR1_{f_dmy}_to_{t_dmy}",
        "gstr2b_register": f"GSTR2B_Purchase_ITC_Register_{f_dmy}_to_{t_dmy}",
        "gstr3b": f"GSTR3B_{f_dmy}_to_{t_dmy}",
        "hsn": f"GSTR_HSN_Summary_{f_dmy}_to_{t_dmy}",
    }
    if key not in name_map:
        raise HTTPException(status_code=400, detail=f"Unsupported GSTR report '{report_key}'")

    base_name = name_map[key]

    if fmt == "json":
        payload = {
            "company": gst.get("company"),
            "from_date": f_dmy,
            "to_date": t_dmy,
            "report": key,
            "data": gst["gstr1"]["hsn_summary"] if key == "hsn" else gst[key],
        }
        return (
            json.dumps(payload, indent=2).encode("utf-8"),
            "application/json",
            f"{base_name}.json",
        )

    wb = openpyxl.Workbook()
    ws = wb.active

    if key == "gstr1":
        ws.title = "B2B Invoices"
        ws.append(["Invoice No", "Date", "Customer Name", "GSTIN", "GSTIN Status", "Taxable (INR)", "CGST", "SGST", "IGST", "Total (INR)", "Tally Synced"])
        _style_sheet(ws, bold, hdr_fill)
        for r in gst["gstr1"]["b2b"]:
            ws.append([r["invoice_number"], _dmy(r["date"]), r["party_name"], r["gstin"], r.get("gst_status") or "", r["taxable"], r["cgst"], r["sgst"], r["igst"], r["total"], "YES" if r.get("tally_synced") else "NO"])

        ws_b2c = wb.create_sheet("B2C Invoices")
        ws_b2c.append(["Invoice No", "Date", "Customer Name", "GSTIN Status", "Taxable (INR)", "CGST", "SGST", "IGST", "Total (INR)", "Tally Synced"])
        _style_sheet(ws_b2c, bold, hdr_fill)
        for r in gst["gstr1"]["b2c"]:
            ws_b2c.append([r["invoice_number"], _dmy(r["date"]), r["party_name"], r.get("gst_status") or "MISSING", r["taxable"], r["cgst"], r["sgst"], r["igst"], r["total"], "YES" if r.get("tally_synced") else "NO"])

        ws_hsn = wb.create_sheet("HSN Summary")
        ws_hsn.append(["HSN Code", "Total Qty", "Taxable Value (INR)", "Total Tax (INR)"])
        _style_sheet(ws_hsn, bold, hdr_fill)
        for h in gst["gstr1"]["hsn_summary"]:
            ws_hsn.append([h["hsn"], h["qty"], h["taxable"], h["tax"]])

    elif key == "gstr2b_register":
        reg = gst["gstr2b_register"]
        ws.title = "Purchase ITC Register"
        ws.append(["Invoice No", "Date", "Supplier Name", "Supplier GSTIN", "GSTIN Status", "2B Reconciled Status", "GST Type", "Taxable (INR)", "CGST (ITC)", "SGST (ITC)", "IGST (ITC)", "Total (INR)", "Tally Synced"])
        _style_sheet(ws, bold, hdr_fill)
        for r in reg["rows"]:
            inv_k = str(r.get("invoice_number") or "").strip().lower()
            recon_st = GSTR2B_RECON_CACHE.get(inv_k, "NOT IN 2B" if GSTR2B_RECON_HAS_RUN["done"] else "Unreconciled")
            ws.append([
                r["invoice_number"],
                _dmy(r["date"]),
                r["party_name"],
                r["gstin"],
                r.get("gst_status") or "",
                recon_st,
                r["gst_type"],
                r["taxable"],
                r["cgst"],
                r["sgst"],
                r["igst"],
                r["total"],
                "YES" if r["tally_synced"] else "NO",
            ])
        ws.append(["TOTAL", "", f"{reg['invoice_count']} Invoices", "", "", "", "", reg["total_taxable"], reg["total_cgst"], reg["total_sgst"], reg["total_igst"], reg["total_value"], ""])
        for c in ws[ws.max_row]:
            c.font = bold

    elif key == "gstr3b":
        g3 = gst["gstr3b"]
        ws.title = "GSTR-3B Summary"
        ws.append(["Section / Particulars", "Taxable (INR)", "CGST (INR)", "SGST (INR)", "IGST (INR)", "Total Tax (INR)"])
        _style_sheet(ws, bold, hdr_fill)
        out_tax = round(g3["output_cgst"] + g3["output_sgst"] + g3["output_igst"], 2)
        itc_tax = round(g3["itc_cgst"] + g3["itc_sgst"] + g3["itc_igst"], 2)
        ws.append(["3.1 Outward Supplies (Sales)", g3["outward_taxable"], g3["output_cgst"], g3["output_sgst"], g3["output_igst"], out_tax])
        ws.append(["4. Eligible ITC (Purchases)", g3["inward_taxable"], g3["itc_cgst"], g3["itc_sgst"], g3["itc_igst"], itc_tax])
        ws.append(["6.1 Net Tax Payable (Output - ITC)", "", g3["net_payable_cgst"], g3["net_payable_sgst"], g3["net_payable_igst"], g3["net_total_payable"]])
        for c in ws[ws.max_row]:
            c.font = bold

    elif key == "hsn":
        ws.title = "HSN Summary"
        ws.append(["HSN Code", "Total Qty", "Taxable Value (INR)", "Total Tax (INR)"])
        _style_sheet(ws, bold, hdr_fill)
        for h in gst["gstr1"]["hsn_summary"]:
            ws.append([h["hsn"], h["qty"], h["taxable"], h["tax"]])

    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    return (
        out.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        f"{base_name}.xlsx",
    )


@router.get("/gstr/download")
def download_single_gstr_report(
    report: str,
    format: str = "xlsx",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    fmt = (format or "xlsx").strip().lower()
    if fmt not in ("xlsx", "json"):
        raise HTTPException(status_code=400, detail="Format must be xlsx or json")
    gst = _compute_gst_return_data(db, f_date, t_date)
    content, media_type, filename = _build_gstr_report_bytes(report, fmt, gst)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/gstr/bundle")
def download_gstr_bundle(
    reports: str = "gstr1,gstr2b_register,gstr3b,hsn",
    format: str = "xlsx",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    import zipfile

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    selected = [r.strip().lower() for r in (reports or "").split(",") if r.strip()]
    if not selected:
        raise HTTPException(status_code=400, detail="Select at least one GSTR report")
    fmt = (format or "xlsx").strip().lower()
    formats = ["xlsx", "json"] if fmt == "both" else ([fmt] if fmt in ("xlsx", "json") else ["xlsx"])

    gst = _compute_gst_return_data(db, f_date, t_date)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rep in selected:
            for f in formats:
                content, _, fname = _build_gstr_report_bytes(rep, f, gst)
                zf.writestr(fname, content)

    bundle_name = f"GSTR_Reports_Pack_{_dmy(f_date)}_to_{_dmy(t_date)}.zip"
    return Response(
        content=zip_buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{bundle_name}"'},
    )


class Gstr2bReconcileExportIn(BaseModel):
    matched: list = []
    amount_mismatch: list = []
    missing_in_books: list = []
    missing_in_gstr2b: list = []


@router.post("/gstr/reconcile-excel")
def export_gstr2b_reconcile_excel(payload: Gstr2bReconcileExportIn):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    ws1 = wb.active
    ws1.title = "Amount Mismatch"
    ws1.append(["Invoice No", "Vendor Name", "Portal Amount (INR)", "Books Amount (INR)", "Difference (INR)"])
    _style_sheet(ws1, bold, hdr_fill)
    for r in payload.amount_mismatch:
        ws1.append([r.get("invoice_number"), r.get("vendor_name"), r.get("portal_amount"), r.get("books_amount"), r.get("difference")])

    ws2 = wb.create_sheet("Missing in Books")
    ws2.append(["Invoice No", "Vendor Name", "GSTIN", "Date", "Portal Amount (INR)"])
    _style_sheet(ws2, bold, hdr_fill)
    for r in payload.missing_in_books:
        ws2.append([r.get("invoice_number"), r.get("vendor_name"), r.get("gstin"), _dmy(r.get("date")), r.get("amount")])

    ws3 = wb.create_sheet("Missing in GSTR-2B")
    ws3.append(["Invoice No", "Vendor Name", "Date", "Books Amount (INR)"])
    _style_sheet(ws3, bold, hdr_fill)
    for r in payload.missing_in_gstr2b:
        ws3.append([r.get("invoice_number"), r.get("vendor_name"), _dmy(r.get("date")), r.get("books_amount")])

    ws4 = wb.create_sheet("Matched")
    ws4.append(["Invoice No", "Vendor Name", "Portal Amount (INR)", "Books Amount (INR)", "Difference (INR)"])
    _style_sheet(ws4, bold, hdr_fill)
    for r in payload.matched:
        ws4.append([r.get("invoice_number"), r.get("vendor_name"), r.get("portal_amount"), r.get("books_amount"), r.get("difference")])

    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    today_dmy = datetime.now().strftime("%d-%m-%Y")
    filename = f"GSTR2B_Reconciliation_{today_dmy}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _compute_gst_status_rows(db: Session, from_date: str, to_date: str, party_filter: str = "") -> list[dict]:
    gst = _compute_gst_return_data(db, from_date, to_date)
    rows = []
    pf = (party_filter or "").strip().lower()

    for inv in (gst["gstr1"]["b2b"] + gst["gstr1"]["b2c"]):
        chk = _validate_gstin(inv.get("gstin"))
        rec = {
            "category": "SALES",
            "invoice_number": inv.get("invoice_number") or "-",
            "date": inv.get("date") or "",
            "party_name": inv.get("party_name") or "",
            "gstin": chk["gstin"],
            "gst_status": chk["status"],
            "gst_valid": chk["valid"],
            "state": chk["state"],
            "reason": chk["reason"],
            "supply_type": "B2B" if len(chk["gstin"]) >= 15 else "B2C",
            "tally_synced": bool(inv.get("tally_synced")),
            "taxable": inv.get("taxable", 0),
            "tax": round(float(inv.get("cgst", 0)) + float(inv.get("sgst", 0)) + float(inv.get("igst", 0)), 2),
            "total": inv.get("total", 0),
        }
        if not pf or pf in rec["party_name"].lower() or pf in rec["gstin"].lower() or pf in rec["invoice_number"].lower():
            rows.append(rec)

    for inv in gst["gstr2b_register"]["rows"]:
        chk = _validate_gstin(inv.get("gstin"))
        rec = {
            "category": "PURCHASE",
            "invoice_number": inv.get("invoice_number") or "-",
            "date": inv.get("date") or "",
            "party_name": inv.get("party_name") or "",
            "gstin": chk["gstin"],
            "gst_status": chk["status"],
            "gst_valid": chk["valid"],
            "state": chk["state"],
            "reason": chk["reason"],
            "supply_type": "B2B" if len(chk["gstin"]) >= 15 else "UNREGISTERED",
            "tally_synced": bool(inv.get("tally_synced")),
            "taxable": inv.get("taxable", 0),
            "tax": round(float(inv.get("cgst", 0)) + float(inv.get("sgst", 0)) + float(inv.get("igst", 0)), 2),
            "total": inv.get("total", 0),
        }
        if not pf or pf in rec["party_name"].lower() or pf in rec["gstin"].lower() or pf in rec["invoice_number"].lower():
            rows.append(rec)

    return rows


@router.get("/gst-status")
def get_gst_status(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    party_name: Optional[str] = None,
    gstin: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if gstin and not party_name:
        return {"single_check": _validate_gstin(gstin)}
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    rows = _compute_gst_status_rows(db, f_date, t_date, party_filter=party_name or "")
    return {
        "from_date": f_date,
        "to_date": t_date,
        "total": len(rows),
        "valid_count": sum(1 for r in rows if r["gst_valid"]),
        "missing_count": sum(1 for r in rows if r["gst_status"] == "MISSING"),
        "invalid_count": sum(1 for r in rows if not r["gst_valid"] and r["gst_status"] != "MISSING"),
        "synced_count": sum(1 for r in rows if r["tally_synced"]),
        "rows": rows,
    }


@router.get("/gst-status/excel")
def export_gst_status_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    rows = _compute_gst_status_rows(db, f_date, t_date)
    sf = (status_filter or "").strip().upper()
    if sf and sf != "ALL":
        if sf == "SYNCED":
            rows = [r for r in rows if r["tally_synced"]]
        elif sf == "PENDING_SYNC":
            rows = [r for r in rows if not r["tally_synced"]]
        elif sf == "INVALID":
            rows = [r for r in rows if not r["gst_valid"] and r["gst_status"] != "MISSING"]
        else:
            rows = [r for r in rows if r["gst_status"] == sf]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "GST Status"
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    ws.append(["Category", "Invoice No", "Date", "Party Name", "GSTIN", "GSTIN Status", "2B Reconciled Status", "State", "Remark", "Supply Type", "Tally Synced", "Taxable (INR)", "GST (INR)", "Total (INR)"])
    _style_sheet(ws, bold, hdr_fill)
    for r in rows:
        inv_k = str(r.get("invoice_number") or "").strip().lower()
        recon_st = "-" if r["category"] != "PURCHASE" else GSTR2B_RECON_CACHE.get(inv_k, "NOT IN 2B" if GSTR2B_RECON_HAS_RUN["done"] else "Unreconciled")
        ws.append([
            r["category"], r["invoice_number"], _dmy(r["date"]), r["party_name"], r["gstin"],
            r["gst_status"], recon_st, r["state"], r["reason"], r["supply_type"],
            "YES" if r["tally_synced"] else "NO", r["taxable"], r["tax"], r["total"],
        ])
    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    filename = f"GST_Status_Report_{_dmy(f_date)}_to_{_dmy(t_date)}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _sum_group_map(nodes: list) -> dict[str, float]:
    totals = {}
    def _walk(items):
        for n in items or []:
            nm = (n.get("name") or "").strip().lower()
            if nm:
                totals[nm] = round(totals.get(nm, 0.0) + float(n.get("amount") or 0), 2)
            _walk(n.get("children"))
    _walk(nodes)
    return totals


def _index_group_nodes(nodes: list) -> dict[str, dict]:
    idx = {}
    def _walk(items):
        for n in items or []:
            nm = (n.get("name") or "").strip().lower()
            if nm:
                idx[nm] = n
            _walk(n.get("children"))
    _walk(nodes)
    return idx


def _build_schedule3_data(from_date: str, to_date: str) -> dict:
    bs = fetch_tally_balance_sheet(from_date=from_date, to_date=to_date)
    pnl = fetch_tally_pnl(from_date=from_date, to_date=to_date)

    liab_tree = bs.get("liabilities_tree") or bs.get("liabilities") or []
    asset_tree = bs.get("assets_tree") or bs.get("assets") or []
    exp_tree = pnl.get("expenses_tree") or pnl.get("expenses") or []
    inc_tree = pnl.get("incomes_tree") or pnl.get("incomes") or []

    liab_map = _sum_group_map(liab_tree)
    asset_map = _sum_group_map(asset_tree)
    exp_map = _sum_group_map(exp_tree)
    inc_map = _sum_group_map(inc_tree)

    liab_nodes = _index_group_nodes(liab_tree)
    asset_nodes = _index_group_nodes(asset_tree)
    exp_nodes = _index_group_nodes(exp_tree)
    inc_nodes = _index_group_nodes(inc_tree)

    def _pick(m: dict, keys: list[str]) -> float:
        return round(sum(m.get(k, 0.0) for k in keys), 2)

    def _kids(node_map: dict, keys: list[str]) -> list[dict]:
        out = []
        for k in keys:
            n = node_map.get(k)
            if n and float(n.get("amount") or 0) >= 0.01:
                out.append(n)
        return out

    share_capital = _pick(liab_map, ["capital account", "share capital"])
    reserves = _pick(liab_map, ["reserves & surplus", "profit & loss a/c"])
    long_term_borrowings = _pick(liab_map, ["loans (liability)", "secured loans", "unsecured loans"])
    trade_payables = _pick(liab_map, ["sundry creditors"])
    other_curr_liab = round(max(0.0, bs.get("liabilities_total", 0.0) - (share_capital + reserves + long_term_borrowings + trade_payables)), 2)

    ppe_fixed_assets = _pick(asset_map, ["fixed assets"])
    investments = _pick(asset_map, ["investments"])
    inventories = _pick(asset_map, ["stock-in-hand", "closing stock"])
    trade_receivables = _pick(asset_map, ["sundry debtors"])
    cash_and_bank = _pick(asset_map, ["cash-in-hand", "bank accounts", "bank od a/c"])
    other_curr_assets = round(max(0.0, bs.get("assets_total", 0.0) - (ppe_fixed_assets + investments + inventories + trade_receivables + cash_and_bank)), 2)

    rev_ops = _pick(inc_map, ["sales accounts", "direct incomes"])
    other_inc = _pick(inc_map, ["indirect incomes"])
    purchases = _pick(exp_map, ["purchase accounts"])
    direct_exp = _pick(exp_map, ["direct expenses"])
    indirect_exp = _pick(exp_map, ["indirect expenses"])
    total_inc = round(pnl.get("incomes_total", 0.0), 2)
    total_exp = round(pnl.get("expenses_total", 0.0), 2)

    def _row(particulars, amount, is_header, note="", children=None):
        return {
            "particulars": particulars,
            "amount": amount,
            "is_header": is_header,
            "note": note,
            "children": children or [],
        }

    return {
        "company": bs.get("company") or pnl.get("company") or "",
        "from_date": bs.get("from_date") or from_date,
        "to_date": bs.get("to_date") or to_date,
        "balance_sheet": [
            _row("I. EQUITY AND LIABILITIES", None, True),
            _row("1. Shareholders' Funds", None, True),
            _row("  (a) Share Capital / Proprietor Capital", share_capital, False, "1", _kids(liab_nodes, ["capital account", "share capital"])),
            _row("  (b) Reserves & Surplus (incl. P&L)", reserves, False, "2", _kids(liab_nodes, ["reserves & surplus", "profit & loss a/c"])),
            _row("2. Non-Current Liabilities", None, True),
            _row("  (a) Long-Term Borrowings", long_term_borrowings, False, "3", _kids(liab_nodes, ["loans (liability)", "secured loans", "unsecured loans"])),
            _row("3. Current Liabilities", None, True),
            _row("  (a) Trade Payables (Sundry Creditors)", trade_payables, False, "4", _kids(liab_nodes, ["sundry creditors"])),
            _row("  (b) Other Current Liabilities & Provisions", other_curr_liab, False, "5", _kids(liab_nodes, ["current liabilities", "duties & taxes", "suspense a/c"])),
            _row("TOTAL EQUITY AND LIABILITIES", round(bs.get("liabilities_total", 0.0), 2), True),
            _row("II. ASSETS", None, True),
            _row("1. Non-Current Assets", None, True),
            _row("  (a) Property, Plant & Equipment (Fixed Assets)", ppe_fixed_assets, False, "6", _kids(asset_nodes, ["fixed assets"])),
            _row("  (b) Non-Current Investments", investments, False, "7", _kids(asset_nodes, ["investments"])),
            _row("2. Current Assets", None, True),
            _row("  (a) Inventories (Stock-in-Hand)", inventories, False, "8", _kids(asset_nodes, ["stock-in-hand", "closing stock"])),
            _row("  (b) Trade Receivables (Sundry Debtors)", trade_receivables, False, "9", _kids(asset_nodes, ["sundry debtors"])),
            _row("  (c) Cash and Cash Equivalents", cash_and_bank, False, "10", _kids(asset_nodes, ["cash-in-hand", "bank accounts", "bank od a/c"])),
            _row("  (d) Short-Term Loans, Advances & Other Assets", other_curr_assets, False, "11", _kids(asset_nodes, ["deposits (asset)", "tds assets", "current assets"])),
            _row("TOTAL ASSETS", round(bs.get("assets_total", 0.0), 2), True),
        ],
        "pnl": [
            _row("I. Revenue from Operations (Sales & Direct Incomes)", rev_ops, False, "12", _kids(inc_nodes, ["sales accounts", "direct incomes"])),
            _row("II. Other Income (Indirect Incomes)", other_inc, False, "13", _kids(inc_nodes, ["indirect incomes"])),
            _row("III. Total Income (I + II)", total_inc, True),
            _row("IV. Expenses", None, True),
            _row("  (a) Cost of Materials / Purchases", purchases, False, "14", _kids(exp_nodes, ["purchase accounts"])),
            _row("  (b) Direct Expenses", direct_exp, False, "15", _kids(exp_nodes, ["direct expenses"])),
            _row("  (c) Employee, Admin & Other Indirect Expenses", indirect_exp, False, "16", _kids(exp_nodes, ["indirect expenses"])),
            _row("Total Expenses (IV)", total_exp, True),
            _row("V. Profit / (Loss) Before Tax (III - IV)", round(total_inc - total_exp, 2), True),
        ],
    }


@router.get("/schedule3")
def get_schedule3(from_date: Optional[str] = None, to_date: Optional[str] = None):
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    return _build_schedule3_data(f_date, t_date)


@router.get("/schedule3/excel")
def export_schedule3_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    expanded: Optional[str] = None,
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    data = _build_schedule3_data(f_date, t_date)

    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    parent_fill = PatternFill(start_color="FFE8D6", end_color="FFE8D6", fill_type="solid")
    subgroup_fill = PatternFill(start_color="FFF7ED", end_color="FFF7ED", fill_type="solid")

    expand_all = (expanded or "").strip() == "__ALL__"
    exp_set = {x.strip() for x in (expanded or "").split(",") if x.strip()}

    def _write_s3_sheet(ws, title_line, rows):
        ws.append([title_line])
        ws[1][0].font = bold
        ws.append(["Particulars", "Note No.", "Amount (INR)"])
        for c in ws[2]:
            c.font = bold
            c.fill = hdr_fill
        for r in rows:
            a = r["amount"]
            val = "" if a is None or abs(float(a)) < 0.005 else float(a)
            ws.append([r["particulars"], r.get("note") or "", val])
            f = parent_fill if r["is_header"] else subgroup_fill
            for c in ws[ws.max_row]:
                c.font = bold
                c.fill = f
            if (expand_all or r["particulars"] in exp_set) and r.get("children"):
                flat = _flatten_ca_tree(r["children"], exp_set, expand_all, data["from_date"], data["to_date"], depth=1)
                for ch in flat:
                    ch_amt = float(ch.get("amount") or 0)
                    if abs(ch_amt) < 0.01:
                        continue
                    ws.append(["   " + ch["name"], "", ch_amt])
                    if not ch.get("is_ledger"):
                        for c in ws[ws.max_row]:
                            c.font = bold
                            c.fill = subgroup_fill

    ws_bs = wb.active
    ws_bs.title = "Schedule III Balance Sheet"
    _write_s3_sheet(ws_bs, f"{data['company']} — Balance Sheet as at {_dmy(data['to_date'])} (Companies Act, 2013 - Schedule III)", data["balance_sheet"])

    ws_pl = wb.create_sheet("Schedule III P&L")
    _write_s3_sheet(ws_pl, f"{data['company']} — Statement of Profit & Loss for {_dmy(data['from_date'])} to {_dmy(data['to_date'])} (Schedule III)", data["pnl"])

    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    filename = f"Schedule_III_Report_{_dmy(data['from_date'])}_to_{_dmy(data['to_date'])}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _fmt_inr_pdf(val) -> str:
    if val is None:
        return ""
    v = float(val or 0)
    if abs(v) < 0.005:
        return ""
    return f"{v:,.2f}"


@router.get("/schedule3/pdf")
def export_schedule3_pdf(from_date: Optional[str] = None, to_date: Optional[str] = None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    data = _build_schedule3_data(f_date, t_date)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = []

    def _add_s3_section(heading, subheading, rows):
        story.append(Paragraph(f"<b>{data['company']}</b>", styles["Title"]))
        story.append(Paragraph(f"<b>{heading}</b><br/>{subheading}<br/><i>(Pursuant to Schedule III of the Companies Act, 2013)</i>", styles["Normal"]))
        story.append(Spacer(1, 5 * mm))
        tbl_data = [["Particulars", "Note No.", f"Figures as at {_dmy(data['to_date'])} (INR)"]]
        style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ALIGN", (1, 0), (1, -1), "CENTER"),
            ("ALIGN", (2, 0), (2, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        for idx, r in enumerate(rows, start=1):
            tbl_data.append([r["particulars"], r.get("note") or "", _fmt_inr_pdf(r["amount"])])
            if r["is_header"]:
                style_cmds.append(("BACKGROUND", (0, idx), (-1, idx), colors.HexColor("#FFE8D6")))
                style_cmds.append(("FONTNAME", (0, idx), (-1, idx), "Helvetica-Bold"))
        t = Table(tbl_data, colWidths=[112 * mm, 20 * mm, 48 * mm], repeatRows=1)
        t.setStyle(TableStyle(style_cmds))
        story.append(t)
        story.append(Spacer(1, 8 * mm))
        story.append(Paragraph(
            "As per our report of even date attached.<br/><br/>"
            "<b>For Chartered Accountants / Statutory Auditor</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "
            "<b>For and on behalf of the Board / Proprietor</b><br/>"
            "M. No.: ____________ &nbsp;|&nbsp; UDIN: ____________ &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "
            "Authorised Signatory &nbsp;|&nbsp; Date: " + _dmy(data["to_date"]),
            styles["Normal"],
        ))

    _add_s3_section("PART I — BALANCE SHEET", f"Balance Sheet as at {_dmy(data['to_date'])}", data["balance_sheet"])
    story.append(PageBreak())
    _add_s3_section("PART II — STATEMENT OF PROFIT AND LOSS", f"For the period {_dmy(data['from_date'])} to {_dmy(data['to_date'])}", data["pnl"])

    doc.build(story)
    filename = f"Schedule_III_Official_{_dmy(data['from_date'])}_to_{_dmy(data['to_date'])}.pdf"
    return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/pnl/pdf")
def export_pnl_pdf(from_date: Optional[str] = None, to_date: Optional[str] = None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    data = fetch_tally_pnl(from_date=from_date or "", to_date=to_date or "")
    exps = [r for r in _flatten_ca_tree(data.get("expenses_tree") or [], set(), False, data.get("from_date") or "", data.get("to_date") or "") if abs(float(r.get("amount") or 0)) >= 0.01]
    incs = [r for r in _flatten_ca_tree(data.get("incomes_tree") or [], set(), False, data.get("from_date") or "", data.get("to_date") or "") if abs(float(r.get("amount") or 0)) >= 0.01]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{data.get('company') or 'Company'}</b>", styles["Title"]),
        Paragraph(f"<b>Trading &amp; Profit and Loss Account</b> — {_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))}", styles["Normal"]),
        Spacer(1, 5 * mm),
    ]
    tbl = [["Particulars (Dr. / Expenses)", "Amount (INR)", "Particulars (Cr. / Incomes)", "Amount (INR)"]]
    for i in range(max(len(exps), len(incs), 1)):
        e = exps[i] if i < len(exps) else None
        inc = incs[i] if i < len(incs) else None
        tbl.append([e["name"] if e else "", _fmt_inr_pdf(e["amount"]) if e else "", inc["name"] if inc else "", _fmt_inr_pdf(inc["amount"]) if inc else ""])
    tbl.append(["TOTAL", _fmt_inr_pdf(data.get("expenses_total", 0)), "TOTAL", _fmt_inr_pdf(data.get("incomes_total", 0))])

    t = Table(tbl, colWidths=[58 * mm, 32 * mm, 58 * mm, 32 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FFE8D6")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
    ]))
    story.append(t)
    doc.build(story)
    filename = f"Profit_and_Loss_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.pdf"
    return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/trial-balance/pdf")
def export_trial_balance_pdf(from_date: Optional[str] = None, to_date: Optional[str] = None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    data = fetch_tally_trial_balance(from_date=from_date or "", to_date=to_date or "")
    rows = [r for r in _flatten_ca_tree(data.get("tree") or [], set(), False, data.get("from_date") or "", data.get("to_date") or "") if abs(float(r.get("debit") or 0)) >= 0.01 or abs(float(r.get("credit") or 0)) >= 0.01]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{data.get('company') or 'Company'}</b>", styles["Title"]),
        Paragraph(f"<b>Trial Balance</b> — {_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))}", styles["Normal"]),
        Spacer(1, 5 * mm),
    ]
    tbl = [["Particulars", "Closing Debit (INR)", "Closing Credit (INR)"]]
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
    ]
    for idx, r in enumerate(rows, start=1):
        tbl.append([r["name"], _fmt_inr_pdf(r.get("debit")), _fmt_inr_pdf(r.get("credit"))])
        if r.get("depth", 0) == 0:
            style_cmds.append(("BACKGROUND", (0, idx), (-1, idx), colors.HexColor("#FFE8D6")))
            style_cmds.append(("FONTNAME", (0, idx), (-1, idx), "Helvetica-Bold"))
    tbl.append(["GRAND TOTAL", _fmt_inr_pdf(data.get("total_debit", 0)), _fmt_inr_pdf(data.get("total_credit", 0))])
    style_cmds.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3F4F6")))
    style_cmds.append(("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"))

    t = Table(tbl, colWidths=[106 * mm, 37 * mm, 37 * mm], repeatRows=1)
    t.setStyle(TableStyle(style_cmds))
    story.append(t)
    doc.build(story)
    filename = f"Trial_Balance_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.pdf"
    return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _compute_ratios_data(from_date: str, to_date: str) -> dict:
    bs = fetch_tally_balance_sheet(from_date=from_date, to_date=to_date)
    pnl = fetch_tally_pnl(from_date=from_date, to_date=to_date)
    liab_map = _sum_group_map(bs.get("liabilities_tree") or bs.get("liabilities") or [])
    asset_map = _sum_group_map(bs.get("assets_tree") or bs.get("assets") or [])
    inc_map = _sum_group_map(pnl.get("incomes_tree") or pnl.get("incomes") or [])

    curr_assets = asset_map.get("current assets", 0.0)
    curr_liab = liab_map.get("current liabilities", 0.0)
    debt = liab_map.get("loans (liability)", 0.0)
    equity = liab_map.get("capital account", 0.0)
    inventory = asset_map.get("stock-in-hand", 0.0)
    debtors = asset_map.get("sundry debtors", 0.0)
    creditors = liab_map.get("sundry creditors", 0.0)
    cash_bank = round(asset_map.get("cash-in-hand", 0.0) + asset_map.get("bank accounts", 0.0), 2)
    sales = inc_map.get("sales accounts", 0.0) or pnl.get("incomes_total", 0.0)
    net_profit = round(float(pnl.get("incomes_total", 0.0)) - float(pnl.get("expenses_total", 0.0)), 2)

    return {
        "company": bs.get("company") or "",
        "from_date": bs.get("from_date") or from_date,
        "to_date": bs.get("to_date") or to_date,
        "ratios": [
            {"metric": "Working Capital (Current Assets - Current Liabilities)", "value": round(curr_assets - curr_liab, 2), "unit": "INR"},
            {"metric": "Current Ratio (Current Assets / Current Liabilities)", "value": round(curr_assets / curr_liab, 2) if curr_liab else 0.0, "unit": "x"},
            {"metric": "Quick Ratio ((Current Assets - Stock) / Current Liabilities)", "value": round((curr_assets - inventory) / curr_liab, 2) if curr_liab else 0.0, "unit": "x"},
            {"metric": "Debt-to-Equity Ratio (Loans / Capital)", "value": round(debt / equity, 2) if equity else 0.0, "unit": "x"},
            {"metric": "Net Profit Margin (%)", "value": round((net_profit / sales) * 100.0, 2) if sales else 0.0, "unit": "%"},
            {"metric": "Cash & Bank Balance", "value": cash_bank, "unit": "INR"},
            {"metric": "Sundry Debtors (Receivables)", "value": debtors, "unit": "INR"},
            {"metric": "Sundry Creditors (Payables)", "value": creditors, "unit": "INR"},
            {"metric": "Closing Stock-in-Hand", "value": inventory, "unit": "INR"},
            {"metric": "Net Profit / (Loss)", "value": net_profit, "unit": "INR"},
        ],
    }


@router.get("/financial-ratios")
def get_financial_ratios(from_date: Optional[str] = None, to_date: Optional[str] = None):
    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    return _compute_ratios_data(f_date, t_date)


@router.get("/financial-ratios/excel")
def export_financial_ratios_excel(from_date: Optional[str] = None, to_date: Optional[str] = None):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    data = _compute_ratios_data(f_date, t_date)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Financial Ratios"
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    ws.append(["Company", data["company"], "Period", f"{_dmy(data['from_date'])} to {_dmy(data['to_date'])}"])
    ws.append([])
    ws.append(["Ratio / Financial Health Metric", "Value", "Unit"])
    for c in ws[3]:
        c.font = bold
        c.fill = hdr_fill
    for r in data["ratios"]:
        ws.append([r["metric"], r["value"], r["unit"]])
    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    filename = f"Financial_Ratios_{_dmy(data['from_date'])}_to_{_dmy(data['to_date'])}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/tds-summary/excel")
def export_tds_summary_excel(from_date: Optional[str] = None, to_date: Optional[str] = None, db: Session = Depends(get_db)):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    data = get_tds_summary(from_date=from_date, to_date=to_date, db=db)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TDS 194C & 194Q"
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    ws.append(["Vendor / Party", "Total Purchase Value (INR)", "Applicable TDS Section", "Estimated TDS (INR)"])
    _style_sheet(ws, bold, hdr_fill)
    for r in data.get("flagged_vendors") or []:
        ws.append([r["vendor_name"], r["total_value"], r["applicable_sections"], r["estimated_tds"]])
    ws.append(["TOTAL ESTIMATED TDS", "", "", data.get("total_estimated_tds", 0)])
    for c in ws[ws.max_row]:
        c.font = bold
    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    filename = f"TDS_Summary_{_dmy(data['from_date'])}_to_{_dmy(data['to_date'])}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/ageing/excel")
def export_ageing_excel(from_date: Optional[str] = None, to_date: Optional[str] = None):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    fys = get_available_fys()
    f_date = (from_date or fys[0]["from_date"]).strip()
    t_date = (to_date or fys[0]["to_date"]).strip()
    try:
        out_data = fetch_tally_outstanding(from_date=f_date, to_date=t_date)
    except Exception:
        out_data = {"receivables": [], "payables": []}

    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    hdr_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    ws1 = wb.active
    ws1.title = "Receivables (Debtors)"
    ws1.append(["Party Name", "Due Amount (INR)"])
    _style_sheet(ws1, bold, hdr_fill)
    for r in out_data.get("receivables") or []:
        ws1.append([r.get("party_name") or r.get("name") or "", r.get("amount") or r.get("due") or 0])

    ws2 = wb.create_sheet("Payables (Creditors)")
    ws2.append(["Party Name", "Due Amount (INR)"])
    _style_sheet(ws2, bold, hdr_fill)
    for r in out_data.get("payables") or []:
        ws2.append([r.get("party_name") or r.get("name") or "", r.get("amount") or r.get("due") or 0])

    _autofit_wb(wb)
    out = io.BytesIO()
    wb.save(out)
    filename = f"Receivables_Payables_Due_{_dmy(f_date)}_to_{_dmy(t_date)}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
