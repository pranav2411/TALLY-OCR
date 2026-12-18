from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SalesOrder, SalesOrderItem
from app.services.tally_service import fetch_tally_vouchers, push_sales_voucher_to_tally

router = APIRouter(prefix="/api/sales-orders", tags=["sales-orders"])


class SOItemIn(BaseModel):
    item_name: str
    hsn_code: Optional[str] = ""
    quantity: float = 1.0
    unit: str = "pcs"
    rate: float = 0.0
    gst_percent: Optional[float] = None


class SOCreate(BaseModel):
    so_number: Optional[str] = None
    so_date: Optional[str] = None
    delivery_date: Optional[str] = ""
    customer_name: str
    customer_gst: Optional[str] = ""
    remarks: Optional[str] = ""
    gst_percent: float = 18.0
    gst_type: str = "CGST_SGST"
    freight_charges: float = 0.0
    packing_charges: float = 0.0
    other_charges: float = 0.0
    other_charges_label: Optional[str] = ""
    round_off: float = 0.0
    voucher_type: str = "Sales Order"
    push_to_tally: bool = True
    items: List[SOItemIn]


def next_so_number(db: Session) -> str:
    year = datetime.now().year
    prefix = f"SO-{year}-"
    rows = db.query(SalesOrder.so_number).filter(SalesOrder.so_number.like(f"{prefix}%")).all()
    max_seq = 0
    for (num,) in rows:
        try:
            max_seq = max(max_seq, int(str(num).split("-")[-1]))
        except Exception:
            pass
    return f"{prefix}{max_seq + 1:04d}"


def serialize_so(so: SalesOrder) -> dict:
    return {
        "id": so.id,
        "so_number": so.so_number,
        "so_date": so.so_date,
        "delivery_date": so.delivery_date,
        "customer_name": so.customer_name,
        "customer_gst": so.customer_gst,
        "remarks": so.remarks,
        "gst_percent": so.gst_percent,
        "gst_type": so.gst_type,
        "cgst_amount": so.cgst_amount,
        "sgst_amount": so.sgst_amount,
        "igst_amount": so.igst_amount,
        "freight_charges": so.freight_charges,
        "packing_charges": so.packing_charges,
        "other_charges": so.other_charges,
        "other_charges_label": so.other_charges_label,
        "round_off": so.round_off,
        "subtotal": so.subtotal,
        "gst_amount": so.gst_amount,
        "grand_total": so.grand_total,
        "status": so.status,
        "voucher_type": so.voucher_type,
        "tally_synced": so.tally_synced,
        "tally_voucher_number": so.tally_voucher_number,
        "tally_error": so.tally_error,
        "created_at": so.created_at.isoformat() if so.created_at else None,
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
            for it in so.items
        ],
    }


def _build_tally_so_payload(so: SalesOrder) -> dict:
    return {
        "pi_number": so.so_number,
        "pi_date": so.so_date,
        "customer_name": so.customer_name,
        "customer_gst": so.customer_gst,
        "gst_type": so.gst_type,
        "cgst_amount": so.cgst_amount,
        "sgst_amount": so.sgst_amount,
        "igst_amount": so.igst_amount,
        "freight_charges": so.freight_charges,
        "packing_charges": so.packing_charges,
        "other_charges": so.other_charges,
        "other_charges_label": so.other_charges_label,
        "round_off": so.round_off,
        "gst_amount": so.gst_amount,
        "grand_total": so.grand_total,
        "voucher_type": so.voucher_type or "Sales Order",
        "items": [
            {
                "product_name": it.item_name,
                "quantity": it.quantity,
                "unit": it.unit,
                "rate": it.rate,
                "amount": it.amount,
            }
            for it in so.items
        ],
    }


@router.get("/next-number")
def get_next_so_number(db: Session = Depends(get_db)):
    return {"so_number": next_so_number(db)}


@router.get("")
def list_sales_orders(db: Session = Depends(get_db)):
    rows = db.query(SalesOrder).order_by(SalesOrder.so_date.desc(), SalesOrder.so_number.desc()).all()
    return {"sales_orders": [serialize_so(r) for r in rows]}


