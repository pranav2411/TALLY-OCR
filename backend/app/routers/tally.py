import json
import os
import subprocess
import sys
from datetime import datetime
from typing import Dict, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ProductBom, ProductBomComponent, StockItem, StockMovement, TallyConfig
from app.services.tally_service import (
    fetch_tally_boms,
    fetch_tally_company_details,
    fetch_tally_customers,
    fetch_tally_ledgers,
    fetch_tally_po_voucher_types,
    fetch_tally_sales_voucher_types,
    fetch_tally_stock_groups,
    fetch_tally_stock_items,
    fetch_tally_suppliers,
    get_ledger_mapping_config,
    get_runtime_tally_config,
    get_tally_status,
)

router = APIRouter(prefix="/api/tally", tags=["tally"])


class TallySettingsUpdate(BaseModel):
    tally_url: str
    tally_company: str
    purchase_ledger: str = "Purchase Ledger"
    sales_ledger: str = "Sales"
    company_state_code: str = "08"
    cgst_ledger: str = "CGST"
    sgst_ledger: str = "SGST"
    igst_ledger: str = "IGST"
    freight_ledger: str = "Freight Charges"
    packing_ledger: str = "Packing Charges"
    other_ledger: str = "Other Charges"
    round_off_ledger: str = "Round Off"
    gemini_api_key: Optional[str] = None
    enabled_tabs: Optional[Dict[str, bool]] = None
    tally_exe_path: Optional[str] = None
    tally_data_path: Optional[str] = None
    tally_username: Optional[str] = None
    tally_password: Optional[str] = None
    tally_auto_launch: Optional[bool] = None
    auto_sync_enabled: Optional[bool] = None
    auto_sync_interval_minutes: Optional[int] = None


class TestConnectionRequest(BaseModel):
    tally_url: str
    tally_company: Optional[str] = None


@router.get("/status")
def check_status():
    return get_tally_status()


DEFAULT_ENABLED_TABS = {
    "po": True,
    "purchase_invoices": True,
    "so": True,
    "si": True,
    "pi": True,
    "stock": True,
    "bom": True,
    "ocr": True,
    "vendors": True,
    "payments": True,
    "reports": True,
    "balance_sheet": True,
    "ca_suite": True,
    "gst_reports": True,
}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)):
    url, company, ledger, gemini_key = get_runtime_tally_config(db=db)
    lmap = get_ledger_mapping_config(db=db)
    cfg = db.query(TallyConfig).filter(TallyConfig.id == 1).first()
    enabled_tabs = dict(DEFAULT_ENABLED_TABS)
    if cfg and cfg.enabled_tabs:
        try:
            parsed = json.loads(cfg.enabled_tabs)
            if isinstance(parsed, dict):
                enabled_tabs.update({k: bool(v) for k, v in parsed.items()})
        except Exception:
            pass
    return {
        "tally_url": url,
        "tally_company": company,
        "purchase_ledger": ledger,
        **lmap,
        "enabled_tabs": enabled_tabs,
        "tally_exe_path": (cfg.tally_exe_path or "") if cfg else "",
        "tally_data_path": (cfg.tally_data_path or "") if cfg else "",
        "tally_username": (cfg.tally_username or "") if cfg else "",
        "has_tally_password": bool(cfg and cfg.tally_password),
        "tally_auto_launch": bool(cfg and cfg.tally_auto_launch),
        "auto_sync_enabled": bool(cfg and cfg.auto_sync_enabled),
        "auto_sync_interval_minutes": int(cfg.auto_sync_interval_minutes or 15) if cfg else 15,
        "has_gemini_key": bool(gemini_key),
        "gemini_api_key_masked": f"...{gemini_key[-6:]}" if len(gemini_key) > 6 else ("Set" if gemini_key else ""),
    }


