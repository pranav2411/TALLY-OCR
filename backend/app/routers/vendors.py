from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Vendor
from app.services.tally_service import create_tally_ledger, fetch_tally_suppliers

router = APIRouter(prefix="/api/vendors", tags=["vendors"])


class VendorIn(BaseModel):
    name: str
    gstin: Optional[str] = ""
    state: Optional[str] = ""
    address: Optional[str] = ""
    phone: Optional[str] = ""
    email: Optional[str] = ""
    payment_terms: Optional[str] = ""
    push_to_tally: bool = True


def serialize_vendor(v: Vendor) -> dict:
    return {
        "id": v.id,
        "name": v.name,
        "gstin": v.gstin or "",
        "state": v.state or "",
        "address": v.address or "",
        "phone": v.phone or "",
        "email": v.email or "",
        "payment_terms": v.payment_terms or "",
        "tally_synced": v.tally_synced,
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


@router.get("")
def list_vendors(search: str = "", db: Session = Depends(get_db)):
    q = db.query(Vendor).order_by(Vendor.name.asc())
    rows = q.all()
    s = search.strip().lower()
    if s:
        rows = [
            v
            for v in rows
            if s in v.name.lower() or s in (v.gstin or "").lower() or s in (v.state or "").lower()
        ]
    return {"vendors": [serialize_vendor(v) for v in rows]}


@router.post("/sync-from-tally")
def sync_vendors_from_tally(db: Session = Depends(get_db)):
    try:
        suppliers = fetch_tally_suppliers(refresh=True)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch suppliers from Tally: {e}")

    created = 0
    updated = 0
    for sup in suppliers:
        name = (sup.get("name") or "").strip()
        if not name:
            continue
        existing = db.query(Vendor).filter(Vendor.name == name).first()
        if existing:
            if sup.get("gst"):
                existing.gstin = sup["gst"]
            if sup.get("state"):
                existing.state = sup["state"]
            if sup.get("address"):
                existing.address = sup["address"]
            if sup.get("phone"):
                existing.phone = sup["phone"]
            if sup.get("email"):
                existing.email = sup["email"]
            existing.tally_synced = True
            updated += 1
        else:
            db.add(
                Vendor(
                    name=name,
                    gstin=sup.get("gst") or "",
                    state=sup.get("state") or "",
                    address=sup.get("address") or "",
                    phone=sup.get("phone") or "",
                    email=sup.get("email") or "",
                    tally_synced=True,
                )
            )
            created += 1
    db.commit()
    return {"success": True, "created": created, "updated": updated, "message": f"Synced {created + updated} vendors from Tally ({created} new, {updated} updated)."}


@router.post("", status_code=201)
def create_vendor(payload: VendorIn, db: Session = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Vendor name is required.")
    if db.query(Vendor).filter(Vendor.name == name).first():
        raise HTTPException(status_code=409, detail=f"Vendor '{name}' already exists.")

    synced = False
    if payload.push_to_tally:
        try:
            synced = create_tally_ledger(
                name=name,
                parent_group="Sundry Creditors",
                gstin=(payload.gstin or "").strip(),
                state=(payload.state or "").strip(),
                address=(payload.address or "").strip(),
                phone=(payload.phone or "").strip(),
            )
        except Exception:
            synced = False

    v = Vendor(
        name=name,
        gstin=(payload.gstin or "").strip().upper(),
        state=(payload.state or "").strip(),
        address=(payload.address or "").strip(),
        phone=(payload.phone or "").strip(),
        email=(payload.email or "").strip(),
        payment_terms=(payload.payment_terms or "").strip(),
        tally_synced=synced,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return serialize_vendor(v)


@router.put("/{vendor_id}")
def update_vendor(vendor_id: str, payload: VendorIn, db: Session = Depends(get_db)):
    v = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    v.name = payload.name.strip() or v.name
    v.gstin = (payload.gstin or "").strip().upper()
    v.state = (payload.state or "").strip()
    v.address = (payload.address or "").strip()
    v.phone = (payload.phone or "").strip()
    v.email = (payload.email or "").strip()
    v.payment_terms = (payload.payment_terms or "").strip()
    if payload.push_to_tally:
        try:
            v.tally_synced = create_tally_ledger(
                name=v.name,
                parent_group="Sundry Creditors",
                gstin=v.gstin,
                state=v.state,
                address=v.address,
                phone=v.phone,
            )
        except Exception:
            pass
    db.commit()
    db.refresh(v)
    return serialize_vendor(v)


@router.delete("/{vendor_id}")
def delete_vendor(vendor_id: str, db: Session = Depends(get_db)):
    v = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    db.delete(v)
    db.commit()
    return {"deleted": True}