@router.post("", status_code=201)
def create_sales_order(payload: SOCreate, db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one line item is required.")
    so_num = (payload.so_number or "").strip() or next_so_number(db)
    if db.query(SalesOrder).filter(SalesOrder.so_number == so_num).first():
        raise HTTPException(status_code=409, detail=f"Sales Order {so_num} already exists.")

    so_date = (payload.so_date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    gst_type = (payload.gst_type or "CGST_SGST").strip().upper()
    if gst_type not in {"CGST_SGST", "IGST", "NONE"}:
        gst_type = "CGST_SGST"

    subtotal = 0.0
    gst_total = 0.0
    so_items = []
    for it in payload.items:
        qty = float(it.quantity or 0)
        rate = float(it.rate or 0)
        amt = round(qty * rate, 2)
        item_gst = 0.0 if gst_type == "NONE" else float(it.gst_percent if it.gst_percent is not None else payload.gst_percent)
        subtotal += amt
        gst_total += round(amt * (item_gst / 100.0), 2)
        so_items.append(
            SalesOrderItem(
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
    so = SalesOrder(
        so_number=so_num,
        so_date=so_date,
        delivery_date=(payload.delivery_date or "").strip(),
        customer_name=payload.customer_name.strip(),
        customer_gst=(payload.customer_gst or "").strip(),
        remarks=(payload.remarks or "").strip(),
        gst_percent=0.0 if gst_type == "NONE" else payload.gst_percent,
        gst_type=gst_type,
        cgst_amount=cgst_amt,
        sgst_amount=sgst_amt,
        igst_amount=igst_amt,
        freight_charges=freight,
        packing_charges=packing,
        other_charges=other,
        other_charges_label=(payload.other_charges_label or "").strip(),
        round_off=round_off,
        subtotal=subtotal,
        gst_amount=gst_total,
        grand_total=grand_total,
        status="OPEN",
        voucher_type=(payload.voucher_type or "Sales Order").strip(),
        items=so_items,
    )
    db.add(so)
    db.flush()

    if payload.push_to_tally:
        res = push_sales_voucher_to_tally(_build_tally_so_payload(so))
        so.tally_synced = bool(res.get("success"))
        so.tally_voucher_number = res.get("tally_voucher_number")
        so.tally_error = None if so.tally_synced else res.get("message")

    db.commit()
    db.refresh(so)
    return serialize_so(so)


@router.post("/retry-pending")
def retry_pending_sos(db: Session = Depends(get_db)):
    pending = db.query(SalesOrder).filter(SalesOrder.tally_synced == False).all()  # noqa: E712
    synced = 0
    failed = 0
    for so in pending:
        res = push_sales_voucher_to_tally(_build_tally_so_payload(so))
        so.tally_synced = bool(res.get("success"))
        so.tally_voucher_number = res.get("tally_voucher_number")
        so.tally_error = None if so.tally_synced else res.get("message")
        if so.tally_synced:
            synced += 1
        else:
            failed += 1
    db.commit()
    return {"synced": synced, "failed": failed, "message": f"Retried {len(pending)} pending Sales Orders: {synced} synced, {failed} failed."}


@router.post("/{so_id}/push-to-tally")
def push_so_to_tally(so_id: str, db: Session = Depends(get_db)):
    so = db.query(SalesOrder).filter(SalesOrder.id == so_id).first()
    if not so:
        raise HTTPException(status_code=404, detail="Sales Order not found.")
    res = push_sales_voucher_to_tally(_build_tally_so_payload(so))
    so.tally_synced = bool(res.get("success"))
    so.tally_voucher_number = res.get("tally_voucher_number")
    so.tally_error = None if so.tally_synced else res.get("message")
    db.commit()
    return {"success": so.tally_synced, "message": res.get("message"), "sales_order": serialize_so(so)}


@router.delete("/{so_id}")
def delete_sales_order(so_id: str, db: Session = Depends(get_db)):
    so = db.query(SalesOrder).filter(SalesOrder.id == so_id).first()
    if not so:
        raise HTTPException(status_code=404, detail="Sales Order not found.")
    db.delete(so)
    db.commit()
    return {"deleted": True}


@router.post("/sync-from-tally")
def sync_sos_from_tally(db: Session = Depends(get_db)):
    try:
        rows = fetch_tally_vouchers("Sales Order", limit=500)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Tally offline or unreachable: {e}")

    created = 0
    updated = 0
    seen_nums = set()
    for r in rows:
        num = (r.get("voucher_number") or "").strip()
        if not num or num in seen_nums:
            continue
        seen_nums.add(num)
        existing = db.query(SalesOrder).filter(SalesOrder.so_number == num).first()
        if existing:
            existing.tally_synced = True
            existing.tally_voucher_number = num
            existing.tally_error = None
            updated += 1
            continue

        so_items = [
            SalesOrderItem(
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
        so = SalesOrder(
            so_number=num,
            so_date=r.get("date") or datetime.now().strftime("%Y-%m-%d"),
            customer_name=r.get("party_name") or "Unknown Customer",
            voucher_type=r.get("voucher_type") or "Sales Order",
            remarks=r.get("narration") or "",
            subtotal=float(r.get("subtotal") or 0.0),
            cgst_amount=float(r.get("cgst_amount") or 0.0),
            sgst_amount=float(r.get("sgst_amount") or 0.0),
            igst_amount=float(r.get("igst_amount") or 0.0),
            gst_amount=float(r.get("gst_amount") or 0.0),
            grand_total=float(r.get("grand_total") or 0.0),
            status="OPEN",
            tally_synced=True,
            tally_voucher_number=num,
            items=so_items,
        )
        db.add(so)
        created += 1

    db.commit()
    return {
        "success": True,
        "total_fetched": len(rows),
        "created": created,
        "updated": updated,
        "message": f"Synced {len(rows)} Sales Orders from Tally ({created} new, {updated} existing).",
    }
