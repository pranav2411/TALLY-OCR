import html
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from app.config import settings
from app.database import SessionLocal
from app.models import TallyConfig

logger = logging.getLogger("tally_service")
logger.setLevel(logging.INFO)

_supplier_cache = {"at": 0.0, "rows": []}
_customer_cache = {"at": 0.0, "rows": []}
_stock_cache = {"at": 0.0, "items": {}}
_po_cache = {"at": 0.0, "rows": []}
_tally_lock = threading.Lock()


def get_ledger_mapping_config(db=None) -> Dict[str, str]:
    defaults = {
        "sales_ledger": "Sales",
        "company_state_code": "08",
        "cgst_ledger": "CGST",
        "sgst_ledger": "SGST",
        "igst_ledger": "IGST",
        "freight_ledger": "Freight Charges",
        "packing_ledger": "Packing Charges",
        "other_ledger": "Other Charges",
        "round_off_ledger": "Round Off",
    }
    own_session = db is None
    session = SessionLocal() if own_session else db
    try:
        cfg = session.query(TallyConfig).filter(TallyConfig.id == 1).first()
        if cfg:
            for k in list(defaults.keys()):
                val = getattr(cfg, k, None)
                if val and str(val).strip():
                    defaults[k] = str(val).strip()
    except Exception:
        pass
    finally:
        if own_session:
            session.close()
    return defaults


def get_runtime_tally_config(db=None) -> Tuple[str, str, str, str]:
    """
    Returns (tally_url, tally_company, purchase_ledger, gemini_api_key)
    from DB TallyConfig if present, otherwise from .env settings.
    """
    own_session = db is None
    session = SessionLocal() if own_session else db
    try:
        cfg = session.query(TallyConfig).filter(TallyConfig.id == 1).first()
        if cfg:
            url = (cfg.tally_url or settings.TALLY_URL or "http://127.0.0.1:9000").strip().rstrip("/")
            if "localhost" in url:
                url = url.replace("localhost", "127.0.0.1")
            company = (cfg.tally_company or settings.TALLY_COMPANY or "").strip()
            ledger = (cfg.purchase_ledger or settings.TALLY_PURCHASE_LEDGER or "Purchase Ledger").strip()
            gemini_key = (cfg.gemini_api_key or settings.GEMINI_API_KEY or "").strip()
            return url, company, ledger, gemini_key
    except Exception as e:
        logger.debug(f"Could not read TallyConfig from DB, using .env: {e}")
    finally:
        if own_session:
            session.close()

    url = (settings.TALLY_URL or "http://127.0.0.1:9000").strip().rstrip("/")
    if "localhost" in url:
        url = url.replace("localhost", "127.0.0.1")
    return url, settings.TALLY_COMPANY, settings.TALLY_PURCHASE_LEDGER, settings.GEMINI_API_KEY


def xml_escape(text: str) -> str:
    if not text:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def clean_xml_text(s: str) -> str:
    if not s:
        return ""
    return (
        s.replace("&quot;", '"')
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&apos;", "'")
        .replace("&#10;", " ")
        .replace("&#13;", "")
        .strip()
    )


def normalize_tally_unit(raw_unit: str) -> str:
    if not raw_unit:
        return "pcs"
    u = str(raw_unit).strip().lower()
    if u in {"nos", "no", "no.", "pcs", "pc", "piece", "pieces", "each"}:
        return "pcs"
    if u in {"box", "boxes", "pkt", "pkts", "packet"}:
        return "Box"
    if u in {"kg", "kgs", "kilo", "kilogram"}:
        return "KG"
    if u in {"ltr", "liter", "liters", "litre"}:
        return "LTR"
    if u in {"mtr", "meter", "meters"}:
        return "Mtr"
    if u in {"sqft", "sq ft", "sft"}:
        return "Sqft"
    if u in {"cft", "cbm"}:
        return "Cft"
    if u in {"set", "sets", "pair", "pairs"}:
        return "Set"
    if u in {"roll", "rolls"}:
        return "Roll"
    return "pcs"


def parse_qty_and_unit(raw_str: str, default_unit: str = "pcs") -> Tuple[float, str]:
    if not raw_str:
        return 0.0, default_unit
    s = raw_str.strip().replace(",", "")
    num_m = re.search(r"([-+]?\d*\.?\d+)", s)
    qty = float(num_m.group(1)) if num_m else 0.0
    parts = s.split()
    unit = parts[-1].strip() if len(parts) >= 2 else default_unit
    return qty, unit


def send_tally_request(xml_content: str, timeout: int = 20, custom_url: Optional[str] = None) -> str:
    tally_url, _, _, _ = get_runtime_tally_config()
    target_url = (custom_url or tally_url).strip().rstrip("/")
    if "localhost" in target_url:
        target_url = target_url.replace("localhost", "127.0.0.1")

    req = urllib.request.Request(
        target_url,
        data=xml_content.encode("utf-8"),
        headers={
            "Content-Type": "text/xml;charset=utf-8",
            "Connection": "close",
            "User-Agent": "Tally-ERP/1.0",
        },
        method="POST",
    )
    with _tally_lock:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="ignore")
        finally:
            time.sleep(0.05)


def get_tally_status(custom_url: Optional[str] = None, custom_company: Optional[str] = None) -> dict:
    tally_url, tally_company, _, _ = get_runtime_tally_config()
    url_to_use = (custom_url or tally_url).strip().rstrip("/")
    company_to_use = (custom_company or tally_company).strip()

    xml_req = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>List of Companies</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="List of Companies" ISINITIALIZE="Yes">
            <TYPE>Company</TYPE>
            <FETCH>Name, StartingFrom, GUID</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    try:
        raw_xml = send_tally_request(xml_req, timeout=15, custom_url=url_to_use)
        companies = [clean_xml_text(m) for m in re.findall(r'<COMPANY NAME="([^"]+)"', raw_xml)]
        active_company = company_to_use if company_to_use in companies else (companies[0] if companies else company_to_use)
        return {
            "connected": True,
            "company": active_company,
            "companies": companies,
            "url": url_to_use,
            "status": "Online",
        }
    except Exception as e:
        logger.warning(f"Failed to connect to Tally on {url_to_use}: {e}")
        return {
            "connected": False,
            "company": company_to_use,
            "companies": [],
            "url": url_to_use,
            "status": f"Offline ({str(e)})",
        }


def fetch_tally_stock_items(limit: int = 25000) -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>StockList</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="StockList" ISINITIALIZE="Yes">
            <TYPE>StockItem</TYPE>
            <FETCH>Name, Parent, Category, BaseUnits, ClosingBalance, ClosingRate, ClosingValue</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=35)
    items = []
    stock_blocks = re.findall(r'<STOCKITEM NAME="([^"]+)"[^>]*>(.*?)</STOCKITEM>', raw_xml, re.DOTALL)
    for name, content in stock_blocks[:limit]:
        clean_name = clean_xml_text(name)
        parent_m = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
        parent_group = clean_xml_text(parent_m.group(1)) if parent_m else ""

        bal_m = re.search(r"<CLOSINGBALANCE[^>]*>([^<]+)</CLOSINGBALANCE>", content)
        qty = 0.0
        unit_from_bal = None
        if bal_m:
            qty, unit_from_bal = parse_qty_and_unit(bal_m.group(1), "")

        unit_m = re.search(r"<BASEUNITS>([^<]+)</BASEUNITS>", content)
        base_unit = clean_xml_text(unit_m.group(1)) if unit_m else ""
        unit = unit_from_bal or base_unit or "pcs"

        rate_m = re.search(r"<CLOSINGRATE[^>]*>([^<]+)</CLOSINGRATE>", content)
        rate = 0.0
        if rate_m:
            raw_rate = rate_m.group(1).strip().replace(",", "")
            num_r = re.search(r"([-+]?\d*\.?\d+)", raw_rate)
            if num_r:
                try:
                    rate = float(num_r.group(1))
                except ValueError:
                    rate = 0.0

        cat_m = re.search(r"<CATEGORY[^>]*>([^<]+)</CATEGORY>", content)
        raw_cat = clean_xml_text(cat_m.group(1)) if cat_m else ""
        cat_clean = "" if (not raw_cat or "not applicable" in raw_cat.lower() or "&#4;" in raw_cat) else raw_cat

        items.append(
            {
                "name": clean_name,
                "parent_group": parent_group or "STORE",
                "category": cat_clean or parent_group or "Material",
                "stock_quantity": qty,
                "unit": unit,
                "rate": rate,
            }
        )
    return items


def fetch_tally_ledgers(limit: int = 5000) -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>LedgerList</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="LedgerList" ISINITIALIZE="Yes">
            <TYPE>Ledger</TYPE>
            <FETCH>Name, Parent, ClosingBalance</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=20)
    ledgers = []
    blocks = re.findall(r'<LEDGER NAME="([^"]+)"[^>]*>(.*?)</LEDGER>', raw_xml, re.DOTALL)
    for name, content in blocks[:limit]:
        parent_m = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
        bal_m = re.search(r"<CLOSINGBALANCE[^>]*>([^<]+)</CLOSINGBALANCE>", content)
        bal = 0.0
        if bal_m:
            try:
                bal = float(bal_m.group(1).strip().replace(",", ""))
            except ValueError:
                bal = 0.0
        ledgers.append(
            {
                "name": clean_xml_text(name),
                "parent": clean_xml_text(parent_m.group(1)) if parent_m else "",
                "closing_balance": bal,
            }
        )
    return ledgers


def _fetch_tally_parties(child_of: str) -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>PartyList</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="PartyList" ISINITIALIZE="Yes">
            <TYPE>Ledger</TYPE>
            <CHILDOF>{xml_escape(child_of)}</CHILDOF>
            <BELONGSTO>Yes</BELONGSTO>
            <FETCH>Name, Parent, GUID, PartyGSTIN, StateName, LedgerPhone, LedgerMobile, Email, EmailCC, LedgerEmail, EmailID, IncomeTaxNumber, Address, LedgerMailingDetails.List</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=20)
    rows = []
    blocks = re.findall(r'<LEDGER NAME="([^"]+)"[^>]*>(.*?)</LEDGER>', raw_xml, re.DOTALL)
    for name, content in blocks:
        gst_m = re.search(r"<PARTYGSTIN[^>]*>([^<]+)</PARTYGSTIN>", content)
        state_m = re.search(r"<STATENAME[^>]*>([^<]+)</STATENAME>", content)
        phone_m = re.search(r"<LEDGERMOBILE[^>]*>([^<]+)</LEDGERMOBILE>", content) or re.search(
            r"<LEDGERPHONE[^>]*>([^<]+)</LEDGERPHONE>", content
        )
        email_m = (
            re.search(r"<EMAIL[^>]*>([^<]+)</EMAIL>", content)
            or re.search(r"<LEDGEREMAIL[^>]*>([^<]+)</LEDGEREMAIL>", content)
            or re.search(r"<EMAILID[^>]*>([^<]+)</EMAILID>", content)
            or re.search(r"<EMAILCC[^>]*>([^<]+)</EMAILCC>", content)
            or re.search(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", content)
        )
        guid_m = re.search(r"<GUID[^>]*>([^<]+)</GUID>", content)
        addr_lines = [clean_xml_text(a) for a in re.findall(r"<ADDRESS[^>]*>([^<]+)</ADDRESS>", content)]
        rows.append(
            {
                "name": clean_xml_text(name),
                "gst": clean_xml_text(gst_m.group(1)) if gst_m else "",
                "state": clean_xml_text(state_m.group(1)) if state_m else "",
                "phone": clean_xml_text(phone_m.group(1)) if phone_m else "",
                "email": clean_xml_text(email_m.group(1)) if email_m else "",
                "address": ", ".join(a for a in addr_lines if a),
                "tally_guid": clean_xml_text(guid_m.group(1)) if guid_m else "",
            }
        )
    return rows


def fetch_tally_suppliers(refresh: bool = False) -> List[dict]:
    now = time.time()
    if not refresh and _supplier_cache["rows"] and (now - _supplier_cache["at"] < 120):
        return _supplier_cache["rows"]
    rows = _fetch_tally_parties("Sundry Creditors")
    _supplier_cache["at"] = now
    _supplier_cache["rows"] = rows
    return rows


def fetch_tally_customers(refresh: bool = False) -> List[dict]:
    now = time.time()
    if not refresh and _customer_cache["rows"] and (now - _customer_cache["at"] < 120):
        return _customer_cache["rows"]
    rows = _fetch_tally_parties("Sundry Debtors")
    _customer_cache["at"] = now
    _customer_cache["rows"] = rows
    return rows


def fetch_tally_po_voucher_types() -> List[str]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>VTCol</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="VTCol" ISINITIALIZE="Yes">
            <TYPE>VoucherType</TYPE>
            <FETCH>Name, Parent</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=15)
    names = [clean_xml_text(m.group(1)) for m in re.finditer(r'<VOUCHERTYPE NAME="([^"]+)"', raw_xml)]
    return [n for n in names if "purchase order" in n.lower()]


def fetch_tally_sales_voucher_types() -> List[str]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>SalesVTCol</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="SalesVTCol" ISINITIALIZE="Yes">
            <TYPE>VoucherType</TYPE>
            <FETCH>Name, Parent</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=15)
    blocks = re.findall(r'<VOUCHERTYPE NAME="([^"]+)"[^>]*>(.*?)</VOUCHERTYPE>', raw_xml, re.DOTALL)
    out = []
    for name, content in blocks:
        cname = clean_xml_text(name)
        pm = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
        parent = clean_xml_text(pm.group(1)).lower() if pm else ""
        if parent in {"sales", "sales order"} or "sales" in cname.lower():
            if cname not in out:
                out.append(cname)
    return out


def create_tally_ledger(
    name: str,
    parent_group: str = "Sundry Creditors",
    gstin: str = "",
    state: str = "",
    address: str = "",
    phone: str = "",
    email: str = "",
) -> bool:
    _, company_name, _, _ = get_runtime_tally_config()
    escaped_name = xml_escape(name)
    escaped_parent = xml_escape(parent_group)
    is_billwise = "<ISBILLWISEON>Yes</ISBILLWISEON>" if "creditor" in parent_group.lower() or "debtor" in parent_group.lower() else ""
    extra_fields = []
    if gstin:
        extra_fields.append(f"<PARTYGSTIN>{xml_escape(gstin)}</PARTYGSTIN>")
        extra_fields.append("<GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE>")
    if state:
        extra_fields.append(f"<LEDSTATENAME>{xml_escape(state)}</LEDSTATENAME>")
        extra_fields.append(f"<STATENAME>{xml_escape(state)}</STATENAME>")
    if phone:
        extra_fields.append(f"<LEDGERMOBILE>{xml_escape(phone)}</LEDGERMOBILE>")
    if email:
        extra_fields.append(f"<EMAIL>{xml_escape(email)}</EMAIL>")
    if address:
        extra_fields.append(f"<ADDRESS.LIST><ADDRESS>{xml_escape(address)}</ADDRESS></ADDRESS.LIST>")

    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>All Masters</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <LEDGER NAME="{escaped_name}" ACTION="Create">
          <NAME.LIST><NAME>{escaped_name}</NAME></NAME.LIST>
          <PARENT>{escaped_parent}</PARENT>
          {is_billwise}
          {"".join(extra_fields)}
        </LEDGER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""
    res = send_tally_request(xml_req, timeout=15)
    if "<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res or "already exists" in res.lower():
        _supplier_cache["at"] = 0.0
        _customer_cache["at"] = 0.0
        return True
    return False


