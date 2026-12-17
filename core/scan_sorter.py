"""Memilah hasil scan asesmen per sekolah.

Header lembar asesmen (Nama, Sekolah, NIS, ...) dicetak otomatis dari data murid, jadi teks header pada hasil
scan berupa cetakan (bukan tulisan tangan) dan bisa dibaca OCR. Halaman dicocokkan ke data murid lewat NIS
(utama) atau nama (cadangan), lalu dikelompokkan berdasarkan kolom Sekolah di data murid.
"""
import io
import re
import zipfile

import pandas as pd
from PIL import Image, ImageOps

from .utils import LEVELS, TitleMatcher, normalize_level, clean_text, murid_index, name_similarity, pick_murid

HEADER_FRACTION = 0.27   # bagian atas halaman yang dibaca (judul s.d. baris NIS/Kelas/Level/Tanggal)
RENDER_SCALE = 3.0       # ~216 dpi
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")


# ------------------------------------------------------------ memuat halaman
def load_pages(files):
    """files: list file upload. Return list dict(src, page, pdf_bytes) -> 1 halaman = 1 entri (PDF 1 halaman)."""
    from pypdf import PdfReader, PdfWriter

    pages = []
    for f in files:
        name = getattr(f, "name", "file")
        data = f.getvalue() if hasattr(f, "getvalue") else f.read()
        if name.lower().endswith(IMAGE_EXT):
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            b = io.BytesIO()
            img.save(b, format="PDF", resolution=200)
            pages.append(dict(src=name, page=1, pdf=b.getvalue()))
            continue
        reader = PdfReader(io.BytesIO(data))
        for i, pg in enumerate(reader.pages):
            w = PdfWriter()
            w.add_page(pg)
            b = io.BytesIO()
            w.write(b)
            pages.append(dict(src=name, page=i + 1, pdf=b.getvalue()))
    return pages


def _render(pdf_bytes) -> Image.Image:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_bytes)
    img = pdf[0].render(scale=RENDER_SCALE).to_pil().convert("L")
    pdf.close()
    return img


def _ocr_header(img: Image.Image) -> str:
    import pytesseract

    h = img.height
    crop = img.crop((0, 0, img.width, int(h * HEADER_FRACTION)))
    crop = ImageOps.autocontrast(crop)
    return pytesseract.image_to_string(crop, lang="eng", config="--psm 6")


# ------------------------------------------------------------ pencocokan
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8"})


def _fix_digits(t: str) -> str:
    d = t.translate(_DIGIT_FIX)
    return d if d.isdigit() else ""


def _nis_candidates(text: str):
    """NIS yang terbaca: utamanya angka setelah 'NIS:'; cadangan semua angka (kecuali bagian Tanggal)."""
    out = []
    for m in re.finditer(r"\bnis\s*[:;.\-]?\s*([0-9OoIl|SB]{2,})", text, re.I):
        d = _fix_digits(m.group(1))
        if d:
            out.append(d)
    if out:
        return out
    cleaned = "\n".join(re.split(r"tanggal", ln, flags=re.I)[0] for ln in text.splitlines())
    return [d for d in (_fix_digits(t) for t in re.findall(r"[0-9OoIl|SB]{3,}", cleaned)) if d]


def _line_value(text: str, key: str) -> str:
    for ln in text.splitlines():
        if re.match(rf"\s*{key}\b", ln, re.I):
            return re.sub(rf"^\s*{key}\s*[:;.\-]*\s*", "", ln, flags=re.I).strip()
    return ""


def _match_student(text: str, murid: pd.DataFrame, nis_set: dict):
    """Return (row_murid | None, cara, skor)."""
    hits = {n for n in _nis_candidates(text) if n in nis_set}
    if len(hits) == 1:
        cands = nis_set[hits.pop()]
        if len(cands) == 1:
            return cands[0], "NIS", 1.0
        # NIS dipakai >1 murid: bedakan lewat nama & sekolah yang tercetak di header
        nama = _line_value(text, "nama")
        sekolah = _line_value(text, "sekolah")
        row, _ = pick_murid(cands, nama, sekolah)
        if row is not None:
            return row, "NIS + Nama", 1.0
        return None, "NIS ganda, nama tidak jelas", 0.0
    if len(hits) > 1:
        return None, "NIS ganda terbaca", 0.0

    # cadangan: nama pada baris "Nama:"
    name_line = ""
    for ln in text.splitlines():
        if re.match(r"\s*nama\b", ln, re.I):
            name_line = re.sub(r"^\s*nama\s*[:;.\-]*\s*", "", ln, flags=re.I)
            break
    if name_line:
        scored = sorted(((name_similarity(name_line, r["Nama Murid"]), i) for i, r in murid.iterrows()),
                        reverse=True)
        if scored and scored[0][0] >= 0.85 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.08):
            return murid.loc[scored[0][1]], "Nama", scored[0][0]
    return None, "Tidak terbaca", 0.0


