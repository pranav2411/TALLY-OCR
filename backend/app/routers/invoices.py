import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PurchaseOrder, ScannedInvoice, StockMovement, Vendor
from app.services.costing_service import update_stock_weighted_avg
from app.services.invoice_ocr import auto_crop_document_image, scan_invoice_file, transform_document_image
from app.services.tally_service import fetch_tally_vouchers, push_purchase_voucher_to_tally

router = APIRouter(prefix="/api/invoices", tags=["invoices-ocr"])

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads" / "invoices"


class InvoiceItemIn(BaseModel):
    item_name: str
    quantity: float = 1.0
    unit: str = "pcs"
    rate: float = 0.0
    gst_percent: Optional[float] = None
    total: float = 0.0


class InvoiceSaveIn(BaseModel):
    invoice_number: str
    invoice_date: Optional[str] = None
    vendor_name: str
    vendor_gst: Optional[str] = ""
    po_id: Optional[str] = None
    po_number: Optional[str] = ""
    stock_group: str = "STORE"
    gst_type: str = "CGST_SGST"
    gst_percent: float = 18.0
    cgst_amount: Optional[float] = None
    sgst_amount: Optional[float] = None
    igst_amount: Optional[float] = None
    freight_charges: float = 0.0
    packing_charges: float = 0.0
    other_charges: float = 0.0
    other_charges_label: Optional[str] = ""
    round_off: float = 0.0
    subtotal: float = 0.0
    gst_amount: float = 0.0
    total_amount: float = 0.0
    file_path: Optional[str] = None
    update_stock: bool = True
    push_to_tally: bool = True
    items: List[InvoiceItemIn]


def serialize_invoice(inv: ScannedInvoice) -> dict:
    try:
        items = json.loads(inv.items_json or "[]")
    except Exception:
        items = []
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date,
        "vendor_name": inv.vendor_name,
        "vendor_gst": inv.vendor_gst,
        "po_id": inv.po_id,
        "po_number": inv.po_number,
        "stock_group": inv.stock_group,
        "gst_type": inv.gst_type,
        "gst_percent": inv.gst_percent,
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
        "total_amount": inv.total_amount,
        "items": items,
        "file_path": inv.file_path,
        "status": inv.status,
        "tally_synced": inv.tally_synced,
        "tally_error": inv.tally_error,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
    }


class ImageTransformIn(BaseModel):
    file_path: str
    angle: int = 0
    corners: Optional[List[dict]] = None
    rescan: bool = False


@router.post("/transform-image")
def transform_uploaded_image(payload: ImageTransformIn, db: Session = Depends(get_db)):
    rel = payload.file_path.lstrip("/")
    if not rel.startswith("uploads/invoices/"):
        raise HTTPException(status_code=400, detail="Invalid file path.")
    target_path = Path(__file__).resolve().parents[2] / rel
    if not target_path.exists():
        raise HTTPException(status_code=404, detail="Uploaded image not found.")
    try:
        out_path = transform_document_image(str(target_path), angle=payload.angle, corners=payload.corners)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Image transform failed: {e}")

    out_rel = f"/uploads/invoices/{Path(out_path).name}"
    result = {"cropped_file_path": out_rel}
    if payload.rescan:
        extracted = scan_invoice_file(out_path)
        extracted["cropped_file_path"] = out_rel
        extracted["file_path"] = payload.file_path
        result.update(extracted)
    return result


