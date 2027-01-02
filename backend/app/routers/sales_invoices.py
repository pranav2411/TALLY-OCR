from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Customer, ProformaInvoice, SalesInvoice, SalesInvoiceItem, SalesOrder
from app.services.invoice_pdf import build_tally_invoice_pdf
from app.services.tally_service import (
    fetch_tally_company_details,
    fetch_tally_vouchers,
    get_runtime_tally_config,
    push_sales_voucher_to_tally,
)

router = APIRouter(prefix="/api/sales-invoices", tags=["sales-invoices"])


class SIItemIn(BaseModel):
    item_name: str
    hsn_code: Optional[str] = ""
    quantity: float = 1.0
    unit: str = "pcs"
    rate: float = 0.0
    gst_percent: Optional[float] = None


class SICreate(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    customer_name: str
    customer_gst: Optional[str] = ""
    so_id: Optional[str] = None
    so_number: Optional[str] = ""
    pi_id: Optional[str] = None
    pi_number: Optional[str] = ""
    remarks: Optional[str] = ""
    gst_percent: float = 18.0
    gst_type: str = "CGST_SGST"
    freight_charges: float = 0.0
    packing_charges: float = 0.0
    other_charges: float = 0.0
    other_charges_label: Optional[str] = ""
    round_off: float = 0.0
    voucher_type: str = "Sales"
    push_to_tally: bool = True
    items: List[SIItemIn]


def next_si_number(db: Session) -> str:
    year = datetime.now().year
    prefix = f"INV-{year}-"
    rows = db.query(SalesInvoice.invoice_number).filter(SalesInvoice.invoice_number.like(f"{prefix}%")).all()
    max_seq = 0
    for (num,) in rows:
        try:
            max_seq = max(max_seq, int(str(num).split("-")[-1]))
        except Exception:
            pass
    return f"{prefix}{max_seq + 1:04d}"


def serialize_si(inv: SalesInvoice) -> dict:
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date,
        "customer_name": inv.customer_name,
        "customer_gst": inv.customer_gst,
        "so_id": inv.so_id,
        "so_number": inv.so_number,
        "pi_id": inv.pi_id,
        "pi_number": inv.pi_number,
        "remarks": inv.remarks,
        "gst_percent": inv.gst_percent,
        "gst_type": inv.gst_type,
        "cgst_amount": inv.cgst_amount,
        "sgst_amount": inv.sgst_amount,
        "igst_amount": inv.igst_amount,
        "freight_charges": inv.freight_charges,
        "packing_charges": inv.packing_charges,
        "other_charges": inv.other_charges,
        "other_charges_label": inv.other_charges_label,
        "round_off": inv.round_off,
        "subtotal": inv.subtotal,
        "gst_amount": inv.gst_amount,
        "grand_total": inv.grand_total,
        "status": inv.status,
        "voucher_type": inv.voucher_type,
        "tally_synced": inv.tally_synced,
        "tally_voucher_number": inv.tally_voucher_number,
        "tally_error": inv.tally_error,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "items": [
            {
                "id": it.id,
                "item_name": it.item_name,
                "hsn_code": it.hsn_code,
                "quantity": it.quantity,
                "unit": it.unit,
                "rate": it.rate,
                "gst_percent": it.gst_percent,
                "amount": it.amount,
            }
            for it in inv.items
        ],
    }


def _build_tally_si_payload(inv: SalesInvoice, action: str = "Create") -> dict:
    return {
        "remote_id": f"TALLY-SI-{inv.id}",
        "action": action,
        "pi_number": inv.invoice_number,
        "pi_date": inv.invoice_date,
        "customer_name": inv.customer_name,
        "customer_gst": inv.customer_gst,
        "gst_type": inv.gst_type,
        "cgst_amount": inv.cgst_amount,
        "sgst_amount": inv.sgst_amount,
        "igst_amount": inv.igst_amount,
        "freight_charges": inv.freight_charges,
        "packing_charges": inv.packing_charges,
        "other_charges": inv.other_charges,
        "other_charges_label": inv.other_charges_label,
        "round_off": inv.round_off,
        "gst_amount": inv.gst_amount,
        "grand_total": inv.grand_total,
        "voucher_type": inv.voucher_type or "Sales",
        "items": [
            {
                "product_name": it.item_name,
                "quantity": it.quantity,
                "unit": it.unit,
                "rate": it.rate,
                "amount": it.amount,
            }
            for it in inv.items
        ],
    }