def create_tally_stock_item(name: str, unit: str = "pcs", parent_group: str = "STORE") -> bool:
    _, company_name, _, _ = get_runtime_tally_config()
    escaped_name = xml_escape(name)
    norm_unit = normalize_tally_unit(unit)
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>All Masters</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <STOCKGROUP NAME="{xml_escape(parent_group)}" ACTION="Create">
          <NAME>{xml_escape(parent_group)}</NAME>
        </STOCKGROUP>
      </TALLYMESSAGE>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <STOCKITEM NAME="{escaped_name}" ACTION="Create">
          <NAME.LIST><NAME>{escaped_name}</NAME></NAME.LIST>
          <PARENT>{xml_escape(parent_group)}</PARENT>
          <BASEUNITS>{xml_escape(norm_unit)}</BASEUNITS>
          <GSTAPPLICABLE>&#4; Applicable</GSTAPPLICABLE>
          <GSTTYPEOFSUPPLY>Goods</GSTTYPEOFSUPPLY>
          <SRCOFGSTDETAILS>As per Company/Stock Group</SRCOFGSTDETAILS>
        </STOCKITEM>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""
    res = send_tally_request(xml_req, timeout=15)
    return "<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res or "already exists" in res.lower()


def fetch_tally_boms(limit: int = 10000) -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>BOMList</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="BOMList" ISINITIALIZE="Yes">
            <TYPE>StockItem</TYPE>
            <FETCH>Name, Parent, BaseUnits, MultiComponentList.*</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=35)
    stock_blocks = re.findall(r'<STOCKITEM [^>]*NAME="([^"]+)"[^>]*>(.*?)</STOCKITEM>', raw_xml, re.DOTALL)
    boms = []
    for name, content in stock_blocks[:limit]:
        if "<COMPONENTLISTNAME>" not in content:
            continue
        clean_prod = clean_xml_text(name)
        parent_m = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
        parent = clean_xml_text(parent_m.group(1)) if parent_m else "Finished Goods"

        bom_blocks = re.findall(r"<MULTICOMPONENTLIST\.LIST>(.*?)</MULTICOMPONENTLIST\.LIST>", content, re.DOTALL)
        for b_block in bom_blocks:
            name_m = re.search(r"<COMPONENTLISTNAME[^>]*>([^<]+)</COMPONENTLISTNAME>", b_block)
            if not name_m:
                continue
            bom_title = clean_xml_text(name_m.group(1))
            basic_m = re.search(r"<COMPONENTBASICQTY[^>]*>([^<]+)</COMPONENTBASICQTY>", b_block)
            base_qty, base_unit = parse_qty_and_unit(basic_m.group(1) if basic_m else "1 pcs", "pcs")

            components = []
            comp_blocks = re.findall(r"<MULTICOMPONENTITEMLIST\.LIST>(.*?)</MULTICOMPONENTITEMLIST\.LIST>", b_block, re.DOTALL)
            for c_block in comp_blocks:
                c_name_m = re.search(r"<STOCKITEMNAME[^>]*>([^<]+)</STOCKITEMNAME>", c_block)
                if not c_name_m:
                    continue
                c_name = clean_xml_text(c_name_m.group(1))
                c_qty_m = re.search(r"<ACTUALQTY[^>]*>([^<]+)</ACTUALQTY>", c_block)
                c_qty, c_unit = parse_qty_and_unit(c_qty_m.group(1) if c_qty_m else "1 pcs", "pcs")
                c_godown_m = re.search(r"<GODOWNNAME[^>]*>([^<]+)</GODOWNNAME>", c_block)
                godown = clean_xml_text(c_godown_m.group(1)) if c_godown_m else "Store"
                components.append(
                    {
                        "item_name": c_name,
                        "quantity": c_qty,
                        "unit": c_unit,
                        "godown": godown,
                    }
                )
            boms.append(
                {
                    "product_name": clean_prod,
                    "bom_name": bom_title,
                    "base_quantity": base_qty or 1.0,
                    "base_unit": base_unit,
                    "parent_group": parent,
                    "components": components,
                }
            )
    return boms


def fetch_tally_stock_groups() -> List[str]:
    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>SGCollection</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="SGCollection" ISINITIALIZE="Yes">
            <TYPE>StockGroup</TYPE>
            <FETCH>Name</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=15)
    names = [clean_xml_text(m.group(1)) for m in re.finditer(r'<STOCKGROUP NAME="([^"]+)"', raw_xml)]
    seen = []
    for n in names:
        if n and n not in seen:
            seen.append(n)
    return seen


def fetch_tally_purchase_orders(limit: int = 500, force_refresh: bool = False) -> List[dict]:
    now = time.time()
    if not force_refresh and _po_cache["rows"] and (now - _po_cache["at"] < 60):
        return _po_cache["rows"]

    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>POCollection</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="POCollection" ISINITIALIZE="Yes">
            <TYPE>Voucher</TYPE>
            <FILTERS>POFilter</FILTERS>
            <FETCH>VoucherNumber, Date, PartyLedgerName, Reference, Narration, AllInventoryEntries.*</FETCH>
          </COLLECTION>
          <SYSTEM TYPE="Formulae" NAME="POFilter">$VoucherTypeName Contains "Purchase Order"</SYSTEM>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw_xml = send_tally_request(xml_req, timeout=25)
    vouchers = re.findall(r"<VOUCHER\s[^>]*>(.*?)</VOUCHER>", raw_xml, re.DOTALL)
    pos = []
    for v in vouchers[:limit]:
        v_num_m = re.search(r"<VOUCHERNUMBER[^>]*>([^<]+)</VOUCHERNUMBER>", v)
        date_m = re.search(r"<DATE[^>]*>([^<]+)</DATE>", v)
        party_m = re.search(r"<PARTYLEDGERNAME[^>]*>([^<]+)</PARTYLEDGERNAME>", v)
        narr_m = re.search(r"<NARRATION[^>]*>([^<]+)</NARRATION>", v)

        inv_blocks = re.findall(r"<(?:ALL)?INVENTORYENTRIES\.LIST>(.*?)</(?:ALL)?INVENTORYENTRIES\.LIST>", v, re.DOTALL)
        items = []
        total_amt = 0.0
        for ib in inv_blocks:
            it_m = re.search(r"<STOCKITEMNAME[^>]*>([^<]+)</STOCKITEMNAME>", ib)
            qty_m = re.search(r"<ACTUALQTY[^>]*>([^<]+)</ACTUALQTY>", ib)
            amt_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", ib)
            rate_m = re.search(r"<RATE[^>]*>([^<]+)</RATE>", ib)
            qty, unit = parse_qty_and_unit(qty_m.group(1) if qty_m else "1 pcs")
            amt = _safe_float(amt_m.group(1)) if amt_m else 0.0
            rate = _safe_float(rate_m.group(1)) if rate_m else 0.0
            total_amt += amt
            items.append(
                {
                    "item_name": clean_xml_text(it_m.group(1)) if it_m else "Item",
                    "quantity": qty,
                    "unit": unit,
                    "rate": rate,
                    "amount": amt,
                }
            )
        pos.append(
            {
                "po_number": clean_xml_text(v_num_m.group(1)) if v_num_m else "",
                "po_date": clean_xml_text(date_m.group(1)) if date_m else "",
                "supplier_name": clean_xml_text(party_m.group(1)) if party_m else "",
                "narration": clean_xml_text(narr_m.group(1)) if narr_m else "",
                "total_amount": round(total_amt, 2),
                "items": items,
                "source": "TALLY",
            }
        )
    _po_cache["at"] = now
    _po_cache["rows"] = pos
    return pos


def create_tally_purchase_order(po_payload: dict) -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    po_number = str(po_payload.get("po_number") or "").strip()
    supplier_name = str(po_payload.get("supplier_name") or "").strip()
    if not po_number or not supplier_name:
        return {"success": False, "message": "PO Number and Supplier Name are required."}

    try:
        create_tally_ledger(supplier_name, parent_group="Sundry Creditors")
    except Exception as e:
        logger.warning(f"Supplier ledger ensure warning: {e}")

    raw_date = str(po_payload.get("po_date") or "").strip()
    try:
        date_str = datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%Y%m%d") if raw_date else datetime.now().strftime("%Y%m%d")
    except Exception:
        date_str = datetime.now().strftime("%Y%m%d")

    items = po_payload.get("items") or []
    if not items:
        return {"success": False, "message": "At least one item is required."}

    inventory_xml_list = []
    for it in items:
        it_name = str(it.get("item_name") or it.get("description") or "Item").strip()
        qty = float(it.get("quantity") or 1.0)
        unit = normalize_tally_unit(it.get("unit") or "pcs")
        rate = float(it.get("rate") or 0.0)
        amt = round(float(it.get("amount") or (qty * rate)), 2)

        try:
            create_tally_stock_item(it_name, unit=unit, parent_group="STORE")
        except Exception as e:
            logger.warning(f"Stock item ensure warning ({it_name}): {e}")

        inventory_xml_list.append(
            f"""<ALLINVENTORYENTRIES.LIST>
          <STOCKITEMNAME>{xml_escape(it_name)}</STOCKITEMNAME>
          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
          <RATE>{rate:g} / {xml_escape(unit)}</RATE>
          <AMOUNT>-{amt:g}</AMOUNT>
          <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
          <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          <BATCHALLOCATIONS.LIST>
            <GODOWNNAME>Store</GODOWNNAME>
            <BATCHNAME>Primary Batch</BATCHNAME>
            <AMOUNT>-{amt:g}</AMOUNT>
            <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
            <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          </BATCHALLOCATIONS.LIST>
          <ACCOUNTINGALLOCATIONS.LIST>
            <LEDGERNAME>Purchase</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <AMOUNT>-{amt:g}</AMOUNT>
          </ACCOUNTINGALLOCATIONS.LIST>
        </ALLINVENTORYENTRIES.LIST>"""
        )

    narration = f"PO: {po_number} | Ordered For: {po_payload.get('ordered_for') or '-'} | {po_payload.get('remarks') or ''}".strip()
    remote_id = f"TALLY-PO-{po_number}-{uuid.uuid4().hex[:8]}"
    po_vch_type = str(po_payload.get("voucher_type") or "").strip() or settings.TALLY_PO_VOUCHER_TYPE or "Purchase Order"
    lmap = get_ledger_mapping_config()

    extra_ledger_entries = []
    charge_ledgers = [
        (lmap["freight_ledger"], float(po_payload.get("freight_charges") or 0)),
        (lmap["packing_ledger"], float(po_payload.get("packing_charges") or 0)),
        (str(po_payload.get("other_charges_label") or "").strip() or lmap["other_ledger"], float(po_payload.get("other_charges") or 0)),
        (lmap["cgst_ledger"], float(po_payload.get("cgst_amount") or 0)),
        (lmap["sgst_ledger"], float(po_payload.get("sgst_amount") or 0)),
        (lmap["igst_ledger"], float(po_payload.get("igst_amount") or 0)),
    ]
    for ledger_name, ledger_amt in charge_ledgers:
        if ledger_amt > 0:
            extra_ledger_entries.append(
                f"""<LEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(ledger_name)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <AMOUNT>-{ledger_amt:g}</AMOUNT>
          </LEDGERENTRIES.LIST>"""
            )
    round_off = float(po_payload.get("round_off") or 0)
    if round_off != 0:
        is_pos = "Yes" if round_off > 0 else "No"
        amt_str = f"-{round_off:g}" if round_off > 0 else f"{abs(round_off):g}"
        extra_ledger_entries.append(
            f"""<LEDGERENTRIES.LIST>
            <LEDGERNAME>Round Off</LEDGERNAME>
            <ISDEEMEDPOSITIVE>{is_pos}</ISDEEMEDPOSITIVE>
            <AMOUNT>{amt_str}</AMOUNT>
          </LEDGERENTRIES.LIST>"""
        )

    envelope = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>All Masters</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER REMOTEID="{remote_id}" VCHTYPE="{xml_escape(po_vch_type)}" ACTION="Create">
          <DATE>{date_str}</DATE>
          <VOUCHERTYPENAME>{xml_escape(po_vch_type)}</VOUCHERTYPENAME>
          <VOUCHERNUMBER>{xml_escape(po_number)}</VOUCHERNUMBER>
          <PARTYLEDGERNAME>{xml_escape(supplier_name)}</PARTYLEDGERNAME>
          <BASICBASEPARTYNAME>{xml_escape(supplier_name)}</BASICBASEPARTYNAME>
          <REFERENCE>{xml_escape(po_number)}</REFERENCE>
          <NARRATION>{xml_escape(narration)}</NARRATION>
          {"".join(inventory_xml_list)}
          {"".join(extra_ledger_entries)}
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""

    try:
        res = send_tally_request(envelope, timeout=15)
        if ("<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res) and "<ERRORS>0</ERRORS>" in res:
            return {"success": True, "message": f"PO #{po_number} created in Tally Prime.", "tally_voucher_number": po_number}
        err_m = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res, re.DOTALL)
        err_msg = err_m.group(1).strip() if err_m else "Tally did not confirm PO creation."
        return {"success": False, "message": f"Tally Prime: {err_msg}"}
    except Exception as e:
        return {"success": False, "message": f"Tally connection error: {e}"}


