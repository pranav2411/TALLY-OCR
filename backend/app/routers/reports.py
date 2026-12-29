from datetime import datetime
from io import BytesIO
from typing import Optional
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PurchaseOrder, SalesInvoice, SalesOrder, ScannedInvoice
from app.services.tally_service import fetch_tally_balance_sheet, fetch_tally_group_ledgers, fetch_tally_vouchers, get_available_fys, get_runtime_tally_config

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _dmy(val: Optional[str]) -> str:
    if not val:
        return "-"
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}-{s[5:7]}-{s[0:4]}"
    return s


def _build_report_data(db: Session, from_date: str, to_date: str) -> dict:
    _, company_name, _, _ = get_runtime_tally_config(db=db)
    source = "TALLY_LIVE"
    tally_warning = None

    try:
        raw_purchases = [
            v for v in fetch_tally_vouchers("Purchase", from_date=from_date, to_date=to_date, limit=1000)
            if "order" not in (v.get("voucher_type") or "").lower()
        ]
        raw_sales = [
            v for v in fetch_tally_vouchers("Sales", from_date=from_date, to_date=to_date, limit=1000)
            if "order" not in (v.get("voucher_type") or "").lower()
        ]
        raw_pos = fetch_tally_vouchers("Purchase Order", from_date=from_date, to_date=to_date, limit=1000)
        raw_sos = fetch_tally_vouchers("Sales Order", from_date=from_date, to_date=to_date, limit=1000)
    except Exception as e:
        source = "LOCAL_DB"
        tally_warning = f"Tally unreachable ({e}). Showing local database records."
        raw_purchases = [
            {
                "voucher_number": r.invoice_number,
                "date": r.invoice_date,
                "party_name": r.vendor_name,
                "subtotal": r.subtotal,
                "cgst_amount": r.cgst_amount,
                "sgst_amount": r.sgst_amount,
                "igst_amount": r.igst_amount,
                "gst_amount": r.gst_amount,
                "grand_total": r.total_amount,
            }
            for r in db.query(ScannedInvoice).all()
            if (not from_date or r.invoice_date >= from_date) and (not to_date or r.invoice_date <= to_date)
        ]
        raw_sales = [
            {
                "voucher_number": r.invoice_number,
                "date": r.invoice_date,
                "party_name": r.customer_name,
                "subtotal": r.subtotal,
                "cgst_amount": r.cgst_amount,
                "sgst_amount": r.sgst_amount,
                "igst_amount": r.igst_amount,
                "gst_amount": r.gst_amount,
                "grand_total": r.grand_total,
            }
            for r in db.query(SalesInvoice).all()
            if (not from_date or r.invoice_date >= from_date) and (not to_date or r.invoice_date <= to_date)
        ]
        raw_pos = [
            {
                "voucher_number": r.po_number,
                "date": r.po_date,
                "party_name": r.supplier_name,
                "grand_total": r.grand_total,
            }
            for r in db.query(PurchaseOrder).all()
            if (not from_date or r.po_date >= from_date) and (not to_date or r.po_date <= to_date)
        ]
        raw_sos = [
            {
                "voucher_number": r.so_number,
                "date": r.so_date,
                "party_name": r.customer_name,
                "grand_total": r.grand_total,
            }
            for r in db.query(SalesOrder).all()
            if (not from_date or r.so_date >= from_date) and (not to_date or r.so_date <= to_date)
        ]

    def _agg(rows):
        return {
            "count": len(rows),
            "subtotal": round(sum(float(r.get("subtotal") or 0) for r in rows), 2),
            "cgst": round(sum(float(r.get("cgst_amount") or 0) for r in rows), 2),
            "sgst": round(sum(float(r.get("sgst_amount") or 0) for r in rows), 2),
            "igst": round(sum(float(r.get("igst_amount") or 0) for r in rows), 2),
            "gst_total": round(sum(float(r.get("gst_amount") or 0) for r in rows), 2),
            "grand_total": round(sum(float(r.get("grand_total") or 0) for r in rows), 2),
            "vouchers": rows[:100],
        }

    p_agg = _agg(raw_purchases)
    s_agg = _agg(raw_sales)
    po_total = round(sum(float(r.get("grand_total") or 0) for r in raw_pos), 2)
    so_total = round(sum(float(r.get("grand_total") or 0) for r in raw_sos), 2)
    net_gst = round(s_agg["gst_total"] - p_agg["gst_total"], 2)

    return {
        "company": company_name or "Tally Company",
        "from_date": from_date,
        "to_date": to_date,
        "source": source,
        "warning": tally_warning,
        "purchase": p_agg,
        "sales": s_agg,
        "purchase_orders": {"count": len(raw_pos), "grand_total": po_total, "vouchers": raw_pos[:50]},
        "sales_orders": {"count": len(raw_sos), "grand_total": so_total, "vouchers": raw_sos[:50]},
        "gst_summary": {
            "output_gst": s_agg["gst_total"],
            "input_gst": p_agg["gst_total"],
            "net_gst_payable": net_gst,
        },
    }