def _title_from_text(text: str, matcher: TitleMatcher):
    for ln in text.splitlines():
        ln = ln.strip()
        if len(ln) < 4 or re.match(r"(asesmen|nama|sekolah|nis)\b", ln, re.I):
            continue
        t, sc = matcher.match(ln, threshold=0.9)
        if t:
            return t
    return ""


def classify_pages(pages, murid: pd.DataFrame, titles, allowed_schools=None, progress_cb=None):
    """Baca tiap halaman -> list hasil (dict). Halaman terbalik 180° dicoba ulang otomatis."""
    nis_set = murid_index(murid)
    matcher = TitleMatcher(titles)
    results = []
    for n, pg in enumerate(pages, start=1):
        img = _render(pg["pdf"])
        text = _ocr_header(img)
        stu, how, sc = _match_student(text, murid, nis_set)
        if stu is None:
            text2 = _ocr_header(img.rotate(180))
            stu2, how2, sc2 = _match_student(text2, murid, nis_set)
            if stu2 is not None:
                stu, how, sc, text = stu2, how2 + " (halaman terbalik)", sc2, text2
        res = dict(src=pg["src"], page=pg["page"], pdf=pg["pdf"], cara=how, skor=sc, student=None,
                   sekolah="", judul="", status="Tidak terbaca")
        if stu is not None:
            res["student"] = stu
            res["sekolah"] = clean_text(stu.get("Sekolah", "")) or "Tanpa_Sekolah"
            res["judul"] = _title_from_text(text, matcher)
            if allowed_schools is not None and res["sekolah"] not in allowed_schools:
                res["status"] = "Sekolah tidak dipilih"
            else:
                res["status"] = "OK"
        results.append(res)
        if progress_cb:
            progress_cb(n, len(pages))
    return results


# ------------------------------------------------------------ keluaran
def _safe(s):
    s = re.sub(r"[^\w\s-]", "", clean_text(s))
    return re.sub(r"\s+", "_", s).strip("_")


def build_school_zips(results):
    """Return (dict nama_zip -> bytes, DataFrame laporan)."""
    by_school, rest = {}, []
    for r in results:
        (by_school.setdefault(r["sekolah"], []) if r["status"] == "OK" else rest).append(r)

    zips = {}
    for school, items in by_school.items():
        buf, used = io.BytesIO(), set()
        items.sort(key=lambda r: (r["student"]["NIS"], r["judul"]))
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for r in items:
                base = "_".join(p for p in (r["student"]["NIS"], _safe(r["student"]["Nama Murid"]),
                                            _safe(r["judul"])) if p)
                lv = normalize_level(r["student"].get("Level", ""))
                folder = lv if lv in LEVELS.values() else "Tanpa_Level"   # Pemula / Madya / Mahir
                name, k = base, 2
                while (folder, name) in used:
                    name = f"{base}_{k}"
                    k += 1
                used.add((folder, name))
                r["level"] = folder
                r["file"] = f"{folder}/{name}.pdf"
                zf.writestr(f"{folder}/{name}.pdf", r["pdf"])
        zips[f"{_safe(school)}.zip"] = buf.getvalue()

    if rest:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i, r in enumerate(rest, start=1):
                r["file"] = f"Perlu_Dipilah_Manual/{i:03d}_{_safe(r['src'])}_hal{r['page']}.pdf"
                zf.writestr(f"{i:03d}_{_safe(r['src'])}_hal{r['page']}.pdf", r["pdf"])
        zips["Perlu_Dipilah_Manual.zip"] = buf.getvalue()

    rep = pd.DataFrame([{
        "File scan": r["src"], "Halaman": r["page"], "Status": r["status"], "Dicocokkan lewat": r["cara"],
        "NIS": r["student"]["NIS"] if r["student"] is not None else "",
        "Nama": r["student"]["Nama Murid"] if r["student"] is not None else "",
        "Sekolah": r["sekolah"], "Folder Level": r.get("level", ""), "Judul (terbaca)": r["judul"],
    } for r in results])
    return zips, rep
