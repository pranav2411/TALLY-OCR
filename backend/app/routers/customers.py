from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Customer
from app.services.tally_service import create_or_update_ledger_in_tally, fetch_tally_customers

router = APIRouter(prefix="/api/customers", tags=["customers"])


class CustomerIn(BaseModel):
    name: str
    gstin: Optional[str] = ""
    state: Optional[str] = ""
    address: Optional[str] = ""
    phone: Optional[str] = ""
    email: Optional[str] = ""
    payment_terms: Optional[str] = ""
    push_to_tally: bool = True


def _serialize(c: Customer) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "gstin": c.gstin or "",
        "state": c.state or "",
        "address": c.address or "",
        "phone": c.phone or "",
        "email": c.email or "",
        "payment_terms": c.payment_terms or "",
        "tally_synced": c.tally_synced,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("")
def list_customers(search: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(Customer)
    if search:
        s = f"%{search.strip()}%"
        q = q.filter((Customer.name.ilike(s)) | (Customer.gstin.ilike(s)) | (Customer.state.ilike(s)))
    rows = q.order_by(Customer.name.asc()).all()
    return {"customers": [_serialize(r) for r in rows]}


@router.post("/sync-from-tally")
def sync_customers_from_tally(db: Session = Depends(get_db)):
    try:
        customers = fetch_tally_customers(refresh=True)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch customers from Tally: {e}")

    created = 0
    updated = 0
    for cust in customers:
        name = (cust.get("name") or "").strip()
        if not name:
            continue
        existing = db.query(Customer).filter(Customer.name == name).first()
        if existing:
            if cust.get("gst"):
                existing.gstin = cust["gst"]
            if cust.get("state"):
                existing.state = cust["state"]
            if cust.get("address"):
                existing.address = cust["address"]
            if cust.get("phone"):
                existing.phone = cust["phone"]
            if cust.get("email"):
                existing.email = cust["email"]
            existing.tally_synced = True
            updated += 1
        else:
            db.add(
                Customer(
                    name=name,
                    gstin=cust.get("gst") or "",
                    state=cust.get("state") or "",
                    address=cust.get("address") or "",
                    phone=cust.get("phone") or "",
                    email=cust.get("email") or "",
                    tally_synced=True,
                )
            )
            created += 1
    db.commit()
    return {
        "success": True,
        "created": created,
        "updated": updated,
        "message": f"Synced {created + updated} customers from Tally ({created} new, {updated} updated).",
    }


@router.post("", status_code=201)
def create_customer(payload: CustomerIn, db: Session = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Customer name is required.")
    if db.query(Customer).filter(Customer.name == name).first():
        raise HTTPException(status_code=409, detail=f"Customer '{name}' already exists.")

    tally_ok = False
    if payload.push_to_tally:
        try:
            create_or_update_ledger_in_tally(
                name=name,
                parent_group="Sundry Debtors",
                gstin=payload.gstin or "",
                state=payload.state or "",
                address=payload.address or "",
                phone=payload.phone or "",
                email=payload.email or "",
            )
            tally_ok = True
        except Exception:
            tally_ok = False

    c = Customer(
        name=name,
        gstin=(payload.gstin or "").strip(),
        state=(payload.state or "").strip(),
        address=(payload.address or "").strip(),
        phone=(payload.phone or "").strip(),
        email=(payload.email or "").strip(),
        payment_terms=(payload.payment_terms or "").strip(),
        tally_synced=tally_ok,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _serialize(c)


@router.put("/{customer_id}")
def update_customer(customer_id: str, payload: CustomerIn, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found.")
    c.name = payload.name.strip() or c.name
    c.gstin = (payload.gstin or "").strip()
    c.state = (payload.state or "").strip()
    c.address = (payload.address or "").strip()
    c.phone = (payload.phone or "").strip()
    c.email = (payload.email or "").strip()
    c.payment_terms = (payload.payment_terms or "").strip()
    if payload.push_to_tally:
        try:
            create_or_update_ledger_in_tally(
                name=c.name,
                parent_group="Sundry Debtors",
                gstin=c.gstin,
                state=c.state,
                address=c.address,
                phone=c.phone,
                email=c.email,
            )
            c.tally_synced = True
        except Exception:
            pass
    db.commit()
    db.refresh(c)
    return _serialize(c)


@router.delete("/{customer_id}")
def delete_customer(customer_id: str, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found.")
    db.delete(c)
    db.commit()
    return {"deleted": True}