@router.put("/settings")
def update_settings(payload: TallySettingsUpdate, db: Session = Depends(get_db)):
    cfg = db.query(TallyConfig).filter(TallyConfig.id == 1).first()
    if not cfg:
        cfg = TallyConfig(id=1)
        db.add(cfg)
    cfg.tally_url = payload.tally_url.strip().rstrip("/")
    cfg.tally_company = payload.tally_company.strip()
    cfg.purchase_ledger = (payload.purchase_ledger or "Purchase Ledger").strip()
    cfg.sales_ledger = (payload.sales_ledger or "Sales").strip()
    cfg.company_state_code = (payload.company_state_code or "08").strip()
    cfg.cgst_ledger = (payload.cgst_ledger or "CGST").strip()
    cfg.sgst_ledger = (payload.sgst_ledger or "SGST").strip()
    cfg.igst_ledger = (payload.igst_ledger or "IGST").strip()
    cfg.freight_ledger = (payload.freight_ledger or "Freight Charges").strip()
    cfg.packing_ledger = (payload.packing_ledger or "Packing Charges").strip()
    cfg.other_ledger = (payload.other_ledger or "Other Charges").strip()
    cfg.round_off_ledger = (payload.round_off_ledger or "Round Off").strip()
    if payload.gemini_api_key is not None and payload.gemini_api_key.strip() != "":
        cfg.gemini_api_key = payload.gemini_api_key.strip()
    if payload.enabled_tabs is not None:
        cfg.enabled_tabs = json.dumps({k: bool(v) for k, v in payload.enabled_tabs.items()})
    if payload.tally_exe_path is not None:
        cfg.tally_exe_path = payload.tally_exe_path.strip().strip('"')
    if payload.tally_data_path is not None:
        cfg.tally_data_path = payload.tally_data_path.strip().strip('"')
    if payload.tally_username is not None:
        cfg.tally_username = payload.tally_username.strip()
    if payload.tally_password is not None and payload.tally_password.strip() != "":
        cfg.tally_password = payload.tally_password.strip()
    if payload.tally_auto_launch is not None:
        cfg.tally_auto_launch = bool(payload.tally_auto_launch)
    if payload.auto_sync_enabled is not None:
        cfg.auto_sync_enabled = bool(payload.auto_sync_enabled)
    if payload.auto_sync_interval_minutes is not None:
        cfg.auto_sync_interval_minutes = max(1, min(240, int(payload.auto_sync_interval_minutes)))
    cfg.updated_at = datetime.utcnow()
    db.commit()
    return {"message": "Tally settings saved", "status": get_tally_status()}


def _resolve_tally_exe(custom_path: str = "") -> str:
    candidates = [
        (custom_path or "").strip().strip('"'),
        r"C:\Program Files\TallyPrime\tally.exe",
        r"C:\Program Files (x86)\TallyPrime\tally.exe",
        r"C:\Program Files\Tally\TallyPrime\tally.exe",
        r"C:\TallyPrime\tally.exe",
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return ""


def launch_tally_process(db: Session) -> dict:
    status = get_tally_status()
    if status.get("connected"):
        return {"launched": False, "already_running": True, "message": "TallyPrime is already running and connected."}

    cfg = db.query(TallyConfig).filter(TallyConfig.id == 1).first()
    exe_path = _resolve_tally_exe(cfg.tally_exe_path if cfg else "")
    if not exe_path:
        raise HTTPException(
            status_code=400,
            detail="Tally.exe not found. Please set the exact path (e.g. C:\\Program Files\\TallyPrime\\tally.exe) in Tally Settings.",
        )

    cmd = [exe_path]
    if cfg and cfg.tally_data_path and os.path.isdir(cfg.tally_data_path.strip()):
        cmd.append(f"/Data:{cfg.tally_data_path.strip()}")

    kwargs = {"cwd": os.path.dirname(exe_path)}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(cmd, **kwargs)
    return {
        "launched": True,
        "already_running": False,
        "exe_path": exe_path,
        "message": f"Launching TallyPrime ({os.path.basename(exe_path)})... It will connect automatically in a few seconds.",
    }


def auto_launch_tally_if_enabled(db: Session) -> None:
    cfg = db.query(TallyConfig).filter(TallyConfig.id == 1).first()
    if not cfg or not cfg.tally_auto_launch:
        return
    try:
        launch_tally_process(db)
    except Exception:
        pass


@router.post("/launch")
def launch_tally(db: Session = Depends(get_db)):
    return launch_tally_process(db)


def _detect_default_mail_app() -> dict:
    if sys.platform != "win32":
        return {"configured": True, "app_name": "System Default Mail", "prog_id": ""}
    try:
        import winreg

        prog_id = ""
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\mailto\UserChoice",
            ) as k:
                prog_id, _ = winreg.QueryValueEx(k, "ProgId")
        except Exception:
            pass

        cmd_str = ""
        if prog_id:
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command") as k:
                    cmd_str, _ = winreg.QueryValueEx(k, "")
            except Exception:
                pass
        if not cmd_str:
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"mailto\shell\open\command") as k:
                    cmd_str, _ = winreg.QueryValueEx(k, "")
            except Exception:
                pass

        raw = f"{prog_id} {cmd_str}".lower()
        if "outlook" in raw:
            name = "Microsoft Outlook"
        elif "chrome" in raw:
            name = "Google Chrome (Webmail / Gmail)"
        elif "msedge" in raw or "edge" in raw:
            name = "Microsoft Edge (Webmail)"
        elif "firefox" in raw:
            name = "Mozilla Firefox (Webmail)"
        elif "thunderbird" in raw:
            name = "Mozilla Thunderbird"
        elif "windowscommunicationsapps" in raw or "hxmail" in raw:
            name = "Windows Mail"
        elif prog_id or cmd_str:
            name = prog_id or os.path.basename(cmd_str.strip('"').split('"')[0])
        else:
            name = "Not configured"
        return {"configured": name != "Not configured", "app_name": name, "prog_id": prog_id}
    except Exception:
        return {"configured": False, "app_name": "Unknown", "prog_id": ""}


