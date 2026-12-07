from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ProformaInvoice, ProformaInvoiceItem
from app.services.tally_service import push_sales_voucher_to_tally

router = APIRouter(prefix="/api/proforma", tags=["proforma"])


class PIItemIn(BaseModel):
    product_name: str
    description: Optional[str] = ""
    hsn_code: Optional[str] = ""
    quantity: float = 1.0
    unit: str = "pcs"
    rate: float = 0.0


class PICreate(BaseModel):
    pi_number: Optional[str] = None
    pi_date: Optional[str] = None
    customer_name: str
    customer_gst: Optional[str] = ""
    customer_address: Optional[str] = ""
    customer_phone: Optional[str] = ""
    customer_email: Optional[str] = ""
    packing_charges: float = 0.0
    freight_charges: float = 0.0
    installation_charges: float = 0.0
    gst_percent: float = 18.0
    round_off: float = 0.0
    advance_amount: float = 0.0
    notes: Optional[str] = ""
    status: str = "DRAFT"
    items: List[PIItemIn]


def next_pi_number(db: Session) -> str:
    year = datetime.now().year
    prefix = f"PI-{year}-"
    rows = db.query(ProformaInvoice.pi_number).filter(ProformaInvoice.pi_number.like(f"{prefix}%")).all()
    max_seq = 0
    for (num,) in rows:
        try:
            seq = int(num.split("-")[-1])
            max_seq = max(max_seq, seq)
        except Exception:
            pass
    return f"{prefix}{max_seq + 1:04d}"


def serialize_pi(pi: ProformaInvoice) -> dict:
    return {
        "id": pi.id,
        "pi_number": pi.pi_number,
        "pi_date": pi.pi_date,
        "customer_name": pi.customer_name,
        "customer_gst": pi.customer_gst,
        "customer_address": pi.customer_address,
        "customer_phone": pi.customer_phone,
        "customer_email": pi.customer_email,
        "packing_charges": pi.packing_charges,
        "freight_charges": pi.freight_charges,
        "installation_charges": pi.installation_charges,
        "gst_percent": pi.gst_percent,
        "round_off": pi.round_off,
        "advance_amount": pi.advance_amount,
        "subtotal": pi.subtotal,
        "gst_amount": pi.gst_amount,
        "grand_total": pi.grand_total,
        "balance_due": pi.balance_due,
        "notes": pi.notes,
        "status": pi.status,
        "tally_synced": pi.tally_synced,
        "tally_voucher_number": pi.tally_voucher_number,
        "tally_error": pi.tally_error,
        "created_at": pi.created_at.isoformat() if pi.created_at else None,
        "items": [
            {
                "id": it.id,
                "product_name": it.product_name,
                "description": it.description,
                "hsn_code": it.hsn_code,
                "quantity": it.quantity,
                "unit": it.unit,
                "rate": it.rate,
                "amount": it.amount,
            }
            for it in pi.items
        ],
    }


def compute_pi_totals(payload: PICreate):
    items_total = sum(round(float(i.quantity or 0) * float(i.rate or 0), 2) for i in payload.items)
    taxable = round(
        items_total + float(payload.packing_charges or 0) + float(payload.freight_charges or 0) + float(payload.installation_charges or 0),
        2,
    )
    gst_amt = round(taxable * (float(payload.gst_percent or 0) / 100.0), 2)
    grand_total = round(taxable + gst_amt + float(payload.round_off or 0), 2)
    balance_due = round(max(0.0, grand_total - float(payload.advance_amount or 0)), 2)
    return taxable, gst_amt, grand_total, balance_due


@router.get("/next-number")
def get_next_pi_number(db: Session = Depends(get_db)):
    return {"pi_number": next_pi_number(db)}


@router.get("")
def list_proforma_invoices(db: Session = Depends(get_db)):
    rows = db.query(ProformaInvoice).order_by(ProformaInvoice.created_at.desc()).all()
    return {"proforma_invoices": [serialize_pi(r) for r in rows]}


