import base64
import hashlib
import hmac
import json
import os
import platform
import struct
import subprocess
import uuid
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Optional

_EPOCH = date(2026, 1, 1)
# Signing secret shared with scripts/generate_license.py
_LICENSE_HMAC_SECRET = b"TALLY-LIVE-ERP-2026-AKFD-SIGNING-SECRET-V1"


def _normalize_key(raw_key: str) -> str:
    return "".join(ch for ch in (raw_key or "").upper() if ch.isalnum())


def format_license_key(clean_32: str) -> str:
    s = _normalize_key(clean_32)
    return "-".join(s[i : i + 4] for i in range(0, len(s), 4))


def get_machine_id() -> str:
    """
    Returns a stable hardware-bound Device ID for this PC: TL-XXXX-XXXX-XXXX.
    Uses Windows MachineGuid (Registry) when on Windows, IOPlatformUUID on macOS,
    or MAC/node fallback.
    """
    override = os.environ.get("TALLY_TEST_MACHINE_ID", "").strip()
    if override:
        return override.upper()

    raw_hw = ""
    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                val, _ = winreg.QueryValueEx(key, "MachineGuid")
                if val:
                    raw_hw = str(val).strip()
        except Exception:
            pass
    elif sys_name == "darwin":
        try:
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
            )
            for line in out.splitlines():
                if "IOPlatformUUID" in line and "=" in line:
                    raw_hw = line.split("=")[-1].strip().strip('"')
                    break
        except Exception:
            pass

    if not raw_hw:
        raw_hw = f"{platform.node()}-{uuid.getnode()}"

    digest = hashlib.sha256(f"TALLY-LIVE-HW:{raw_hw}".encode("utf-8")).hexdigest().upper()
    return f"TL-{digest[0:4]}-{digest[4:8]}-{digest[8:12]}"


def _machine_tag(machine_id: str) -> bytes:
    return hashlib.sha256(machine_id.strip().upper().encode("utf-8")).digest()[:4]


def create_signed_license_key(machine_id: str, days: int = 365) -> Dict[str, str]:
    """
    Generates a 32-char Base32 license key locked to `machine_id` and `days` (0 = lifetime).
    """
    mid = machine_id.strip().upper()
    if days and days > 0:
        exp_date = date.today() + timedelta(days=int(days))
        exp_days = max(1, (exp_date - _EPOCH).days)
        exp_str = exp_date.isoformat()
    else:
        exp_days = 0
        exp_str = "LIFETIME"

    header = struct.pack(">BBH", 1, 1, exp_days) + _machine_tag(mid)  # 8 bytes
    crc16 = zlib.crc32(header) & 0xFFFF
    payload = header + struct.pack(">H", crc16)  # 10 bytes
    sig = hmac.new(_LICENSE_HMAC_SECRET, payload, hashlib.sha256).digest()[:10]  # 10 bytes
    raw_20 = payload + sig
    b32 = base64.b32encode(raw_20).decode("ascii")
    return {
        "license_key": format_license_key(b32),
        "machine_id": mid,
        "expires_at": exp_str,
    }


def verify_license_key(raw_key: str, machine_id: Optional[str] = None) -> Dict:
    """
    Verifies a 32-char license key's format, CRC16 checksum, HMAC-SHA256 signature,
    1-PC hardware lock, and expiry date.
    """
    clean = _normalize_key(raw_key)
    if len(clean) != 32:
        return {"valid": False, "error": "License key must be exactly 32 characters (8 groups of 4)."}

    try:
        raw_20 = base64.b32decode(clean, casefold=True)
    except Exception:
        return {"valid": False, "error": "Invalid license key characters (checksum failed)."}

    if len(raw_20) != 20:
        return {"valid": False, "error": "Invalid license key length."}

    payload, sig = raw_20[:10], raw_20[10:]
    expected_sig = hmac.new(_LICENSE_HMAC_SECRET, payload, hashlib.sha256).digest()[:10]
    if not hmac.compare_digest(sig, expected_sig):
        return {"valid": False, "error": "Invalid license key signature."}

    header, crc16 = payload[:8], struct.unpack(">H", payload[8:10])[0]
    if (zlib.crc32(header) & 0xFFFF) != crc16:
        return {"valid": False, "error": "License key checksum mismatch."}

    version, _flags, exp_days = struct.unpack(">BBH", header[:4])
    if version != 1:
        return {"valid": False, "error": "Unsupported license key version."}

    current_mid = (machine_id or get_machine_id()).strip().upper()
    if header[4:8] != _machine_tag(current_mid):
        return {
            "valid": False,
            "error": f"This license key is locked to another PC and cannot be activated on {current_mid}.",
        }

    if exp_days == 0:
        return {
            "valid": True,
            "machine_id": current_mid,
            "expires_at": "LIFETIME",
            "days_left": None,
            "license_key": format_license_key(clean),
        }

    exp_date = _EPOCH + timedelta(days=exp_days)
    today = date.today()
    if today > exp_date:
        return {
            "valid": False,
            "error": f"License expired on {exp_date.isoformat()}. Please renew your license.",
            "expires_at": exp_date.isoformat(),
        }

    return {
        "valid": True,
        "machine_id": current_mid,
        "expires_at": exp_date.isoformat(),
        "days_left": (exp_date - today).days,
        "license_key": format_license_key(clean),
    }


def _license_file_path() -> Path:
    data_dir = os.environ.get("TALLY_DATA_DIR", "").strip()
    base = Path(data_dir) if data_dir else Path(__file__).resolve().parents[2]
    base.mkdir(parents=True, exist_ok=True)
    return base / "license.json"


def get_active_license_status() -> Dict:
    mid = get_machine_id()
    if os.environ.get("TALLY_SKIP_LICENSE", "").strip() == "1":
        return {
            "valid": True,
            "machine_id": mid,
            "customer": "Dev Bypass",
            "expires_at": "LIFETIME",
            "days_left": None,
            "license_key": "",
        }

    lpath = _license_file_path()
    if not lpath.exists():
        return {"valid": False, "machine_id": mid, "error": "Application is not activated."}

    try:
        saved = json.loads(lpath.read_text(encoding="utf-8"))
        res = verify_license_key(saved.get("license_key", ""), machine_id=mid)
        if res.get("valid"):
            res["customer"] = saved.get("customer") or "Licensed User"
            res["activated_at"] = saved.get("activated_at")
        return res
    except Exception:
        return {"valid": False, "machine_id": mid, "error": "Corrupted license file. Please re-activate."}


def activate_license(raw_key: str, customer: str = "") -> Dict:
    mid = get_machine_id()
    res = verify_license_key(raw_key, machine_id=mid)
    if not res.get("valid"):
        return res

    lpath = _license_file_path()
    data = {
        "license_key": res["license_key"],
        "machine_id": mid,
        "customer": customer.strip() or "Licensed User",
        "expires_at": res["expires_at"],
        "activated_at": datetime.utcnow().isoformat(),
    }
    lpath.write_text(json.dumps(data, indent=2), encoding="utf-8")
    res["customer"] = data["customer"]
    res["activated_at"] = data["activated_at"]
    return res


def deactivate_license() -> Dict:
    lpath = _license_file_path()
    if lpath.exists():
        lpath.unlink(missing_ok=True)
    return {"valid": False, "machine_id": get_machine_id()}