def push_purchase_voucher_to_tally(
    date_str: str,
    invoice_number: str,
    vendor_name: str,
    amount: float,
    narration: str,
    items: Optional[List[dict]] = None,
    po_no: Optional[str] = None,
    stock_group: str = "STORE",
    extra_charges: Optional[dict] = None,
) -> dict:
    _, company_name, purchase_ledger, _ = get_runtime_tally_config()
    try:
        tally_date = datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%Y%m%d") if date_str else datetime.now().strftime("%Y%m%d")
    except Exception:
        tally_date = datetime.now().strftime("%Y%m%d")

    sg_clean = (stock_group or "").strip() or "STORE"
    sg_lower = sg_clean.lower()
    if "wood" in sg_lower:
        godown_name = "Wood Department"
    elif "part" in sg_lower:
        godown_name = "Parts"
    else:
        godown_name = "Store"

    try:
        create_tally_ledger(vendor_name or "Cash Vendor", "Sundry Creditors")
        create_tally_ledger(purchase_ledger or "Purchase Ledger", "Purchase Accounts")
    except Exception as e:
        logger.warning(f"Master ledger ensure warning: {e}")

    stock_map = {}
    try:
        stock_map = {str(s.get("name") or "").strip().lower(): s for s in fetch_tally_stock_items(limit=25000)}
    except Exception:
        pass

    effective_items = items or [
        {"item_name": "Raw Material / Store Item", "quantity": 1, "unit": "NOS", "rate": float(amount or 0), "total": float(amount or 0)}
    ]
    inventory_xml = []
    computed_total = 0.0
    for it in effective_items:
        it_name = str(it.get("item_name") or it.get("name") or "Store Item").strip()
        qty = float(it.get("quantity") or 1.0)
        existing_item = stock_map.get(it_name.lower())
        unit = ((existing_item.get("unit") or "").strip() if existing_item else "") or str(it.get("unit") or "").strip() or "NOS"
        rate = float(it.get("rate") or 0.0)
        line_total = round(float(it.get("total") or it.get("amount") or (qty * rate)), 2)
        if line_total <= 0 and rate > 0:
            line_total = round(qty * rate, 2)
        computed_total = round(computed_total + line_total, 2)

        if not existing_item:
            try:
                create_tally_stock_item(it_name, unit=unit, parent_group=sg_clean)
            except Exception as e:
                logger.warning(f"Stock item ensure warning ({it_name}): {e}")

        po_ref_xml = f"<BASICPURCHASEORDERNO>{xml_escape(po_no)}</BASICPURCHASEORDERNO>" if po_no else ""
        inventory_xml.append(
            f"""<ALLINVENTORYENTRIES.LIST>
          <STOCKITEMNAME>{xml_escape(it_name)}</STOCKITEMNAME>
          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
          <RATE>{rate:g} / {xml_escape(unit)}</RATE>
          <AMOUNT>-{line_total:g}</AMOUNT>
          <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
          <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          <BATCHALLOCATIONS.LIST>
            <GODOWNNAME>{xml_escape(godown_name)}</GODOWNNAME>
            <BATCHNAME>Primary Batch</BATCHNAME>
            {po_ref_xml}
            <AMOUNT>-{line_total:g}</AMOUNT>
            <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
            <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          </BATCHALLOCATIONS.LIST>
          <ACCOUNTINGALLOCATIONS.LIST>
            <LEDGERNAME>{xml_escape(purchase_ledger)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <AMOUNT>-{line_total:g}</AMOUNT>
          </ACCOUNTINGALLOCATIONS.LIST>
        </ALLINVENTORYENTRIES.LIST>"""
        )

    ec = extra_charges or {}
    lmap = get_ledger_mapping_config()
    extra_ledger_xml = []
    charge_ledgers = [
        (lmap["freight_ledger"], float(ec.get("freight_charges") or 0)),
        (lmap["packing_ledger"], float(ec.get("packing_charges") or 0)),
        (str(ec.get("other_charges_label") or "").strip() or lmap["other_ledger"], float(ec.get("other_charges") or 0)),
        (lmap["cgst_ledger"], float(ec.get("cgst_amount") or 0)),
        (lmap["sgst_ledger"], float(ec.get("sgst_amount") or 0)),
        (lmap["igst_ledger"], float(ec.get("igst_amount") or 0)),
    ]
    for ledger_name, ledger_amt in charge_ledgers:
        if ledger_amt > 0:
            extra_ledger_xml.append(
                f"""<ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(ledger_name)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <AMOUNT>-{ledger_amt:g}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>"""
            )
    round_off_val = float(ec.get("round_off") or 0)
    if round_off_val != 0:
        is_pos = "Yes" if round_off_val > 0 else "No"
        amt_str = f"-{round_off_val:g}" if round_off_val > 0 else f"{abs(round_off_val):g}"
        extra_ledger_xml.append(
            f"""<ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(lmap["round_off_ledger"])}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>{is_pos}</ISDEEMEDPOSITIVE>
            <AMOUNT>{amt_str}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>"""
        )

    final_amt = float(amount) if float(amount or 0) > 0 else computed_total
    full_narration = f"{narration} | PO Ref: {po_no}" if po_no else narration
    remote_id = f"TALLY-BILL-{invoice_number}-{uuid.uuid4().hex[:8]}"

    envelope = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER REMOTEID="{remote_id}" VCHTYPE="Purchase" ACTION="Create">
          <DATE>{tally_date}</DATE>
          <VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
          <VOUCHERNUMBER>{xml_escape(invoice_number)}</VOUCHERNUMBER>
          <REFERENCE>{xml_escape(invoice_number)}</REFERENCE>
          <PARTYLEDGERNAME>{xml_escape(vendor_name)}</PARTYLEDGERNAME>
          <BASICBASEPARTYNAME>{xml_escape(vendor_name)}</BASICBASEPARTYNAME>
          <NARRATION>{xml_escape(full_narration)}</NARRATION>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(vendor_name)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{final_amt:g}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>
          {"".join(extra_ledger_xml)}
          {"".join(inventory_xml)}
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""

    try:
        res = send_tally_request(envelope, timeout=20)
        if ("<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res) and "<ERRORS>0</ERRORS>" in res:
            return {"success": True, "message": f"Purchase Voucher #{invoice_number} pushed to Tally."}
        err_m = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res, re.DOTALL)
        err_msg = err_m.group(1).strip() if err_m else "Tally did not confirm Purchase Voucher."
        return {"success": False, "message": f"Tally Prime: {err_msg}"}
    except Exception as e:
        return {"success": False, "message": f"Tally connection error: {e}"}


