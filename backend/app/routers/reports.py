from datetime import datetime
from io import BytesIO
from typing import Optional
from fastapi import APIRouter, Depends, Response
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
