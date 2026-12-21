from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PaymentReceipt
from app.services.tally_service import fetch_tally_outstanding, push_payment_receipt_to_tally

router = APIRouter(prefix="/api/payments", tags=["payments-outstanding"])


class PaymentCreate(BaseModel):
    voucher_number: Optional[str] = None
    voucher_date: Optional[str] = None
    voucher_type: str = "PAYMENT"  # PAYMENT | RECEIPT
    party_name: str
    party_type: Optional[str] = None
    payment_mode: str = "Bank"
    bank_ledger: str = "Cash"
    amount: float
    reference_no: Optional[str] = ""
    narration: Optional[str] = ""
    push_to_tally: bool = True


def _next_vch_number(db: Session, vtype: str) -> str:
    year = datetime.now().year
    prefix = f"{'RCT' if vtype == 'RECEIPT' else 'PAY'}-{year}-"
    rows = db.query(PaymentReceipt.voucher_number).filter(PaymentReceipt.voucher_number.like(f"{prefix}%")).all()
    max_seq = 0
    for (num,) in rows:
        try:
            max_seq = max(max_seq, int(num.split("-")[-1]))
        except Exception:
            pass
    return f"{prefix}{max_seq + 1:04d}"


def _serialize(row: PaymentReceipt) -> dict:
    return {
        "id": row.id,
        "voucher_number": row.voucher_number,
        "voucher_date": row.voucher_date,
        "voucher_type": row.voucher_type,
        "party_name": row.party_name,
        "party_type": row.party_type,
        "payment_mode": row.payment_mode,
        "bank_ledger": row.bank_ledger,
        "amount": row.amount,
        "reference_no": row.reference_no,
        "narration": row.narration,
        "tally_synced": row.tally_synced,
        "tally_voucher_number": row.tally_voucher_number,
        "tally_error": row.tally_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/outstanding")
def get_outstanding(
    kind: str = "all",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    try:
        data = fetch_tally_outstanding(kind=kind, from_date=from_date, to_date=to_date)
        return {"source": "TALLY_LIVE", **data}
    except Exception as e:
        return {
            "source": "OFFLINE",
            "warning": f"Tally offline: {e}",
            "receivables": [],
            "payables": [],
            "total_receivable": 0.0,
            "total_payable": 0.0,
        }


@router.get("/next-number")
def get_next_number(voucher_type: str = "PAYMENT", db: Session = Depends(get_db)):
    vt = "RECEIPT" if voucher_type.upper() == "RECEIPT" else "PAYMENT"
    return {"voucher_number": _next_vch_number(db, vt)}


@router.get("")
def list_payments(db: Session = Depends(get_db)):
    rows = db.query(PaymentReceipt).order_by(PaymentReceipt.created_at.desc()).all()
    return {"payments": [_serialize(r) for r in rows]}


@router.post("", status_code=201)
def create_payment(payload: PaymentCreate, db: Session = Depends(get_db)):
    vt = "RECEIPT" if payload.voucher_type.upper() == "RECEIPT" else "PAYMENT"
    if payload.amount <= 0 or not payload.party_name.strip():
        raise HTTPException(status_code=400, detail="Party name and positive amount are required.")

    num = (payload.voucher_number or "").strip() or _next_vch_number(db, vt)
    if db.query(PaymentReceipt).filter(PaymentReceipt.voucher_number == num).first():
        raise HTTPException(status_code=409, detail=f"Voucher {num} already exists.")

    row = PaymentReceipt(
        voucher_number=num,
        voucher_date=(payload.voucher_date or "").strip() or datetime.now().strftime("%Y-%m-%d"),
        voucher_type=vt,
        party_name=payload.party_name.strip(),
        party_type=payload.party_type or ("Customer" if vt == "RECEIPT" else "Vendor"),
        payment_mode=payload.payment_mode or "Bank",
        bank_ledger=(payload.bank_ledger or "Cash").strip(),
        amount=round(float(payload.amount), 2),
        reference_no=(payload.reference_no or "").strip(),
        narration=(payload.narration or "").strip(),
    )
    db.add(row)
    db.flush()

    if payload.push_to_tally:
        res = push_payment_receipt_to_tally(_serialize(row))
        row.tally_synced = bool(res.get("success"))
        row.tally_voucher_number = res.get("tally_voucher_number")
        row.tally_error = None if row.tally_synced else res.get("message")

    db.commit()
    db.refresh(row)
    return _serialize(row)


@router.post("/{payment_id}/push-to-tally")
def push_payment(payment_id: str, db: Session = Depends(get_db)):
    row = db.query(PaymentReceipt).filter(PaymentReceipt.id == payment_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Payment/Receipt not found.")
    res = push_payment_receipt_to_tally(_serialize(row))
    row.tally_synced = bool(res.get("success"))
    row.tally_voucher_number = res.get("tally_voucher_number")
    row.tally_error = None if row.tally_synced else res.get("message")
    db.commit()
    return {"success": row.tally_synced, "message": res.get("message"), "payment": _serialize(row)}


@router.delete("/{payment_id}")
def delete_payment(payment_id: str, db: Session = Depends(get_db)):
    row = db.query(PaymentReceipt).filter(PaymentReceipt.id == payment_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Payment/Receipt not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True}
