"""Membuat PDF asesmen membaca (A4) dengan tata letak seperti contoh."""
import io

from reportlab.lib.colors import Color
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

PAGE_W, PAGE_H = A4
LEFT, RIGHT = 48, PAGE_W - 48
BOTTOM = 40

FONT, FONT_B = "Helvetica", "Helvetica-Bold"
BLACK = Color(0, 0, 0)
VALUE_COLOR = Color(0.10, 0.16, 0.45)       # isian nama/NIS dll (biru tua)
LINE_BLUE = Color(0.36, 0.68, 0.90)         # garis jawaban
LINE_GRAY = Color(0.62, 0.66, 0.70)

BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def format_tanggal(d) -> str:
    return f"{d.day} {BULAN[d.month - 1]} {d.year}" if d else ""


def _safe(s) -> str:
    """Helvetica bawaan memakai WinAnsi; huruf di luar cp1252 (mis. 'ā') diubah ke huruf dasarnya."""
    import unicodedata
    out = []
    for ch in ("" if s is None else str(s)):
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            out.append(base or "?")
    return "".join(out)


def _wrap(text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if stringWidth(trial, font, size) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _field(c, label, value, x, y, line_end, size=11):
    c.setFillColor(BLACK)
    c.setFont(FONT, size)
    c.drawString(x, y, label)
    vx = x + stringWidth(label, FONT, size) + 6
    c.setStrokeColor(BLACK)
    c.setLineWidth(0.7)
    c.line(vx, y - 3, line_end, y - 3)
    if value:
        c.setFillColor(VALUE_COLOR)
        val, fs = _safe(value), 10
        while fs > 6 and stringWidth(val, FONT, fs) > line_end - vx - 4:
            fs -= 0.5
        c.setFont(FONT, fs)
        c.drawString(vx + 3, y, val)
        c.setFillColor(BLACK)


def _header(c, judul, nama, nis, kelas, level, tanggal, sekolah=""):
    y = PAGE_H - 50
    c.setFillColor(BLACK)
    c.setFont(FONT_B, 18)
    c.drawCentredString(PAGE_W / 2, y, "ASESMEN MEMBACA")
    y -= 25
    c.setFont(FONT_B, 14)
    for ln in _wrap(_safe(judul), FONT_B, 14, RIGHT - LEFT):
        c.drawCentredString(PAGE_W / 2, y, ln)
        y -= 17
    y -= 14
    _field(c, "Nama:", nama, LEFT, y, RIGHT)
    y -= 24
    _field(c, "Sekolah:", sekolah, LEFT, y, RIGHT)
    y -= 24
    # 4 kolom: NIS, Kelas, Level, Tanggal (proporsi seperti contoh)
    _field(c, "NIS:", nis, LEFT, y, LEFT + 97)
    _field(c, "Kelas:", kelas, LEFT + 113, y, LEFT + 217)
    _field(c, "Level:", level, LEFT + 233, y, LEFT + 327)
    _field(c, "Tanggal:", tanggal, LEFT + 343, y, RIGHT)
    return y - 30


def build_pdf(judul, questions, nama="", nis="", kelas="", level="", tanggal="", answer_lines=4, sekolah="") -> bytes:
    """1 murid -> PDF 1 halaman. questions: list of (no, teks)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Asesmen Membaca - {judul} - {nama}")
    _draw_page(c, judul, questions, nama, nis, kelas, level, tanggal, answer_lines, sekolah)
    c.showPage()
    c.save()
    return buf.getvalue()


def build_pdf_merged(items, title="Asesmen Membaca") -> bytes:
    """Banyak murid -> 1 PDF, tiap murid tepat 1 halaman.
    items: list of dict (judul, questions, nama, nis, kelas, level, tanggal, sekolah)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(title)
    for it in items:
        _draw_page(c, **it)
        c.showPage()
    c.save()
    return buf.getvalue()


def _draw_page(c, judul, questions, nama="", nis="", kelas="", level="", tanggal="", answer_lines=4, sekolah=""):
    """Menggambar 1 halaman asesmen. Ukuran huruf/jarak dikecilkan otomatis agar selalu muat 1 halaman."""
    num_w = 20
    text_w = RIGHT - (LEFT + num_w)

    y = _header(c, judul, nama, nis, kelas, level, tanggal, sekolah)
    avail = y - BOTTOM

    # Coba beberapa ukuran dari yang paling lega; pakai yang pertama muat 1 halaman
    configs = [(11, 14, 8.0, 14), (11, 13.5, 7.5, 10), (10.5, 13, 7.0, 8), (10, 12, 6.5, 6)]
    # cadangan untuk soal yang sangat panjang: terus dikecilkan sampai muat
    f = 9.5
    while f >= 6:
        configs.append((f, f * 1.2, f * 0.62, 3))
        f -= 0.5
    for q_size, q_lead, line_gap, min_space in configs:
        blocks = []
        for no, teks in questions:
            lines = _wrap(_safe(teks), FONT, q_size, text_w)
            h = len(lines) * q_lead + 2 + answer_lines * line_gap
            blocks.append((no, lines, h))
        total = sum(b[2] for b in blocks)
        n = max(len(blocks), 1)
        if total + min_space * n <= avail:
            break
    # sebar sisa ruang di antara soal (maks 34pt)
    spacing = max(0, min(34, (avail - total) / n))

    for idx, (no, lines, h) in enumerate(blocks):
        c.setFillColor(BLACK)
        c.setFont(FONT, q_size)
        c.drawString(LEFT, y, f"{no}.")
        ty = y
        for ln in lines:
            c.drawString(LEFT + num_w, ty, ln)
            ty -= q_lead
        ly = ty + q_lead - q_size * 0.8
        c.setLineWidth(0.6)
        for i in range(answer_lines):
            c.setStrokeColor(LINE_BLUE if (i + idx) % 2 == 0 else LINE_GRAY)
            c.line(LEFT + num_w, ly, RIGHT, ly)
            ly -= line_gap
        y -= h + spacing
