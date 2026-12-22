from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle


def _inr_words(amount: float) -> str:
    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def _two(n: int) -> str:
        if n < 20:
            return ones[n]
        return (tens[n // 10] + (" " + ones[n % 10] if n % 10 else "")).strip()

    def _three(n: int) -> str:
        if n >= 100:
            return (ones[n // 100] + " Hundred" + (" " + _two(n % 100) if n % 100 else "")).strip()
        return _two(n)

    amt = abs(float(amount or 0))
    rupees = int(amt)
    paise = int(round((amt - rupees) * 100))
    if rupees == 0 and paise == 0:
        return "INR Zero Only"

    parts = []
    crore = rupees // 10000000
    rupees %= 10000000
    lakh = rupees // 100000
    rupees %= 100000
    thousand = rupees // 1000
    rupees %= 1000
    if crore:
        parts.append(_three(crore) + " Crore")
    if lakh:
        parts.append(_two(lakh) + " Lakh")
    if thousand:
        parts.append(_two(thousand) + " Thousand")
    if rupees:
        parts.append(_three(rupees))

    res = "INR " + " ".join(parts)
    if paise:
        res += f" and {_two(paise)} Paise"
    return res + " Only"


def _fmt_dmy(date_str: str) -> str:
    s = str(date_str or "").strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}-{s[5:7]}-{s[0:4]}"
    return s or "-"


def build_tally_invoice_pdf(inv, company_name: str = "", company_info: dict = None, customer_info: dict = None) -> bytes:
    """Render a bordered TallyPrime-style Tax Invoice PDF."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    s_small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8.5, leading=11)
    s_bold = ParagraphStyle("bold", parent=styles["Normal"], fontSize=9, leading=12, fontName="Helvetica-Bold")
    s_title = ParagraphStyle("title", parent=styles["Normal"], fontSize=13, leading=16, fontName="Helvetica-Bold", alignment=1)
    s_right = ParagraphStyle("right", parent=styles["Normal"], fontSize=8.5, leading=11, alignment=2)
    s_right_bold = ParagraphStyle("right_b", parent=styles["Normal"], fontSize=9, leading=12, fontName="Helvetica-Bold", alignment=2)

    comp = company_info or {}
    cust = customer_info or {}
    comp_name = (company_name or comp.get("name") or "Company").strip()
    comp_addr = (comp.get("address") or "").strip()
    comp_gst = (comp.get("gstin") or "").strip()
    comp_state = (comp.get("state") or "").strip()

    elements = []
    elements.append(Paragraph("TAX INVOICE", s_title))
    elements.append(Spacer(1, 3 * mm))

    seller_lines = [f"<b>{comp_name}</b>"]
    if comp_addr:
        seller_lines.append(comp_addr.replace("\n", "<br/>"))
    if comp_gst:
        seller_lines.append(f"GSTIN/UIN: {comp_gst}")
    if comp_state:
        seller_lines.append(f"State Name: {comp_state}")

    buyer_lines = ["<b>Buyer (Bill to)</b>", f"<b>{inv.customer_name}</b>"]
    if cust.get("address"):
        buyer_lines.append(str(cust["address"]).replace("\n", "<br/>"))
    if inv.customer_gst or cust.get("gstin"):
        buyer_lines.append(f"GSTIN/UIN: {inv.customer_gst or cust.get('gstin')}")
    if cust.get("state"):
        buyer_lines.append(f"State Name: {cust['state']}")
    if cust.get("phone"):
        buyer_lines.append(f"Phone: {cust['phone']}")

    meta_rows = [
        [Paragraph("<b>Invoice No.</b>", s_small), Paragraph(str(inv.invoice_number or "-"), s_bold)],
        [Paragraph("<b>Dated</b>", s_small), Paragraph(_fmt_dmy(inv.invoice_date), s_bold)],
        [Paragraph("<b>Voucher Type</b>", s_small), Paragraph(str(inv.voucher_type or "Sales"), s_small)],
        [Paragraph("<b>Buyer's Order No.</b>", s_small), Paragraph(str(inv.so_number or "-"), s_small)],
        [Paragraph("<b>PI Ref</b>", s_small), Paragraph(str(inv.pi_number or "-"), s_small)],
    ]
    meta_tbl = Table(meta_rows, colWidths=[34 * mm, 46 * mm])
    meta_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    top_tbl = Table(
        [
            [Paragraph("<br/>".join(seller_lines), s_small), meta_tbl],
            [Paragraph("<br/>".join(buyer_lines), s_small), Paragraph(f"<b>Remarks / Terms:</b><br/>{inv.remarks or '-'}", s_small)],
        ],
        colWidths=[106 * mm, 80 * mm],
    )
    top_tbl.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements.append(top_tbl)

    # Items Table
    item_rows = [[
        Paragraph("<b>Sl</b>", s_small),
        Paragraph("<b>Description of Goods</b>", s_small),
        Paragraph("<b>HSN/SAC</b>", s_small),
        Paragraph("<b>Qty</b>", s_right_bold),
        Paragraph("<b>Rate</b>", s_right_bold),
        Paragraph("<b>per</b>", s_small),
        Paragraph("<b>Amount (INR)</b>", s_right_bold),
    ]]
    for idx, it in enumerate(inv.items or [], start=1):
        item_rows.append([
            Paragraph(str(idx), s_small),
            Paragraph(str(it.item_name or ""), s_small),
            Paragraph(str(it.hsn_code or "-"), s_small),
            Paragraph(f"{float(it.quantity or 0):g}", s_right),
            Paragraph(f"{float(it.rate or 0):,.2f}", s_right),
            Paragraph(str(it.unit or "pcs"), s_small),
            Paragraph(f"{float(it.amount or 0):,.2f}", s_right),
        ])

    # Summary rows
    item_rows.append(["", Paragraph("Subtotal", s_right_bold), "", "", "", "", Paragraph(f"{float(inv.subtotal or 0):,.2f}", s_right_bold)])
    if float(inv.cgst_amount or 0) > 0:
        item_rows.append(["", Paragraph(f"CGST @ {float(inv.gst_percent or 0)/2:g}%", s_right), "", "", "", "", Paragraph(f"{float(inv.cgst_amount):,.2f}", s_right)])
    if float(inv.sgst_amount or 0) > 0:
        item_rows.append(["", Paragraph(f"SGST @ {float(inv.gst_percent or 0)/2:g}%", s_right), "", "", "", "", Paragraph(f"{float(inv.sgst_amount):,.2f}", s_right)])
    if float(inv.igst_amount or 0) > 0:
        item_rows.append(["", Paragraph(f"IGST @ {float(inv.gst_percent or 0):g}%", s_right), "", "", "", "", Paragraph(f"{float(inv.igst_amount):,.2f}", s_right)])
    if float(inv.freight_charges or 0) > 0:
        item_rows.append(["", Paragraph("Freight Charges", s_right), "", "", "", "", Paragraph(f"{float(inv.freight_charges):,.2f}", s_right)])
    if float(inv.packing_charges or 0) > 0:
        item_rows.append(["", Paragraph("Packing Charges", s_right), "", "", "", "", Paragraph(f"{float(inv.packing_charges):,.2f}", s_right)])
    if float(inv.other_charges or 0) > 0:
        lbl = inv.other_charges_label or "Other Charges"
        item_rows.append(["", Paragraph(lbl, s_right), "", "", "", "", Paragraph(f"{float(inv.other_charges):,.2f}", s_right)])
    if abs(float(inv.round_off or 0)) > 0:
        item_rows.append(["", Paragraph("Round Off", s_right), "", "", "", "", Paragraph(f"{float(inv.round_off):,.2f}", s_right)])
    item_rows.append(["", Paragraph("<b>Total</b>", s_right_bold), "", "", "", "", Paragraph(f"<b>INR {float(inv.grand_total or 0):,.2f}</b>", s_right_bold)])

    items_tbl = Table(item_rows, colWidths=[10 * mm, 74 * mm, 20 * mm, 18 * mm, 22 * mm, 14 * mm, 28 * mm])
    items_tbl.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f6")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f3f4f6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(items_tbl)

    footer_tbl = Table(
        [
            [
                Paragraph(f"<b>Amount Chargeable (in words):</b><br/>{_inr_words(inv.grand_total)}", s_small),
                Paragraph(f"<b>for {comp_name}</b><br/><br/><br/>Authorised Signatory", s_right),
            ]
        ],
        colWidths=[120 * mm, 66 * mm],
    )
    footer_tbl.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements.append(footer_tbl)

    doc.build(elements)
    return buf.getvalue()
