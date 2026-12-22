import uuid
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class TallyConfig(Base):
    __tablename__ = "tally_config"

    id = Column(Integer, primary_key=True, default=1)
    tally_url = Column(String(500), nullable=False, default="http://127.0.0.1:9000")
    tally_company = Column(String(255), nullable=False, default="")
    purchase_ledger = Column(String(255), nullable=False, default="Purchase Ledger")
    sales_ledger = Column(String(255), nullable=False, default="Sales")
    company_state_code = Column(String(10), nullable=False, default="08")
    cgst_ledger = Column(String(255), nullable=False, default="CGST")
    sgst_ledger = Column(String(255), nullable=False, default="SGST")
    igst_ledger = Column(String(255), nullable=False, default="IGST")
    freight_ledger = Column(String(255), nullable=False, default="Freight Charges")
    packing_ledger = Column(String(255), nullable=False, default="Packing Charges")
    other_ledger = Column(String(255), nullable=False, default="Other Charges")
    round_off_ledger = Column(String(255), nullable=False, default="Round Off")
    gemini_api_key = Column(String(500), nullable=True, default="")
    enabled_tabs = Column(Text, nullable=True, default="")
    tally_exe_path = Column(String(500), nullable=True, default="")
    tally_data_path = Column(String(500), nullable=True, default="")
    tally_username = Column(String(150), nullable=True, default="")
    tally_password = Column(String(150), nullable=True, default="")
    tally_auto_launch = Column(Boolean, nullable=False, default=False)
    auto_sync_enabled = Column(Boolean, nullable=False, default=False)
    auto_sync_interval_minutes = Column(Integer, nullable=False, default=15)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(255), unique=True, nullable=False, index=True)
    gstin = Column(String(50), nullable=True, default="")
    state = Column(String(100), nullable=True, default="")
    address = Column(Text, nullable=True, default="")
    phone = Column(String(50), nullable=True, default="")
    email = Column(String(150), nullable=True, default="")
    payment_terms = Column(String(255), nullable=True, default="")
    tally_synced = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(255), unique=True, nullable=False, index=True)
    gstin = Column(String(50), nullable=True, default="")
    state = Column(String(100), nullable=True, default="")
    address = Column(Text, nullable=True, default="")
    phone = Column(String(50), nullable=True, default="")
    email = Column(String(150), nullable=True, default="")
    payment_terms = Column(String(255), nullable=True, default="")
    tally_synced = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class StockItem(Base):
    __tablename__ = "stock_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(255), unique=True, nullable=False, index=True)
    stock_quantity = Column(Float, nullable=False, default=0.0)
    unit = Column(String(50), nullable=False, default="pcs")
    category = Column(String(100), nullable=False, default="Material")
    tally_parent = Column(String(100), nullable=False, default="STORE")
    valuation_rate = Column(Float, nullable=False, default=0.0)
    min_stock_level = Column(Float, nullable=False, default=0.0)
    rate_source = Column(String(255), nullable=True, default="Manual")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    stock_item_id = Column(String(36), ForeignKey("stock_items.id", ondelete="SET NULL"), nullable=True)
    item_name = Column(String(255), nullable=False, index=True)
    movement_type = Column(String(50), nullable=False)  # IN, OUT, ADJUST, TALLY_SYNC, PRODUCTION
    quantity = Column(Float, nullable=False, default=0.0)
    unit = Column(String(50), nullable=False, default="pcs")
    rate = Column(Float, nullable=False, default=0.0)
    reference_type = Column(String(50), nullable=True)  # PO, INVOICE, PRODUCTION, MANUAL
    reference_no = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    po_number = Column(String(100), unique=True, nullable=False, index=True)
    po_date = Column(String(20), nullable=False)
    supplier_name = Column(String(255), nullable=False)
    supplier_gst = Column(String(50), nullable=True, default="")
    supplier_address = Column(Text, nullable=True, default="")
    supplier_phone = Column(String(50), nullable=True, default="")
    supplier_state = Column(String(100), nullable=True, default="")
    ordered_for = Column(String(255), nullable=True, default="")
    delivery_terms = Column(String(255), nullable=True, default="")
    payment_terms = Column(String(255), nullable=True, default="")
    remarks = Column(Text, nullable=True, default="")
    gst_percent = Column(Float, nullable=False, default=18.0)
    gst_type = Column(String(20), nullable=False, default="CGST_SGST")  # CGST_SGST, IGST, NONE
    cgst_amount = Column(Float, nullable=False, default=0.0)
    sgst_amount = Column(Float, nullable=False, default=0.0)
    igst_amount = Column(Float, nullable=False, default=0.0)
    freight_charges = Column(Float, nullable=False, default=0.0)
    packing_charges = Column(Float, nullable=False, default=0.0)
    other_charges = Column(Float, nullable=False, default=0.0)
    other_charges_label = Column(String(100), nullable=True, default="")
    round_off = Column(Float, nullable=False, default=0.0)
    subtotal = Column(Float, nullable=False, default=0.0)
    gst_amount = Column(Float, nullable=False, default=0.0)
    grand_total = Column(Float, nullable=False, default=0.0)
    status = Column(String(50), nullable=False, default="OPEN")  # OPEN, PARTIAL, RECEIVED, CLOSED
    voucher_type = Column(String(100), nullable=False, default="Purchase Order (PART)")
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_voucher_number = Column(String(100), nullable=True)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    items = relationship("PurchaseOrderItem", back_populates="po", cascade="all, delete-orphan")


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    po_id = Column(String(36), ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False)
    item_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True, default="")
    quantity = Column(Float, nullable=False, default=1.0)
    received_quantity = Column(Float, nullable=False, default=0.0)
    unit = Column(String(50), nullable=False, default="pcs")
    rate = Column(Float, nullable=False, default=0.0)
    gst_percent = Column(Float, nullable=False, default=18.0)
    amount = Column(Float, nullable=False, default=0.0)

    po = relationship("PurchaseOrder", back_populates="items")


