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
from app.services.tally_service import fetch_tally_vouchers, get_runtime_tally_config

router = APIRouter(prefix="/api/reports", tags=["reports"])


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
    elements.append(Paragraph(f"Company: <b>{data['company']}</b> | Period: <b>{f_date}</b> to <b>{t_date}</b> | Source: {data['source']}", styles["Normal"]))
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
    ws.append(["Company", data["company"], "Period", f"{f_date} to {t_date}", "Source", data["source"]])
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
        headers = [str(c.value or "").strip().lower() for c in next(ws.iter_rows(min_row=1, max_row=1))]
        def _col(keywords):
            for idx, h in enumerate(headers):
                if any(k in h for k in keywords):
                    return idx
            return None
        inv_col = _col(["invoice no", "invoice number", "inum", "bill no"])
        gst_col = _col(["gstin", "ctin"])
        name_col = _col(["trade", "legal", "vendor", "supplier", "party"])
        amt_col = _col(["invoice value", "total", "val", "amount"])
        for row in ws.iter_rows(min_row=2, values_only=True):
            inv_no = str(row[inv_col] or "").strip() if inv_col is not None else ""
            if not inv_no:
                continue
            try:
                amt = float(str(row[amt_col] or 0).replace(",", "")) if amt_col is not None else 0.0
            except ValueError:
                amt = 0.0
            portal_rows.append(
                {
                    "invoice_number": inv_no,
                    "gstin": str(row[gst_col] or "").strip() if gst_col is not None else "",
                    "vendor_name": str(row[name_col] or "").strip() if name_col is not None else "",
                    "date": "",
                    "amount": round(amt, 2),
                }
            )
    else:
        raise HTTPException(status_code=400, detail="Upload a GSTR-2B .xlsx or .json file.")

    books = db.query(ScannedInvoice).all()
    book_by_inv = {b.invoice_number.strip().lower(): b for b in books if b.invoice_number}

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
            diff = round(abs(float(b.total_amount or 0) - float(pr["amount"] or 0)), 2)
            item = {
                "invoice_number": pr["invoice_number"],
                "vendor_name": b.vendor_name or pr["vendor_name"],
                "portal_amount": pr["amount"],
                "books_amount": float(b.total_amount or 0),
                "difference": diff,
            }
            if diff <= 2.0:
                matched.append(item)
            else:
                amount_mismatch.append(item)

    missing_in_gstr2b = [
        {
            "invoice_number": b.invoice_number,
            "vendor_name": b.vendor_name,
            "books_amount": float(b.total_amount or 0),
            "date": b.invoice_date,
        }
        for k, b in book_by_inv.items()
        if k not in seen_book_keys
    ]

    return {
        "portal_count": len(portal_rows),
        "books_count": len(books),
        "matched": matched,
        "amount_mismatch": amount_mismatch,
        "missing_in_books": missing_in_books,
        "missing_in_gstr2b": missing_in_gstr2b,
    }
