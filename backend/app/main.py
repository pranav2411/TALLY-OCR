import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import text
from app.config import settings
from app.database import Base, engine
from app.routers import boms, ca_suite, customers, invoices, license as license_router, payments, proforma, purchase_orders, reports, sales_invoices, sales_orders, stock, tally, vendors
from app.services.license_service import get_active_license_status

Base.metadata.create_all(bind=engine)


def _ensure_sqlite_columns():
    """Add new GST/extra-charge columns to existing SQLite tables."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    table_migrations = {
        "tally_config": [
            ("sales_ledger", "VARCHAR(255) NOT NULL DEFAULT 'Sales'"),
            ("company_state_code", "VARCHAR(10) NOT NULL DEFAULT '08'"),
            ("cgst_ledger", "VARCHAR(255) NOT NULL DEFAULT 'CGST'"),
            ("sgst_ledger", "VARCHAR(255) NOT NULL DEFAULT 'SGST'"),
            ("igst_ledger", "VARCHAR(255) NOT NULL DEFAULT 'IGST'"),
            ("freight_ledger", "VARCHAR(255) NOT NULL DEFAULT 'Freight Charges'"),
            ("packing_ledger", "VARCHAR(255) NOT NULL DEFAULT 'Packing Charges'"),
            ("other_ledger", "VARCHAR(255) NOT NULL DEFAULT 'Other Charges'"),
            ("round_off_ledger", "VARCHAR(255) NOT NULL DEFAULT 'Round Off'"),
            ("enabled_tabs", "TEXT DEFAULT ''"),
        ],
        "purchase_orders": [
            ("voucher_type", "VARCHAR(100) NOT NULL DEFAULT 'Purchase Order (PART)'"),
            ("gst_type", "VARCHAR(20) NOT NULL DEFAULT 'CGST_SGST'"),
            ("cgst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sgst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("igst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("freight_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("packing_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("other_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("other_charges_label", "VARCHAR(100) DEFAULT ''"),
            ("round_off", "FLOAT NOT NULL DEFAULT 0.0"),
        ],
        "tally_config": [
            ("tally_exe_path", "VARCHAR(500) DEFAULT ''"),
            ("tally_data_path", "VARCHAR(500) DEFAULT ''"),
            ("tally_username", "VARCHAR(150) DEFAULT ''"),
            ("tally_password", "VARCHAR(150) DEFAULT ''"),
            ("tally_auto_launch", "BOOLEAN NOT NULL DEFAULT 0"),
            ("auto_sync_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
            ("auto_sync_interval_minutes", "INTEGER NOT NULL DEFAULT 15"),
        ],
        "proforma_invoices": [
            ("tally_synced", "BOOLEAN NOT NULL DEFAULT 0"),
            ("tally_voucher_number", "VARCHAR(100)"),
            ("tally_error", "TEXT"),
        ],
        "stock_items": [
            ("min_stock_level", "FLOAT NOT NULL DEFAULT 0.0"),
        ],
        "scanned_invoices": [
            ("gst_type", "VARCHAR(20) NOT NULL DEFAULT 'CGST_SGST'"),
            ("gst_percent", "FLOAT NOT NULL DEFAULT 18.0"),
            ("cgst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("sgst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("igst_amount", "FLOAT NOT NULL DEFAULT 0.0"),
            ("freight_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("packing_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("other_charges", "FLOAT NOT NULL DEFAULT 0.0"),
            ("other_charges_label", "VARCHAR(100) DEFAULT ''"),
            ("round_off", "FLOAT NOT NULL DEFAULT 0.0"),
        ],
    }
    with engine.begin() as conn:
        for table_name, cols_to_add in table_migrations.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()}
            for col_name, col_def in cols_to_add:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


_ensure_sqlite_columns()

app = FastAPI(
    title="Tally ERP Integration Suite",
    description="Standalone Tally Prime integration for PO, PI, Stock, BOM, Product Costing, and OCR Invoice Scanning.",
    version="1.0.0",
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()] or ["*"]


@app.on_event("startup")
def _auto_launch_tally_on_startup():
    import threading

    def _run():
        try:
            from app.database import SessionLocal
            from app.routers.tally import auto_launch_tally_if_enabled

            with SessionLocal() as db:
                auto_launch_tally_if_enabled(db)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def license_guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in {"/api/health", "/api/license/status", "/api/license/activate", "/api/license/deactivate"}:
        status_info = get_active_license_status()
        if not status_info.get("valid"):
            return JSONResponse(
                status_code=403,
                content={"detail": status_info.get("error") or "License required. Please activate Tally Live ERP."},
            )
    return await call_next(request)

_data_dir = os.environ.get("TALLY_DATA_DIR", "").strip()
uploads_dir = (Path(_data_dir) / "uploads") if _data_dir else (Path(__file__).resolve().parents[1] / "uploads")
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")

app.include_router(tally.router)
app.include_router(purchase_orders.router)
app.include_router(proforma.router)
app.include_router(stock.router)
app.include_router(boms.router)
app.include_router(invoices.router)
app.include_router(vendors.router)
app.include_router(customers.router)
app.include_router(sales_orders.router)
app.include_router(sales_invoices.router)
app.include_router(reports.router)
app.include_router(ca_suite.router)
app.include_router(payments.router)
app.include_router(license_router.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "tally-erp-suite"}


_static_dir = os.environ.get("TALLY_STATIC_DIR", "").strip()
if _static_dir and Path(_static_dir).is_dir():
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="static-frontend")