def _detect_whatsapp_status() -> dict:
    if sys.platform != "win32":
        return {
            "desktop_installed": False,
            "desktop_running": False,
            "note": "WhatsApp Web runs in your browser (login is managed by your browser).",
        }
    installed = False
    running = False
    try:
        local_app = os.environ.get("LOCALAPPDATA", "")
        if os.path.isfile(os.path.join(local_app, "WhatsApp", "WhatsApp.exe")):
            installed = True
        pkg_dir = os.path.join(local_app, "Packages")
        if os.path.isdir(pkg_dir):
            for entry in os.listdir(pkg_dir):
                if "whatsapp" in entry.lower():
                    installed = True
                    break
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq WhatsApp.exe"],
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=3,
        ).decode(errors="ignore")
        if "whatsapp.exe" in out.lower():
            running = True
            installed = True
    except Exception:
        pass
    return {
        "desktop_installed": installed,
        "desktop_running": running,
        "note": (
            "WhatsApp Desktop is running."
            if running
            else (
                "WhatsApp Desktop installed (not running); wa.me will open WhatsApp Desktop or Web."
                if installed
                else "Uses WhatsApp Web in your browser (make sure web.whatsapp.com is logged in)."
            )
        ),
    }


@router.get("/comm-status")
def get_comm_status():
    return {
        "mail": _detect_default_mail_app(),
        "whatsapp": _detect_whatsapp_status(),
    }


@router.post("/test-connection")
def test_connection(payload: TestConnectionRequest):
    return get_tally_status(custom_url=payload.tally_url, custom_company=payload.tally_company)


@router.get("/stock-groups")
def get_stock_groups(db: Session = Depends(get_db)):
    try:
        groups = fetch_tally_stock_groups()
        if groups:
            return {"groups": groups, "source": "tally"}
    except Exception:
        pass
    rows = db.query(StockItem.tally_parent).distinct().all()
    groups = sorted({r[0].strip() for r in rows if r[0] and r[0].strip()})
    return {"groups": groups, "source": "local"}


@router.post("/sync-stock")
def sync_stock(db: Session = Depends(get_db)):
    try:
        items = fetch_tally_stock_items(limit=25000)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch stock from Tally: {e}")

    created_count = 0
    updated_count = 0
    for it in items:
        name = (it.get("name") or "").strip()
        if not name:
            continue
        existing = db.query(StockItem).filter(StockItem.name == name).first()
        qty = float(it.get("stock_quantity") or 0.0)
        rate = float(it.get("rate") or 0.0)
        unit = str(it.get("unit") or "pcs")
        parent = str(it.get("parent_group") or "STORE")
        cat = str(it.get("category") or parent or "Material")

        if existing:
            existing.stock_quantity = qty
            existing.unit = unit
            existing.category = cat
            existing.tally_parent = parent
            if rate > 0:
                existing.valuation_rate = rate
                existing.rate_source = "Tally Closing Rate"
            updated_count += 1
        else:
            db.add(
                StockItem(
                    name=name,
                    stock_quantity=qty,
                    unit=unit,
                    category=cat,
                    tally_parent=parent,
                    valuation_rate=rate,
                    rate_source="Tally Closing Rate" if rate > 0 else "Tally Sync",
                )
            )
            created_count += 1

    db.add(
        StockMovement(
            item_name="ALL_ITEMS",
            movement_type="TALLY_SYNC",
            quantity=float(created_count + updated_count),
            unit="items",
            rate=0.0,
            reference_type="TALLY",
            reference_no="SYNC",
            notes=f"Synced {created_count} new, {updated_count} updated items from Tally.",
        )
    )
    db.commit()
    return {
        "success": True,
        "total_fetched": len(items),
        "created": created_count,
        "updated": updated_count,
        "message": f"Synced {len(items)} stock items from Tally ({created_count} new, {updated_count} updated).",
    }