def push_manufacturing_journal_to_tally(
    product_name: str,
    produced_qty: float,
    produced_unit: str,
    components: List[dict],
    date_str: Optional[str] = None,
    narration: str = "",
) -> dict:
    """
    Posts a Stock Journal voucher in Tally consuming raw materials and producing finished goods.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    try:
        tally_date = datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%Y%m%d") if date_str else datetime.now().strftime("%Y%m%d")
    except Exception:
        tally_date = datetime.now().strftime("%Y%m%d")

    p_unit = normalize_tally_unit(produced_unit or "pcs")
    try:
        create_tally_stock_item(product_name, unit=p_unit, parent_group="Finished Goods")
    except Exception:
        pass

    out_entries = []
    total_rm_value = 0.0
    for c in components:
        c_name = str(c.get("item_name") or "").strip()
        c_qty = float(c.get("quantity") or 0.0)
        c_unit = normalize_tally_unit(c.get("unit") or "pcs")
        c_rate = float(c.get("rate") or 0.0)
        c_amt = round(c_qty * c_rate, 2)
        total_rm_value += c_amt
        godown = str(c.get("godown") or "Store")
        out_entries.append(
            f"""<INVENTORYENTRIESOUT.LIST>
          <STOCKITEMNAME>{xml_escape(c_name)}</STOCKITEMNAME>
          <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
          <RATE>{c_rate:g} / {xml_escape(c_unit)}</RATE>
          <AMOUNT>{c_amt:g}</AMOUNT>
          <ACTUALQTY> {c_qty:g} {xml_escape(c_unit)}</ACTUALQTY>
          <BILLEDQTY> {c_qty:g} {xml_escape(c_unit)}</BILLEDQTY>
          <BATCHALLOCATIONS.LIST>
            <GODOWNNAME>{xml_escape(godown)}</GODOWNNAME>
            <BATCHNAME>Primary Batch</BATCHNAME>
            <AMOUNT>{c_amt:g}</AMOUNT>
            <ACTUALQTY> {c_qty:g} {xml_escape(c_unit)}</ACTUALQTY>
            <BILLEDQTY> {c_qty:g} {xml_escape(c_unit)}</BILLEDQTY>
          </BATCHALLOCATIONS.LIST>
        </INVENTORYENTRIESOUT.LIST>"""
        )

    eff_rate = round(total_rm_value / produced_qty, 2) if produced_qty > 0 else 0.0
    in_entry = f"""<INVENTORYENTRIESIN.LIST>
          <STOCKITEMNAME>{xml_escape(product_name)}</STOCKITEMNAME>
          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
          <RATE>{eff_rate:g} / {xml_escape(p_unit)}</RATE>
          <AMOUNT>-{total_rm_value:g}</AMOUNT>
          <ACTUALQTY> {produced_qty:g} {xml_escape(p_unit)}</ACTUALQTY>
          <BILLEDQTY> {produced_qty:g} {xml_escape(p_unit)}</BILLEDQTY>
          <BATCHALLOCATIONS.LIST>
            <GODOWNNAME>Store</GODOWNNAME>
            <BATCHNAME>Primary Batch</BATCHNAME>
            <AMOUNT>-{total_rm_value:g}</AMOUNT>
            <ACTUALQTY> {produced_qty:g} {xml_escape(p_unit)}</ACTUALQTY>
            <BILLEDQTY> {produced_qty:g} {xml_escape(p_unit)}</BILLEDQTY>
          </BATCHALLOCATIONS.LIST>
        </INVENTORYENTRIESIN.LIST>"""

    remote_id = f"TALLY-MFG-{uuid.uuid4().hex[:10]}"
    envelope = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER REMOTEID="{remote_id}" VCHTYPE="Stock Journal" ACTION="Create">
          <DATE>{tally_date}</DATE>
          <VOUCHERTYPENAME>Stock Journal</VOUCHERTYPENAME>
          <NARRATION>{xml_escape(narration or f"Production of {produced_qty} {p_unit} {product_name}")}</NARRATION>
          {"".join(out_entries)}
          {in_entry}
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""

    try:
        res = send_tally_request(envelope, timeout=20)
        if ("<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res) and "<ERRORS>0</ERRORS>" in res:
            return {"success": True, "message": f"Stock Journal for {product_name} posted to Tally."}
        err_m = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res, re.DOTALL)
        err_msg = err_m.group(1).strip() if err_m else "Tally did not confirm Stock Journal."
        return {"success": False, "message": f"Tally Prime: {err_msg}"}
    except Exception as e:
        return {"success": False, "message": f"Tally connection error: {e}"}


def push_sales_voucher_to_tally(pi_payload: dict) -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    lmap = get_ledger_mapping_config()
    pi_number = str(pi_payload.get("pi_number") or "").strip()
    customer_name = str(pi_payload.get("customer_name") or "").strip()
    if not pi_number or not customer_name:
        return {"success": False, "message": "PI Number and Customer Name are required."}

    try:
        create_tally_ledger(customer_name, parent_group="Sundry Debtors", gstin=str(pi_payload.get("customer_gst") or ""))
    except Exception as e:
        logger.warning(f"Customer ledger ensure warning: {e}")

    raw_date = str(pi_payload.get("pi_date") or "").strip()
    try:
        tally_date = datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%Y%m%d") if raw_date else datetime.now().strftime("%Y%m%d")
    except Exception:
        tally_date = datetime.now().strftime("%Y%m%d")

    sales_ledger = lmap["sales_ledger"]
    cgst_amt = round(float(pi_payload.get("cgst_amount") or 0), 2)
    sgst_amt = round(float(pi_payload.get("sgst_amount") or 0), 2)
    igst_amt = round(float(pi_payload.get("igst_amount") or 0), 2)
    if cgst_amt == 0 and sgst_amt == 0 and igst_amt == 0 and float(pi_payload.get("gst_amount") or 0) > 0:
        if str(pi_payload.get("gst_type") or "").upper() == "IGST":
            igst_amt = round(float(pi_payload.get("gst_amount") or 0), 2)
        else:
            cgst_amt = round(float(pi_payload.get("gst_amount") or 0) / 2.0, 2)
            sgst_amt = round(float(pi_payload.get("gst_amount") or 0) - cgst_amt, 2)

    charge_ledgers = [
        (lmap["packing_ledger"], round(float(pi_payload.get("packing_charges") or 0), 2)),
        (lmap["freight_ledger"], round(float(pi_payload.get("freight_charges") or 0), 2)),
        ("Installation Charges", round(float(pi_payload.get("installation_charges") or 0), 2)),
        (str(pi_payload.get("other_charges_label") or "").strip() or lmap["other_ledger"], round(float(pi_payload.get("other_charges") or 0), 2)),
        (lmap["cgst_ledger"], cgst_amt),
        (lmap["sgst_ledger"], sgst_amt),
        (lmap["igst_ledger"], igst_amt),
    ]
    ro_amt = round(float(pi_payload.get("round_off") or 0), 2)

    # Pre-check that all referenced ledgers exist in Tally so Tally doesn't drop them into Import Exceptions
    try:
        tally_ledgers_set = {str(l.get("name") or "").strip().lower() for l in fetch_tally_ledgers(limit=5000)}
        if tally_ledgers_set:
            required_ledgers = [sales_ledger] + [ln for ln, amt in charge_ledgers if amt > 0]
            if ro_amt != 0:
                required_ledgers.append(lmap["round_off_ledger"])
            missing = [ln for ln in required_ledgers if ln and ln.strip().lower() not in tally_ledgers_set]
            if missing:
                return {
                    "success": False,
                    "message": f"Missing Ledger(s) in Tally: {', '.join(missing)}. Open TALLY URL -> Tally Ledger Mapping and select your exact Tally ledger names.",
                }
    except Exception:
        pass

    stock_map = {}
    try:
        stock_map = {str(s.get("name") or "").strip().lower(): s for s in fetch_tally_stock_items(limit=25000)}
    except Exception:
        pass

    inventory_xml = []
    items_total = 0.0
    for it in pi_payload.get("items") or []:
        it_name = str(it.get("product_name") or it.get("item_name") or "Product").strip()
        qty = float(it.get("quantity") or 1.0)
        existing_item = stock_map.get(it_name.lower())
        unit = ((existing_item.get("unit") or "").strip() if existing_item else "") or str(it.get("unit") or "").strip() or "NOS"
        rate = float(it.get("rate") or 0.0)
        amt = round(float(it.get("amount") or (qty * rate)), 2)
        items_total = round(items_total + amt, 2)
        if not existing_item:
            try:
                create_tally_stock_item(it_name, unit=unit, parent_group="Primary")
            except Exception:
                pass
        inventory_xml.append(
            f"""<ALLINVENTORYENTRIES.LIST>
          <STOCKITEMNAME>{xml_escape(it_name)}</STOCKITEMNAME>
          <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
          <RATE>{rate:g} / {xml_escape(unit)}</RATE>
          <AMOUNT>{amt:g}</AMOUNT>
          <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
          <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          <BATCHALLOCATIONS.LIST>
            <GODOWNNAME>Main Location</GODOWNNAME>
            <BATCHNAME>Primary Batch</BATCHNAME>
            <AMOUNT>{amt:g}</AMOUNT>
            <ACTUALQTY> {qty:g} {xml_escape(unit)}</ACTUALQTY>
            <BILLEDQTY> {qty:g} {xml_escape(unit)}</BILLEDQTY>
          </BATCHALLOCATIONS.LIST>
          <ACCOUNTINGALLOCATIONS.LIST>
            <LEDGERNAME>{xml_escape(sales_ledger)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{amt:g}</AMOUNT>
          </ACCOUNTINGALLOCATIONS.LIST>
        </ALLINVENTORYENTRIES.LIST>"""
        )

    extra_xml = []
    extra_total = 0.0
    for lname, lamt in charge_ledgers:
        if lamt > 0:
            extra_total = round(extra_total + lamt, 2)
            extra_xml.append(
                f"""<LEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(lname)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <AMOUNT>{lamt:g}</AMOUNT>
          </LEDGERENTRIES.LIST>"""
            )
    if ro_amt != 0:
        is_pos = "No" if ro_amt > 0 else "Yes"
        amt_str = f"{ro_amt:g}" if ro_amt > 0 else f"-{abs(ro_amt):g}"
        extra_xml.append(
            f"""<LEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(lmap["round_off_ledger"])}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>{is_pos}</ISDEEMEDPOSITIVE>
            <AMOUNT>{amt_str}</AMOUNT>
          </LEDGERENTRIES.LIST>"""
        )

    grand_total = round(items_total + extra_total + ro_amt, 2)
    remote_id = str(pi_payload.get("remote_id") or "").strip() or f"TALLY-PI-{pi_number}-{uuid.uuid4().hex[:8]}"
    vch_action = "Alter" if str(pi_payload.get("action") or "").strip().lower() == "alter" else "Create"
    vch_type = str(pi_payload.get("voucher_type") or "Sales").strip() or "Sales"

    def _build_envelope(act: str) -> str:
        return f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER REMOTEID="{xml_escape(remote_id)}" VCHTYPE="{xml_escape(vch_type)}" ACTION="{act}" OBJVIEW="Invoice Voucher View">
          <DATE>{tally_date}</DATE>
          <VOUCHERTYPENAME>{xml_escape(vch_type)}</VOUCHERTYPENAME>
          <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>
          <ISINVOICE>Yes</ISINVOICE>
          <VOUCHERNUMBER>{xml_escape(pi_number)}</VOUCHERNUMBER>
          <REFERENCE>{xml_escape(pi_number)}</REFERENCE>
          <PARTYLEDGERNAME>{xml_escape(customer_name)}</PARTYLEDGERNAME>
          <PARTYNAME>{xml_escape(customer_name)}</PARTYNAME>
          <BASICBASEPARTYNAME>{xml_escape(customer_name)}</BASICBASEPARTYNAME>
          <NARRATION>Proforma/Sales {xml_escape(pi_number)} for {xml_escape(customer_name)}</NARRATION>
          <LEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(customer_name)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <ISPARTYLEDGER>Yes</ISPARTYLEDGER>
            <AMOUNT>-{grand_total:g}</AMOUNT>
          </LEDGERENTRIES.LIST>
          {"".join(extra_xml)}
          {"".join(inventory_xml)}
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""

    try:
        res = send_tally_request(_build_envelope(vch_action), timeout=20)
        if not _is_tally_import_success(res) and vch_action == "Alter":
            res = send_tally_request(_build_envelope("Create"), timeout=20)
        if _is_tally_import_success(res):
            return {"success": True, "message": f"{vch_type} #{pi_number} pushed to Tally.", "tally_voucher_number": pi_number}
        err_m = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res, re.DOTALL)
        if err_m:
            err_msg = html.unescape(err_m.group(1).strip())
        else:
            logger.warning(f"Tally {vch_type} push unexpected response: {res[:1200]}")
            compact_xml = re.sub(r"\s+", " ", (res or "")).strip()[:450]
            err_msg = f"Tally did not confirm {vch_type} creation. ({compact_xml or 'empty response'})"
        if "does not exist" in err_msg.lower():
            err_msg += " — Open TALLY URL -> Tally Ledger Mapping and select your exact ledger name from Tally."
        return {"success": False, "message": f"Tally Prime: {err_msg}"}
    except Exception as e:
        return {"success": False, "message": f"Tally connection error: {e}"}


def _is_tally_import_success(res: str) -> bool:
    if not res:
        return False
    if re.search(r"<LINEERROR>.*?</LINEERROR>", res, re.DOTALL):
        return False
    has_errors_zero = bool(re.search(r"<ERRORS>\s*0\s*</ERRORS>", res))
    has_created_or_altered = bool(re.search(r"<(?:CREATED|ALTERED)>\s*[1-9]\d*\s*</(?:CREATED|ALTERED)>", res))
    has_vch_id = bool(re.search(r"<LASTVCHID>\s*[1-9]\d*\s*</LASTVCHID>", res))
    if has_created_or_altered and (has_errors_zero or has_vch_id):
        return True
    if has_vch_id and not re.search(r"<ERRORS>\s*[1-9]\d*\s*</ERRORS>", res):
        return True
    return False


def _signed_float(raw: Optional[str]) -> float:
    if not raw:
        return 0.0
    s = clean_xml_text(str(raw)).replace(",", "")
    m = re.search(r"([-+]?\d*\.?\d+)", s)
    if not m:
        return 0.0
    try:
        return float(m.group(1))
    except ValueError:
        return 0.0


def _strip_nested_lists(xml_block: str) -> str:
    return re.sub(
        r"<(?:BATCHALLOCATIONS|ACCOUNTINGALLOCATIONS|BILLALLOCATIONS|CATEGORYALLOCATIONS|RATEDETAILS|COSTCENTREALLOCATIONS)\.LIST\b[^>]*>.*?</(?:BATCHALLOCATIONS|ACCOUNTINGALLOCATIONS|BILLALLOCATIONS|CATEGORYALLOCATIONS|RATEDETAILS|COSTCENTREALLOCATIONS)\.LIST>",
        "",
        xml_block,
        flags=re.DOTALL,
    )


def _safe_float(raw: Optional[str]) -> float:
    if not raw:
        return 0.0
    s = clean_xml_text(str(raw)).replace(",", "")
    m = re.search(r"([-+]?\d*\.?\d+)", s)
    if not m:
        return 0.0
    try:
        return abs(float(m.group(1)))
    except ValueError:
        return 0.0


def _tally_date_to_iso(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s


def _iso_to_tally_date(iso: Optional[str]) -> str:
    if not iso:
        return ""
    s = iso.strip().replace("-", "").replace("/", "")
    return s if len(s) == 8 and s.isdigit() else ""


def fetch_tally_vouchers(
    voucher_type_contains: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    limit: int = 500,
) -> List[dict]:
    """
    Generic Tally voucher exporter for Purchase, Sales, Purchase Order, Sales Order, etc.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    sv_from = _iso_to_tally_date(from_date) or "20200401"
    sv_to = _iso_to_tally_date(to_date) or "20300331"
    date_vars = f"\n        <SVFROMDATE>{sv_from}</SVFROMDATE>\n        <SVTODATE>{sv_to}</SVTODATE>"

    vt_low = voucher_type_contains.strip().lower()
    if vt_low == "sales":
        filter_formula = "$$IsSales:$VoucherTypeName"
    elif vt_low == "purchase":
        filter_formula = "$$IsPurchase:$VoucherTypeName"
    elif vt_low == "sales order":
        filter_formula = "$$IsSalesOrder:$VoucherTypeName"
    elif vt_low == "purchase order":
        filter_formula = "$$IsPurcOrder:$VoucherTypeName"
    elif vt_low == "payment":
        filter_formula = "$$IsPayment:$VoucherTypeName"
    elif vt_low == "receipt":
        filter_formula = "$$IsReceipt:$VoucherTypeName"
    else:
        filter_formula = f'$VoucherTypeName Contains "{xml_escape(voucher_type_contains)}"'

    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>DynamicVouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>{date_vars}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="DynamicVouchers" ISINITIALIZE="Yes">
            <TYPE>Voucher</TYPE>
            <FILTERS>VchFilter</FILTERS>
            <FETCH>VoucherNumber, Date, VoucherTypeName, PartyLedgerName, PartyGSTIN, Reference, Narration, AllInventoryEntries.*, AllLedgerEntries.*</FETCH>
          </COLLECTION>
          <SYSTEM TYPE="Formulae" NAME="VchFilter">{filter_formula}</SYSTEM>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""

    raw_xml = send_tally_request(xml_req, timeout=30)
    vouchers = re.findall(r"<VOUCHER\b[^>]*>(.*?)</VOUCHER>", raw_xml, re.DOTALL)
    results: List[dict] = []
    for v in vouchers[:limit]:
        v_num_m = re.search(r"<VOUCHERNUMBER[^>]*>([^<]+)</VOUCHERNUMBER>", v)
        date_m = re.search(r"<DATE[^>]*>([^<]+)</DATE>", v)
        vtype_m = re.search(r"<VOUCHERTYPENAME[^>]*>([^<]+)</VOUCHERTYPENAME>", v)
        party_m = re.search(r"<PARTYLEDGERNAME[^>]*>([^<]+)</PARTYLEDGERNAME>", v)
        gstin_m = re.search(r"<PARTYGSTIN[^>]*>([^<]+)</PARTYGSTIN>", v)
        ref_m = re.search(r"<REFERENCE[^>]*>([^<]+)</REFERENCE>", v)
        narr_m = re.search(r"<NARRATION[^>]*>([^<]+)</NARRATION>", v)

        if re.search(r"<ISCANCELLED[^>]*>\s*Yes\s*</ISCANCELLED>", v, re.IGNORECASE):
            continue
        if re.search(r"<ISOPTIONAL[^>]*>\s*Yes\s*</ISOPTIONAL>", v, re.IGNORECASE):
            continue

        v_date_iso = _tally_date_to_iso(clean_xml_text(date_m.group(1)) if date_m else "")
        if from_date and v_date_iso and v_date_iso < from_date:
            continue
        if to_date and v_date_iso and v_date_iso > to_date:
            continue

        inv_blocks = re.findall(r"<ALLINVENTORYENTRIES\.LIST\b[^>]*>(.*?)</ALLINVENTORYENTRIES\.LIST>", v, re.DOTALL)
        if not inv_blocks:
            inv_blocks = re.findall(r"<INVENTORYENTRIES\.LIST\b[^>]*>(.*?)</INVENTORYENTRIES\.LIST>", v, re.DOTALL)
        items = []
        inv_subtotal = 0.0
        for ib in inv_blocks:
            ib_clean = _strip_nested_lists(ib)
            it_m = re.search(r"<STOCKITEMNAME[^>]*>([^<]+)</STOCKITEMNAME>", ib_clean)
            qty_m = re.search(r"<ACTUALQTY[^>]*>([^<]+)</ACTUALQTY>", ib_clean) or re.search(r"<BILLEDQTY[^>]*>([^<]+)</BILLEDQTY>", ib_clean)
            amt_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", ib_clean)
            rate_m = re.search(r"<RATE[^>]*>([^<]+)</RATE>", ib_clean)
            qty, unit = parse_qty_and_unit(qty_m.group(1) if qty_m else "1 pcs")
            amt = _safe_float(amt_m.group(1)) if amt_m else 0.0
            rate = _safe_float(rate_m.group(1)) if rate_m else 0.0
            inv_subtotal += amt
            items.append(
                {
                    "item_name": clean_xml_text(it_m.group(1)) if it_m else "Item",
                    "quantity": qty,
                    "unit": unit,
                    "rate": rate,
                    "amount": round(amt, 2),
                }
            )

        party_name = clean_xml_text(party_m.group(1)) if party_m else ""
        ledger_blocks = re.findall(r"<ALLLEDGERENTRIES\.LIST\b[^>]*>(.*?)</ALLLEDGERENTRIES\.LIST>", v, re.DOTALL)
        if not ledger_blocks:
            ledger_blocks = re.findall(r"<LEDGERENTRIES\.LIST\b[^>]*>(.*?)</LEDGERENTRIES\.LIST>", v, re.DOTALL)
        cgst_signed = sgst_signed = igst_signed = round_off_signed = 0.0
        party_total = 0.0
        service_items = []
        for lb in ledger_blocks:
            lb_clean = _strip_nested_lists(lb)
            lname_m = re.search(r"<LEDGERNAME[^>]*>([^<]+)</LEDGERNAME>", lb_clean)
            lamt_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", lb_clean)
            if not lname_m or not lamt_m:
                continue
            raw_lname = clean_xml_text(lname_m.group(1))
            lname = raw_lname.lower()
            s_amt = _signed_float(lamt_m.group(1))
            lamt = abs(s_amt)
            if party_name and lname == party_name.lower():
                party_total = max(party_total, lamt)
            elif "cgst" in lname:
                cgst_signed += s_amt
            elif "sgst" in lname:
                sgst_signed += s_amt
            elif "igst" in lname:
                igst_signed += s_amt
            elif "round" in lname:
                round_off_signed += s_amt
            elif lamt > 0:
                service_items.append(
                    {
                        "item_name": raw_lname,
                        "quantity": 1.0,
                        "unit": "Service",
                        "rate": round(lamt, 2),
                        "amount": round(lamt, 2),
                    }
                )

        cgst = abs(cgst_signed)
        sgst = abs(sgst_signed)
        igst = abs(igst_signed)
        round_off = round_off_signed if party_total == 0 else 0.0

        packing_charges = freight_charges = installation_charges = other_charges = 0.0
        other_labels = []
        if not items and service_items:
            items = service_items
            inv_subtotal = sum(si["amount"] for si in service_items)
        elif items and service_items:
            for si in service_items:
                sname = (si["item_name"] or "").strip()
                slow = sname.lower()
                amt = float(si["amount"] or 0)
                if abs(amt - inv_subtotal) < 0.01 and ("sales" in slow or "purchase" in slow):
                    continue
                if "pack" in slow and "service" not in slow:
                    packing_charges = round(packing_charges + amt, 2)
                elif ("freight" in slow or "fright" in slow or "cartage" in slow or "transport" in slow) and "service" not in slow and "repair" not in slow:
                    freight_charges = round(freight_charges + amt, 2)
                elif "install" in slow:
                    installation_charges = round(installation_charges + amt, 2)
                else:
                    other_charges = round(other_charges + amt, 2)
                    if sname and sname not in other_labels:
                        other_labels.append(sname)

        extra_total = round(packing_charges + freight_charges + installation_charges + other_charges, 2)
        gst_total = round(cgst + sgst + igst, 2)
        grand_total = round(party_total if party_total > 0 else (inv_subtotal + extra_total + gst_total + round_off), 2)
        subtotal = round(inv_subtotal if inv_subtotal > 0 else max(0.0, grand_total - extra_total - gst_total - round_off), 2)

        v_num_str = clean_xml_text(v_num_m.group(1)) if v_num_m else ""
        if not v_num_str and grand_total == 0:
            continue

        results.append(
            {
                "voucher_number": v_num_str,
                "date": v_date_iso,
                "voucher_type": clean_xml_text(vtype_m.group(1)) if vtype_m else voucher_type_contains,
                "party_name": party_name,
                "party_gstin": clean_xml_text(gstin_m.group(1)).strip() if gstin_m else "",
                "reference": clean_xml_text(ref_m.group(1)) if ref_m else "",
                "narration": clean_xml_text(narr_m.group(1)) if narr_m else "",
                "subtotal": subtotal,
                "packing_charges": packing_charges,
                "freight_charges": freight_charges,
                "installation_charges": installation_charges,
                "other_charges": other_charges,
                "other_charges_label": ", ".join(other_labels),
                "round_off": round(round_off, 2),
                "cgst_amount": round(cgst, 2),
                "sgst_amount": round(sgst, 2),
                "igst_amount": round(igst, 2),
                "gst_amount": gst_total,
                "grand_total": grand_total,
                "items": items,
            }
        )
    return results