@router.get("/summary")
def get_report_summary(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    return _build_report_data(db, f_date, t_date)


@router.get("/pdf")
def download_report_pdf(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    data = _build_report_data(db, f_date, t_date)

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph(f"<b>Tally Live ERP — Overall Report</b>", styles["Title"]))
    elements.append(Paragraph(f"Company: <b>{data['company']}</b> | Period: <b>{_dmy(f_date)}</b> to <b>{_dmy(t_date)}</b> | Source: {data['source']}", styles["Normal"]))
    elements.append(Spacer(1, 10))

    summary_rows = [
        ["Metric", "Count", "Taxable (INR)", "GST (INR)", "Grand Total (INR)"],
        [
            "Total Purchases",
            str(data["purchase"]["count"]),
            f"{data['purchase']['subtotal']:,.2f}",
            f"{data['purchase']['gst_total']:,.2f}",
            f"{data['purchase']['grand_total']:,.2f}",
        ],
        [
            "Total Sales",
            str(data["sales"]["count"]),
            f"{data['sales']['subtotal']:,.2f}",
            f"{data['sales']['gst_total']:,.2f}",
            f"{data['sales']['grand_total']:,.2f}",
        ],
        [
            "Purchase Orders (PO)",
            str(data["purchase_orders"]["count"]),
            "-",
            "-",
            f"{data['purchase_orders']['grand_total']:,.2f}",
        ],
        [
            "Sales Orders (SO)",
            str(data["sales_orders"]["count"]),
            "-",
            "-",
            f"{data['sales_orders']['grand_total']:,.2f}",
        ],
        [
            "Net GST (Output - Input)",
            "-",
            "-",
            f"{data['gst_summary']['net_gst_payable']:,.2f}",
            f"{data['gst_summary']['net_gst_payable']:,.2f}",
        ],
    ]
    t = Table(summary_rows, colWidths=[58 * mm, 18 * mm, 35 * mm, 32 * mm, 38 * mm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0a0a0a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d4d4d4")),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#fff5f2")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(t)
    elements.append(Spacer(1, 14))

    for title, vlist in [("Sales Vouchers", data["sales"]["vouchers"]), ("Purchase Vouchers", data["purchase"]["vouchers"])]:
        elements.append(Paragraph(f"<b>{title} ({len(vlist)})</b>", styles["Heading3"]))
        if vlist:
            rows = [["Date", "Voucher #", "Party", "GST (INR)", "Total (INR)"]]
            for v in vlist[:40]:
                rows.append(
                    [
                        str(v.get("date") or ""),
                        str(v.get("voucher_number") or ""),
                        str(v.get("party_name") or "")[:32],
                        f"{float(v.get('gst_amount') or 0):,.2f}",
                        f"{float(v.get('grand_total') or 0):,.2f}",
                    ]
                )
            vt = Table(rows, colWidths=[24 * mm, 30 * mm, 68 * mm, 28 * mm, 31 * mm])
            vt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4f4f5")),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e5e5")),
                        ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            elements.append(vt)
        else:
            elements.append(Paragraph("No vouchers in this period.", styles["Normal"]))
        elements.append(Spacer(1, 10))

    doc.build(elements)
    pdf_bytes = buf.getvalue()
    filename = f"Report_{f_date}_to_{t_date}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/excel")
