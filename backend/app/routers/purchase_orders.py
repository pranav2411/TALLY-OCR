import json
import re
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import PurchaseOrder, PurchaseOrderItem, ScannedInvoice
from app.services.tally_service import create_tally_purchase_order, fetch_tally_purchase_orders, fetch_tally_vouchers

router = APIRouter(prefix="/api/purchase-orders", tags=["purchase-orders"])


class POItemIn(BaseModel):
    item_name: str
    description: Optional[str] = ""
    quantity: float = 1.0
    unit: str = "pcs"
    rate: float = 0.0
    gst_percent: Optional[float] = None


class POCreate(BaseModel):
    po_number: Optional[str] = None
    po_date: Optional[str] = None
    supplier_name: str
    supplier_gst: Optional[str] = ""
    supplier_address: Optional[str] = ""
    supplier_phone: Optional[str] = ""
    supplier_state: Optional[str] = ""
    ordered_for: Optional[str] = ""
    delivery_terms: Optional[str] = ""
    payment_terms: Optional[str] = ""
    remarks: Optional[str] = ""
    gst_percent: float = 18.0
    gst_type: str = "CGST_SGST"  # CGST_SGST, IGST, NONE
    freight_charges: float = 0.0
    packing_charges: float = 0.0
    other_charges: float = 0.0
    other_charges_label: Optional[str] = ""
    round_off: float = 0.0
    voucher_type: Optional[str] = None
    push_to_tally: bool = True
    items: List[POItemIn]


def _split_po_pattern(num: str):
    """
    Dynamically split any PO number into (prefix, seq_int, width, suffix).
    Handles financial-year suffixes like 'PO#0329/26-27' as well as 'PO/26-27/0050' or 'PO-2026-0001'.
    """
    s = str(num or "").strip()
    if not s:
        return None
    # Prefer a numeric sequence before a trailing financial-year suffix like /26-27 or /2026-27
    fy_m = re.match(r"^(.*?)(\d+)(/\d{2,4}-\d{2,4})$", s)
    if fy_m:
        return (fy_m.group(1), int(fy_m.group(2)), len(fy_m.group(2)), fy_m.group(3))
    # Otherwise use the last numeric sequence in the PO string
    last_m = re.match(r"^(.*?)(\d+)([^\d]*)$", s)
    if last_m:
        return (last_m.group(1), int(last_m.group(2)), len(last_m.group(2)), last_m.group(3))
    return None


def next_po_number(db: Session) -> str:
    local_nums = [r[0] for r in db.query(PurchaseOrder.po_number).all() if r[0]]
    tally_nums = []
    try:
        tally_nums = [p.get("po_number", "") for p in fetch_tally_purchase_orders(force_refresh=True) if p.get("po_number")]
    except Exception:
        tally_nums = []

    # Determine the active (prefix, suffix) template from the latest Tally PO (or latest local PO)
    template = None
    for candidate in reversed(tally_nums):
        parsed = _split_po_pattern(candidate)
        if parsed:
            template = (parsed[0], parsed[3])
            break
    if template is None:
        for candidate in reversed(local_nums):
            parsed = _split_po_pattern(candidate)
            if parsed:
                template = (parsed[0], parsed[3])
                break

    if template is not None:
        tmpl_prefix, tmpl_suffix = template
        max_seq = 0
        max_width = 4
        for num in tally_nums + local_nums:
            parsed = _split_po_pattern(num)
            if parsed and parsed[0] == tmpl_prefix and parsed[3] == tmpl_suffix:
                seq, width = parsed[1], parsed[2]
                if seq >= max_seq:
                    max_seq = seq
                    max_width = max(max_width, width)
        return f"{tmpl_prefix}{max_seq + 1:0{max_width}d}{tmpl_suffix}"

    year = datetime.now().year
    return f"PO-{year}-0001"


def serialize_po(po: PurchaseOrder) -> dict:
    return {
        "id": po.id,
        "po_number": po.po_number,
        "po_date": po.po_date,
        "supplier_name": po.supplier_name,
        "supplier_gst": po.supplier_gst,
        "supplier_address": po.supplier_address,
        "supplier_phone": po.supplier_phone,
        "supplier_state": po.supplier_state,
        "ordered_for": po.ordered_for,
        "delivery_terms": po.delivery_terms,
        "payment_terms": po.payment_terms,
        "remarks": po.remarks,
        "gst_percent": po.gst_percent,
        "gst_type": po.gst_type,
        "cgst_amount": po.cgst_amount,
        "sgst_amount": po.sgst_amount,
        "igst_amount": po.igst_amount,
        "freight_charges": po.freight_charges,
        "packing_charges": po.packing_charges,
        "other_charges": po.other_charges,
        "other_charges_label": po.other_charges_label,
        "round_off": po.round_off,
        "subtotal": po.subtotal,
        "gst_amount": po.gst_amount,
        "grand_total": po.grand_total,
        "status": po.status,
        "voucher_type": po.voucher_type,
        "tally_synced": po.tally_synced,
        "tally_voucher_number": po.tally_voucher_number,
        "tally_error": po.tally_error,
        "created_at": po.created_at.isoformat() if po.created_at else None,
        "items": [
            {
                "id": it.id,
                "item_name": it.item_name,
                "description": it.description,
                "quantity": it.quantity,
                "received_quantity": it.received_quantity,
                "unit": it.unit,
                "rate": it.rate,
                "gst_percent": it.gst_percent,
                "amount": it.amount,
            }
            for it in po.items
        ],
    }