@router.post("/scan")
def scan_uploaded_invoice(file: UploadFile = File(...), db: Session = Depends(get_db)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(status_code=400, detail="Upload a PDF, PNG, JPG, or WebP invoice.")

    content = file.file.read(25 * 1024 * 1024 + 1)
    if not content or len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File must be between 1 byte and 25 MB.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    saved_name = f"{uuid.uuid4().hex}{ext}"
    saved_path = UPLOAD_DIR / saved_name
    saved_path.write_bytes(content)

    crop_info = auto_crop_document_image(str(saved_path))
    cropped_path = crop_info["cropped_path"] if crop_info else None
    scan_target = cropped_path or str(saved_path)
    extracted = scan_invoice_file(scan_target)

    # Try auto-matching an open PO by vendor name
    vendor_low = (extracted.get("vendor_name") or "").strip().lower()
    suggested_po = None
    if vendor_low:
        open_pos = db.query(PurchaseOrder).filter(PurchaseOrder.status.in_(["OPEN", "PARTIAL"])).all()
        for po in open_pos:
            if vendor_low in po.supplier_name.lower() or po.supplier_name.lower() in vendor_low:
                suggested_po = {"id": po.id, "po_number": po.po_number, "supplier_name": po.supplier_name, "grand_total": po.grand_total}
                break

    extracted["file_path"] = f"/uploads/invoices/{saved_name}"
    if cropped_path:
        extracted["cropped_file_path"] = f"/uploads/invoices/{Path(cropped_path).name}"
        extracted["auto_corners"] = crop_info.get("corners")
    else:
        extracted["cropped_file_path"] = None
        extracted["auto_corners"] = None
    extracted["suggested_po"] = suggested_po
    return extracted


@router.get("/check-duplicate")
def check_duplicate_invoice(invoice_number: str = "", vendor_name: str = "", db: Session = Depends(get_db)):
    inv_num = invoice_number.strip().lower()
    v_name = vendor_name.strip().lower()
    if not inv_num or not v_name:
        return {"duplicate": False}
    existing = (
        db.query(ScannedInvoice)
        .filter(
            func.lower(ScannedInvoice.invoice_number) == inv_num,
            func.lower(ScannedInvoice.vendor_name) == v_name,
        )
        .first()
    )
    return {
        "duplicate": bool(existing),
        "existing_id": existing.id if existing else None,
        "existing_date": existing.invoice_date if existing else None,
    }


@router.get("")
def list_invoices(db: Session = Depends(get_db)):
    rows = db.query(ScannedInvoice).order_by(ScannedInvoice.invoice_date.desc(), ScannedInvoice.invoice_number.desc()).all()
    return {"invoices": [serialize_invoice(r) for r in rows]}


@router.post("", status_code=201)
def save_and_process_invoice(payload: InvoiceSaveIn, db: Session = Depends(get_db)):
    inv_num = payload.invoice_number.strip()
    v_name_clean = payload.vendor_name.strip()
    if not inv_num or not v_name_clean:
        raise HTTPException(status_code=400, detail="Invoice number and vendor name are required.")

    dup = (
        db.query(ScannedInvoice)
        .filter(
            func.lower(ScannedInvoice.invoice_number) == inv_num.lower(),
            func.lower(ScannedInvoice.vendor_name) == v_name_clean.lower(),
        )
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail=f"Duplicate bill: Invoice {inv_num} from {v_name_clean} already exists.")

    inv_date = (payload.invoice_date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    items_dicts = [it.model_dump() for it in payload.items]

    po = None
    po_number = (payload.po_number or "").strip()
    if payload.po_id:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.id == payload.po_id).first()
    elif po_number:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_number).first()

    if po:
        po_number = po.po_number
        # Update PO item received quantities
        for inv_it in items_dicts:
            inv_name_low = inv_it["item_name"].strip().lower()
            for po_it in po.items:
                if po_it.item_name.strip().lower() == inv_name_low or inv_name_low in po_it.item_name.strip().lower():
                    po_it.received_quantity = round(float(po_it.received_quantity or 0) + float(inv_it.get("quantity") or 0), 4)
                    break
        all_received = all((i.received_quantity or 0) >= (i.quantity or 0) for i in po.items) if po.items else False
        any_received = any((i.received_quantity or 0) > 0 for i in po.items)
        po.status = "RECEIVED" if all_received else ("PARTIAL" if any_received else po.status)

    if payload.update_stock:
        for inv_it in items_dicts:
            qty = float(inv_it.get("quantity") or 0)
            rate = float(inv_it.get("rate") or 0)
            if rate <= 0 and qty > 0 and float(inv_it.get("total") or 0) > 0:
                rate = round(float(inv_it["total"]) / qty, 2)
            st = update_stock_weighted_avg(
                db,
                item_name=inv_it["item_name"].strip(),
                added_qty=qty,
                unit_rate=rate,
                unit=inv_it.get("unit") or "pcs",
                tally_parent=payload.stock_group or "STORE",
                source=f"Invoice #{inv_num}",
            )
            db.add(
                StockMovement(
                    stock_item_id=st.id,
                    item_name=st.name,
                    movement_type="IN",
                    quantity=qty,
                    unit=st.unit,
                    rate=rate,
                    reference_type="PO" if po_number else "INVOICE",
                    reference_no=po_number or inv_num,
                    notes=f"Received via Invoice {inv_num} ({payload.vendor_name})",
                )
            )

    gst_type = (payload.gst_type or "CGST_SGST").strip().upper()
    if gst_type not in {"CGST_SGST", "IGST", "NONE"}:
        gst_type = "CGST_SGST"

    freight = round(float(payload.freight_charges or 0), 2)
    packing = round(float(payload.packing_charges or 0), 2)
    other = round(float(payload.other_charges or 0), 2)
    round_off = round(float(payload.round_off or 0), 2)
    gst_total = round(float(payload.gst_amount or 0), 2)

    if gst_type == "CGST_SGST":
        cgst_amt = round(float(payload.cgst_amount), 2) if payload.cgst_amount is not None else round(gst_total / 2.0, 2)
        sgst_amt = round(float(payload.sgst_amount), 2) if payload.sgst_amount is not None else round(gst_total - cgst_amt, 2)
        igst_amt = 0.0
        gst_total = round(cgst_amt + sgst_amt, 2)
    elif gst_type == "IGST":
        cgst_amt = 0.0
        sgst_amt = 0.0
        igst_amt = round(float(payload.igst_amount), 2) if payload.igst_amount is not None else gst_total
        gst_total = igst_amt
    else:
        cgst_amt = sgst_amt = igst_amt = gst_total = 0.0

    inv = ScannedInvoice(
        invoice_number=inv_num,
        invoice_date=inv_date,
        vendor_name=payload.vendor_name.strip(),
        vendor_gst=(payload.vendor_gst or "").strip(),
        po_id=po.id if po else None,
        po_number=po_number,
        stock_group=payload.stock_group or "STORE",
        gst_type=gst_type,
        gst_percent=0.0 if gst_type == "NONE" else float(payload.gst_percent or 0),
        cgst_amount=cgst_amt,
        sgst_amount=sgst_amt,
        igst_amount=igst_amt,
        freight_charges=freight,
        packing_charges=packing,
        other_charges=other,
        other_charges_label=(payload.other_charges_label or "").strip(),
        round_off=round_off,
        subtotal=float(payload.subtotal or 0),
        gst_amount=gst_total,
        total_amount=float(payload.total_amount or 0),
        items_json=json.dumps(items_dicts),
        file_path=payload.file_path,
        status="VERIFIED",
    )
    db.add(inv)
    # Ensure vendor is saved in local Vendor master
    v_name = payload.vendor_name.strip()
    if v_name and not db.query(Vendor).filter(Vendor.name == v_name).first():
        db.add(Vendor(name=v_name, gstin=(payload.vendor_gst or "").strip().upper(), tally_synced=False))
    db.flush()

    if payload.push_to_tally:
        res = push_purchase_voucher_to_tally(
            date_str=inv.invoice_date,
            invoice_number=inv.invoice_number,
            vendor_name=inv.vendor_name,
            amount=inv.total_amount,
            narration=f"Purchase Invoice {inv.invoice_number} from {inv.vendor_name}",
            items=items_dicts,
            po_no=po_number or None,
            stock_group=inv.stock_group,
            extra_charges={
                "freight_charges": inv.freight_charges,
                "packing_charges": inv.packing_charges,
                "other_charges": inv.other_charges,
                "other_charges_label": inv.other_charges_label,
                "cgst_amount": inv.cgst_amount,
                "sgst_amount": inv.sgst_amount,
                "igst_amount": inv.igst_amount,
                "round_off": inv.round_off,
            },
        )
        inv.tally_synced = bool(res.get("success"))
        inv.tally_error = None if inv.tally_synced else res.get("message")
        if inv.tally_synced:
            inv.status = "SYNCED_TO_TALLY"

    db.commit()
    db.refresh(inv)
    return serialize_invoice(inv)


