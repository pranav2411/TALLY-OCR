from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PaymentReceipt
from app.services.tally_service import fetch_tally_outstanding, fetch_tally_vouchers, push_payment_receipt_to_tally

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


@router.post("/sync-from-tally")
def sync_payments_from_tally(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Session = Depends(get_db),
):
    today = datetime.now()
    fy_year = today.year if today.month >= 4 else today.year - 1
    f_date = from_date or f"{fy_year}-04-01"
    t_date = to_date or today.strftime("%Y-%m-%d")

    try:
        pay_vouchers = fetch_tally_vouchers("payment", from_date=f_date, to_date=t_date, limit=2000)
        rct_vouchers = fetch_tally_vouchers("receipt", from_date=f_date, to_date=t_date, limit=2000)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch payments/receipts from Tally: {e}")

    created = 0
    updated = 0
    existing_vnums = {row[0] for row in db.query(PaymentReceipt.voucher_number).all()}
    for vlist, vtype_label in [(pay_vouchers, "PAYMENT"), (rct_vouchers, "RECEIPT")]:
        for v in vlist:
            v_num = (v.get("voucher_number") or "").strip()
            v_date = (v.get("date") or "").strip()
            party = (v.get("party_name") or "").strip()
            amt = round(abs(float(v.get("grand_total") or 0.0)), 2)
            if not v_num or not party or amt <= 0:
                continue
            items = v.get("items") or []
            raw_bank = (items[0].get("item_name") or "").strip() if items else ""
            bank_ledger = raw_bank if raw_bank and raw_bank.lower() != "item" else "Cash / Bank"
            mode = "Cash" if "cash" in bank_ledger.lower() else "Bank"

            existing = (
                db.query(PaymentReceipt)
                .filter(
                    PaymentReceipt.voucher_type == vtype_label,
                    PaymentReceipt.tally_voucher_number == v_num,
                    PaymentReceipt.voucher_date == v_date,
                )
                .first()
            )
            if existing:
                existing.party_name = party
                existing.bank_ledger = bank_ledger
                existing.payment_mode = mode
                existing.amount = amt
                existing.narration = v.get("narration") or ""
                existing.tally_synced = True
                updated += 1
            else:
                unique_vnum = v_num
                if unique_vnum in existing_vnums:
                    unique_vnum = f"{vtype_label[:3]}-{v_num}"
                if unique_vnum in existing_vnums:
                    unique_vnum = f"{vtype_label[:3]}-{v_num}-{v_date}"
                seq = 2
                while unique_vnum in existing_vnums:
                    unique_vnum = f"{vtype_label[:3]}-{v_num}-{v_date}-{seq}"
                    seq += 1
                existing_vnums.add(unique_vnum)
                db.add(
                    PaymentReceipt(
                        voucher_number=unique_vnum,
                        voucher_date=v_date or t_date,
                        voucher_type=vtype_label,
                        party_name=party,
                        party_type="Vendor" if vtype_label == "PAYMENT" else "Customer",
                        payment_mode=mode,
                        bank_ledger=bank_ledger,
                        amount=amt,
                        reference_no=v.get("reference") or "",
                        narration=v.get("narration") or "",
                        tally_synced=True,
                        tally_voucher_number=v_num,
                    )
                )
                created += 1

    db.commit()
    return {
        "success": True,
        "created": created,
        "updated": updated,
        "message": f"Synced {created + updated} payment/receipt vouchers from Tally ({created} new, {updated} updated).",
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
