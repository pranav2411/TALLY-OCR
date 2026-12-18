#!/usr/bin/env python3
"""
Tally Live ERP — 32-Char Hardware-Locked License Key Generator.
Run this on your Mac (never shipped inside the Windows .exe).

Usage:
  python3 scripts/generate_license.py --machine-id TL-XXXX-XXXX-XXXX --days 365 --customer "Client Name"
  python3 scripts/generate_license.py --machine-id TL-XXXX-XXXX-XXXX --days 0 --customer "Lifetime Client"
"""
import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.license_service import create_signed_license_key  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Generate 1-PC hardware-locked 32-char license key for Tally Live ERP")
    parser.add_argument("--machine-id", required=True, help="Customer PC Device ID (e.g. TL-9F3A-8C12-4B77)")
    parser.add_argument("--days", type=int, default=365, help="Validity in days (0 = Lifetime, default: 365)")
    parser.add_argument("--customer", default="Client", help="Customer / Company name")
    args = parser.parse_args()

    res = create_signed_license_key(machine_id=args.machine_id, days=args.days)

    log_path = Path(__file__).resolve().parent / "issued_licenses.csv"
    write_header = not log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow(["issued_at", "customer", "machine_id", "days", "expires_at", "license_key"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), args.customer, res["machine_id"], args.days, res["expires_at"], res["license_key"]])

    print("\n=== TALLY LIVE ERP — LICENSE KEY GENERATED ===")
    print(f"Customer   : {args.customer}")
    print(f"Device ID  : {res['machine_id']} (Locked to 1 PC)")
    print(f"Expires At : {res['expires_at']}")
    print(f"License Key: {res['license_key']}")
    print(f"Logged to  : {log_path}\n")


if __name__ == "__main__":
    main()