def fetch_tally_outstanding(
    kind: str = "all",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> dict:
    """
    Fetches Sundry Debtors (Receivable = Dr balance) and Sundry Creditors (Payable = Cr balance)
    from Tally using CHILDOF + BELONGSTO (so sub-groups are included) and optional date range.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    sv_from = _iso_to_tally_date(from_date) if from_date else ""
    sv_to = _iso_to_tally_date(to_date) if to_date else ""
    date_vars = ""
    if sv_from:
        date_vars += f"\n        <SVFROMDATE>{sv_from}</SVFROMDATE>"
    if sv_to:
        date_vars += f"\n        <SVTODATE>{sv_to}</SVTODATE>"

    def _query_group(group_name: str) -> List[tuple]:
        xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>Outstanding_{xml_escape(group_name).replace(" ", "")}</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>{date_vars}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="Outstanding_{xml_escape(group_name).replace(" ", "")}" ISINITIALIZE="Yes">
            <TYPE>Ledger</TYPE>
            <CHILDOF>{xml_escape(group_name)}</CHILDOF>
            <BELONGSTO>Yes</BELONGSTO>
            <FETCH>Name, Parent, ClosingBalance, PartyGSTIN, LedgerMobile, LedgerPhone, Email, LedgerEmail, EmailID, EmailCC</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
        raw_xml = send_tally_request(xml_req, timeout=25)
        return re.findall(r'<LEDGER NAME="([^"]+)"[^>]*>(.*?)</LEDGER>', raw_xml, re.DOTALL)

    def _parse_bal(content: str) -> float:
        bal_m = re.search(r"<CLOSINGBALANCE[^>]*>([^<]+)</CLOSINGBALANCE>", content)
        if not bal_m:
            return 0.0
        raw_bal = clean_xml_text(bal_m.group(1)).replace(",", "")
        is_dr = "dr" in raw_bal.lower()
        is_cr = "cr" in raw_bal.lower()
        num_m = re.search(r"-?\d+(?:\.\d+)?", raw_bal)
        if not num_m:
            return 0.0
        try:
            val = float(num_m.group(0))
            if is_dr:
                return -abs(val)
            if is_cr:
                return abs(val)
            return val
        except ValueError:
            return 0.0

    def _extract_contact(content: str) -> Tuple[str, str]:
        pm = re.search(r"<LEDGERMOBILE[^>]*>([^<]+)</LEDGERMOBILE>", content) or re.search(
            r"<LEDGERPHONE[^>]*>([^<]+)</LEDGERPHONE>", content
        )
        em = (
            re.search(r"<EMAIL[^>]*>([^<]+)</EMAIL>", content)
            or re.search(r"<LEDGEREMAIL[^>]*>([^<]+)</LEDGEREMAIL>", content)
            or re.search(r"<EMAILID[^>]*>([^<]+)</EMAILID>", content)
            or re.search(r"<EMAILCC[^>]*>([^<]+)</EMAILCC>", content)
            or re.search(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", content)
        )
        return (clean_xml_text(pm.group(1)) if pm else "", clean_xml_text(em.group(1)) if em else "")

    receivables = []
    payables = []

    if kind in ("all", "receivable"):
        for name, content in _query_group("Sundry Debtors"):
            bal = _parse_bal(content)
            # In Tally: negative = Dr (customer owes us), positive = Cr (advance from customer)
            if bal >= -0.01:
                continue
            parent_m = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
            gst_m = re.search(r"<PARTYGSTIN[^>]*>([^<]+)</PARTYGSTIN>", content)
            phone, email = _extract_contact(content)
            receivables.append(
                {
                    "party_name": clean_xml_text(name),
                    "parent": clean_xml_text(parent_m.group(1)) if parent_m else "Sundry Debtors",
                    "amount": round(abs(bal), 2),
                    "gstin": clean_xml_text(gst_m.group(1)) if gst_m else "",
                    "phone": phone,
                    "email": email,
                }
            )

    if kind in ("all", "payable"):
        for name, content in _query_group("Sundry Creditors"):
            bal = _parse_bal(content)
            # In Tally: positive = Cr (we owe vendor), negative = Dr (advance paid to vendor)
            if bal <= 0.01:
                continue
            parent_m = re.search(r"<PARENT[^>]*>([^<]+)</PARENT>", content)
            gst_m = re.search(r"<PARTYGSTIN[^>]*>([^<]+)</PARTYGSTIN>", content)
            phone, email = _extract_contact(content)
            payables.append(
                {
                    "party_name": clean_xml_text(name),
                    "parent": clean_xml_text(parent_m.group(1)) if parent_m else "Sundry Creditors",
                    "amount": round(abs(bal), 2),
                    "gstin": clean_xml_text(gst_m.group(1)) if gst_m else "",
                    "phone": phone,
                    "email": email,
                }
            )

    receivables.sort(key=lambda x: x["amount"], reverse=True)
    payables.sort(key=lambda x: x["amount"], reverse=True)
    return {
        "receivables": receivables,
        "payables": payables,
        "total_receivable": round(sum(r["amount"] for r in receivables), 2),
        "total_payable": round(sum(p["amount"] for p in payables), 2),
    }


def push_payment_receipt_to_tally(payload: dict) -> dict:
    """
    Posts a Payment or Receipt voucher to Tally Prime.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    vch_type = "Receipt" if str(payload.get("voucher_type") or "").upper() == "RECEIPT" else "Payment"
    vch_no = str(payload.get("voucher_number") or "").strip()
    party_name = str(payload.get("party_name") or "").strip()
    bank_ledger = str(payload.get("bank_ledger") or "Cash").strip()
    amount = float(payload.get("amount") or 0.0)
    if not vch_no or not party_name or amount <= 0:
        return {"success": False, "message": "Voucher number, party name, and positive amount are required."}

    raw_date = str(payload.get("voucher_date") or "").strip()
    try:
        tally_date = datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%Y%m%d") if raw_date else datetime.now().strftime("%Y%m%d")
    except Exception:
        tally_date = datetime.now().strftime("%Y%m%d")

    party_group = "Sundry Debtors" if vch_type == "Receipt" else "Sundry Creditors"
    bank_group = "Cash-in-Hand" if "cash" in bank_ledger.lower() else "Bank Accounts"
    try:
        create_tally_ledger(party_name, parent_group=party_group)
        create_tally_ledger(bank_ledger, parent_group=bank_group)
    except Exception as e:
        logger.warning(f"Ledger ensure warning: {e}")

    # In Tally XML:
    # Payment: Party Dr (ISDEEMEDPOSITIVE=Yes, -amount), Bank/Cash Cr (ISDEEMEDPOSITIVE=No, +amount)
    # Receipt: Bank/Cash Dr (ISDEEMEDPOSITIVE=Yes, -amount), Party Cr (ISDEEMEDPOSITIVE=No, +amount)
    if vch_type == "Payment":
        party_pos, party_amt = "Yes", f"-{amount:g}"
        bank_pos, bank_amt = "No", f"{amount:g}"
    else:
        party_pos, party_amt = "No", f"{amount:g}"
        bank_pos, bank_amt = "Yes", f"-{amount:g}"

    ref = str(payload.get("reference_no") or vch_no).strip()
    narr = str(payload.get("narration") or f"{vch_type} {vch_no} ({payload.get('payment_mode') or 'Bank'}) Ref: {ref}").strip()
    remote_id = f"AKFD-{vch_type.upper()}-{vch_no}-{uuid.uuid4().hex[:8]}"

    envelope = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER REMOTEID="{remote_id}" VCHTYPE="{vch_type}" ACTION="Create">
          <DATE>{tally_date}</DATE>
          <VOUCHERTYPENAME>{vch_type}</VOUCHERTYPENAME>
          <VOUCHERNUMBER>{xml_escape(vch_no)}</VOUCHERNUMBER>
          <REFERENCE>{xml_escape(ref)}</REFERENCE>
          <PARTYLEDGERNAME>{xml_escape(party_name)}</PARTYLEDGERNAME>
          <NARRATION>{xml_escape(narr)}</NARRATION>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(party_name)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>{party_pos}</ISDEEMEDPOSITIVE>
            <AMOUNT>{party_amt}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>
          <ALLLEDGERENTRIES.LIST>
            <LEDGERNAME>{xml_escape(bank_ledger)}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>{bank_pos}</ISDEEMEDPOSITIVE>
            <AMOUNT>{bank_amt}</AMOUNT>
          </ALLLEDGERENTRIES.LIST>
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""

    try:
        res = send_tally_request(envelope, timeout=20)
        if ("<CREATED>1</CREATED>" in res or "<ALTERED>1</ALTERED>" in res) and "<ERRORS>0</ERRORS>" in res:
            return {"success": True, "message": f"{vch_type} #{vch_no} pushed to Tally.", "tally_voucher_number": vch_no}
        err_m = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res, re.DOTALL)
        err_msg = html.unescape(err_m.group(1).strip()) if err_m else f"Tally did not confirm {vch_type} creation."
        if "does not exist" in err_msg.lower():
            err_msg += " — Open TALLY URL -> Tally Ledger Mapping and select your exact ledger name from Tally."
        return {"success": False, "message": f"Tally Prime: {err_msg}"}
    except Exception as e:
        return {"success": False, "message": f"Tally connection error: {e}"}


_company_info_cache = {"at": 0.0, "data": None}


def fetch_tally_company_details(force_refresh: bool = False) -> dict:
    """
    Fetches the active Tally company's Name, Address, State, GSTIN, Phone, Email.
    """
    now = time.time()
    if not force_refresh and _company_info_cache["data"] and (now - _company_info_cache["at"] < 120):
        return _company_info_cache["data"]

    _, company_name, _, _ = get_runtime_tally_config()
    xml_req = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>CompanyDetails</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="CompanyDetails" ISINITIALIZE="Yes">
            <TYPE>Company</TYPE>
            <FETCH>Name, FormalName, Address, StateName, Pincode, Email, PhoneNumber, MobileNo, GSTIN, StartingFrom</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    try:
        raw_xml = send_tally_request(xml_req, timeout=8)
        blocks = re.findall(r'<COMPANY NAME="([^"]+)"[^>]*>(.*?)</COMPANY>', raw_xml, re.DOTALL)
        chosen = None
        for name, content in blocks:
            cname = clean_xml_text(name)
            if company_name and cname.lower() == company_name.lower():
                chosen = (cname, content)
                break
        if not chosen and blocks:
            chosen = (clean_xml_text(blocks[0][0]), blocks[0][1])

        if chosen:
            cname, content = chosen
            addr_lines = [clean_xml_text(a) for a in re.findall(r"<ADDRESS[^>]*>([^<]+)</ADDRESS>", content)]
            state_m = re.search(r"<STATENAME[^>]*>([^<]+)</STATENAME>", content)
            pin_m = re.search(r"<PINCODE[^>]*>([^<]+)</PINCODE>", content)
            email_m = re.search(r"<EMAIL[^>]*>([^<]+)</EMAIL>", content)
            phone_m = re.search(r"<PHONENUMBER[^>]*>([^<]+)</PHONENUMBER>", content) or re.search(r"<MOBILENO[^>]*>([^<]+)</MOBILENO>", content)
            gst_m = re.search(r"<GSTIN[^>]*>([^<]+)</GSTIN>", content)
            info = {
                "name": cname,
                "address": ", ".join(a for a in addr_lines if a),
                "state": clean_xml_text(state_m.group(1)) if state_m else "",
                "pincode": clean_xml_text(pin_m.group(1)) if pin_m else "",
                "email": clean_xml_text(email_m.group(1)) if email_m else "",
                "phone": clean_xml_text(phone_m.group(1)) if phone_m else "",
                "gstin": clean_xml_text(gst_m.group(1)) if gst_m else "",
            }
            _company_info_cache["at"] = now
            _company_info_cache["data"] = info
            return info
    except Exception as e:
        logger.debug(f"Could not fetch company details from Tally: {e}")

    return {
        "name": company_name or "Tally Live ERP",
        "address": "",
        "state": "",
        "pincode": "",
        "email": "",
        "phone": "",
        "gstin": "",
    }


