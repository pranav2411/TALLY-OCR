from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StockItem, StockMovement
from app.services.costing_service import update_stock_weighted_avg

router = APIRouter(prefix="/api/stock", tags=["stock"])


class StockItemIn(BaseModel):
    name: str
    stock_quantity: float = 0.0
    unit: str = "pcs"
    category: str = "Material"
    tally_parent: str = "STORE"
    valuation_rate: float = 0.0


class StockAdjustIn(BaseModel):
    item_name: str
    movement_type: str  # IN, OUT, ADJUST
    quantity: float
    unit: str = "pcs"
    rate: float = 0.0
    tally_parent: str = "STORE"
    notes: Optional[str] = ""


@router.get("")
def list_stock(search: str = "", group: str = "", low_only: bool = False, db: Session = Depends(get_db)):
    q = db.query(StockItem).order_by(StockItem.name.asc())
    rows = q.all()
    s = search.strip().lower()
    g = group.strip().lower()

    filtered = []
    total_value = 0.0
    low_stock_count = 0
    for r in rows:
        is_low = float(r.min_stock_level or 0) > 0 and float(r.stock_quantity or 0) <= float(r.min_stock_level or 0)
        if is_low:
            low_stock_count += 1
        if low_only and not is_low:
            continue
        if s and s not in r.name.lower() and s not in (r.category or "").lower():
            continue
        if g and g != "all" and g != "low" and g not in (r.tally_parent or "").lower() and g not in (r.category or "").lower():
            continue
        val = round(float(r.stock_quantity or 0) * float(r.valuation_rate or 0), 2)
        total_value += val
        filtered.append(
            {
                "id": r.id,
                "name": r.name,
                "stock_quantity": r.stock_quantity,
                "unit": r.unit,
                "category": r.category,
                "tally_parent": r.tally_parent,
                "valuation_rate": r.valuation_rate,
                "min_stock_level": r.min_stock_level,
                "is_low_stock": is_low,
                "total_value": val,
                "rate_source": r.rate_source,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
        )
    return {"items": filtered, "total_items": len(filtered), "total_stock_value": round(total_value, 2), "low_stock_count": low_stock_count}


class MinStockIn(BaseModel):
    min_stock_level: float = 0.0


@router.put("/{item_id}/min-level")
def update_min_stock_level(item_id: str, payload: MinStockIn, db: Session = Depends(get_db)):
    item = db.query(StockItem).filter(StockItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Stock item not found.")
    item.min_stock_level = max(0.0, float(payload.min_stock_level or 0))
    db.commit()
    db.refresh(item)
    return {"id": item.id, "min_stock_level": item.min_stock_level}


@router.post("", status_code=201)
def create_or_update_stock(payload: StockItemIn, db: Session = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Item name is required.")
    existing = db.query(StockItem).filter(StockItem.name == name).first()
    if existing:
        existing.stock_quantity = payload.stock_quantity
        existing.unit = payload.unit
        existing.category = payload.category
        existing.tally_parent = payload.tally_parent
        if payload.valuation_rate > 0:
            existing.valuation_rate = payload.valuation_rate
            existing.rate_source = "Manual Update"
        db.commit()
        db.refresh(existing)
        return existing

    item = StockItem(
        name=name,
        stock_quantity=payload.stock_quantity,
        unit=payload.unit,
        category=payload.category,
        tally_parent=payload.tally_parent,
        valuation_rate=payload.valuation_rate,
        rate_source="Manual Entry",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.post("/adjust")
def adjust_stock(payload: StockAdjustIn, db: Session = Depends(get_db)):
    mtype = payload.movement_type.strip().upper()
    if mtype not in {"IN", "OUT", "ADJUST"}:
        raise HTTPException(status_code=400, detail="movement_type must be IN, OUT, or ADJUST.")

    name = payload.item_name.strip()
    if mtype == "IN":
        item = update_stock_weighted_avg(
            db,
            item_name=name,
            added_qty=abs(payload.quantity),
            unit_rate=payload.rate,
            unit=payload.unit,
            tally_parent=payload.tally_parent,
            source="Manual Stock IN",
        )
    else:
        item = db.query(StockItem).filter(StockItem.name == name).first()
        if not item:
            raise HTTPException(status_code=404, detail=f"Stock item '{name}' not found.")
        if mtype == "OUT":
            item.stock_quantity = round(max(0.0, float(item.stock_quantity or 0) - abs(payload.quantity)), 4)
        else:
            item.stock_quantity = round(payload.quantity, 4)
            if payload.rate > 0:
                item.valuation_rate = payload.rate
                item.rate_source = "Manual Adjustment"

    db.add(
        StockMovement(
            stock_item_id=item.id,
            item_name=item.name,
            movement_type=mtype,
            quantity=payload.quantity,
            unit=item.unit,
            rate=payload.rate or item.valuation_rate,
            reference_type="MANUAL",
            reference_no=mtype,
            notes=payload.notes or "",
        )
    )
    db.commit()
    return {
        "success": True,
        "item": {
            "id": item.id,
            "name": item.name,
            "stock_quantity": item.stock_quantity,
            "valuation_rate": item.valuation_rate,
            "unit": item.unit,
        },
    }


@router.get("/movements")
def list_movements(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.query(StockMovement).order_by(StockMovement.created_at.desc()).limit(limit).all()
    return {
        "movements": [
            {
                "id": m.id,
                "item_name": m.item_name,
                "movement_type": m.movement_type,
                "quantity": m.quantity,
                "unit": m.unit,
                "rate": m.rate,
                "reference_type": m.reference_type,
                "reference_no": m.reference_no,
                "notes": m.notes,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ]
    }
