import base64
import json
import logging
import mimetypes
import re
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from app.services.tally_service import get_runtime_tally_config

logger = logging.getLogger("invoice_ocr")

NON_STOCK_TERMS = (
    "freight",
    "cartage",
    "transport",
    "delivery",
    "shipping",
    "packing",
    "loading",
    "unloading",
    "cgst",
    "sgst",
    "igst",
    "round off",
    "rounding",
    "discount",
)


def is_non_stock_charge(name: str) -> bool:
    low = (name or "").strip().lower()
    return any(t in low for t in NON_STOCK_TERMS)


def parse_pdf_text_deterministically(file_path: str) -> Dict:
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    full_text = "\n".join((page.extract_text() or "") for page in reader.pages)
    if not full_text.strip():
        return {
            "vendor_name": "",
            "vendor_gst": "",
            "invoice_number": "",
            "invoice_date": "",
            "subtotal": 0.0,
            "gst_amount": 0.0,
            "total_amount": 0.0,
            "items": [],
            "ocr_source": "pdf_empty_needs_gemini_or_manual",
        }

    gst_m = re.search(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", full_text)
    inv_m = re.search(r"(?:Invoice\s*(?:No|Number|#)|Bill\s*No)[:.\s#-]*([A-Z0-9/-]{3,30})", full_text, re.I)
    date_m = re.search(r"(\d{2,4}[-/]\d{2}[-/]\d{2,4})", full_text)

    total_m = re.findall(r"(?:Grand\s*Total|Total\s*Amount|Net\s*Payable)[:\s₹Rs.]*([\d,]+\.\d{2})", full_text, re.I)
    total_amt = float(total_m[-1].replace(",", "")) if total_m else 0.0

    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
    vendor_name = lines[0][:100] if lines else ""

    items: List[dict] = []
    # Basic line-item regex: description qty unit rate amount
    item_pat = re.compile(
        r"^(.{3,60}?)\s+(\d+(?:\.\d+)?)\s+(pcs|nos|kg|mtr|sqft|cft|box|set|roll|ltr)\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)$",
        re.I,
    )
    for ln in lines:
        m = item_pat.match(ln)
        if m:
            name = m.group(1).strip()
            if is_non_stock_charge(name):
                continue
            qty = float(m.group(2))
            unit = m.group(3)
            rate = float(m.group(4).replace(",", ""))
            amt = float(m.group(5).replace(",", ""))
            items.append(
                {
                    "item_name": name,
                    "quantity": qty,
                    "unit": unit,
                    "rate": rate,
                    "total": amt,
                }
            )

    return {
        "vendor_name": vendor_name,
        "vendor_gst": gst_m.group(0) if gst_m else "",
        "invoice_number": inv_m.group(1).strip() if inv_m else "",
        "invoice_date": date_m.group(1).strip() if date_m else "",
        "gst_type": "CGST_SGST",
        "gst_percent": 18.0,
        "cgst_amount": 0.0,
        "sgst_amount": 0.0,
        "igst_amount": 0.0,
        "freight_charges": 0.0,
        "packing_charges": 0.0,
        "other_charges": 0.0,
        "other_charges_label": "",
        "round_off": 0.0,
        "subtotal": round(sum(i["total"] for i in items), 2) if items else total_amt,
        "gst_amount": 0.0,
        "total_amount": total_amt or round(sum(i["total"] for i in items), 2),
        "items": items,
        "ocr_source": "deterministic_pdf",
    }


def auto_crop_document_image(file_path: str) -> Optional[str]:
    """
    Auto-crops camera photos of bills/documents using Pillow:
    1. Applies EXIF orientation.
    2. Compares against border background brightness + edge contrast to locate the document bounding box.
    3. Saves a cropped copy next to the original file and returns its path (or None if no crop needed).
    """
    ext = Path(file_path).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        return None
    try:
        from PIL import Image, ImageFilter, ImageOps
    except Exception:
        return None

    try:
        with Image.open(file_path) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
            w, h = img.size
            if w < 100 or h < 100:
                return None

            # Downscale for fast bounding-box detection
            scale = min(1.0, 480.0 / max(w, h))
            sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
            small = img.resize((sw, sh), Image.Resampling.BILINEAR)
            gray = small.convert("L").filter(ImageFilter.GaussianBlur(radius=2))
            edges = gray.filter(ImageFilter.FIND_EDGES)
            g_px = gray.load()
            e_px = edges.load()

            # Sample border pixels to estimate background brightness
            border_vals = []
            for x in range(sw):
                border_vals.append(g_px[x, 0])
                border_vals.append(g_px[x, sh - 1])
            for y in range(sh):
                border_vals.append(g_px[0, y])
                border_vals.append(g_px[sw - 1, y])
            border_vals.sort()
            bg_med = border_vals[len(border_vals) // 2]

            # A pixel belongs to the document if it differs significantly from background or has strong text/edge contrast
            row_counts = [0] * sh
            col_counts = [0] * sw
            for y in range(2, sh - 2):
                for x in range(2, sw - 2):
                    diff = abs(g_px[x, y] - bg_med)
                    if diff > 28 or e_px[x, y] > 26:
                        row_counts[y] += 1
                        col_counts[x] += 1

            min_row_hits = max(6, int(sw * 0.08))
            min_col_hits = max(6, int(sh * 0.08))
            ys = [y for y, c in enumerate(row_counts) if c >= min_row_hits]
            xs = [x for x, c in enumerate(col_counts) if c >= min_col_hits]
            if not xs or not ys:
                return None

            x0, x1 = xs[0], xs[-1]
            y0, y1 = ys[0], ys[-1]
            area_ratio = ((x1 - x0) * (y1 - y0)) / float(sw * sh)
            if area_ratio < 0.12 or area_ratio > 0.94:
                return None

            # Map back to original coordinates with 2% padding
            pad_x = int(w * 0.02)
            pad_y = int(h * 0.02)
            ox0 = max(0, int(x0 / scale) - pad_x)
            oy0 = max(0, int(y0 / scale) - pad_y)
            ox1 = min(w, int(x1 / scale) + pad_x)
            oy1 = min(h, int(y1 / scale) + pad_y)

            if (ox1 - ox0) < 80 or (oy1 - oy0) < 80:
                return None

            cropped = img.crop((ox0, oy0, ox1, oy1))
            src = Path(file_path)
            out_path = src.with_name(f"cropped_{src.stem}.jpg")
            cropped.save(out_path, format="JPEG", quality=92)
            return str(out_path)
    except Exception as e:
        logger.warning(f"Auto-crop skipped ({file_path}): {e}")
        return None


def _solve_perspective_coeffs(dst_pts, src_pts):
    """
    Solve the 8 perspective transform coefficients mapping dst_pts -> src_pts
    using pure-Python Gaussian elimination (no numpy needed).
    """
    matrix = []
    for (x, y), (u, v) in zip(dst_pts, src_pts):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])

    n = 8
    for i in range(n):
        max_row = max(range(i, n), key=lambda r: abs(matrix[r][i]))
        matrix[i], matrix[max_row] = matrix[max_row], matrix[i]
        pivot = matrix[i][i]
        if abs(pivot) < 1e-12:
            raise ValueError("Degenerate corner points")
        for j in range(i, n + 1):
            matrix[i][j] /= pivot
        for r in range(n):
            if r != i:
                factor = matrix[r][i]
                for j in range(i, n + 1):
                    matrix[r][j] -= factor * matrix[i][j]
    return tuple(matrix[i][n] for i in range(n))