def download_report_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    data = _build_report_data(db, f_date, t_date)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Tally Live ERP — Overall Report"])
    ws.append(["Company", data["company"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}", "Source", data["source"]])
    ws.append([])
    ws.append(["Metric", "Count", "Taxable (INR)", "GST (INR)", "Grand Total (INR)"])
    ws.append(["Total Purchases", data["purchase"]["count"], data["purchase"]["subtotal"], data["purchase"]["gst_total"], data["purchase"]["grand_total"]])
    ws.append(["Total Sales", data["sales"]["count"], data["sales"]["subtotal"], data["sales"]["gst_total"], data["sales"]["grand_total"]])
    ws.append(["Purchase Orders", data["purchase_orders"]["count"], 0, 0, data["purchase_orders"]["grand_total"]])
    ws.append(["Sales Orders", data["sales_orders"]["count"], 0, 0, data["sales_orders"]["grand_total"]])
    ws.append(["Net GST (Output - Input)", "", "", data["gst_summary"]["net_gst_payable"], data["gst_summary"]["net_gst_payable"]])

    for sheet_name, vlist in [("Sales Vouchers", data["sales"]["vouchers"]), ("Purchase Vouchers", data["purchase"]["vouchers"])]:
        s_ws = wb.create_sheet(sheet_name)
        s_ws.append(["Date", "Voucher #", "Party Name", "Taxable", "CGST", "SGST", "IGST", "Total GST", "Grand Total"])
        for v in vlist:
            s_ws.append([
                v.get("date") or "",
                v.get("voucher_number") or "",
                v.get("party_name") or "",
                float(v.get("subtotal") or 0),
                float(v.get("cgst_amount") or 0),
                float(v.get("sgst_amount") or 0),
                float(v.get("igst_amount") or 0),
                float(v.get("gst_amount") or 0),
                float(v.get("grand_total") or 0),
            ])

    out = BytesIO()
    wb.save(out)
    filename = f"Report_{f_date}_to_{t_date}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/gstr1")
def download_gstr1_json(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    import json

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    data = _build_report_data(db, f_date, t_date)

    b2b_invoices = []
    for v in data["sales"]["vouchers"]:
        b2b_invoices.append(
            {
                "inum": v.get("voucher_number") or "",
                "idt": v.get("date") or "",
                "party_name": v.get("party_name") or "",
                "txval": float(v.get("subtotal") or 0),
                "camt": float(v.get("cgst_amount") or 0),
                "samt": float(v.get("sgst_amount") or 0),
                "iamt": float(v.get("igst_amount") or 0),
                "val": float(v.get("grand_total") or 0),
            }
        )
    payload = {
        "fp": f_date[:7].replace("-", ""),
        "from_date": f_date,
        "to_date": t_date,
        "company": data["company"],
        "b2b": b2b_invoices,
    }
    filename = f"GSTR1_{f_date}_to_{t_date}.json"
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/gstr2b-reconcile")
async def reconcile_gstr2b(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    import json
    from openpyxl import load_workbook

    content = await file.read()
    fname = (file.filename or "").lower()
    portal_rows = []

    if fname.endswith(".json"):
        raw = json.loads(content.decode("utf-8", errors="ignore"))
        b2b = raw.get("data", {}).get("docdata", {}).get("b2b", []) if isinstance(raw, dict) else []
        if not b2b and isinstance(raw, dict):
            b2b = raw.get("b2b", [])
        for sup in b2b:
            ctin = sup.get("ctin", "")
            sname = sup.get("trdnm", "") or ctin
            for inv in sup.get("inv", []):
                portal_rows.append(
                    {
                        "invoice_number": str(inv.get("inum") or "").strip(),
                        "gstin": ctin,
                        "vendor_name": sname,
                        "date": str(inv.get("dt") or ""),
                        "amount": float(inv.get("val") or 0),
                    }
                )
    elif fname.endswith(".xlsx"):
        wb = load_workbook(BytesIO(content), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        header_row_idx = 0
        headers = []
        for r_idx, row in enumerate(all_rows[:15]):
            cand = [str(c or "").strip().lower() for c in row]
            if any("invoice" in h or "inum" in h or "bill no" in h for h in cand):
                header_row_idx = r_idx
                headers = cand
                break
        if not headers and all_rows:
            headers = [str(c or "").strip().lower() for c in all_rows[0]]

        def _col(keywords):
            for idx, h in enumerate(headers):
                if any(k in h for k in keywords):
                    return idx
            return None
        inv_col = _col(["invoice no", "invoice number", "inum", "bill no"])
        gst_col = _col(["gstin", "ctin"])
        name_col = _col(["trade", "legal", "vendor", "supplier", "party"])
        amt_col = _col(["invoice value", "total", "val", "amount"])
        for row in all_rows[header_row_idx + 1:]:
            inv_no = str(row[inv_col] or "").strip() if inv_col is not None and inv_col < len(row) else ""
            if not inv_no:
                continue
            try:
                amt = float(str(row[amt_col] or 0).replace(",", "")) if amt_col is not None and amt_col < len(row) else 0.0
            except ValueError:
                amt = 0.0
            portal_rows.append(
                {
                    "invoice_number": inv_no,
                    "gstin": str(row[gst_col] or "").strip() if gst_col is not None and gst_col < len(row) else "",
                    "vendor_name": str(row[name_col] or "").strip() if name_col is not None and name_col < len(row) else "",
                    "date": "",
                    "amount": round(amt, 2),
                }
            )
    else:
        raise HTTPException(status_code=400, detail="Upload a GSTR-2B .xlsx or .json file.")

    books = db.query(ScannedInvoice).all()
    book_by_inv = {}
    tally_online = False
    try:
        for tv in fetch_tally_vouchers("Purchase", limit=2000):
            if "order" in (tv.get("voucher_type") or "").lower():
                continue
            vnum = str(tv.get("voucher_number") or "").strip()
            vref = str(tv.get("reference") or "").strip()
            key_str = vref or vnum
            if not key_str:
                continue
            rec = {
                "invoice_number": key_str,
                "vendor_name": tv.get("party_name") or "",
                "amount": float(tv.get("grand_total") or 0),
                "date": tv.get("date") or "",
            }
            book_by_inv[key_str.lower()] = rec
            if vnum and vnum.lower() != key_str.lower():
                book_by_inv[vnum.lower()] = rec
        tally_online = True
    except Exception:
        tally_online = False

    for b in books:
        if tally_online and b.tally_synced:
            continue
        if b.invoice_number and b.invoice_number.strip().lower() not in book_by_inv:
            book_by_inv[b.invoice_number.strip().lower()] = {
                "invoice_number": b.invoice_number,
                "vendor_name": b.vendor_name,
                "amount": float(b.total_amount or 0),
                "date": b.invoice_date,
            }

    matched = []
    amount_mismatch = []
    missing_in_books = []
    seen_book_keys = set()

    for pr in portal_rows:
        key = pr["invoice_number"].lower()
        b = book_by_inv.get(key)
        if not b:
            missing_in_books.append(pr)
        else:
            seen_book_keys.add(key)
            diff = round(abs(float(b["amount"] or 0) - float(pr["amount"] or 0)), 2)
            item = {
                "invoice_number": pr["invoice_number"],
                "vendor_name": b["vendor_name"] or pr["vendor_name"],
                "portal_amount": pr["amount"],
                "books_amount": float(b["amount"] or 0),
                "difference": diff,
            }
            if diff <= 2.0:
                matched.append(item)
            else:
                amount_mismatch.append(item)

    missing_in_gstr2b = [
        {
            "invoice_number": b["invoice_number"],
            "vendor_name": b["vendor_name"],
            "books_amount": float(b["amount"] or 0),
            "date": b["date"],
        }
        for k, b in book_by_inv.items()
        if k not in seen_book_keys
    ]

    from app.routers.ca_suite import GSTR2B_RECON_CACHE, GSTR2B_RECON_HAS_RUN

    GSTR2B_RECON_CACHE.clear()
    for x in matched:
        GSTR2B_RECON_CACHE[str(x.get("invoice_number") or "").strip().lower()] = "RECONCILED"
    for x in amount_mismatch:
        GSTR2B_RECON_CACHE[str(x.get("invoice_number") or "").strip().lower()] = "MISMATCH"
    for x in missing_in_gstr2b:
        GSTR2B_RECON_CACHE[str(x.get("invoice_number") or "").strip().lower()] = "MISSING IN 2B"
    GSTR2B_RECON_HAS_RUN["done"] = True

    return {
        "portal_count": len(portal_rows),
        "books_count": len(book_by_inv),
        "matched": matched,
        "amount_mismatch": amount_mismatch,
        "missing_in_books": missing_in_books,
        "missing_in_gstr2b": missing_in_gstr2b,
    }


@router.get("/export/{module}")
def export_module_excel(module: str, db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from app.models import (
        PaymentReceipt,
        ProductBom,
        ProformaInvoice,
        StockItem,
        Vendor,
    )
    from app.services.costing_service import calculate_product_costing

    wb = Workbook()
    ws = wb.active
    mod = module.strip().lower()

    if mod == "sales_invoices":
        ws.title = "Sales Invoices"
        ws.append(["Invoice #", "Date", "Customer", "GSTIN", "SO Ref", "Voucher Type", "Subtotal", "CGST", "SGST", "IGST", "Total GST", "Grand Total", "Tally Synced"])
        for r in db.query(SalesInvoice).order_by(SalesInvoice.invoice_date.desc(), SalesInvoice.invoice_number.desc()).all():
            ws.append([r.invoice_number, r.invoice_date, r.customer_name, r.customer_gst, r.so_number, r.voucher_type, r.subtotal, r.cgst_amount, r.sgst_amount, r.igst_amount, r.gst_amount, r.grand_total, "Yes" if r.tally_synced else "No"])
    elif mod == "sales_orders":
        ws.title = "Sales Orders"
        ws.append(["SO #", "Date", "Customer", "GSTIN", "Voucher Type", "Subtotal", "GST", "Grand Total", "Status", "Tally Synced"])
        for r in db.query(SalesOrder).order_by(SalesOrder.so_date.desc(), SalesOrder.so_number.desc()).all():
            ws.append([r.so_number, r.so_date, r.customer_name, r.customer_gst, r.voucher_type, r.subtotal, r.gst_amount, r.grand_total, r.status, "Yes" if r.tally_synced else "No"])
    elif mod == "purchase_orders":
        ws.title = "Purchase Orders"
        ws.append(["PO #", "Date", "Supplier", "GSTIN", "Voucher Type", "Subtotal", "GST", "Grand Total", "Status", "Tally Synced"])
        for r in db.query(PurchaseOrder).order_by(PurchaseOrder.po_date.desc(), PurchaseOrder.po_number.desc()).all():
            ws.append([r.po_number, r.po_date, r.supplier_name, r.supplier_gst, r.voucher_type, r.subtotal, r.gst_amount, r.grand_total, r.status, "Yes" if r.tally_synced else "No"])
    elif mod == "purchase_invoices":
        ws.title = "Purchase Invoices"
        ws.append(["Invoice #", "Date", "Vendor", "GSTIN", "Linked PO", "Group", "Subtotal", "CGST", "SGST", "IGST", "GST", "Grand Total", "Tally Synced"])
        for r in db.query(ScannedInvoice).order_by(ScannedInvoice.invoice_date.desc(), ScannedInvoice.invoice_number.desc()).all():
            ws.append([r.invoice_number, r.invoice_date, r.vendor_name, r.vendor_gst, r.po_number, r.stock_group, r.subtotal, r.cgst_amount, r.sgst_amount, r.igst_amount, r.gst_amount, r.total_amount, "Yes" if r.tally_synced else "No"])
    elif mod == "proforma_invoices":
        ws.title = "Proforma Invoices"
        ws.append(["PI #", "Date", "Customer", "GSTIN", "Subtotal", "GST", "Grand Total", "Advance", "Balance Due", "Tally Synced"])
        for r in db.query(ProformaInvoice).order_by(ProformaInvoice.pi_date.desc(), ProformaInvoice.pi_number.desc()).all():
            ws.append([r.pi_number, r.pi_date, r.customer_name, r.customer_gst, r.subtotal, r.gst_amount, r.grand_total, r.advance_amount, r.balance_due, "Yes" if r.tally_synced else "No"])
    elif mod == "stock":
        ws.title = "Stock Items"
        ws.append(["Item Name", "Group", "Category", "Quantity", "Unit", "Valuation Rate", "Total Value", "Min Stock Level"])
        for r in db.query(StockItem).order_by(StockItem.name.asc()).all():
            ws.append([r.name, r.tally_parent, r.category, r.stock_quantity, r.unit, r.valuation_rate, round((r.stock_quantity or 0) * (r.valuation_rate or 0), 2), r.min_stock_level])
    elif mod == "boms":
        ws.title = "BOM & Costing"
        ws.append(["Product Name", "Base Qty", "Unit", "Material Cost", "Labour", "Packing", "Other", "Overhead", "Total Cost", "Unit Cost", "Suggested Price"])
        for b in db.query(ProductBom).order_by(ProductBom.product_name.asc()).all():
            c = calculate_product_costing(db, b)
            ws.append([c["product_name"], c["base_quantity"], c["base_unit"], c["material_cost"], c["labour_cost"], c["packing_cost"], c["other_cost"], c["overhead_amount"], c["total_cost"], c["unit_cost"], c["suggested_selling_price"]])
    elif mod == "vendors":
        ws.title = "Vendors"
        ws.append(["Vendor Name", "GSTIN", "State", "Phone", "Email / Gmail", "Address", "Payment Terms", "Tally Synced"])
        for r in db.query(Vendor).order_by(Vendor.name.asc()).all():
            ws.append([r.name, r.gstin, r.state, r.phone, r.email, r.address, r.payment_terms, "Yes" if r.tally_synced else "No"])
    elif mod == "payments":
        ws.title = "Payments & Receipts"
        ws.append(["Voucher #", "Type", "Date", "Party Name", "Mode", "Bank/Cash Ledger", "Amount", "Ref #", "Tally Synced"])
        for r in db.query(PaymentReceipt).order_by(PaymentReceipt.voucher_date.desc(), PaymentReceipt.voucher_number.desc()).all():
            ws.append([r.voucher_number, r.voucher_type, r.voucher_date, r.party_name, r.payment_mode, r.bank_ledger, r.amount, r.reference_no, "Yes" if r.tally_synced else "No"])
    else:
        raise HTTPException(status_code=404, detail=f"Unknown export module: {module}")

    out = BytesIO()
    wb.save(out)
    filename = f"{mod}_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/ledger-statement")
def get_ledger_statement(
    ledger_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from app.services.tally_service import fetch_tally_ledger_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        return fetch_tally_ledger_statement(ledger_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch ledger statement from Tally: {e}")


@router.get("/ledger-statement/pdf")
def download_ledger_statement_pdf(
    ledger_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from app.services.tally_service import fetch_tally_ledger_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_tally_ledger_statement(ledger_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch ledger statement from Tally: {e}")

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>Ledger Statement: {data['ledger_name']}</b>", styles["Title"]),
        Paragraph(
            f"Company: <b>{data['company']}</b> | Group: {data['parent'] or '-'} | Period: <b>{_dmy(f_date)}</b> to <b>{_dmy(t_date)}</b>",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(
            f"Opening: <b>{data['opening_abs']:,.2f} {data['opening_type']}</b> | "
            f"Total Debit: <b>{data['total_debit']:,.2f}</b> | "
            f"Total Credit: <b>{data['total_credit']:,.2f}</b> | "
            f"Closing: <b>{data['closing_abs']:,.2f} {data['closing_type']}</b>",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]

    rows = [["Date", "Voucher #", "Type", "Particulars", "Debit (INR)", "Credit (INR)", "Balance"]]
    for e in data["entries"]:
        rows.append(
            [
                _dmy(e["date"]),
                e["voucher_number"],
                e["voucher_type"][:14],
                e["particulars"][:28],
                f"{e['debit']:,.2f}" if e["debit"] else "-",
                f"{e['credit']:,.2f}" if e["credit"] else "-",
                f"{e['balance']:,.2f} {e['balance_type']}",
            ]
        )
    if len(rows) == 1:
        rows.append(["-", "-", "-", "No transactions in this period", "-", "-", "-"])

    t = Table(rows, colWidths=[21 * mm, 24 * mm, 24 * mm, 47 * mm, 22 * mm, 22 * mm, 26 * mm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0a0a0a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d4d4d4")),
                ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(t)
    doc.build(elements)

    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in data["ledger_name"])[:40]
    filename = f"Ledger_{safe_name}_{f_date}_to_{t_date}.pdf"
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/ledger-statement/excel")
def download_ledger_statement_excel(
    ledger_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from openpyxl import Workbook
    from app.services.tally_service import fetch_tally_ledger_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_tally_ledger_statement(ledger_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch ledger statement from Tally: {e}")

    wb = Workbook()
    ws = wb.active
    ws.title = "Ledger Statement"
    ws.append(["Ledger Statement", data["ledger_name"]])
    ws.append(["Company", data["company"], "Group", data["parent"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws.append(["Opening Balance", f"{data['opening_abs']} {data['opening_type']}", "Total Debit", data["total_debit"], "Total Credit", data["total_credit"], "Closing Balance", f"{data['closing_abs']} {data['closing_type']}"])
    ws.append([])
    ws.append(["Date", "Voucher #", "Voucher Type", "Particulars", "Narration", "Debit", "Credit", "Balance", "Dr/Cr"])
    for e in data["entries"]:
        ws.append([_dmy(e["date"]), e["voucher_number"], e["voucher_type"], e["particulars"], e["narration"], e["debit"], e["credit"], e["balance"], e["balance_type"]])

    out = BytesIO()
    wb.save(out)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in data["ledger_name"])[:40]
    filename = f"Ledger_{safe_name}_{f_date}_to_{t_date}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/item-statement")
def get_item_statement(
    item_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from app.services.tally_service import fetch_tally_item_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        return fetch_tally_item_statement(item_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch stock item report from Tally: {e}")


@router.get("/item-statement/pdf")
def download_item_statement_pdf(
    item_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from app.services.tally_service import fetch_tally_item_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_tally_item_statement(item_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch stock item report from Tally: {e}")

    unit = data.get("unit") or "pcs"
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=10 * mm, rightMargin=10 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>Stock Item Movement Report: {data['item_name']}</b>", styles["Title"]),
        Paragraph(
            f"Company: <b>{data['company']}</b> | Group: {data['parent'] or '-'} | Unit: {unit} | Period: <b>{_dmy(f_date)}</b> to <b>{_dmy(t_date)}</b>",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(
            f"Opening: <b>{data['opening_qty']:g} {unit}</b> | "
            f"Inward (Stocked In): <b>{data['total_inward_qty']:g} {unit}</b> (INR {data['total_inward_value']:,.2f}) | "
            f"Outward (Sold): <b>{data['total_outward_qty']:g} {unit}</b> (INR {data['total_outward_value']:,.2f}) | "
            f"Closing: <b>{data['closing_qty']:g} {unit}</b>",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]

    rows = [["Date", "Voucher #", "Type", "Party (Supplier/Customer)", "In Qty", "In Amt", "Out Qty", "Out Amt", "Bal Qty"]]
    for e in data["entries"]:
        rows.append(
            [
                _dmy(e["date"]),
                e["voucher_number"],
                e["voucher_type"][:12],
                e["party_name"][:24],
                f"{e['inward_qty']:g}" if e["inward_qty"] else "-",
                f"{e['inward_amount']:,.2f}" if e["inward_amount"] else "-",
                f"{e['outward_qty']:g}" if e["outward_qty"] else "-",
                f"{e['outward_amount']:,.2f}" if e["outward_amount"] else "-",
                f"{e['balance_qty']:g}",
            ]
        )
    if len(rows) == 1:
        rows.append(["-", "-", "-", "No item movements in this period", "-", "-", "-", "-", "-"])

    t = Table(rows, colWidths=[19 * mm, 21 * mm, 20 * mm, 42 * mm, 14 * mm, 20 * mm, 14 * mm, 20 * mm, 16 * mm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0a0a0a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d4d4d4")),
                ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    elements.append(t)
    doc.build(elements)

    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in data["item_name"])[:40]
    filename = f"Item_{safe_name}_{f_date}_to_{t_date}.pdf"
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/item-statement/excel")
def download_item_statement_excel(
    item_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    from openpyxl import Workbook
    from app.services.tally_service import fetch_tally_item_statement

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_tally_item_statement(item_name, from_date=f_date, to_date=t_date)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch stock item report from Tally: {e}")

    wb = Workbook()
    ws = wb.active
    ws.title = "Item Movement"
    ws.append(["Stock Item Report", data["item_name"], "Unit", data["unit"]])
    ws.append(["Company", data["company"], "Group", data["parent"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws.append(["Opening Qty", data["opening_qty"], "Total Inward Qty", data["total_inward_qty"], "Total Inward Value", data["total_inward_value"], "Total Outward Qty", data["total_outward_qty"], "Total Outward Value", data["total_outward_value"], "Closing Qty", data["closing_qty"]])
    ws.append([])
    ws.append(["Date", "Voucher #", "Voucher Type", "Party (Supplier/Customer)", "Reference", "Narration", "Inward Qty", "Inward Rate", "Inward Amount", "Outward Qty", "Outward Rate", "Outward Amount", "Balance Qty"])
    for e in data["entries"]:
        ws.append([
            _dmy(e["date"]), e["voucher_number"], e["voucher_type"], e["party_name"],
            e["reference"], e["narration"],
            e["inward_qty"], e["inward_rate"], e["inward_amount"],
            e["outward_qty"], e["outward_rate"], e["outward_amount"],
            e["balance_qty"],
        ])

    out = BytesIO()
    wb.save(out)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in data["item_name"])[:40]
    filename = f"Item_{safe_name}_{f_date}_to_{t_date}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _autofit_ws(ws):
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            val = str(cell.value or "")
            if len(val) > max_len:
                max_len = len(val)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 10), 48)


@router.get("/all-ledgers/excel")
def download_all_ledgers_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group: Optional[str] = None,
    include_empty: bool = False,
):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from app.services.tally_service import fetch_all_ledgers_statement_bulk

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_all_ledgers_statement_bulk(
            from_date=f_date,
            to_date=t_date,
            group_filter=group,
            include_empty=include_empty,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch all ledgers report from Tally: {e}")

    wb = Workbook()
    bold_font = Font(bold=True)
    header_fill = PatternFill(start_color="EFEFEF", end_color="EFEFEF", fill_type="solid")
    ledger_fill = PatternFill(start_color="FCEEE8", end_color="FCEEE8", fill_type="solid")

    # Sheet 1: Grouped by Ledger with Item-Wise Purchase/Sales Details
    ws_grp = wb.active
    ws_grp.title = "Party & Item Statement"
    ws_grp.append(["Company", data["company"], "Group", data["group_filter"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws_grp.append([])
    ws_grp.append([
        "Ledger / Date", "Voucher #", "Voucher Type", "Item Name / Particulars",
        "Qty", "Unit", "Rate (Price)", "Item Amount",
        "Debit (INR)", "Credit (INR)", "Running Balance",
    ])
    for cell in ws_grp[3]:
        cell.font = bold_font
        cell.fill = header_fill

    for lobj in data.get("grouped_ledgers", []):
        ws_grp.append([
            f"LEDGER: {lobj['ledger_name']}",
            lobj["parent"],
            f"{lobj['voucher_count']} voucher(s)",
            f"Opening: {lobj['opening_abs']:,.2f} {lobj['opening_type']}",
            "", "", "", "",
            lobj["total_debit"],
            lobj["total_credit"],
            f"Closing: {lobj['closing_abs']:,.2f} {lobj['closing_type']}",
        ])
        for cell in ws_grp[ws_grp.max_row]:
            cell.font = bold_font
            cell.fill = ledger_fill

        if not lobj["entries"]:
            ws_grp.append(["-", "-", "-", "No transactions in selected period", "", "", "", "", 0, 0, f"{lobj['closing_abs']:,.2f} {lobj['closing_type']}"])
        else:
            for e in lobj["entries"]:
                items = e.get("items") or []
                if items:
                    for idx, it in enumerate(items):
                        ws_grp.append([
                            _dmy(e["date"]) if idx == 0 else "",
                            e["voucher_number"] if idx == 0 else "",
                            e["voucher_type"] if idx == 0 else "",
                            it["item_name"],
                            it["qty"],
                            it["unit"],
                            it["rate"],
                            it["amount"],
                            e["debit"] if idx == 0 else "",
                            e["credit"] if idx == 0 else "",
                            f"{e['balance']:,.2f} {e['balance_type']}" if idx == 0 else "",
                        ])
                else:
                    ws_grp.append([
                        _dmy(e["date"]),
                        e["voucher_number"],
                        e["voucher_type"],
                        e["particulars"] + (f" ({e['narration']})" if e.get("narration") else ""),
                        "", "", "", "",
                        e["debit"],
                        e["credit"],
                        f"{e['balance']:,.2f} {e['balance_type']}",
                    ])
        ws_grp.append([])

    _autofit_ws(ws_grp)

    # Sheet 2: Ledger Summary
    ws_sum = wb.create_sheet("Ledger Summary")
    ws_sum.append(["Company", data["company"], "Group", data["group_filter"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws_sum.append([])
    ws_sum.append([
        "Ledger Name", "Group", "Opening Balance", "Open Dr/Cr",
        "Total Debit", "Total Credit", "Closing Balance", "Close Dr/Cr", "Vouchers",
    ])
    for cell in ws_sum[3]:
        cell.font = bold_font
        cell.fill = header_fill
    for s in data["summaries"]:
        ws_sum.append([
            s["ledger_name"], s["parent"],
            s["opening_abs"], s["opening_type"], s["total_debit"], s["total_credit"],
            s["closing_abs"], s["closing_type"], s["voucher_count"],
        ])
    _autofit_ws(ws_sum)

    out = BytesIO()
    wb.save(out)
    safe_grp = "".join(c if c.isalnum() or c in "-_" else "_" for c in (data["group_filter"] or "All"))[:30]
    filename = f"All_Ledgers_{safe_grp}_{_dmy(f_date)}_to_{_dmy(t_date)}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/all-items/excel")
def download_all_items_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group: Optional[str] = None,
    include_empty: bool = False,
):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from app.services.tally_service import fetch_all_items_statement_bulk

    today = datetime.now().strftime("%Y-%m-%d")
    f_date = from_date or f"{today[:7]}-01"
    t_date = to_date or today
    try:
        data = fetch_all_items_statement_bulk(
            from_date=f_date,
            to_date=t_date,
            group_filter=group,
            include_empty=include_empty,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch all stock items report from Tally: {e}")

    wb = Workbook()
    bold_font = Font(bold=True)
    header_fill = PatternFill(start_color="EFEFEF", end_color="EFEFEF", fill_type="solid")
    item_fill = PatternFill(start_color="FCEEE8", end_color="FCEEE8", fill_type="solid")

    # Sheet 1: Grouped by Stock Item with Party, Qty, Rate & Amount
    ws_grp = wb.active
    ws_grp.title = "Item Movement Grouped"
    ws_grp.append(["Company", data["company"], "Group", data["group_filter"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws_grp.append([])
    ws_grp.append([
        "Item / Date", "Voucher #", "Voucher Type", "Party (Supplier / Customer)",
        "In Qty", "In Rate", "In Amount",
        "Out Qty", "Out Rate", "Out Amount", "Balance Qty",
    ])
    for cell in ws_grp[3]:
        cell.font = bold_font
        cell.fill = header_fill

    for iobj in data.get("grouped_items", []):
        unit = iobj["unit"] or "pcs"
        ws_grp.append([
            f"ITEM: {iobj['item_name']}",
            iobj["parent"],
            f"Unit: {unit} ({iobj['movement_count']})",
            f"Opening: {iobj['opening_qty']:g} {unit}",
            iobj["total_inward_qty"],
            "",
            iobj["total_inward_value"],
            iobj["total_outward_qty"],
            "",
            iobj["total_outward_value"],
            f"Closing: {iobj['closing_qty']:g} {unit}",
        ])
        for cell in ws_grp[ws_grp.max_row]:
            cell.font = bold_font
            cell.fill = item_fill

        if not iobj["entries"]:
            ws_grp.append(["-", "-", "-", "No movements in selected period", 0, "", 0, 0, "", 0, f"{iobj['closing_qty']:g} {unit}"])
        else:
            for e in iobj["entries"]:
                ws_grp.append([
                    _dmy(e["date"]),
                    e["voucher_number"],
                    e["voucher_type"],
                    e["party_name"] + (f" ({e['narration']})" if e.get("narration") else ""),
                    e["inward_qty"] if e["inward_qty"] else "",
                    e["inward_rate"] if e["inward_rate"] else "",
                    e["inward_amount"] if e["inward_amount"] else "",
                    e["outward_qty"] if e["outward_qty"] else "",
                    e["outward_rate"] if e["outward_rate"] else "",
                    e["outward_amount"] if e["outward_amount"] else "",
                    f"{e['balance_qty']:g} {unit}",
                ])
        ws_grp.append([])

    _autofit_ws(ws_grp)

    # Sheet 2: Stock Item Summary
    ws_sum = wb.create_sheet("Stock Item Summary")
    ws_sum.append(["Company", data["company"], "Group", data["group_filter"], "Period", f"{_dmy(f_date)} to {_dmy(t_date)}"])
    ws_sum.append([])
    ws_sum.append([
        "Stock Item", "Group", "Unit", "Opening Qty",
        "Total Inward Qty", "Total Inward Value",
        "Total Outward Qty", "Total Outward Value",
        "Closing Qty", "Tally Closing Value", "Movements",
    ])
    for cell in ws_sum[3]:
        cell.font = bold_font
        cell.fill = header_fill
    for s in data["summaries"]:
        ws_sum.append([
            s["item_name"], s["parent"], s["unit"], s["opening_qty"],
            s["total_inward_qty"], s["total_inward_value"],
            s["total_outward_qty"], s["total_outward_value"],
            s["closing_qty"], s["tally_closing_value"], s["movement_count"],
        ])
    _autofit_ws(ws_sum)

    out = BytesIO()
    wb.save(out)
    safe_grp = "".join(c if c.isalnum() or c in "-_" else "_" for c in (data["group_filter"] or "All"))[:30]
    filename = f"All_Stock_Items_{safe_grp}_{_dmy(f_date)}_to_{_dmy(t_date)}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/group-ledgers")
def get_group_ledgers(group_name: str, from_date: Optional[str] = None, to_date: Optional[str] = None):
    try:
        return {"group_name": group_name, "ledgers": fetch_tally_group_ledgers(group_name, from_date or "", to_date or "")}
    except Exception as e:
        return {"group_name": group_name, "ledgers": [], "error": str(e)}


@router.get("/balance-sheet")
def get_balance_sheet(from_date: Optional[str] = None, to_date: Optional[str] = None):
    try:
        return fetch_tally_balance_sheet(from_date=from_date or "", to_date=to_date or "")
    except Exception as e:
        return {
            "company": "",
            "from_date": from_date or "",
            "to_date": to_date or "",
            "liabilities": [],
            "assets": [],
            "liabilities_total": 0.0,
            "assets_total": 0.0,
            "available_fys": get_available_fys(),
            "error": str(e),
        }


def _flatten_bs_tree(nodes: list, expanded_set: set, expand_all: bool, from_date: str = "", to_date: str = "", depth: int = 0) -> list:
    rows = []
    for n in nodes or []:
        amt = float(n.get("amount") or 0)
        children = list(n.get("children") or [])
        if abs(amt) < 0.01 and not children:
            continue
        rows.append({
            "name": ("   " * depth) + n["name"],
            "amount": amt,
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
                rows.extend(_flatten_bs_tree(children, expanded_set, expand_all, from_date, to_date, depth + 1))
    return rows


@router.get("/balance-sheet/pdf")
def export_balance_sheet_pdf(from_date: Optional[str] = None, to_date: Optional[str] = None):
    data = fetch_tally_balance_sheet(from_date=from_date or "", to_date=to_date or "")
    liabs = [r for r in _flatten_bs_tree(data.get("liabilities_tree") or [], set(), False, data.get("from_date") or "", data.get("to_date") or "") if abs(float(r.get("amount") or 0)) >= 0.01]
    assets = [r for r in _flatten_bs_tree(data.get("assets_tree") or [], set(), False, data.get("from_date") or "", data.get("to_date") or "") if abs(float(r.get("amount") or 0)) >= 0.01]

    def _fmt(v):
        val = float(v or 0)
        return f"{val:,.2f}" if abs(val) >= 0.005 else ""

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{data.get('company') or 'Company'}</b>", styles["Title"]),
        Paragraph(f"<b>Balance Sheet</b> — As at {_dmy(data.get('to_date'))} (Period: {_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))})", styles["Normal"]),
        Spacer(1, 5 * mm),
    ]
    tbl = [["Liabilities", "Amount (INR)", "Assets", "Amount (INR)"]]
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
    ]
    for i in range(max(len(liabs), len(assets), 1)):
        lr = liabs[i] if i < len(liabs) else None
        ar = assets[i] if i < len(assets) else None
        tbl.append([lr["name"] if lr else "", _fmt(lr["amount"]) if lr else "", ar["name"] if ar else "", _fmt(ar["amount"]) if ar else ""])
        row_idx = i + 1
        if lr and lr.get("depth", 0) == 0:
            style_cmds.append(("BACKGROUND", (0, row_idx), (1, row_idx), colors.HexColor("#FFE8D6")))
            style_cmds.append(("FONTNAME", (0, row_idx), (1, row_idx), "Helvetica-Bold"))
        if ar and ar.get("depth", 0) == 0:
            style_cmds.append(("BACKGROUND", (2, row_idx), (3, row_idx), colors.HexColor("#FFE8D6")))
            style_cmds.append(("FONTNAME", (2, row_idx), (3, row_idx), "Helvetica-Bold"))

    tbl.append(["TOTAL LIABILITIES", _fmt(data.get("liabilities_total", 0)), "TOTAL ASSETS", _fmt(data.get("assets_total", 0))])
    style_cmds.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3F4F6")))
    style_cmds.append(("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"))

    t = Table(tbl, colWidths=[58 * mm, 32 * mm, 58 * mm, 32 * mm], repeatRows=1)
    t.setStyle(TableStyle(style_cmds))
    story.append(t)
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(
        f"For <b>{data.get('company') or 'Company'}</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Authorised Signatory / Chartered Accountant<br/>Date: {_dmy(data.get('to_date'))}",
        styles["Normal"],
    ))
    doc.build(story)
    filename = f"Balance_Sheet_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.pdf"
    return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/balance-sheet/excel")
def export_balance_sheet_excel(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    expanded: Optional[str] = None,
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    data = fetch_tally_balance_sheet(from_date=from_date or "", to_date=to_date or "")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Balance Sheet"
    bold_font = Font(bold=True)
    header_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    parent_fill = PatternFill(start_color="FFE8D6", end_color="FFE8D6", fill_type="solid")
    subgroup_fill = PatternFill(start_color="FFF7ED", end_color="FFF7ED", fill_type="solid")

    ws.append(["Company", data.get("company") or "", "Period", f"{_dmy(data.get('from_date'))} to {_dmy(data.get('to_date'))}"])
    ws.append([])
    ws.append(["Liabilities", "Amount (INR)", "Assets", "Amount (INR)"])
    for cell in ws[3]:
        cell.font = bold_font
        cell.fill = header_fill

    expand_all = (expanded or "").strip() == "__ALL__"
    exp_set = {x.strip() for x in (expanded or "").split(",") if x.strip()}
    if data.get("liabilities_tree") or data.get("assets_tree"):
        liabs = _flatten_bs_tree(data.get("liabilities_tree") or [], exp_set, expand_all, data.get("from_date") or "", data.get("to_date") or "")
        assets = _flatten_bs_tree(data.get("assets_tree") or [], exp_set, expand_all, data.get("from_date") or "", data.get("to_date") or "")
    else:
        liabs = data.get("liabilities") or []
        assets = data.get("assets") or []

    def _nz(val):
        v = float(val or 0)
        return v if abs(v) >= 0.005 else ""

    max_len = max(len(liabs), len(assets))
    for i in range(max_len):
        l_row = liabs[i] if i < len(liabs) else None
        a_row = assets[i] if i < len(assets) else None
        l_name = l_row["name"] if l_row else ""
        l_amt = _nz(l_row["amount"]) if l_row else ""
        a_name = a_row["name"] if a_row else ""
        a_amt = _nz(a_row["amount"]) if a_row else ""
        ws.append([l_name, l_amt, a_name, a_amt])
        row_cells = ws[ws.max_row]
        if l_row and not l_row.get("is_ledger"):
            f = parent_fill if l_row.get("depth", 0) == 0 else subgroup_fill
            row_cells[0].font = bold_font
            row_cells[0].fill = f
            row_cells[1].font = bold_font
            row_cells[1].fill = f
        if a_row and not a_row.get("is_ledger"):
            f = parent_fill if a_row.get("depth", 0) == 0 else subgroup_fill
            row_cells[2].font = bold_font
            row_cells[2].fill = f
            row_cells[3].font = bold_font
            row_cells[3].fill = f

    ws.append(["Total Liabilities", data.get("liabilities_total", 0), "Total Assets", data.get("assets_total", 0)])
    for cell in ws[ws.max_row]:
        cell.font = bold_font
        cell.fill = header_fill

    for col in ws.columns:
        max_w = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_w + 3, 14), 44)

    out = BytesIO()
    wb.save(out)
    filename = f"Balance_Sheet_{_dmy(data.get('from_date'))}_to_{_dmy(data.get('to_date'))}.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
