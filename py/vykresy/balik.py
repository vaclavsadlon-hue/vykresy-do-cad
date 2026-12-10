"""
Balíček exportu pro e-mail: obrázek skenu ve zvolené kvalitě, ZIP, odhad velikosti v e-mailu.

Limity příloh (ověřeno 2026-12, viz docs/vyvoj/2026-12-09_21_export-velke.md):
  Gmail odeslání 25 MB, Outlook.com 25 MB, iCloud 20 MB (Mail Drop až 5 GB), Exchange Online 35 MB,
  Exchange on-premise výchozí 10 MB, Seznam 15–25 MB (oficiální údaj nenalezen).
Limity se počítají z velikosti celé zprávy po kódování base64 (+33 % a zalomení řádků).

Funkce jsou čisté (bez stavu jádra) – testuje je tests/test_export_velke.py.
"""
from __future__ import annotations

import io
import zipfile

import cv2
import numpy as np

MB = 1_000_000
SAFE_B = 7 * MB       # syrová velikost příloh, která projde všude (i firemní Exchange 10 MB po base64)
MAX_B = 14 * MB       # nad tímto ji odmítne iCloud (20 MB) a s rezervou i Gmail/Outlook/Seznam (25 MB)
SMALL_DPI = 200.0     # „malý“ obrázek – pro podklad v AutoCADu stačí, čáry jsou čitelné

IMAGE_MODES = ("auto", "png", "jpg", "jpg_small", "none")


def mail_size(raw_bytes: int) -> int:
    """velikost přílohy v e-mailu: base64 (4/3) + konce řádků po 76 znacích + hlavičky MIME"""
    b64 = (raw_bytes + 2) // 3 * 4
    return b64 + b64 // 76 * 2 + 600


def verdict(raw_bytes: int) -> str:
    """'ok' (projde všude) | 'big' (projde běžné schránky, firemní může odmítnout) | 'too_big' (zmenšit / rozdělit / odkaz)"""
    if raw_bytes <= SAFE_B:
        return "ok"
    if raw_bytes <= MAX_B:
        return "big"
    return "too_big"


def encode_image(img: np.ndarray, dpi: float, fmt: str = "png", target_dpi: float | None = None, quality: int = 85):
    """šedotónový list → (bajty, info). target_dpi < dpi obrázek zmenší (rozměry se zaokrouhlí a vrátí v info)."""
    h, w = img.shape[:2]
    out_dpi = float(dpi)
    if target_dpi and target_dpi < dpi * 0.98:
        s = target_dpi / dpi
        nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
        img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
        out_dpi = dpi * nw / w
    hh, ww = img.shape[:2]
    if fmt == "png":
        ok, enc = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 6])
        mime, ext = "image/png", "png"
    elif fmt == "jpg":
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality), cv2.IMWRITE_JPEG_OPTIMIZE, 1])
        mime, ext = "image/jpeg", "jpg"
    else:
        raise ValueError(f"Neznámý formát obrázku {fmt}")
    if not ok:
        raise ValueError("Obrázek skenu se nepodařilo zakódovat.")
    return enc.tobytes(), {"fmt": fmt, "ext": ext, "mime": mime, "w": ww, "h": hh, "dpi": round(out_dpi, 1), "bytes": int(enc.size)}


def choose_image(img: np.ndarray, dpi: float, mode: str = "auto", budget_b: int = SAFE_B, quality: int = 85):
    """
    Obrázek skenu podle volby. 'auto' = nejlepší kvalita, která se vejde do budget_b:
    PNG plné rozlišení → JPEG plné rozlišení → JPEG 300 DPI (u skenu nad 300 DPI) → JPEG 200 DPI
    (ten se vejde vždy, ~0,5 MB na A3, ~1,7 MB na A1).
    Vrací (bajty | None, info | None).
    """
    if mode not in IMAGE_MODES:
        raise ValueError(f"Neznámá volba obrázku {mode}")
    if mode == "none":
        return None, None
    if mode == "png":
        return encode_image(img, dpi, "png")
    if mode == "jpg":
        return encode_image(img, dpi, "jpg", quality=quality)
    if mode == "jpg_small":
        return encode_image(img, dpi, "jpg", target_dpi=SMALL_DPI, quality=80)
    tried = []
    steps = [("png", None, None), ("jpg", None, quality)]
    if dpi > 330:
        steps.append(("jpg", 300.0, quality))
    steps.append(("jpg", SMALL_DPI, 80))
    for fmt, tdpi, q in steps:
        b, info = encode_image(img, dpi, fmt, target_dpi=tdpi, quality=q or quality)
        tried.append({"fmt": fmt, "dpi": info["dpi"], "bytes": info["bytes"]})
        if info["bytes"] <= budget_b:
            break
    info["auto_tried"] = tried
    return b, info


def make_zip(files: list[tuple[str, bytes]]) -> bytes:
    """ZIP: texty (DXF, protokol) komprimované, obrázky PNG/JPEG jen uložené (už jsou komprimované)."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        for name, data in files:
            stored = name.lower().endswith((".png", ".jpg", ".jpeg"))
            zi = zipfile.ZipInfo(name, date_time=_now_tuple())
            zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data, compresslevel=None if stored else 6)
    return bio.getvalue()


def _now_tuple():
    import time
    t = time.localtime()
    return (max(1980, t.tm_year), t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec)


def split_parts(sizes: list[int], limit_b: int = MAX_B) -> list[list[int]]:
    """rozdělení souborů (indexy) do co nejméně e-mailů s limitem limit_b; první soubor (DXF) vždy v první části"""
    order = [0] + sorted(range(1, len(sizes)), key=lambda i: -sizes[i]) if sizes else []
    parts: list[list[int]] = []
    totals: list[int] = []
    for i in order:
        for k, t in enumerate(totals):
            if t + sizes[i] <= limit_b:
                parts[k].append(i)
                totals[k] += sizes[i]
                break
        else:
            parts.append([i])
            totals.append(sizes[i])
    return [sorted(p) for p in parts]