class ProformaInvoice(Base):
    __tablename__ = "proforma_invoices"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    pi_number = Column(String(100), unique=True, nullable=False, index=True)
    pi_date = Column(String(20), nullable=False)
    customer_name = Column(String(255), nullable=False)
    customer_gst = Column(String(50), nullable=True, default="")
    customer_address = Column(Text, nullable=True, default="")
    customer_phone = Column(String(50), nullable=True, default="")
    customer_email = Column(String(150), nullable=True, default="")
    packing_charges = Column(Float, nullable=False, default=0.0)
    freight_charges = Column(Float, nullable=False, default=0.0)
    installation_charges = Column(Float, nullable=False, default=0.0)
    gst_percent = Column(Float, nullable=False, default=18.0)
    round_off = Column(Float, nullable=False, default=0.0)
    advance_amount = Column(Float, nullable=False, default=0.0)
    subtotal = Column(Float, nullable=False, default=0.0)
    gst_amount = Column(Float, nullable=False, default=0.0)
    grand_total = Column(Float, nullable=False, default=0.0)
    balance_due = Column(Float, nullable=False, default=0.0)
    notes = Column(Text, nullable=True, default="")
    status = Column(String(50), nullable=False, default="DRAFT")  # DRAFT, SENT, APPROVED, CONVERTED
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_voucher_number = Column(String(100), nullable=True)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    items = relationship("ProformaInvoiceItem", back_populates="pi", cascade="all, delete-orphan")


class ProformaInvoiceItem(Base):
    __tablename__ = "proforma_invoice_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    pi_id = Column(String(36), ForeignKey("proforma_invoices.id", ondelete="CASCADE"), nullable=False)
    product_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True, default="")
    hsn_code = Column(String(50), nullable=True, default="")
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(50), nullable=False, default="pcs")
    rate = Column(Float, nullable=False, default=0.0)
    amount = Column(Float, nullable=False, default=0.0)

    pi = relationship("ProformaInvoice", back_populates="items")