@router.get("/next-number")
def get_next_si_number(db: Session = Depends(get_db)):
    return {"invoice_number": next_si_number(db)}


@router.get("")
def list_sales_invoices(db: Session = Depends(get_db)):
    rows = db.query(SalesInvoice).order_by(SalesInvoice.invoice_date.desc(), SalesInvoice.invoice_number.desc()).all()
    return {"sales_invoices": [serialize_si(r) for r in rows]}


def _build_si_items_and_totals(payload: SICreate):
    gst_type = (payload.gst_type or "CGST_SGST").strip().upper()
    if gst_type not in {"CGST_SGST", "IGST", "NONE"}:
        gst_type = "CGST_SGST"

    subtotal = 0.0
    gst_total = 0.0
    inv_items = []
    for it in payload.items:
        qty = float(it.quantity or 0)
        rate = float(it.rate or 0)
        amt = round(qty * rate, 2)
        item_gst = 0.0 if gst_type == "NONE" else float(it.gst_percent if it.gst_percent is not None else payload.gst_percent)
        subtotal += amt
        gst_total += round(amt * (item_gst / 100.0), 2)
        inv_items.append(
            SalesInvoiceItem(
                item_name=it.item_name.strip(),
                hsn_code=(it.hsn_code or "").strip(),
                quantity=qty,
                unit=it.unit.strip() or "pcs",
                rate=rate,
                gst_percent=item_gst,
                amount=amt,
            )
        )

    freight = round(float(payload.freight_charges or 0), 2)
    packing = round(float(payload.packing_charges or 0), 2)
    other = round(float(payload.other_charges or 0), 2)
    extra_charges = round(freight + packing + other, 2)
    round_off = round(float(payload.round_off or 0), 2)
    if gst_type != "NONE" and extra_charges > 0 and float(payload.gst_percent or 0) > 0:
        gst_total += round(extra_charges * (float(payload.gst_percent) / 100.0), 2)

    subtotal = round(subtotal, 2)
    gst_total = round(gst_total, 2)
    if gst_type == "CGST_SGST":
        cgst_amt = round(gst_total / 2.0, 2)
        sgst_amt = round(gst_total - cgst_amt, 2)
        igst_amt = 0.0
    elif gst_type == "IGST":
        cgst_amt = sgst_amt = 0.0
        igst_amt = gst_total
    else:
        cgst_amt = sgst_amt = igst_amt = 0.0

    grand_total = round(subtotal + extra_charges + gst_total + round_off, 2)
    return {
        "gst_type": gst_type,
        "inv_items": inv_items,
        "subtotal": subtotal,
        "gst_total": gst_total,
        "cgst_amt": cgst_amt,
        "sgst_amt": sgst_amt,
        "igst_amt": igst_amt,
        "freight": freight,
        "packing": packing,
        "other": other,
        "round_off": round_off,
        "grand_total": grand_total,
    }