@router.post("/sync-boms")
def sync_boms(db: Session = Depends(get_db)):
    try:
        boms = fetch_tally_boms(limit=10000)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch BOMs from Tally: {e}")

    synced = 0
    for b in boms:
        prod_name = b["product_name"]
        existing = db.query(ProductBom).filter(ProductBom.product_name == prod_name).first()
        if not existing:
            existing = ProductBom(
                product_name=prod_name,
                bom_name=b["bom_name"],
                base_quantity=b["base_quantity"],
                base_unit=b["base_unit"],
                parent_group=b["parent_group"],
                source="TALLY",
            )
            db.add(existing)
            db.flush()
        else:
            existing.bom_name = b["bom_name"]
            existing.base_quantity = b["base_quantity"]
            existing.base_unit = b["base_unit"]
            existing.parent_group = b["parent_group"]
            existing.source = "TALLY"
            existing.components.clear()
            db.flush()

        for c in b["components"]:
            existing.components.append(
                ProductBomComponent(
                    item_name=c["item_name"],
                    quantity=float(c["quantity"] or 1.0),
                    unit=c["unit"] or "pcs",
                    godown=c.get("godown") or "Store",
                )
            )
        synced += 1

    db.commit()
    return {"success": True, "synced": synced, "message": f"Synced {synced} product BOMs from Tally."}


@router.get("/suppliers")
def list_suppliers(query: str = "", refresh: bool = False):
    try:
        rows = fetch_tally_suppliers(refresh=refresh)
    except Exception as e:
        return {"suppliers": [], "warning": f"Tally offline: {e}"}
    q = query.strip().lower()
    if q:
        rows = [r for r in rows if q in r["name"].lower() or q in (r.get("gst") or "").lower()]
    return {"suppliers": rows[:100]}


@router.get("/customers")
def list_customers(query: str = "", refresh: bool = False):
    try:
        rows = fetch_tally_customers(refresh=refresh)
    except Exception as e:
        return {"customers": [], "warning": f"Tally offline: {e}"}
    q = query.strip().lower()
    if q:
        rows = [r for r in rows if q in r["name"].lower() or q in (r.get("gst") or "").lower()]
    return {"customers": rows[:100]}


@router.get("/po-voucher-types")
def list_po_voucher_types():
    try:
        vtypes = fetch_tally_po_voucher_types()
        if vtypes:
            return {"voucher_types": vtypes}
    except Exception:
        pass
    return {"voucher_types": ["Purchase Order (PART)", "Purchase Order (JOB WORK)", "Purchase Order"]}


@router.get("/sales-voucher-types")
def list_sales_voucher_types():
    try:
        vtypes = fetch_tally_sales_voucher_types()
        if vtypes:
            return {"voucher_types": vtypes}
    except Exception:
        pass
    return {"voucher_types": ["Sales", "Retail", "Wholesale", "Project", "Online", "Export"]}


@router.get("/ledgers")
def list_ledgers():
    try:
        return {"ledgers": fetch_tally_ledgers()}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Tally offline: {e}")


@router.get("/logs")
def get_backend_logs(lines: int = 150):
    import os
    from pathlib import Path

    data_dir = os.environ.get("TALLY_DATA_DIR", "").strip()
    log_file = (Path(data_dir) / "logs" / "backend.log") if data_dir else (Path(__file__).resolve().parents[2] / "logs" / "backend.log")
    if not log_file.exists():
        return {"log_path": str(log_file), "lines": ["No log file created yet."]}
    content = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    return {"log_path": str(log_file), "lines": content[-max(10, min(lines, 500)):]}


@router.get("/company-info")
def get_company_info(refresh: bool = False):
    return fetch_tally_company_details(force_refresh=refresh)