class ProductBom(Base):
    __tablename__ = "product_boms"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    product_name = Column(String(255), unique=True, nullable=False, index=True)
    bom_name = Column(String(255), nullable=False, default="Standard BOM")
    base_quantity = Column(Float, nullable=False, default=1.0)
    base_unit = Column(String(50), nullable=False, default="pcs")
    parent_group = Column(String(100), nullable=False, default="Finished Goods")
    labour_cost = Column(Float, nullable=False, default=0.0)
    packing_cost = Column(Float, nullable=False, default=0.0)
    other_cost = Column(Float, nullable=False, default=0.0)
    overhead_percent = Column(Float, nullable=False, default=10.0)
    target_margin_percent = Column(Float, nullable=False, default=20.0)
    source = Column(String(50), nullable=False, default="MANUAL")  # MANUAL, TALLY
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    components = relationship("ProductBomComponent", back_populates="bom", cascade="all, delete-orphan")


class ProductBomComponent(Base):
    __tablename__ = "product_bom_components"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    bom_id = Column(String(36), ForeignKey("product_boms.id", ondelete="CASCADE"), nullable=False)
    item_name = Column(String(255), nullable=False)
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(50), nullable=False, default="pcs")
    wastage_percent = Column(Float, nullable=False, default=0.0)
    department = Column(String(50), nullable=False, default="store")
    godown = Column(String(100), nullable=True, default="Store")

    bom = relationship("ProductBom", back_populates="components")


class ScannedInvoice(Base):
    __tablename__ = "scanned_invoices"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    invoice_number = Column(String(100), nullable=False, index=True)
    invoice_date = Column(String(20), nullable=False)
    vendor_name = Column(String(255), nullable=False)
    vendor_gst = Column(String(50), nullable=True, default="")
    po_id = Column(String(36), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True)
    po_number = Column(String(100), nullable=True, default="")
    stock_group = Column(String(100), nullable=False, default="STORE")
    gst_type = Column(String(20), nullable=False, default="CGST_SGST")  # CGST_SGST, IGST, NONE
    gst_percent = Column(Float, nullable=False, default=18.0)
    cgst_amount = Column(Float, nullable=False, default=0.0)
    sgst_amount = Column(Float, nullable=False, default=0.0)
    igst_amount = Column(Float, nullable=False, default=0.0)
    freight_charges = Column(Float, nullable=False, default=0.0)
    packing_charges = Column(Float, nullable=False, default=0.0)
    other_charges = Column(Float, nullable=False, default=0.0)
    other_charges_label = Column(String(100), nullable=True, default="")
    round_off = Column(Float, nullable=False, default=0.0)
    subtotal = Column(Float, nullable=False, default=0.0)
    gst_amount = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False, default=0.0)
    items_json = Column(Text, nullable=False, default="[]")
    file_path = Column(String(500), nullable=True)
    status = Column(String(50), nullable=False, default="SCANNED")  # SCANNED, VERIFIED, SYNCED_TO_TALLY
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class SalesOrder(Base):
    __tablename__ = "sales_orders"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    so_number = Column(String(100), unique=True, nullable=False, index=True)
    so_date = Column(String(20), nullable=False)
    delivery_date = Column(String(20), nullable=True, default="")
    customer_name = Column(String(255), nullable=False)
    customer_gst = Column(String(50), nullable=True, default="")
    remarks = Column(Text, nullable=True, default="")
    gst_percent = Column(Float, nullable=False, default=18.0)
    gst_type = Column(String(20), nullable=False, default="CGST_SGST")
    cgst_amount = Column(Float, nullable=False, default=0.0)
    sgst_amount = Column(Float, nullable=False, default=0.0)
    igst_amount = Column(Float, nullable=False, default=0.0)
    freight_charges = Column(Float, nullable=False, default=0.0)
    packing_charges = Column(Float, nullable=False, default=0.0)
    other_charges = Column(Float, nullable=False, default=0.0)
    other_charges_label = Column(String(100), nullable=True, default="")
    round_off = Column(Float, nullable=False, default=0.0)
    subtotal = Column(Float, nullable=False, default=0.0)
    gst_amount = Column(Float, nullable=False, default=0.0)
    grand_total = Column(Float, nullable=False, default=0.0)
    status = Column(String(50), nullable=False, default="OPEN")  # OPEN, INVOICED, CLOSED
    voucher_type = Column(String(100), nullable=False, default="Sales Order")
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_voucher_number = Column(String(100), nullable=True)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    items = relationship("SalesOrderItem", back_populates="so", cascade="all, delete-orphan")