def _build_tally_po_payload(po: PurchaseOrder) -> dict:
    return {
        "po_number": po.po_number,
        "po_date": po.po_date,
        "supplier_name": po.supplier_name,
        "ordered_for": po.ordered_for,
        "remarks": po.remarks,
        "gst_type": po.gst_type,
        "cgst_amount": po.cgst_amount,
        "sgst_amount": po.sgst_amount,
        "igst_amount": po.igst_amount,
        "freight_charges": po.freight_charges,
        "packing_charges": po.packing_charges,
        "other_charges": po.other_charges,
        "other_charges_label": po.other_charges_label,
        "round_off": po.round_off,
        "grand_total": po.grand_total,
        "voucher_type": po.voucher_type,
        "items": [
            {
                "item_name": i.item_name,
                "quantity": i.quantity,
                "unit": i.unit,
                "rate": i.rate,
                "gst_percent": i.gst_percent,
                "amount": i.amount,
            }
            for i in po.items
        ],
    }


@router.get("/next-number")
def get_next_po_number(db: Session = Depends(get_db)):
    return {"po_number": next_po_number(db)}


@router.get("/tally")
def get_tally_pos(refresh: bool = False, db: Session = Depends(get_db)):
    try:
        tally_pos = fetch_tally_purchase_orders(force_refresh=refresh)
    except Exception as e:
        return {"purchase_orders": [], "warning": f"Tally offline: {e}"}

    # Aggregate received quantities from linked ScannedInvoices
    linked_invoices = db.query(ScannedInvoice).filter(ScannedInvoice.po_number != "").all()
    received_by_po = {}
    for inv in linked_invoices:
        pno = (inv.po_number or "").strip()
        if not pno:
            continue
        bucket = received_by_po.setdefault(pno, {})
        try:
            inv_items = json.loads(inv.items_json or "[]")
        except Exception:
            inv_items = []
        for ii in inv_items:
            iname = (ii.get("item_name") or "").strip().lower()
            if iname:
                bucket[iname] = bucket.get(iname, 0.0) + float(ii.get("quantity") or 0)

    enriched = []
    for po in tally_pos:
        pno = (po.get("po_number") or "").strip()
        rec_map = received_by_po.get(pno, {})
        items_with_rec = []
        any_rec = False
        all_rec = True if po.get("items") else False
        for it in po.get("items") or []:
            iname_low = (it.get("item_name") or "").strip().lower()
            rec_qty = round(rec_map.get(iname_low, 0.0), 4)
            ord_qty = float(it.get("quantity") or 0)
            if rec_qty > 0:
                any_rec = True
            if rec_qty < ord_qty:
                all_rec = False
            items_with_rec.append({**it, "received_quantity": rec_qty})
        status = "RECEIVED" if all_rec else ("PARTIAL" if any_rec else "OPEN")
        enriched.append({**po, "items": items_with_rec, "status": status})

    return {"purchase_orders": enriched}


