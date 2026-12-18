import os
import tempfile
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

_tmp_dir = tempfile.mkdtemp()
os.environ["TALLY_DATA_DIR"] = _tmp_dir
os.environ["TALLY_TEST_MACHINE_ID"] = "TL-1111-2222-3333"

from app.database import Base, get_db
from app.main import app
from app.services.license_service import create_signed_license_key

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_license_enforcement_and_1pc_lock():
    # Unlicensed API call must be blocked (403)
    blocked = client.get("/api/stock")
    assert blocked.status_code == 403

    # Key generated for ANOTHER PC must fail on this PC
    other_pc_key = create_signed_license_key("TL-AAAA-BBBB-CCCC", days=30)["license_key"]
    bad_res = client.post("/api/license/activate", json={"license_key": other_pc_key, "customer": "Other PC"})
    assert bad_res.status_code == 400
    assert "another PC" in bad_res.json()["detail"]

    # Tampered key must fail checksum/signature
    tampered = "A" + other_pc_key[1:]
    tamper_res = client.post("/api/license/activate", json={"license_key": tampered})
    assert tamper_res.status_code == 400

    # Key generated for THIS PC activates cleanly
    valid_key = create_signed_license_key("TL-1111-2222-3333", days=30)["license_key"]
    assert len(valid_key.replace("-", "")) == 32
    ok_res = client.post("/api/license/activate", json={"license_key": valid_key, "customer": "Test Client"})
    assert ok_res.status_code == 200
    assert ok_res.json()["valid"] is True
    assert ok_res.json()["days_left"] == 30


def test_health_and_settings():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # Update Tally URL to a public link and verify it persists
    upd = client.put(
        "/api/tally/settings",
        json={
            "tally_url": "https://tally-public.example.com",
            "tally_company": "AKFD JOB WORK",
            "purchase_ledger": "Purchase Ledger",
        },
    )
    assert upd.status_code == 200
    cfg = client.get("/api/tally/settings").json()
    assert cfg["tally_url"] == "https://tally-public.example.com"


def test_po_pi_stock_bom_costing_and_invoice_flow():
    # 1. Create Stock item
    s_res = client.post(
        "/api/stock",
        json={
            "name": "Teak Wood Plank",
            "stock_quantity": 10.0,
            "unit": "Cft",
            "category": "Wood Material",
            "tally_parent": "Wood Department",
            "valuation_rate": 2000.0,
        },
    )
    assert s_res.status_code == 201

    # 2. Create PO (push_to_tally=False in offline test)
    po_res = client.post(
        "/api/purchase-orders",
        json={
            "supplier_name": "Sharma Timber Traders",
            "gst_percent": 18.0,
            "push_to_tally": False,
            "items": [
                {"item_name": "Teak Wood Plank", "quantity": 10, "unit": "Cft", "rate": 2200.0}
            ],
        },
    )
    assert po_res.status_code == 201
    po_data = po_res.json()
    assert po_data["grand_total"] == 25960.0  # 22000 + 18% GST

    # 3. Create PI
    pi_res = client.post(
        "/api/proforma",
        json={
            "customer_name": "Design Studio Jaipur",
            "packing_charges": 500,
            "gst_percent": 18.0,
            "advance_amount": 5000,
            "items": [
                {"product_name": "Teak Dining Chair", "quantity": 2, "unit": "pcs", "rate": 8000.0}
            ],
        },
    )
    assert pi_res.status_code == 201
    pi_data = pi_res.json()
    assert pi_data["subtotal"] == 16500.0
    assert pi_data["grand_total"] == 19470.0
    assert pi_data["balance_due"] == 14470.0

    # 4. Save Invoice linked to PO -> updates PO status & weighted avg stock rate!
    inv_res = client.post(
        "/api/invoices",
        json={
            "invoice_number": "INV-9001",
            "vendor_name": "Sharma Timber Traders",
            "po_id": po_data["id"],
            "stock_group": "Wood Department",
            "subtotal": 22000.0,
            "gst_amount": 3960.0,
            "total_amount": 25960.0,
            "update_stock": True,
            "push_to_tally": False,
            "items": [
                {"item_name": "Teak Wood Plank", "quantity": 10, "unit": "Cft", "rate": 2200.0, "total": 22000.0}
            ],
        },
    )
    assert inv_res.status_code == 201
    assert inv_res.json()["po_number"] == po_data["po_number"]

    # Check weighted avg stock: (10*2000 + 10*2200)/20 = 2100.0
    stock_list = client.get("/api/stock?search=Teak").json()["items"]
    assert stock_list[0]["stock_quantity"] == 20.0
    assert stock_list[0]["valuation_rate"] == 2100.0

    # 5. Create Product BOM & verify Material + Total Product Costing
    bom_res = client.post(
        "/api/boms",
        json={
            "product_name": "Teak Dining Chair",
            "base_quantity": 1,
            "base_unit": "pcs",
            "labour_cost": 1200.0,
            "packing_cost": 300.0,
            "overhead_percent": 10.0,
            "target_margin_percent": 25.0,
            "components": [
                {"item_name": "Teak Wood Plank", "quantity": 2.0, "unit": "Cft", "wastage_percent": 10.0}
            ],
        },
    )
    assert bom_res.status_code == 201
    cost = bom_res.json()
    # Effective qty = 2 * 1.1 = 2.2 Cft * 2100 = 4620 material cost
    assert cost["material_cost"] == 4620.0
    # Direct cost = 4620 + 1200 + 300 = 6120; Overhead 10% = 612; Total = 6732
    assert cost["direct_cost"] == 6120.0
    assert cost["overhead_amount"] == 612.0
    assert cost["total_cost"] == 6732.0
    assert cost["unit_cost"] == 6732.0