class SalesOrderItem(Base):
    __tablename__ = "sales_order_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    so_id = Column(String(36), ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    item_name = Column(String(255), nullable=False)
    hsn_code = Column(String(50), nullable=True, default="")
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(50), nullable=False, default="pcs")
    rate = Column(Float, nullable=False, default=0.0)
    gst_percent = Column(Float, nullable=False, default=18.0)
    amount = Column(Float, nullable=False, default=0.0)

    so = relationship("SalesOrder", back_populates="items")


class SalesInvoice(Base):
    __tablename__ = "sales_invoices"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    invoice_number = Column(String(100), unique=True, nullable=False, index=True)
    invoice_date = Column(String(20), nullable=False)
    customer_name = Column(String(255), nullable=False)
    customer_gst = Column(String(50), nullable=True, default="")
    so_id = Column(String(36), ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True)
    so_number = Column(String(100), nullable=True, default="")
    pi_id = Column(String(36), ForeignKey("proforma_invoices.id", ondelete="SET NULL"), nullable=True)
    pi_number = Column(String(100), nullable=True, default="")
    remarks = Column(Text, nullable=True, default="")
    gst_percent = Column(Float, nullable=False, default=18.0)
    gst_type = Column(String(20), nullable=False, default="CGST_SGST")
    cgst_amount = Column(Float, nullable=False, default=0.0)
    sgst_amount = Column(Float, nullable=False, default=0.0)
    igst_amount = Column(Float, nullable=False, default=0.0)
    freight_charges = Column(Float, nullable=False, default=0.0)
    packing_charges = Column(Float, nullable=False, default=0.0)
    other_charges = Column(Float, nullable=False, default=0.0)
    other_charges_label = Column(String(100), nullable=True, default="")
    round_off = Column(Float, nullable=False, default=0.0)
    subtotal = Column(Float, nullable=False, default=0.0)
    gst_amount = Column(Float, nullable=False, default=0.0)
    grand_total = Column(Float, nullable=False, default=0.0)
    status = Column(String(50), nullable=False, default="ISSUED")
    voucher_type = Column(String(100), nullable=False, default="Sales")
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_voucher_number = Column(String(100), nullable=True)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    items = relationship("SalesInvoiceItem", back_populates="invoice", cascade="all, delete-orphan")


class SalesInvoiceItem(Base):
    __tablename__ = "sales_invoice_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    invoice_id = Column(String(36), ForeignKey("sales_invoices.id", ondelete="CASCADE"), nullable=False)
    item_name = Column(String(255), nullable=False)
    hsn_code = Column(String(50), nullable=True, default="")
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(50), nullable=False, default="pcs")
    rate = Column(Float, nullable=False, default=0.0)
    gst_percent = Column(Float, nullable=False, default=18.0)
    amount = Column(Float, nullable=False, default=0.0)

    invoice = relationship("SalesInvoice", back_populates="items")


class PaymentReceipt(Base):
    __tablename__ = "payment_receipts"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    voucher_number = Column(String(100), unique=True, nullable=False, index=True)
    voucher_date = Column(String(20), nullable=False)
    voucher_type = Column(String(30), nullable=False, default="PAYMENT")  # PAYMENT | RECEIPT
    party_name = Column(String(255), nullable=False)
    party_type = Column(String(30), nullable=False, default="Vendor")  # Vendor | Customer
    payment_mode = Column(String(50), nullable=False, default="Bank")  # Cash, Bank, UPI, NEFT, Cheque
    bank_ledger = Column(String(255), nullable=False, default="Cash")
    amount = Column(Float, nullable=False, default=0.0)
    reference_no = Column(String(100), nullable=True, default="")
    narration = Column(Text, nullable=True, default="")
    tally_synced = Column(Boolean, nullable=False, default=False)
    tally_voucher_number = Column(String(100), nullable=True)
    tally_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