@router.post("", status_code=201)
def create_proforma_invoice(payload: PICreate, db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one item is required.")

    pi_num = (payload.pi_number or "").strip() or next_pi_number(db)
    if db.query(ProformaInvoice).filter(ProformaInvoice.pi_number == pi_num).first():
        raise HTTPException(status_code=409, detail=f"PI Number {pi_num} already exists.")

    subtotal, gst_amt, grand_total, balance_due = compute_pi_totals(payload)
    pi_items = [
        ProformaInvoiceItem(
            product_name=it.product_name.strip(),
            description=(it.description or "").strip(),
            hsn_code=(it.hsn_code or "").strip(),
            quantity=float(it.quantity or 1.0),
            unit=it.unit.strip() or "pcs",
            rate=float(it.rate or 0.0),
            amount=round(float(it.quantity or 0) * float(it.rate or 0), 2),
        )
        for it in payload.items
    ]
    pi = ProformaInvoice(
        pi_number=pi_num,
        pi_date=(payload.pi_date or "").strip() or datetime.now().strftime("%Y-%m-%d"),
        customer_name=payload.customer_name.strip(),
        customer_gst=(payload.customer_gst or "").strip(),
        customer_address=(payload.customer_address or "").strip(),
        customer_phone=(payload.customer_phone or "").strip(),
        customer_email=(payload.customer_email or "").strip(),
        packing_charges=payload.packing_charges,
        freight_charges=payload.freight_charges,
        installation_charges=payload.installation_charges,
        gst_percent=payload.gst_percent,
        round_off=payload.round_off,
        advance_amount=payload.advance_amount,
        subtotal=subtotal,
        gst_amount=gst_amt,
        grand_total=grand_total,
        balance_due=balance_due,
        notes=(payload.notes or "").strip(),
        status=payload.status or "DRAFT",
        items=pi_items,
    )
    db.add(pi)
    db.commit()
    db.refresh(pi)
    return serialize_pi(pi)


@router.put("/{pi_id}")
def update_proforma_invoice(pi_id: str, payload: PICreate, db: Session = Depends(get_db)):
    pi = db.query(ProformaInvoice).filter(ProformaInvoice.id == pi_id).first()
    if not pi:
        raise HTTPException(status_code=404, detail="Proforma Invoice not found.")

    subtotal, gst_amt, grand_total, balance_due = compute_pi_totals(payload)
    pi.customer_name = payload.customer_name.strip()
    pi.customer_gst = (payload.customer_gst or "").strip()
    pi.customer_address = (payload.customer_address or "").strip()
    pi.customer_phone = (payload.customer_phone or "").strip()
    pi.customer_email = (payload.customer_email or "").strip()
    pi.packing_charges = payload.packing_charges
    pi.freight_charges = payload.freight_charges
    pi.installation_charges = payload.installation_charges
    pi.gst_percent = payload.gst_percent
    pi.round_off = payload.round_off
    pi.advance_amount = payload.advance_amount
    pi.subtotal = subtotal
    pi.gst_amount = gst_amt
    pi.grand_total = grand_total
    pi.balance_due = balance_due
    pi.notes = (payload.notes or "").strip()
    pi.status = payload.status or pi.status

    pi.items.clear()
    for it in payload.items:
        pi.items.append(
            ProformaInvoiceItem(
                product_name=it.product_name.strip(),
                description=(it.description or "").strip(),
                hsn_code=(it.hsn_code or "").strip(),
                quantity=float(it.quantity or 1.0),
                unit=it.unit.strip() or "pcs",
                rate=float(it.rate or 0.0),
                amount=round(float(it.quantity or 0) * float(it.rate or 0), 2),
            )
        )
    db.commit()
    db.refresh(pi)
    return serialize_pi(pi)


@router.post("/{pi_id}/push-to-tally")
def push_pi_to_tally(pi_id: str, voucher_type: str = "Sales", db: Session = Depends(get_db)):
    pi = db.query(ProformaInvoice).filter(ProformaInvoice.id == pi_id).first()
    if not pi:
        raise HTTPException(status_code=404, detail="Proforma Invoice not found.")
    res = push_sales_voucher_to_tally(
        {
            "pi_number": pi.pi_number,
            "pi_date": pi.pi_date,
            "customer_name": pi.customer_name,
            "customer_gst": pi.customer_gst,
            "packing_charges": pi.packing_charges,
            "freight_charges": pi.freight_charges,
            "installation_charges": pi.installation_charges,
            "gst_amount": pi.gst_amount,
            "grand_total": pi.grand_total,
            "voucher_type": voucher_type,
            "items": [
                {
                    "product_name": it.product_name,
                    "quantity": it.quantity,
                    "unit": it.unit,
                    "rate": it.rate,
                    "amount": it.amount,
                }
                for it in pi.items
            ],
        }
    )
    pi.tally_synced = bool(res.get("success"))
    pi.tally_voucher_number = res.get("tally_voucher_number")
    pi.tally_error = None if pi.tally_synced else res.get("message")
    if pi.tally_synced:
        pi.status = "CONVERTED"
    db.commit()
    return {"success": pi.tally_synced, "message": res.get("message"), "proforma": serialize_pi(pi)}


@router.delete("/{pi_id}")
def delete_proforma_invoice(pi_id: str, db: Session = Depends(get_db)):
    pi = db.query(ProformaInvoice).filter(ProformaInvoice.id == pi_id).first()
    if not pi:
        raise HTTPException(status_code=404, detail="Proforma Invoice not found.")
    db.delete(pi)
    db.commit()
    return {"deleted": True}