def transform_document_image(
    file_path: str,
    angle: int = 0,
    corners: Optional[List[dict]] = None,
) -> str:
    """
    Applies rotation (0/90/180/270) and optional 4-corner perspective warp
    (corners normalized 0..1 as [TL, TR, BR, BL]) and saves a new cropped JPEG.
    """
    import math
    import uuid
    from PIL import Image, ImageOps

    with Image.open(file_path) as raw_img:
        img = ImageOps.exif_transpose(raw_img).convert("RGB")
        if angle % 360 != 0:
            img = img.rotate(-(angle % 360), expand=True)

        w, h = img.size
        if corners and len(corners) == 4:
            src_pts = [(float(c["x"]) * w, float(c["y"]) * h) for c in corners]
            tl, tr, br, bl = src_pts
            width_top = math.hypot(tr[0] - tl[0], tr[1] - tl[1])
            width_bot = math.hypot(br[0] - bl[0], br[1] - bl[1])
            height_left = math.hypot(bl[0] - tl[0], bl[1] - tl[1])
            height_right = math.hypot(br[0] - tr[0], br[1] - tr[1])
            out_w = max(100, int(round(max(width_top, width_bot))))
            out_h = max(100, int(round(max(height_left, height_right))))
            dst_pts = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
            coeffs = _solve_perspective_coeffs(dst_pts, src_pts)
            img = img.transform((out_w, out_h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)

        src = Path(file_path)
        out_path = src.with_name(f"cropped_{uuid.uuid4().hex[:10]}.jpg")
        img.save(out_path, format="JPEG", quality=92)
        return str(out_path)


def scan_invoice_file(file_path: str) -> Dict:
    """
    Uses Gemini 2.5 Flash if GEMINI_API_KEY is configured, otherwise falls back to
    deterministic PDF text extraction (or returns an editable template for images).
    """
    _, _, _, api_key = get_runtime_tally_config()
    ext = Path(file_path).suffix.lower()

    if api_key:
        try:
            mime_type, _ = mimetypes.guess_type(file_path)
            if not mime_type:
                mime_type = "application/pdf" if ext == ".pdf" else "image/jpeg"

            with open(file_path, "rb") as f:
                b64_data = base64.b64encode(f.read()).decode("utf-8")

            prompt = (
                "Extract structured purchase invoice data from this document and return ONLY valid JSON with keys:\n"
                '{"vendor_name": str, "vendor_gst": str, "invoice_number": str, "invoice_date": "YYYY-MM-DD", '
                '"gst_type": "CGST_SGST" | "IGST" | "NONE", "gst_percent": float, '
                '"cgst_amount": float, "sgst_amount": float, "igst_amount": float, '
                '"freight_charges": float, "packing_charges": float, "other_charges": float, '
                '"other_charges_label": str, "round_off": float, '
                '"subtotal": float, "gst_amount": float, "total_amount": float, '
                '"items": [{"item_name": str, "quantity": float, "unit": str, "rate": float, "gst_percent": float, "total": float}]}\n'
                "Put tax/freight/packing/loading/round-off into their dedicated fields and exclude them from items. Use standard units (pcs, KG, Mtr, Sqft, Cft, Box, Set, LTR)."
            )

            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime_type, "data": b64_data}},
                        ]
                    }
                ],
                "generationConfig": {"response_mime_type": "application/json"},
            }
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(raw_text)
                if isinstance(parsed, list) and parsed:
                    parsed = parsed[0]
                parsed["items"] = [it for it in (parsed.get("items") or []) if not is_non_stock_charge(it.get("item_name", ""))]
                parsed["ocr_source"] = "gemini_ai"
                return parsed
        except Exception as e:
            logger.warning(f"Gemini OCR failed, falling back: {e}")

    if ext == ".pdf":
        try:
            return parse_pdf_text_deterministically(file_path)
        except Exception as e:
            logger.warning(f"PDF text parse failed: {e}")

    return {
        "vendor_name": "",
        "vendor_gst": "",
        "invoice_number": "",
        "invoice_date": "",
        "gst_type": "CGST_SGST",
        "gst_percent": 18.0,
        "cgst_amount": 0.0,
        "sgst_amount": 0.0,
        "igst_amount": 0.0,
        "freight_charges": 0.0,
        "packing_charges": 0.0,
        "other_charges": 0.0,
        "other_charges_label": "",
        "round_off": 0.0,
        "subtotal": 0.0,
        "gst_amount": 0.0,
        "total_amount": 0.0,
        "items": [],
        "ocr_source": "manual_entry_required",
    }