def fetch_tally_ledger_statement(
    ledger_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> dict:
    """
    Fetches an individual Tally ledger's details (Opening/Closing Balance, Parent, GSTIN)
    and all vouchers involving that ledger within [from_date, to_date].
    """
    _, company_name, _, _ = get_runtime_tally_config()
    target = (ledger_name or "").strip()
    if not target:
        raise ValueError("Ledger name is required.")

    sv_from = _iso_to_tally_date(from_date) or "20200401"
    sv_to = _iso_to_tally_date(to_date) or "20300331"

    # 1. Fetch Ledger master info (OpeningBalance, ClosingBalance, Parent, GSTIN, Phone, Email)
    ledger_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>SingleLedgerInfo</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        <SVFROMDATE>{sv_from}</SVFROMDATE>
        <SVTODATE>{sv_to}</SVTODATE>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="SingleLedgerInfo" ISINITIALIZE="Yes">
            <TYPE>Ledger</TYPE>
            <FILTERS>ExactLedger</FILTERS>
            <FETCH>Name, Parent, OpeningBalance, ClosingBalance, PartyGSTIN, StateName, LedgerMobile, LedgerPhone, Email</FETCH>
          </COLLECTION>
          <SYSTEM TYPE="Formulae" NAME="ExactLedger">$Name = "{xml_escape(target)}"</SYSTEM>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""

    raw_l = send_tally_request(ledger_xml, timeout=15)
    l_blocks = re.findall(r'<LEDGER NAME="([^"]+)"[^>]*>(.*?)</LEDGER>', raw_l, re.DOTALL)
    info = {
        "ledger_name": target,
        "parent": "",
        "gstin": "",
        "state": "",
        "phone": "",
        "email": "",
        "opening_balance": 0.0,
        "closing_balance": 0.0,
    }
    if l_blocks:
        lname, lcontent = l_blocks[0]
        info["ledger_name"] = clean_xml_text(lname)
        for tag, key in [
            ("PARENT", "parent"),
            ("PARTYGSTIN", "gstin"),
            ("STATENAME", "state"),
            ("EMAIL", "email"),
        ]:
            m = re.search(rf"<{tag}[^>]*>([^<]+)</{tag}>", lcontent)
            if m:
                info[key] = clean_xml_text(m.group(1))
        pm = re.search(r"<LEDGERMOBILE[^>]*>([^<]+)</LEDGERMOBILE>", lcontent) or re.search(r"<LEDGERPHONE[^>]*>([^<]+)</LEDGERPHONE>", lcontent)
        if pm:
            info["phone"] = clean_xml_text(pm.group(1))
        for tag, key in [("OPENINGBALANCE", "opening_balance"), ("CLOSINGBALANCE", "closing_balance")]:
            bm = re.search(rf"<{tag}[^>]*>([^<]+)</{tag}>", lcontent)
            if bm:
                raw_bal = clean_xml_text(bm.group(1)).replace(",", "")
                is_dr = "dr" in raw_bal.lower()
                is_cr = "cr" in raw_bal.lower()
                num_m = re.search(r"-?\d+(?:\.\d+)?", raw_bal)
                if num_m:
                    try:
                        val = float(num_m.group(0))
                        if is_dr:
                            val = -abs(val)
                        elif is_cr:
                            val = abs(val)
                        info[key] = val
                    except ValueError:
                        pass

    # 2. Fetch vouchers for this exact ledger using Tally's native Vouchers : Ledger collection (instant)
    def _build_ledger_vch_xml(use_child_of: bool) -> str:
        col_body = (
            f"""          <COLLECTION NAME="LedgerVouchers" ISINITIALIZE="Yes">
            <TYPE>Vouchers : Ledger</TYPE>
            <CHILDOF>{xml_escape(info["ledger_name"])}</CHILDOF>
            <FETCH>VoucherNumber, Date, VoucherTypeName, PartyLedgerName, Reference, Narration, AllInventoryEntries.*, AllLedgerEntries.*, LedgerEntries.*</FETCH>
          </COLLECTION>"""
            if use_child_of
            else """          <COLLECTION NAME="LedgerVouchers" ISINITIALIZE="Yes">
            <TYPE>Voucher</TYPE>
            <FETCH>VoucherNumber, Date, VoucherTypeName, PartyLedgerName, Reference, Narration, AllInventoryEntries.*, AllLedgerEntries.*, LedgerEntries.*</FETCH>
          </COLLECTION>"""
        )
        return f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>LedgerVouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        <SVFROMDATE>{sv_from}</SVFROMDATE>
        <SVTODATE>{sv_to}</SVTODATE>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
{col_body}
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""

    raw_v = send_tally_request(_build_ledger_vch_xml(True), timeout=30)
    if "<LINEERROR>" in raw_v:
        raw_v = send_tally_request(_build_ledger_vch_xml(False), timeout=90)
    vouchers = re.findall(r"<VOUCHER\b[^>]*>(.*?)</VOUCHER>", raw_v, re.DOTALL)
    logger.info(
        "Ledger statement '%s' (%s..%s): ledger_blocks=%d open=%s close=%s raw_vouchers=%d",
        target, sv_from, sv_to, len(l_blocks), info["opening_balance"], info["closing_balance"], len(vouchers),
    )
    target_low = info["ledger_name"].lower()
    entries = []

    for v in vouchers:
        date_m = re.search(r"<DATE[^>]*>([^<]+)</DATE>", v)
        v_date = _tally_date_to_iso(clean_xml_text(date_m.group(1)) if date_m else "")
        if from_date and v_date and v_date < from_date:
            continue
        if to_date and v_date and v_date > to_date:
            continue

        ledger_blocks = re.findall(r"<ALLLEDGERENTRIES\.LIST\b[^>]*>(.*?)</ALLLEDGERENTRIES\.LIST>", v, re.DOTALL)
        if not ledger_blocks:
            ledger_blocks = re.findall(r"<LEDGERENTRIES\.LIST\b[^>]*>(.*?)</LEDGERENTRIES\.LIST>", v, re.DOTALL)

        matched_amt = None
        other_ledgers = []
        for lb in ledger_blocks:
            ln_m = re.search(r"<LEDGERNAME[^>]*>([^<]+)</LEDGERNAME>", lb)
            la_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", lb)
            if not ln_m or not la_m:
                continue
            ln = clean_xml_text(ln_m.group(1))
            try:
                signed_amt = float(la_m.group(1).strip().replace(",", ""))
            except ValueError:
                signed_amt = 0.0
            if ln.lower() == target_low:
                matched_amt = (matched_amt or 0.0) + signed_amt
            else:
                other_ledgers.append(ln)

        if matched_amt is None or abs(matched_amt) < 0.005:
            continue

        v_num_m = re.search(r"<VOUCHERNUMBER[^>]*>([^<]+)</VOUCHERNUMBER>", v)
        vtype_m = re.search(r"<VOUCHERTYPENAME[^>]*>([^<]+)</VOUCHERTYPENAME>", v)
        party_m = re.search(r"<PARTYLEDGERNAME[^>]*>([^<]+)</PARTYLEDGERNAME>", v)
        narr_m = re.search(r"<NARRATION[^>]*>([^<]+)</NARRATION>", v)

        # In Tally XML: negative amount = Debit (Dr), positive amount = Credit (Cr)
        debit = round(abs(matched_amt), 2) if matched_amt < 0 else 0.0
        credit = round(abs(matched_amt), 2) if matched_amt > 0 else 0.0
        particulars = clean_xml_text(party_m.group(1)) if party_m else ""
        if not particulars or particulars.lower() == target_low:
            particulars = ", ".join(other_ledgers[:3]) or "-"

        entries.append(
            {
                "date": v_date,
                "voucher_number": clean_xml_text(v_num_m.group(1)) if v_num_m else "",
                "voucher_type": clean_xml_text(vtype_m.group(1)) if vtype_m else "",
                "particulars": particulars,
                "narration": clean_xml_text(narr_m.group(1)) if narr_m else "",
                "debit": debit,
                "credit": credit,
            }
        )

    entries.sort(key=lambda x: (x["date"], x["voucher_number"]))

    total_debit = round(sum(e["debit"] for e in entries), 2)
    total_credit = round(sum(e["credit"] for e in entries), 2)

    # Tally's CLOSINGBALANCE for the requested SVFROMDATE..SVTODATE is authoritative;
    # deriving opening from closing + debit - credit avoids Tally returning closing in OPENINGBALANCE.
    has_closing = l_blocks and bool(re.search(r"<CLOSINGBALANCE[^>]*>", l_blocks[0][1]))
    if has_closing:
        opening_val = round(float(info["closing_balance"] or 0.0) + total_debit - total_credit, 2)
    else:
        opening_val = float(info["opening_balance"] or 0.0)
    info["opening_balance"] = opening_val

    running = opening_val
    for e in entries:
        # Tally convention: Dr is negative, Cr is positive
        running = round(running - e["debit"] + e["credit"], 2)
        e["balance"] = round(abs(running), 2)
        e["balance_type"] = "Dr" if running < 0 else "Cr"

    return {
        **info,
        "company": company_name,
        "from_date": from_date or "",
        "to_date": to_date or "",
        "total_debit": total_debit,
        "total_credit": total_credit,
        "opening_abs": round(abs(opening_val), 2),
        "opening_type": "Dr" if opening_val < 0 else "Cr",
        "closing_abs": round(abs(running), 2),
        "closing_type": "Dr" if running < 0 else "Cr",
        "entries": entries,
    }


def fetch_tally_item_statement(
    item_name: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> dict:
    """
    Fetches an individual Tally stock item's master details and all inward (purchase)
    & outward (sales) voucher movements within [from_date, to_date], using the proven
    fetch_tally_stock_items + fetch_tally_vouchers queries so TallyPrime never hangs/crashes.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    target = (item_name or "").strip()
    if not target:
        raise ValueError("Stock item name is required.")

    target_low = target.lower()
    info = {
        "item_name": target,
        "parent": "",
        "category": "",
        "unit": "pcs",
        "opening_qty": 0.0,
        "opening_value": 0.0,
        "tally_closing_qty": 0.0,
        "tally_closing_value": 0.0,
    }

    try:
        all_items = fetch_tally_stock_items()
        for it in all_items:
            if (it.get("name") or "").strip().lower() == target_low:
                info["item_name"] = it.get("name") or target
                info["parent"] = it.get("stock_group") or ""
                info["category"] = it.get("category") or ""
                info["unit"] = it.get("unit") or "pcs"
                info["tally_closing_qty"] = round(float(it.get("stock_quantity") or 0.0), 4)
                info["tally_closing_value"] = round(
                    float(it.get("stock_quantity") or 0.0) * float(it.get("valuation_rate") or 0.0), 2
                )
                break
    except Exception as e:
        logger.warning("Could not fetch stock item master for '%s': %s", target, e)

    purchase_vouchers = fetch_tally_vouchers("purchase", from_date=from_date, to_date=to_date, limit=2000)
    sales_vouchers = fetch_tally_vouchers("sales", from_date=from_date, to_date=to_date, limit=2000)
    logger.info(
        "Item statement '%s' (%s..%s): purchases=%d sales=%d",
        target, from_date, to_date, len(purchase_vouchers), len(sales_vouchers),
    )

    entries = []
    for vlist, is_inward in [(purchase_vouchers, True), (sales_vouchers, False)]:
        for v in vlist:
            for item in v.get("items") or []:
                if (item.get("item_name") or "").strip().lower() != target_low:
                    continue
                qty = abs(float(item.get("quantity") or 0.0))
                abs_amt = round(abs(float(item.get("amount") or 0.0)), 2)
                rate = abs(float(item.get("rate") or 0.0))
                if rate == 0 and qty > 0 and abs_amt > 0:
                    rate = round(abs_amt / qty, 2)
                entries.append(
                    {
                        "date": v.get("date") or "",
                        "voucher_number": v.get("voucher_number") or "",
                        "voucher_type": v.get("voucher_type") or ("Purchase" if is_inward else "Sales"),
                        "party_name": v.get("party_name") or "-",
                        "reference": v.get("reference") or "",
                        "narration": v.get("narration") or "",
                        "direction": "IN" if is_inward else "OUT",
                        "inward_qty": round(qty, 4) if is_inward else 0.0,
                        "inward_rate": round(rate, 2) if is_inward else 0.0,
                        "inward_amount": abs_amt if is_inward else 0.0,
                        "outward_qty": round(qty, 4) if not is_inward else 0.0,
                        "outward_rate": round(rate, 2) if not is_inward else 0.0,
                        "outward_amount": abs_amt if not is_inward else 0.0,
                    }
                )

    entries.sort(key=lambda x: (x["date"], x["voucher_number"]))

    total_inward_qty = round(sum(e["inward_qty"] for e in entries), 4)
    total_inward_value = round(sum(e["inward_amount"] for e in entries), 2)
    total_outward_qty = round(sum(e["outward_qty"] for e in entries), 4)
    total_outward_value = round(sum(e["outward_amount"] for e in entries), 2)

    opening_qty = round(info["tally_closing_qty"] - total_inward_qty + total_outward_qty, 4)
    info["opening_qty"] = opening_qty

    running_qty = opening_qty
    for e in entries:
        running_qty = round(running_qty + e["inward_qty"] - e["outward_qty"], 4)
        e["balance_qty"] = running_qty

    return {
        **info,
        "company": company_name,
        "from_date": from_date or "",
        "to_date": to_date or "",
        "total_inward_qty": total_inward_qty,
        "total_inward_value": total_inward_value,
        "total_outward_qty": total_outward_qty,
        "total_outward_value": total_outward_value,
        "closing_qty": round(running_qty, 4),
        "entries": entries,
    }


def fetch_all_ledgers_statement_bulk(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group_filter: Optional[str] = None,
    include_empty: bool = False,
) -> dict:
    """
    Bulk-fetches summary + transaction lines for ALL ledgers (or a specific Tally group
    such as Sundry Debtors / Sundry Creditors) within [from_date, to_date].
    """
    from datetime import datetime as _dt, timedelta as _td

    _, company_name, _, _ = get_runtime_tally_config()
    sv_from = _iso_to_tally_date(from_date) or "20200401"
    sv_to = _iso_to_tally_date(to_date) or "20300331"
    grp = (group_filter or "").strip()
    # Use fetch_tally_ledgers() (without SVFROMDATE/SVTODATE on all 1101 ledgers, which hangs TallyPrime EDU)
    base_ledgers = fetch_tally_ledgers(limit=5000)
    logger.info("BulkLedgers via fetch_tally_ledgers: %d ledgers (group=%s)", len(base_ledgers), grp or "all")

    ledgers_map = {}
    grp_low = grp.lower()
    for lrow in base_ledgers:
        clean_name = (lrow.get("name") or "").strip()
        if not clean_name:
            continue
        parent = (lrow.get("parent") or "").strip()
        if grp_low and grp_low != "all":
            p_low = parent.lower()
            if grp_low not in p_low and not (
                grp_low == "sundry debtors" and "debtor" in p_low
            ) and not (
                grp_low == "sundry creditors" and "creditor" in p_low
            ):
                continue
        close_b = float(lrow.get("closing_balance") or 0.0)
        ledgers_map[clean_name.lower()] = {
            "ledger_name": clean_name,
            "parent": parent,
            "gstin": "",
            "phone": "",
            "email": "",
            "raw_open": 0.0,
            "has_close": True,
            "raw_close": close_b,
            "entries": [],
        }

    vch_formulas = [
        ("Sales", "$$IsSales:$VoucherTypeName"),
        ("Purchase", "$$IsPurchase:$VoucherTypeName"),
        ("Receipt", "$$IsReceipt:$VoucherTypeName"),
        ("Payment", "$$IsPayment:$VoucherTypeName"),
        ("Journal", "$$IsJournal:$VoucherTypeName"),
        ("Contra", "$$IsContra:$VoucherTypeName"),
    ]
    if grp.lower() == "sundry debtors":
        vch_formulas = [v for v in vch_formulas if v[0] in ("Sales", "Receipt", "Journal")]
    elif grp.lower() == "sundry creditors":
        vch_formulas = [v for v in vch_formulas if v[0] in ("Purchase", "Payment", "Journal")]

    vouchers = []
    for vlabel, formula in vch_formulas:
        inv_fields = (
            ", AllInventoryEntries.StockItemName, AllInventoryEntries.ActualQty, AllInventoryEntries.BilledQty, AllInventoryEntries.Rate, AllInventoryEntries.Amount"
            if vlabel in ("Sales", "Purchase")
            else ""
        )
        vch_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>BulkLedger_{vlabel}</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        <SVFROMDATE>{sv_from}</SVFROMDATE>
        <SVTODATE>{sv_to}</SVTODATE>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="BulkLedger_{vlabel}" ISINITIALIZE="Yes">
            <TYPE>Voucher</TYPE>
            <FILTERS>VchTypeFilter</FILTERS>
            <FETCH>VoucherNumber, Date, VoucherTypeName, PartyLedgerName, Narration, AllLedgerEntries.LedgerName, AllLedgerEntries.Amount{inv_fields}</FETCH>
          </COLLECTION>
          <SYSTEM TYPE="Formulae" NAME="VchTypeFilter">{formula}</SYSTEM>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
        try:
            raw_v = send_tally_request(vch_xml, timeout=45)
            if "<LINEERROR>" not in raw_v:
                found = re.findall(r"<VOUCHER\b[^>]*>(.*?)</VOUCHER>", raw_v, re.DOTALL)
                vouchers.extend(found)
                logger.info("BulkLedger_%s (%s..%s): %d vouchers", vlabel, sv_from, sv_to, len(found))
        except Exception as e:
            logger.warning("BulkLedger_%s failed (%s..%s): %s", vlabel, sv_from, sv_to, e)
        time.sleep(0.25)

    for v in vouchers:
        date_m = re.search(r"<DATE[^>]*>([^<]+)</DATE>", v)
        v_date = _tally_date_to_iso(clean_xml_text(date_m.group(1)) if date_m else "")
        if from_date and v_date and v_date < from_date:
            continue
        if to_date and v_date and v_date > to_date:
            continue
        v_num_m = re.search(r"<VOUCHERNUMBER[^>]*>([^<]+)</VOUCHERNUMBER>", v)
        vtype_m = re.search(r"<VOUCHERTYPENAME[^>]*>([^<]+)</VOUCHERTYPENAME>", v)
        party_m = re.search(r"<PARTYLEDGERNAME[^>]*>([^<]+)</PARTYLEDGERNAME>", v)
        narr_m = re.search(r"<NARRATION[^>]*>([^<]+)</NARRATION>", v)
        v_num = clean_xml_text(v_num_m.group(1)) if v_num_m else ""
        v_type = clean_xml_text(vtype_m.group(1)) if vtype_m else ""
        v_party = clean_xml_text(party_m.group(1)) if party_m else ""
        v_narr = clean_xml_text(narr_m.group(1)) if narr_m else ""

        l_blocks_v = re.findall(r"<ALLLEDGERENTRIES\.LIST\b[^>]*>(.*?)</ALLLEDGERENTRIES\.LIST>", v, re.DOTALL)
        if not l_blocks_v:
            l_blocks_v = re.findall(r"<LEDGERENTRIES\.LIST\b[^>]*>(.*?)</LEDGERENTRIES\.LIST>", v, re.DOTALL)

        per_v_ledger = {}
        all_names = []
        for lb in l_blocks_v:
            ln_m = re.search(r"<LEDGERNAME[^>]*>([^<]+)</LEDGERNAME>", lb)
            la_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", lb)
            if not ln_m or not la_m:
                continue
            ln = clean_xml_text(ln_m.group(1))
            all_names.append(ln)
            try:
                amt = float(la_m.group(1).strip().replace(",", ""))
            except ValueError:
                amt = 0.0
            per_v_ledger[ln.lower()] = per_v_ledger.get(ln.lower(), 0.0) + amt

        inv_blocks_v = re.findall(r"<(?:ALL)?INVENTORYENTRIES\.LIST\b[^>]*>(.*?)</(?:ALL)?INVENTORYENTRIES\.LIST>", v, re.DOTALL)
        v_items = []
        for ib in inv_blocks_v:
            it_m = re.search(r"<STOCKITEMNAME[^>]*>([^<]+)</STOCKITEMNAME>", ib)
            if not it_m:
                continue
            qty_m = re.search(r"<ACTUALQTY[^>]*>([^<]+)</ACTUALQTY>", ib) or re.search(r"<BILLEDQTY[^>]*>([^<]+)</BILLEDQTY>", ib)
            rate_m = re.search(r"<RATE[^>]*>([^<]+)</RATE>", ib)
            amt_m = re.search(r"<AMOUNT[^>]*>([^<]+)</AMOUNT>", ib)
            q_val, q_unit = parse_qty_and_unit(qty_m.group(1) if qty_m else "1 pcs", "pcs")
            r_val = _safe_float(rate_m.group(1)) if rate_m else 0.0
            a_val = round(abs(_safe_float(amt_m.group(1))), 2) if amt_m else 0.0
            if r_val == 0 and abs(q_val) > 0 and a_val > 0:
                r_val = round(a_val / abs(q_val), 2)
            v_items.append(
                {
                    "item_name": clean_xml_text(it_m.group(1)),
                    "qty": round(abs(q_val), 4),
                    "unit": q_unit or "pcs",
                    "rate": round(abs(r_val), 2),
                    "amount": a_val,
                }
            )

        for ln_low, signed_amt in per_v_ledger.items():
            if ln_low not in ledgers_map or abs(signed_amt) < 0.005:
                continue
            debit = round(abs(signed_amt), 2) if signed_amt < 0 else 0.0
            credit = round(abs(signed_amt), 2) if signed_amt > 0 else 0.0
            others = [n for n in all_names if n.lower() != ln_low]
            particulars = v_party if (v_party and v_party.lower() != ln_low) else (", ".join(others[:3]) or "-")
            ledgers_map[ln_low]["entries"].append(
                {
                    "date": v_date,
                    "voucher_number": v_num,
                    "voucher_type": v_type,
                    "particulars": particulars,
                    "narration": v_narr,
                    "debit": debit,
                    "credit": credit,
                    "items": v_items,
                }
            )

    summaries = []
    all_rows = []
    grouped_ledgers = []
    for ldata in sorted(ledgers_map.values(), key=lambda x: x["ledger_name"].lower()):
        entries = sorted(ldata["entries"], key=lambda x: (x["date"], x["voucher_number"]))
        if not include_empty and not entries:
            continue
        t_dr = round(sum(e["debit"] for e in entries), 2)
        t_cr = round(sum(e["credit"] for e in entries), 2)
        if ldata["has_close"]:
            opening_val = round(ldata["raw_close"] + t_dr - t_cr, 2)
        else:
            opening_val = round(ldata["raw_open"], 2)
        running = opening_val
        enriched_entries = []
        for e in entries:
            running = round(running - e["debit"] + e["credit"], 2)
            row = {
                "ledger_name": ldata["ledger_name"],
                "parent": ldata["parent"],
                **e,
                "balance": round(abs(running), 2),
                "balance_type": "Dr" if running < 0 else "Cr",
            }
            all_rows.append(row)
            enriched_entries.append(row)
        summary_obj = {
            "ledger_name": ldata["ledger_name"],
            "parent": ldata["parent"],
            "gstin": ldata["gstin"],
            "phone": ldata["phone"],
            "email": ldata["email"],
            "opening_abs": round(abs(opening_val), 2),
            "opening_type": "Dr" if opening_val < 0 else "Cr",
            "total_debit": t_dr,
            "total_credit": t_cr,
            "closing_abs": round(abs(running), 2),
            "closing_type": "Dr" if running < 0 else "Cr",
            "voucher_count": len(entries),
        }
        summaries.append(summary_obj)
        grouped_ledgers.append({**summary_obj, "entries": enriched_entries})

    return {
        "company": company_name,
        "from_date": from_date or "",
        "to_date": to_date or "",
        "group_filter": grp or "All",
        "summaries": summaries,
        "entries": all_rows,
        "grouped_ledgers": grouped_ledgers,
    }


def fetch_all_items_statement_bulk(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group_filter: Optional[str] = None,
    include_empty: bool = False,
) -> dict:
    """
    Bulk-fetches summary + inward/outward movement lines for ALL stock items
    within [from_date, to_date] using fetch_tally_stock_items + fetch_tally_vouchers.
    """
    _, company_name, _, _ = get_runtime_tally_config()
    grp = (group_filter or "").strip()
    grp_low = grp.lower()

    all_items = fetch_tally_stock_items()
    items_map = {}
    for it in all_items:
        name = (it.get("name") or "").strip()
        if not name:
            continue
        parent = (it.get("stock_group") or "").replace("&#4;", "").strip()
        if grp_low and grp_low != "all" and grp_low not in parent.lower():
            continue
        qty = round(float(it.get("stock_quantity") or 0.0), 4)
        rate = float(it.get("valuation_rate") or 0.0)
        items_map[name.lower()] = {
            "item_name": name,
            "parent": parent,
            "unit": it.get("unit") or "pcs",
            "tally_closing_qty": qty,
            "tally_closing_value": round(qty * rate, 2),
            "entries": [],
        }

    purchase_vouchers = fetch_tally_vouchers("purchase", from_date=from_date, to_date=to_date, limit=5000)
    sales_vouchers = fetch_tally_vouchers("sales", from_date=from_date, to_date=to_date, limit=5000)

    for vlist, is_inward in [(purchase_vouchers, True), (sales_vouchers, False)]:
        for v in vlist:
            for item in v.get("items") or []:
                iname_low = (item.get("item_name") or "").strip().lower()
                if iname_low not in items_map:
                    continue
                qty = abs(float(item.get("quantity") or 0.0))
                abs_amt = round(abs(float(item.get("amount") or 0.0)), 2)
                rate = abs(float(item.get("rate") or 0.0))
                if rate == 0 and qty > 0 and abs_amt > 0:
                    rate = round(abs_amt / qty, 2)
                items_map[iname_low]["entries"].append(
                    {
                        "date": v.get("date") or "",
                        "voucher_number": v.get("voucher_number") or "",
                        "voucher_type": v.get("voucher_type") or ("Purchase" if is_inward else "Sales"),
                        "party_name": v.get("party_name") or "-",
                        "reference": v.get("reference") or "",
                        "narration": v.get("narration") or "",
                        "direction": "IN" if is_inward else "OUT",
                        "inward_qty": round(qty, 4) if is_inward else 0.0,
                        "inward_rate": round(rate, 2) if is_inward else 0.0,
                        "inward_amount": abs_amt if is_inward else 0.0,
                        "outward_qty": round(qty, 4) if not is_inward else 0.0,
                        "outward_rate": round(rate, 2) if not is_inward else 0.0,
                        "outward_amount": abs_amt if not is_inward else 0.0,
                    }
                )

    summaries = []
    all_rows = []
    grouped_items = []
    for idata in sorted(items_map.values(), key=lambda x: x["item_name"].lower()):
        entries = sorted(idata["entries"], key=lambda x: (x["date"], x["voucher_number"]))
        if not include_empty and not entries:
            continue
        in_qty = round(sum(e["inward_qty"] for e in entries), 4)
        in_val = round(sum(e["inward_amount"] for e in entries), 2)
        out_qty = round(sum(e["outward_qty"] for e in entries), 4)
        out_val = round(sum(e["outward_amount"] for e in entries), 2)
        open_qty = round(idata["tally_closing_qty"] - in_qty + out_qty, 4)
        running_qty = open_qty
        enriched_entries = []
        for e in entries:
            running_qty = round(running_qty + e["inward_qty"] - e["outward_qty"], 4)
            row = {
                "item_name": idata["item_name"],
                "parent": idata["parent"],
                "unit": idata["unit"],
                **e,
                "balance_qty": running_qty,
            }
            all_rows.append(row)
            enriched_entries.append(row)
        summary_obj = {
            "item_name": idata["item_name"],
            "parent": idata["parent"],
            "unit": idata["unit"],
            "opening_qty": open_qty,
            "total_inward_qty": in_qty,
            "total_inward_value": in_val,
            "total_outward_qty": out_qty,
            "total_outward_value": out_val,
            "closing_qty": round(running_qty, 4),
            "tally_closing_value": idata["tally_closing_value"],
            "movement_count": len(entries),
        }
        summaries.append(summary_obj)
        grouped_items.append({**summary_obj, "entries": enriched_entries})

    return {
        "company": company_name,
        "from_date": from_date or "",
        "to_date": to_date or "",
        "group_filter": grp or "All",
        "summaries": summaries,
        "entries": all_rows,
        "grouped_items": grouped_items,
    }


def _current_indian_fy_start_year() -> int:
    now = datetime.now()
    return now.year if now.month >= 4 else now.year - 1


def get_available_fys(start_year: int = 2018) -> List[dict]:
    cur_start = _current_indian_fy_start_year()
    fys = []
    for yr in range(cur_start, start_year - 1, -1):
        fys.append({
            "label": f"FY {yr}-{str(yr + 1)[-2:]}",
            "from_date": f"{yr}-04-01",
            "to_date": f"{yr + 1}-03-31",
        })
    return fys


def fetch_tally_balance_sheet(from_date: str = "", to_date: str = "") -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    f_date, t_date, _ = _tally_date_vars(from_date, to_date)
    trees = _build_tally_account_trees(f_date, t_date)
    liabilities = [{"name": n["name"], "amount": n["amount"], "is_sub": False} for n in trees["liabilities_tree"]]
    assets = [{"name": n["name"], "amount": n["amount"], "is_sub": False} for n in trees["assets_tree"]]
    return {
        "company": company_name,
        "from_date": f_date,
        "to_date": t_date,
        "liabilities": liabilities,
        "assets": assets,
        "liabilities_tree": trees["liabilities_tree"],
        "assets_tree": trees["assets_tree"],
        "liabilities_total": trees["liabilities_total"],
        "assets_total": trees["assets_total"],
        "available_fys": get_available_fys(),
    }


def fetch_tally_companies() -> List[str]:
    xml_req = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>CompanyList</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="CompanyList" ISINITIALIZE="Yes">
            <TYPE>Company</TYPE>
            <FETCH>Name</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw = send_tally_request(xml_req, timeout=8)
    names = []
    for m in re.findall(r'<COMPANY[^>]*NAME="([^"]+)"', raw):
        n = clean_xml_text(m).strip()
        if n and n not in names:
            names.append(n)
    if not names:
        for m in re.findall(r"<NAME[^>]*>([^<]+)</NAME>", raw):
            n = clean_xml_text(m).strip()
            if n and n not in names:
                names.append(n)
    return names


def _tally_date_vars(from_date: str, to_date: str):
    cur_fy_start = _current_indian_fy_start_year()
    f_date = (from_date or f"{cur_fy_start}-04-01").strip()
    t_date = (to_date or f"{cur_fy_start + 1}-03-31").strip()

    def _to_tally(d: str) -> str:
        try:
            return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%Y%m%d")
        except Exception:
            return ""

    sv = ""
    ft, tt = _to_tally(f_date), _to_tally(t_date)
    if ft:
        sv += f"<SVFROMDATE>{ft}</SVFROMDATE>"
    if tt:
        sv += f"<SVTODATE>{tt}</SVTODATE>"
    return f_date, t_date, sv


def _fetch_tally_group_balances(from_date: str, to_date: str) -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    _, _, sv_dates = _tally_date_vars(from_date, to_date)
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>GroupBalances</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        {sv_dates}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="GroupBalances" ISINITIALIZE="Yes">
            <TYPE>Group</TYPE>
            <FETCH>Name, Parent, PrimaryGroup, IsRevenue, ClosingBalance</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    # 1. Fetch date-filtered Trial Balance report from Tally (respects SVFROMDATE & SVTODATE)
    tb_map = {}
    try:
        tb_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Trial Balance</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        {sv_dates}
        <EXPLODEFLAG>Yes</EXPLODEFLAG>
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
        tb_raw = send_tally_request(tb_xml, timeout=20)
        for name_raw, info_body in re.findall(
            r"<DSPACCNAME>\s*<DSPDISPNAME>(.*?)</DSPDISPNAME>\s*</DSPACCNAME>\s*<DSPACCINFO>(.*?)</DSPACCINFO>",
            tb_raw,
            re.DOTALL,
        ):
            nm = " ".join(clean_xml_text(name_raw).split()).lower()
            if not nm:
                continue
            dr_m = re.search(r"<DSPCLDRAMTA?>(.*?)</DSPCLDRAMTA?>", info_body, re.DOTALL)
            cr_m = re.search(r"<DSPCLCRAMTA?>(.*?)</DSPCLCRAMTA?>", info_body, re.DOTALL)
            dr = _safe_float(dr_m.group(1)) if dr_m else 0.0
            cr = _safe_float(cr_m.group(1)) if cr_m else 0.0
            tb_map[nm] = (round(dr, 2), round(cr, 2))
    except Exception:
        tb_map = {}

    raw = send_tally_request(xml_req, timeout=20)
    REV_GROUPS = {
        "sales accounts", "purchase accounts", "direct expenses",
        "indirect expenses", "direct incomes", "indirect incomes",
    }
    out = []
    for m in re.finditer(r'<GROUP\b[^>]*NAME="([^"]+)"[^>]*>(.*?)</GROUP>', raw, re.DOTALL):
        name = clean_xml_text(m.group(1)).strip()
        body = m.group(2)
        if not name:
            continue
        p_m = re.search(r"<PARENT\b[^>]*>(.*?)</PARENT>", body, re.DOTALL)
        pg_m = re.search(r"<PRIMARYGROUP\b[^>]*>(.*?)</PRIMARYGROUP>", body, re.DOTALL)
        rev_m = re.search(r"<ISREVENUE\b[^>]*>(.*?)</ISREVENUE>", body, re.DOTALL)
        cb_m = re.search(r"<CLOSINGBALANCE\b[^>]*>(.*?)</CLOSINGBALANCE>", body, re.DOTALL)
        parent = (clean_xml_text(p_m.group(1)).replace("&#4;", "").strip()) if p_m else ""
        prim_grp = (clean_xml_text(pg_m.group(1)).replace("&#4;", "").strip()) if pg_m else ""
        is_rev_tag = (clean_xml_text(rev_m.group(1)).strip().lower() == "yes") if rev_m else False
        is_rev = is_rev_tag or (name.lower() in REV_GROUPS) or (parent.lower() in REV_GROUPS) or (prim_grp.lower() in REV_GROUPS)

        norm_name = " ".join(name.split()).lower()
        if tb_map:
            dr, cr = tb_map.get(norm_name, (0.0, 0.0))
            signed = round(cr - dr, 2)
        else:
            raw_cb = clean_xml_text(cb_m.group(1)).replace(",", "") if cb_m else "0"
            num_m = re.search(r"([-+]?\d*\.?\d+)", raw_cb)
            signed = float(num_m.group(1)) if num_m else 0.0

        out.append({
            "name": name,
            "parent": parent,
            "primary_group": prim_grp,
            "is_top_level": (not parent or parent.lower() == "primary"),
            "is_revenue": is_rev,
            "signed_balance": round(signed, 2),
            "amount": round(abs(signed), 2),
        })
    return out


def fetch_tally_group_ledgers(group_name: str, from_date: str = "", to_date: str = "") -> List[dict]:
    _, company_name, _, _ = get_runtime_tally_config()
    f_date, t_date, sv_dates = _tally_date_vars(from_date, to_date)
    gname = (group_name or "").strip()
    if not gname:
        return []

    # Fetch date-filtered balances via Tally's Group Summary report
    gs_map = {}
    try:
        gs_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Group Summary</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        <GROUPNAME>{xml_escape(gname)}</GROUPNAME>
        {sv_dates}
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
        gs_raw = send_tally_request(gs_xml, timeout=15)
        for name_raw, info_body in re.findall(
            r"<DSPACCNAME>\s*<DSPDISPNAME>(.*?)</DSPDISPNAME>\s*</DSPACCNAME>\s*<DSPACCINFO>(.*?)</DSPACCINFO>",
            gs_raw,
            re.DOTALL,
        ):
            nm = " ".join(clean_xml_text(name_raw).split()).lower()
            if not nm:
                continue
            dr_m = re.search(r"<DSPCLDRAMTA?>(.*?)</DSPCLDRAMTA?>", info_body, re.DOTALL)
            cr_m = re.search(r"<DSPCLCRAMTA?>(.*?)</DSPCLCRAMTA?>", info_body, re.DOTALL)
            dr = _safe_float(dr_m.group(1)) if dr_m else 0.0
            cr = _safe_float(cr_m.group(1)) if cr_m else 0.0
            gs_map[nm] = (round(dr, 2), round(cr, 2))
    except Exception:
        gs_map = {}
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>GroupLedgers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        {sv_dates}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="GroupLedgers" ISINITIALIZE="Yes">
            <TYPE>Ledger</TYPE>
            <CHILDOF>{xml_escape(gname)}</CHILDOF>
            <FETCH>Name, Parent, ClosingBalance</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw = send_tally_request(xml_req, timeout=15)
    out = []
    for m in re.finditer(r'<LEDGER\b[^>]*NAME="([^"]+)"[^>]*>(.*?)</LEDGER>', raw, re.DOTALL):
        name = clean_xml_text(m.group(1)).strip()
        body = m.group(2)
        if not name:
            continue
        p_m = re.search(r"<PARENT\b[^>]*>(.*?)</PARENT>", body, re.DOTALL)
        cb_m = re.search(r"<CLOSINGBALANCE\b[^>]*>(.*?)</CLOSINGBALANCE>", body, re.DOTALL)
        parent = (clean_xml_text(p_m.group(1)).replace("&#4;", "").strip()) if p_m else ""
        norm_parent = " ".join(parent.split()).lower()
        norm_gname = " ".join(gname.split()).lower()
        if norm_parent and norm_parent != norm_gname:
            continue
        norm_name = " ".join(name.split()).lower()
        if gs_map:
            dr, cr = gs_map.get(norm_name, (0.0, 0.0))
            signed = round(cr - dr, 2)
        else:
            raw_cb = clean_xml_text(cb_m.group(1)).replace(",", "") if cb_m else "0"
            num_m = re.search(r"([-+]?\d*\.?\d+)", raw_cb)
            signed = float(num_m.group(1)) if num_m else 0.0
        if abs(signed) < 0.01:
            continue
        out.append({
            "name": name,
            "parent": parent,
            "signed_balance": round(signed, 2),
            "amount": round(abs(signed), 2),
            "debit": round(abs(signed), 2) if signed < 0 else 0.0,
            "credit": round(abs(signed), 2) if signed > 0 else 0.0,
            "is_ledger": True,
            "children": [],
        })
    out.sort(key=lambda x: (-x["amount"], x["name"].lower()))
    return out


_account_tree_cache = {"key": None, "at": 0.0, "data": None}


def _build_tally_account_trees(from_date: str, to_date: str) -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    cache_key = (company_name, from_date, to_date)
    now = time.time()
    if _account_tree_cache["key"] == cache_key and (now - _account_tree_cache["at"]) < 45.0 and _account_tree_cache["data"]:
        return _account_tree_cache["data"]
    try:
        groups = _fetch_tally_group_balances(from_date, to_date)
    except Exception:
        return {
            "liabilities_tree": [],
            "assets_tree": [],
            "liabilities_total": 0.0,
            "assets_total": 0.0,
            "expenses_tree": [],
            "incomes_tree": [],
            "tb_tree": [],
        }

    children_by_parent = {}
    for g in groups:
        pkey = (g["parent"] or "Primary").strip().lower()
        children_by_parent.setdefault(pkey, []).append({
            "name": g["name"],
            "amount": g["amount"],
            "signed_balance": g["signed_balance"],
            "debit": g["amount"] if g["signed_balance"] < 0 else 0.0,
            "credit": g["amount"] if g["signed_balance"] > 0 else 0.0,
            "is_revenue": g["is_revenue"],
            "is_top_level": g["is_top_level"],
            "is_ledger": False,
        })

    def _attach_children(node: dict, depth: int = 0) -> dict | None:
        if depth > 6:
            return {**node, "children": [], "can_expand": False}
        key = node["name"].strip().lower()
        sub_grps = []
        for c in children_by_parent.get(key, []):
            attached = _attach_children(c, depth + 1)
            if attached is not None:
                sub_grps.append(attached)
        if node["amount"] == 0 and not sub_grps:
            return None
        return {**node, "children": sub_grps, "can_expand": True}

    LIAB_PRIMARIES = {"capital account", "loans (liability)", "current liabilities", "branch / divisions", "suspense a/c"}
    ASSET_PRIMARIES = {"fixed assets", "investments", "current assets", "misc. expenses (asset)"}
    EXPENSE_PRIMARIES = {"purchase accounts", "direct expenses", "indirect expenses"}
    INCOME_PRIMARIES = {"sales accounts", "direct incomes", "indirect incomes"}

    top_groups = [
        attached
        for g in children_by_parent.get("primary", [])
        if (attached := _attach_children(g)) is not None
    ]

    liabilities_tree = []
    assets_tree = []
    expenses_tree = []
    incomes_tree = []
    rev_net = 0.0

    for node in top_groups:
        low = node["name"].strip().lower()
        if node.get("is_revenue") or low in EXPENSE_PRIMARIES or low in INCOME_PRIMARIES:
            rev_net += node["signed_balance"]
            if low in EXPENSE_PRIMARIES or (low not in INCOME_PRIMARIES and node["signed_balance"] < 0):
                expenses_tree.append(node)
            else:
                incomes_tree.append(node)
        else:
            if low in LIAB_PRIMARIES or (low not in ASSET_PRIMARIES and node["signed_balance"] >= 0):
                liabilities_tree.append(node)
            else:
                assets_tree.append(node)

    if abs(rev_net) > 0.01:
        pnl_node = {
            "name": "Profit & Loss A/c",
            "amount": round(abs(rev_net), 2),
            "signed_balance": round(rev_net, 2),
            "debit": round(abs(rev_net), 2) if rev_net < 0 else 0.0,
            "credit": round(abs(rev_net), 2) if rev_net >= 0 else 0.0,
            "is_ledger": False,
            "children": [],
        }
        if rev_net >= 0:
            liabilities_tree.append(pnl_node)
        else:
            assets_tree.append(pnl_node)

    liab_total = round(sum(n["amount"] for n in liabilities_tree), 2)
    asset_total = round(sum(n["amount"] for n in assets_tree), 2)
    result = {
        "liabilities_tree": liabilities_tree,
        "assets_tree": assets_tree,
        "liabilities_total": liab_total,
        "assets_total": asset_total,
        "expenses_tree": expenses_tree,
        "incomes_tree": incomes_tree,
        "tb_tree": top_groups,
    }
    _account_tree_cache["key"] = cache_key
    _account_tree_cache["at"] = time.time()
    _account_tree_cache["data"] = result
    return result


def fetch_tally_pnl(from_date: str = "", to_date: str = "") -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    f_date, t_date, sv_dates = _tally_date_vars(from_date, to_date)
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Profit and Loss</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        {sv_dates}
        <EXPLODEFLAG>Yes</EXPLODEFLAG>
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw = send_tally_request(xml_req, timeout=25)
    tokens = re.findall(r"<(PLNAME|DSPACCNAME|PLAMT)\b[^>]*>(.*?)</\1>", raw, re.DOTALL)

    EXPENSE_HINTS = {
        "opening stock", "purchase accounts", "direct expenses", "indirect expenses",
        "gross profit c/o", "nett profit", "net profit",
    }
    INCOME_HINTS = {
        "sales accounts", "direct incomes", "indirect incomes", "closing stock",
        "gross profit b/f", "nett loss", "net loss",
    }

    expenses = []
    incomes = []
    pending_name = ""
    last_side = "expense"

    for tag, body in tokens:
        if tag in {"PLNAME", "DSPACCNAME"}:
            m = re.search(r"<DSPDISPNAME>(.*?)</DSPDISPNAME>", body, re.DOTALL)
            pending_name = clean_xml_text(m.group(1)) if m else clean_xml_text(body)
        elif tag == "PLAMT" and pending_name:
            sub_m = re.search(r"<PLSUBAMT>(.*?)</PLSUBAMT>", body, re.DOTALL)
            main_m = re.search(r"<PLMAINAMT>(.*?)</PLMAINAMT>", body, re.DOTALL)
            sub_val = _safe_float(sub_m.group(1)) if sub_m else 0.0
            main_val = _safe_float(main_m.group(1)) if main_m else 0.0
            amount = main_val if main_val > 0 else sub_val
            is_sub = main_val == 0 and sub_val > 0

            low = pending_name.strip().lower()
            if low in EXPENSE_HINTS:
                side = "expense"
            elif low in INCOME_HINTS:
                side = "income"
            else:
                side = last_side
            if not is_sub:
                last_side = side

            if amount > 0 or not is_sub:
                row = {"name": pending_name, "amount": round(amount, 2), "is_sub": is_sub}
                if side == "expense":
                    expenses.append(row)
                else:
                    incomes.append(row)
            pending_name = ""

    if not expenses and not incomes:
        logger.warning(f"P&L XML returned 0 parsed rows (raw={raw[:400]}), using Group Collection fallback")
        for g in _fetch_tally_group_balances(f_date, t_date):
            if not g["is_revenue"] or g["amount"] == 0:
                continue
            row = {"name": g["name"], "amount": g["amount"], "is_sub": bool(g["parent"] and g["parent"].lower() != "primary")}
            if g["signed_balance"] < 0:
                expenses.append(row)
            else:
                incomes.append(row)

    exp_total = round(sum(r["amount"] for r in expenses if not r["is_sub"]), 2)
    inc_total = round(sum(r["amount"] for r in incomes if not r["is_sub"]), 2)
    if exp_total == 0 and expenses:
        exp_total = round(sum(r["amount"] for r in expenses), 2)
    if inc_total == 0 and incomes:
        inc_total = round(sum(r["amount"] for r in incomes), 2)
    trees = _build_tally_account_trees(f_date, t_date)
    return {
        "company": company_name,
        "from_date": f_date,
        "to_date": t_date,
        "expenses": expenses,
        "incomes": incomes,
        "expenses_tree": trees["expenses_tree"],
        "incomes_tree": trees["incomes_tree"],
        "expenses_total": exp_total,
        "incomes_total": inc_total,
        "available_fys": get_available_fys(),
    }


def fetch_tally_trial_balance(from_date: str = "", to_date: str = "") -> dict:
    _, company_name, _, _ = get_runtime_tally_config()
    f_date, t_date, sv_dates = _tally_date_vars(from_date, to_date)
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Trial Balance</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{xml_escape(company_name)}</SVCURRENTCOMPANY>
        {sv_dates}
        <EXPLODEFLAG>Yes</EXPLODEFLAG>
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
    raw = send_tally_request(xml_req, timeout=25)
    blocks = re.findall(
        r"<DSPACCNAME>\s*<DSPDISPNAME>(.*?)</DSPDISPNAME>\s*</DSPACCNAME>\s*<DSPACCINFO>(.*?)</DSPACCINFO>",
        raw,
        re.DOTALL,
    )
    rows = []
    total_dr = 0.0
    total_cr = 0.0
    for name_raw, info_body in blocks:
        name = clean_xml_text(name_raw)
        if not name:
            continue
        dr_m = re.search(r"<DSPCLDRAMTA?>(.*?)</DSPCLDRAMTA?>", info_body, re.DOTALL)
        cr_m = re.search(r"<DSPCLCRAMTA?>(.*?)</DSPCLCRAMTA?>", info_body, re.DOTALL)
        dr = _safe_float(dr_m.group(1)) if dr_m else 0.0
        cr = _safe_float(cr_m.group(1)) if cr_m else 0.0
        if dr == 0 and cr == 0:
            continue
        total_dr = round(total_dr + dr, 2)
        total_cr = round(total_cr + cr, 2)
        rows.append({"name": name, "debit": round(dr, 2), "credit": round(cr, 2)})

    if not rows:
        for g in _fetch_tally_group_balances(f_date, t_date):
            if g["amount"] == 0:
                continue
            dr = g["amount"] if g["signed_balance"] < 0 else 0.0
            cr = g["amount"] if g["signed_balance"] > 0 else 0.0
            if g["is_top_level"]:
                total_dr = round(total_dr + dr, 2)
                total_cr = round(total_cr + cr, 2)
            rows.append({"name": g["name"], "debit": dr, "credit": cr, "is_sub": not g["is_top_level"]})

    trees = _build_tally_account_trees(f_date, t_date)
    return {
        "company": company_name,
        "from_date": f_date,
        "to_date": t_date,
        "rows": rows,
        "tree": trees["tb_tree"],
        "total_debit": total_dr,
        "total_credit": total_cr,
        "available_fys": get_available_fys(),
    }