@router.post("", status_code=201)
def create_sales_invoice(payload: SICreate, db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one line item is required.")
    inv_num = (payload.invoice_number or "").strip() or next_si_number(db)
    if db.query(SalesInvoice).filter(SalesInvoice.invoice_number == inv_num).first():
        raise HTTPException(status_code=409, detail=f"Sales Invoice {inv_num} already exists.")

    inv_date = (payload.invoice_date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    calc = _build_si_items_and_totals(payload)

    so_num = (payload.so_number or "").strip()
    if payload.so_id:
        so = db.query(SalesOrder).filter(SalesOrder.id == payload.so_id).first()
        if so:
            so_num = so.so_number
            so.status = "INVOICED"

    pi_num = (payload.pi_number or "").strip()
    if payload.pi_id:
        pi = db.query(ProformaInvoice).filter(ProformaInvoice.id == payload.pi_id).first()
        if pi:
            pi_num = pi.pi_number
            pi.status = "CONVERTED"

    inv = SalesInvoice(
        invoice_number=inv_num,
        invoice_date=inv_date,
        customer_name=payload.customer_name.strip(),
        customer_gst=(payload.customer_gst or "").strip(),
        so_id=payload.so_id or None,
        so_number=so_num,
        pi_id=payload.pi_id or None,
        pi_number=pi_num,
        remarks=(payload.remarks or "").strip(),
        gst_percent=0.0 if calc["gst_type"] == "NONE" else payload.gst_percent,
        gst_type=calc["gst_type"],
        cgst_amount=calc["cgst_amt"],
        sgst_amount=calc["sgst_amt"],
        igst_amount=calc["igst_amt"],
        freight_charges=calc["freight"],
        packing_charges=calc["packing"],
        other_charges=calc["other"],
        other_charges_label=(payload.other_charges_label or "").strip(),
        round_off=calc["round_off"],
        subtotal=calc["subtotal"],
        gst_amount=calc["gst_total"],
        grand_total=calc["grand_total"],
        status="ISSUED",
        voucher_type=(payload.voucher_type or "Sales").strip(),
        items=calc["inv_items"],
    )
    db.add(inv)
    db.flush()

    if payload.push_to_tally:
        vch_action = "Alter" if inv.tally_synced else "Create"
        res = push_sales_voucher_to_tally(_build_tally_si_payload(inv, action=vch_action))
        inv.tally_synced = bool(res.get("success"))
        inv.tally_voucher_number = res.get("tally_voucher_number")
        inv.tally_error = None if inv.tally_synced else res.get("message")
        if inv.tally_synced:
            inv.status = "SYNCED_TO_TALLY"

    db.commit()
    db.refresh(inv)
    return serialize_si(inv)


@router.put("/{inv_id}")
def update_sales_invoice(inv_id: str, payload: SICreate, db: Session = Depends(get_db)):
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Sales Invoice not found.")
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one line item is required.")

    new_num = (payload.invoice_number or "").strip() or inv.invoice_number
    if new_num != inv.invoice_number:
        dup = db.query(SalesInvoice).filter(SalesInvoice.invoice_number == new_num, SalesInvoice.id != inv_id).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Sales Invoice {new_num} already exists.")

    calc = _build_si_items_and_totals(payload)
    inv.invoice_number = new_num
    inv.invoice_date = (payload.invoice_date or "").strip() or inv.invoice_date
    inv.customer_name = payload.customer_name.strip() or inv.customer_name
    inv.customer_gst = (payload.customer_gst or "").strip()
    inv.so_id = payload.so_id or None
    inv.so_number = (payload.so_number or "").strip()
    inv.remarks = (payload.remarks or "").strip()
    inv.gst_percent = 0.0 if calc["gst_type"] == "NONE" else payload.gst_percent
    inv.gst_type = calc["gst_type"]
    inv.cgst_amount = calc["cgst_amt"]
    inv.sgst_amount = calc["sgst_amt"]
    inv.igst_amount = calc["igst_amt"]
    inv.freight_charges = calc["freight"]
    inv.packing_charges = calc["packing"]
    inv.other_charges = calc["other"]
    inv.other_charges_label = (payload.other_charges_label or "").strip()
    inv.round_off = calc["round_off"]
    inv.subtotal = calc["subtotal"]
    inv.gst_amount = calc["gst_total"]
    inv.grand_total = calc["grand_total"]
    inv.voucher_type = (payload.voucher_type or "Sales").strip()
    inv.items.clear()
    db.flush()
    inv.items = calc["inv_items"]

    if payload.push_to_tally:
        vch_action = "Alter" if inv.tally_synced else "Create"
        res = push_sales_voucher_to_tally(_build_tally_si_payload(inv, action=vch_action))
        inv.tally_synced = bool(res.get("success"))
        inv.tally_voucher_number = res.get("tally_voucher_number")
        inv.tally_error = None if inv.tally_synced else res.get("message")
        if inv.tally_synced:
            inv.status = "SYNCED_TO_TALLY"
    else:
        inv.tally_synced = False
        inv.status = "ISSUED"

    db.commit()
    db.refresh(inv)
    return serialize_si(inv)


@router.post("/retry-pending")
def retry_pending_sis(db: Session = Depends(get_db)):
    pending = db.query(SalesInvoice).filter(SalesInvoice.tally_synced == False).all()  # noqa: E712
    synced = 0
    failed = 0
    for inv in pending:
        res = push_sales_voucher_to_tally(_build_tally_si_payload(inv))
        inv.tally_synced = bool(res.get("success"))
        inv.tally_voucher_number = res.get("tally_voucher_number")
        inv.tally_error = None if inv.tally_synced else res.get("message")
        if inv.tally_synced:
            inv.status = "SYNCED_TO_TALLY"
            synced += 1
        else:
            failed += 1
    db.commit()
    return {"synced": synced, "failed": failed, "message": f"Retried {len(pending)} pending Sales Invoices: {synced} synced, {failed} failed."}


@router.post("/{inv_id}/push-to-tally")
def push_si_to_tally(inv_id: str, db: Session = Depends(get_db)):
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Sales Invoice not found.")
    res = push_sales_voucher_to_tally(_build_tally_si_payload(inv))
    inv.tally_synced = bool(res.get("success"))
    inv.tally_voucher_number = res.get("tally_voucher_number")
    inv.tally_error = None if inv.tally_synced else res.get("message")
    if inv.tally_synced:
        inv.status = "SYNCED_TO_TALLY"
    db.commit()
    return {"success": inv.tally_synced, "message": res.get("message"), "sales_invoice": serialize_si(inv)}


@router.delete("/{inv_id}")
def delete_sales_invoice(inv_id: str, db: Session = Depends(get_db)):
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Sales Invoice not found.")
    db.delete(inv)
    db.commit()
    return {"deleted": True}


@router.post("/sync-from-tally")
def sync_sis_from_tally(db: Session = Depends(get_db)):
    try:
        rows = fetch_tally_vouchers("Sales", limit=500)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Tally offline or unreachable: {e}")

    created = 0
    updated = 0
    seen_nums = set()
    for r in rows:
        vtype = (r.get("voucher_type") or "").lower()
        if "order" in vtype:
            continue
        num = (r.get("voucher_number") or "").strip()
        if not num or num in seen_nums:
            continue
        seen_nums.add(num)
        existing = db.query(SalesInvoice).filter(SalesInvoice.invoice_number == num).first()
        if existing:
            existing.tally_synced = True
            existing.tally_voucher_number = num
            existing.tally_error = None
            has_dummy_item = not existing.items or (len(existing.items) == 1 and existing.items[0].item_name == "Item" and existing.items[0].rate == 0)
            if has_dummy_item and r.get("items"):
                existing.items.clear()
                for it in r["items"]:
                    existing.items.append(
                        SalesInvoiceItem(
                            item_name=it.get("item_name") or "Item",
                            hsn_code="",
                            quantity=float(it.get("quantity") or 1.0),
                            unit=it.get("unit") or "pcs",
                            rate=float(it.get("rate") or 0.0),
                            gst_percent=18.0,
                            amount=float(it.get("amount") or 0.0),
                        )
                    )
                existing.subtotal = float(r.get("subtotal") or existing.subtotal or 0.0)
                existing.cgst_amount = float(r.get("cgst_amount") or 0.0)
                existing.sgst_amount = float(r.get("sgst_amount") or 0.0)
                existing.igst_amount = float(r.get("igst_amount") or 0.0)
                existing.gst_amount = float(r.get("gst_amount") or 0.0)
                existing.grand_total = float(r.get("grand_total") or existing.grand_total or 0.0)
            if (
                float(existing.packing_charges or 0) == 0 and float(r.get("packing_charges") or 0) != 0
                or float(existing.freight_charges or 0) == 0 and float(r.get("freight_charges") or 0) != 0
                or float(existing.installation_charges or 0) == 0 and float(r.get("installation_charges") or 0) != 0
                or float(existing.other_charges or 0) == 0 and float(r.get("other_charges") or 0) != 0
            ):
                existing.packing_charges = float(r.get("packing_charges") or existing.packing_charges or 0.0)
                existing.freight_charges = float(r.get("freight_charges") or existing.freight_charges or 0.0)
                existing.installation_charges = float(r.get("installation_charges") or existing.installation_charges or 0.0)
                existing.other_charges = float(r.get("other_charges") or existing.other_charges or 0.0)
                existing.other_charges_label = r.get("other_charges_label") or existing.other_charges_label or ""
            updated += 1
            continue

        si_items = [
            SalesInvoiceItem(
                item_name=it.get("item_name") or "Item",
                hsn_code="",
                quantity=float(it.get("quantity") or 1.0),
                unit=it.get("unit") or "pcs",
                rate=float(it.get("rate") or 0.0),
                gst_percent=18.0,
                amount=float(it.get("amount") or 0.0),
            )
            for it in (r.get("items") or [])
        ]
        si = SalesInvoice(
            invoice_number=num,
            invoice_date=r.get("date") or datetime.now().strftime("%Y-%m-%d"),
            customer_name=r.get("party_name") or "Unknown Customer",
            voucher_type=r.get("voucher_type") or "Sales",
            remarks=r.get("narration") or "",
            subtotal=float(r.get("subtotal") or 0.0),
            packing_charges=float(r.get("packing_charges") or 0.0),
            freight_charges=float(r.get("freight_charges") or 0.0),
            installation_charges=float(r.get("installation_charges") or 0.0),
            other_charges=float(r.get("other_charges") or 0.0),
            other_charges_label=r.get("other_charges_label") or "",
            round_off=float(r.get("round_off") or 0.0),
            cgst_amount=float(r.get("cgst_amount") or 0.0),
            sgst_amount=float(r.get("sgst_amount") or 0.0),
            igst_amount=float(r.get("igst_amount") or 0.0),
            gst_amount=float(r.get("gst_amount") or 0.0),
            grand_total=float(r.get("grand_total") or 0.0),
            status="ISSUED",
            tally_synced=True,
            tally_voucher_number=num,
            items=si_items,
        )
        db.add(si)
        created += 1

    db.commit()
    return {
        "success": True,
        "total_fetched": created + updated,
        "created": created,
        "updated": updated,
        "message": f"Synced {created + updated} Sales Invoices from Tally ({created} new, {updated} existing).",
    }


@router.get("/{invoice_id}/pdf")
def download_sales_invoice_pdf(invoice_id: str, db: Session = Depends(get_db)):
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Sales Invoice not found.")
    _, company_name, _, _ = get_runtime_tally_config(db=db)
    comp_info = {}
    try:
        comp_info = fetch_tally_company_details() or {}
    except Exception:
        pass
    cust = db.query(Customer).filter(Customer.name == inv.customer_name).first()
    cust_info = (
        {
            "address": cust.address or "",
            "gstin": cust.gstin or "",
            "state": cust.state or "",
            "phone": cust.phone or "",
        }
        if cust
        else {}
    )
    pdf_bytes = build_tally_invoice_pdf(
        inv,
        company_name=company_name or comp_info.get("name") or "",
        company_info=comp_info,
        customer_info=cust_info,
    )
    safe_num = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(inv.invoice_number or "invoice"))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Invoice_{safe_num}.pdf"'},
    )