@router.post("/{invoice_id}/push-to-tally")
def push_existing_invoice_to_tally(invoice_id: str, db: Session = Depends(get_db)):
    inv = db.query(ScannedInvoice).filter(ScannedInvoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        items = json.loads(inv.items_json or "[]")
    except Exception:
        items = []

    res = push_purchase_voucher_to_tally(
        date_str=inv.invoice_date,
        invoice_number=inv.invoice_number,
        vendor_name=inv.vendor_name,
        amount=inv.total_amount,
        narration=f"Purchase Invoice {inv.invoice_number} from {inv.vendor_name}",
        items=items,
        po_no=inv.po_number or None,
        stock_group=inv.stock_group,
        extra_charges={
            "freight_charges": inv.freight_charges,
            "packing_charges": inv.packing_charges,
            "other_charges": inv.other_charges,
            "other_charges_label": inv.other_charges_label,
            "cgst_amount": inv.cgst_amount,
            "sgst_amount": inv.sgst_amount,
            "igst_amount": inv.igst_amount,
            "round_off": inv.round_off,
        },
    )
    inv.tally_synced = bool(res.get("success"))
    inv.tally_error = None if inv.tally_synced else res.get("message")
    if inv.tally_synced:
        inv.status = "SYNCED_TO_TALLY"
    db.commit()
    return {"success": inv.tally_synced, "message": res.get("message"), "invoice": serialize_invoice(inv)}


@router.post("/retry-pending")
def retry_pending_invoices(db: Session = Depends(get_db)):
    pending = db.query(ScannedInvoice).filter(ScannedInvoice.tally_synced == False).all()  # noqa: E712
    synced = 0
    failed = 0
    for inv in pending:
        try:
            items = json.loads(inv.items_json or "[]")
        except Exception:
            items = []
        res = push_purchase_voucher_to_tally(
            date_str=inv.invoice_date,
            invoice_number=inv.invoice_number,
            vendor_name=inv.vendor_name,
            amount=inv.total_amount,
            narration=f"Purchase Invoice {inv.invoice_number} from {inv.vendor_name}",
            items=items,
            po_no=inv.po_number or None,
            stock_group=inv.stock_group,
            extra_charges={
                "freight_charges": inv.freight_charges,
                "packing_charges": inv.packing_charges,
                "other_charges": inv.other_charges,
                "other_charges_label": inv.other_charges_label,
                "cgst_amount": inv.cgst_amount,
                "sgst_amount": inv.sgst_amount,
                "igst_amount": inv.igst_amount,
                "round_off": inv.round_off,
            },
        )
        inv.tally_synced = bool(res.get("success"))
        inv.tally_error = None if inv.tally_synced else res.get("message")
        if inv.tally_synced:
            inv.status = "SYNCED_TO_TALLY"
            synced += 1
        else:
            failed += 1
    db.commit()
    return {"synced": synced, "failed": failed, "message": f"Retried {len(pending)} pending invoices: {synced} synced, {failed} failed."}


@router.delete("/{invoice_id}")
def delete_invoice(invoice_id: str, db: Session = Depends(get_db)):
    inv = db.query(ScannedInvoice).filter(ScannedInvoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    db.delete(inv)
    db.commit()
    return {"deleted": True}


@router.post("/sync-from-tally")
def sync_purchase_invoices_from_tally(db: Session = Depends(get_db)):
    try:
        rows = fetch_tally_vouchers("Purchase", limit=500)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Tally offline or unreachable: {e}")

    created = 0
    updated = 0
    for r in rows:
        vtype = (r.get("voucher_type") or "").lower()
        if "order" in vtype:
            continue
        num = (r.get("voucher_number") or r.get("reference") or "").strip()
        if not num:
            continue
        existing = db.query(ScannedInvoice).filter(ScannedInvoice.invoice_number == num).first()
        if existing:
            existing.tally_synced = True
            existing.tally_error = None
            existing.status = "SYNCED_TO_TALLY"
            updated += 1
            continue

        items_list = [
            {
                "item_name": it.get("item_name") or "Item",
                "quantity": float(it.get("quantity") or 1.0),
                "unit": it.get("unit") or "pcs",
                "rate": float(it.get("rate") or 0.0),
                "total": float(it.get("amount") or 0.0),
            }
            for it in (r.get("items") or [])
        ]
        inv = ScannedInvoice(
            invoice_number=num,
            invoice_date=r.get("date") or datetime.now().strftime("%Y-%m-%d"),
            vendor_name=r.get("party_name") or "Unknown Vendor",
            vendor_gst="",
            po_number=r.get("reference") or "",
            stock_group="STORE",
            subtotal=float(r.get("subtotal") or 0.0),
            cgst_amount=float(r.get("cgst_amount") or 0.0),
            sgst_amount=float(r.get("sgst_amount") or 0.0),
            igst_amount=float(r.get("igst_amount") or 0.0),
            gst_amount=float(r.get("gst_amount") or 0.0),
            total_amount=float(r.get("grand_total") or 0.0),
            items_json=json.dumps(items_list),
            status="SYNCED_TO_TALLY",
            tally_synced=True,
        )
        db.add(inv)
        created += 1

    db.commit()
    return {
        "success": True,
        "total_fetched": created + updated,
        "created": created,
        "updated": updated,
        "message": f"Synced {created + updated} Purchase Invoices from Tally ({created} new, {updated} existing).",
    }