@router.get("")
def list_purchase_orders(status: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(PurchaseOrder).order_by(PurchaseOrder.po_date.desc(), PurchaseOrder.po_number.desc())
    if status:
        q = q.filter(PurchaseOrder.status == status)
    return {"purchase_orders": [serialize_po(p) for p in q.all()]}


@router.post("", status_code=201)
def create_purchase_order(payload: POCreate, db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one line item is required.")

    po_num = (payload.po_number or "").strip() or next_po_number(db)
    if db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_num).first():
        raise HTTPException(status_code=409, detail=f"PO Number {po_num} already exists.")

    po_date = (payload.po_date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    gst_type = (payload.gst_type or "CGST_SGST").strip().upper()
    if gst_type not in {"CGST_SGST", "IGST", "NONE"}:
        gst_type = "CGST_SGST"

    subtotal = 0.0
    gst_total = 0.0
    po_items = []

    for it in payload.items:
        qty = float(it.quantity or 0)
        rate = float(it.rate or 0)
        amt = round(qty * rate, 2)
        item_gst = 0.0 if gst_type == "NONE" else float(it.gst_percent if it.gst_percent is not None else payload.gst_percent)
        subtotal += amt
        gst_total += round(amt * (item_gst / 100.0), 2)
        po_items.append(
            PurchaseOrderItem(
                item_name=it.item_name.strip(),
                description=(it.description or "").strip(),
                quantity=qty,
                received_quantity=0.0,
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
        cgst_amt = 0.0
        sgst_amt = 0.0
        igst_amt = gst_total
    else:
        cgst_amt = sgst_amt = igst_amt = 0.0

    grand_total = round(subtotal + extra_charges + gst_total + round_off, 2)

    po = PurchaseOrder(
        po_number=po_num,
        po_date=po_date,
        supplier_name=payload.supplier_name.strip(),
        supplier_gst=(payload.supplier_gst or "").strip(),
        supplier_address=(payload.supplier_address or "").strip(),
        supplier_phone=(payload.supplier_phone or "").strip(),
        supplier_state=(payload.supplier_state or "").strip(),
        ordered_for=(payload.ordered_for or "").strip(),
        delivery_terms=(payload.delivery_terms or "").strip(),
        payment_terms=(payload.payment_terms or "").strip(),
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
        voucher_type=(payload.voucher_type or "").strip() or settings.TALLY_PO_VOUCHER_TYPE,
        items=po_items,
    )
    db.add(po)
    db.flush()

    if payload.push_to_tally:
        res = create_tally_purchase_order(_build_tally_po_payload(po))
        po.tally_synced = bool(res.get("success"))
        po.tally_voucher_number = res.get("tally_voucher_number")
        po.tally_error = None if po.tally_synced else res.get("message")

    db.commit()
    db.refresh(po)
    return serialize_po(po)


@router.post("/retry-pending")
def retry_pending_pos(db: Session = Depends(get_db)):
    pending = db.query(PurchaseOrder).filter(PurchaseOrder.tally_synced == False).all()  # noqa: E712
    synced = 0
    failed = 0
    for po in pending:
        res = create_tally_purchase_order(_build_tally_po_payload(po))
        po.tally_synced = bool(res.get("success"))
        po.tally_voucher_number = res.get("tally_voucher_number")
        po.tally_error = None if po.tally_synced else res.get("message")
        if po.tally_synced:
            synced += 1
        else:
            failed += 1
    db.commit()
    return {"synced": synced, "failed": failed, "message": f"Retried {len(pending)} pending POs: {synced} synced, {failed} failed."}


@router.post("/{po_id}/push-to-tally")
def push_po_to_tally(po_id: str, db: Session = Depends(get_db)):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order not found.")

    res = create_tally_purchase_order(_build_tally_po_payload(po))
    po.tally_synced = bool(res.get("success"))
    po.tally_voucher_number = res.get("tally_voucher_number")
    po.tally_error = None if po.tally_synced else res.get("message")
    db.commit()
    return {"success": po.tally_synced, "message": res.get("message"), "po": serialize_po(po)}


@router.delete("/{po_id}")
def delete_purchase_order(po_id: str, db: Session = Depends(get_db)):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order not found.")
    db.delete(po)
    db.commit()
    return {"deleted": True}


@router.post("/sync-from-tally")
def sync_pos_from_tally(db: Session = Depends(get_db)):
    try:
        rows = fetch_tally_vouchers("Purchase Order", limit=500)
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
        existing = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == num).first()
        if existing:
            existing.tally_synced = True
            existing.tally_voucher_number = num
            existing.tally_error = None
            updated += 1
            continue

        po_items = [
            PurchaseOrderItem(
                item_name=it.get("item_name") or "Item",
                description="",
                quantity=float(it.get("quantity") or 1.0),
                received_quantity=0.0,
                unit=it.get("unit") or "pcs",
                rate=float(it.get("rate") or 0.0),
                gst_percent=18.0,
                amount=float(it.get("amount") or 0.0),
            )
            for it in (r.get("items") or [])
        ]
        po = PurchaseOrder(
            po_number=num,
            po_date=r.get("date") or datetime.now().strftime("%Y-%m-%d"),
            supplier_name=r.get("party_name") or "Unknown Supplier",
            voucher_type=r.get("voucher_type") or "Purchase Order",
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
            items=po_items,
        )
        db.add(po)
        created += 1

    db.commit()
    return {
        "success": True,
        "total_fetched": len(rows),
        "created": created,
        "updated": updated,
        "message": f"Synced {len(rows)} Purchase Orders from Tally ({created} new, {updated} existing).",
    }
