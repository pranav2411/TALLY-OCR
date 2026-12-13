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


def auto_crop_document_image(file_path: str) -> Optional[dict]:
    """
    Automatically detects the 4 corners (TL, TR, BR, BL) of a camera-photographed
    bill/document, applies EXIF orientation + perspective warp, and saves a cropped JPEG.
    Returns {"cropped_path": str, "corners": [...]} or None if no crop is needed.
    """
    ext = Path(file_path).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        return None
    try:
        import math
        from PIL import Image, ImageFilter, ImageOps
    except Exception:
        return None

    try:
        with Image.open(file_path) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
            w, h = img.size
            if w < 100 or h < 100:
                return None

            scale = min(1.0, 360.0 / max(w, h))
            sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
            small = img.resize((sw, sh), Image.Resampling.BILINEAR)
            gray = small.convert("L").filter(ImageFilter.GaussianBlur(radius=2))
            edges = gray.filter(ImageFilter.FIND_EDGES)
            g_px = gray.load()
            e_px = edges.load()

            # Sample border vs center brightness to separate paper from desk/background
            border_vals = []
            for x in range(sw):
                border_vals.append(g_px[x, 0])
                border_vals.append(g_px[x, sh - 1])
            for y in range(sh):
                border_vals.append(g_px[0, y])
                border_vals.append(g_px[sw - 1, y])
            border_vals.sort()
            bg_med = border_vals[len(border_vals) // 2]

            center_vals = [
                g_px[x, y]
                for y in range(int(sh * 0.3), int(sh * 0.7), 2)
                for x in range(int(sw * 0.3), int(sw * 0.7), 2)
            ]
            center_vals.sort()
            doc_med = center_vals[len(center_vals) // 2] if center_vals else bg_med

            bright_paper = doc_med > bg_med + 18
            thresh = (bg_med + doc_med) * 0.48 if bright_paper else 0

            # Build binary foreground mask
            mask = [[False] * sw for _ in range(sh)]
            for y in range(2, sh - 2):
                for x in range(2, sw - 2):
                    g = g_px[x, y]
                    if bright_paper:
                        mask[y][x] = g >= thresh or e_px[x, y] > 32
                    else:
                        mask[y][x] = abs(g - bg_med) > 28 or e_px[x, y] > 28

            # Denoise: keep pixels with at least 5 of 8 neighbors set
            pts = []
            for y in range(3, sh - 3):
                for x in range(3, sw - 3):
                    if not mask[y][x]:
                        continue
                    nbrs = (
                        mask[y - 1][x - 1] + mask[y - 1][x] + mask[y - 1][x + 1]
                        + mask[y][x - 1] + mask[y][x + 1]
                        + mask[y + 1][x - 1] + mask[y + 1][x] + mask[y + 1][x + 1]
                    )
                    if nbrs >= 5:
                        pts.append((x, y))

            if len(pts) < 100:
                return None

            # Find 4 extreme corners: TL (min x+y), TR (max x-y), BR (max x+y), BL (min x-y)
            tl = min(pts, key=lambda p: p[0] + p[1])
            tr = max(pts, key=lambda p: p[0] - p[1])
            br = max(pts, key=lambda p: p[0] + p[1])
            bl = min(pts, key=lambda p: p[0] - p[1])

            # Check bounding area ratio
            xs = [tl[0], tr[0], br[0], bl[0]]
            ys = [tl[1], tr[1], br[1], bl[1]]
            area_ratio = ((max(xs) - min(xs)) * (max(ys) - min(ys))) / float(sw * sh)
            if area_ratio < 0.12 or area_ratio > 0.94:
                return None

            # Normalize corners (with slight 1.5% outward padding)
            cx = sum(xs) / (4.0 * sw)
            cy = sum(ys) / (4.0 * sh)
            norm_corners = []
            for px, py in (tl, tr, br, bl):
                nx = px / float(sw)
                ny = py / float(sh)
                nx = min(1.0, max(0.0, nx + (0.015 if nx > cx else -0.015)))
                ny = min(1.0, max(0.0, ny + (0.015 if ny > cy else -0.015)))
                norm_corners.append({"x": round(nx, 4), "y": round(ny, 4)})

            src_pts = [(c["x"] * w, c["y"] * h) for c in norm_corners]
            p_tl, p_tr, p_br, p_bl = src_pts
            out_w = max(100, int(round(max(math.hypot(p_tr[0] - p_tl[0], p_tr[1] - p_tl[1]), math.hypot(p_br[0] - p_bl[0], p_br[1] - p_bl[1])))))
            out_h = max(100, int(round(max(math.hypot(p_bl[0] - p_tl[0], p_bl[1] - p_tl[1]), math.hypot(p_br[0] - p_tr[0], p_br[1] - p_tr[1])))))
            dst_pts = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
            coeffs = _solve_perspective_coeffs(dst_pts, src_pts)
            cropped = img.transform((out_w, out_h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)

            src = Path(file_path)
            out_path = src.with_name(f"cropped_{src.stem}.jpg")
            cropped.save(out_path, format="JPEG", quality=92)
            return {"cropped_path": str(out_path), "corners": norm_corners}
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
            models_to_try = [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash",
                "gemini-flash-latest",
                "gemini-2.5-flash",
            ]
            last_err = None
            for model_name in models_to_try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=45) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = json.loads(raw_text)
                        if isinstance(parsed, list) and parsed:
                            parsed = parsed[0]
                        parsed["items"] = [it for it in (parsed.get("items") or []) if not is_non_stock_charge(it.get("item_name", ""))]
                        parsed["ocr_source"] = f"gemini_ai ({model_name})"
                        return parsed
                except Exception as model_err:
                    last_err = model_err
                    logger.warning(f"Gemini model {model_name} failed: {model_err}")
            if last_err:
                raise last_err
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
