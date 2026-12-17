"""Proses file alokasi -> daftar tugas -> ZIP berisi PDF asesmen + laporan."""
import io
import re
import zipfile

import pandas as pd

from .pdf_builder import build_pdf, build_pdf_merged
from .utils import (RandomPicker, TitleMatcher, clean_nis, clean_text, murid_index, name_similarity,
                    name_status, normalize_level, pick_murid)


def _safe_filename(s: str) -> str:
    s = re.sub(r"[^\w\s-]", "", clean_text(s))
    return re.sub(r"\s+", "_", s).strip("_")


def plan_allocation(alokasi: pd.DataFrame, murid: pd.DataFrame, bank_titles, pool, seed=None):
    """Return DataFrame rencana: satu baris per baris alokasi, beserta status."""
    if "NIS" not in alokasi.columns:
        raise ValueError("Kolom 'NIS' tidak ditemukan di file alokasi.")
    if "Judul Buku" not in alokasi.columns:
        raise ValueError("Kolom 'Judul Buku' tidak ditemukan di file alokasi.")

    murid_map = murid_index(murid)
    matcher = TitleMatcher(bank_titles)
    picker = RandomPicker(pool, seed=seed)
    rows = []

    for i, r in alokasi.reset_index(drop=True).iterrows():
        nis = clean_nis(r.get("NIS"))
        nama_alok = clean_text(r.get("Nama Murid"))
        judul_raw = clean_text(r.get("Judul Buku"))
        row = {
            "Baris Excel": i + 2, "NIS": nis, "Nama (alokasi)": nama_alok, "Nama (data murid)": "",
            "Status Nama": "", "Skor Nama": None, "Sekolah": "", "Kelas": "", "Level": "",
            "Judul (alokasi)": judul_raw, "Judul Buku": "", "Sumber Judul": "", "Status": "OK",
            "Keterangan": "",
        }
        if not nis:
            row.update(Status="Dilewati", Keterangan="NIS kosong")
            rows.append(row)
            continue
        cands = murid_map.get(nis)
        if not cands:
            row.update(Status="Dilewati", Keterangan="NIS tidak ada di data murid")
            rows.append(row)
            continue
        ref, alasan = pick_murid(cands, nama_alok, clean_text(r.get("Sekolah")))
        if ref is None:
            row.update(Status="Dilewati", Keterangan=alasan)
            rows.append(row)
            continue

        row["Nama (data murid)"] = ref["Nama Murid"]
        if nama_alok:
            sc = name_similarity(nama_alok, ref["Nama Murid"])
            row["Skor Nama"] = sc
            row["Status Nama"] = name_status(sc)
        else:
            row["Status Nama"] = "Nama kosong di alokasi"

        # Kelas & Level: utamakan file alokasi, jika kosong ambil dari data murid
        row["Kelas"] = clean_text(r.get("Kelas")) or ref.get("Kelas", "")
        row["Level"] = normalize_level(r.get("Level")) or ref.get("Level", "")
        row["Sekolah"] = clean_text(r.get("Sekolah")) or ref.get("Sekolah", "")

        if judul_raw:
            judul, sc = matcher.match(judul_raw)
            if judul is None:
                row.update(Status="Dilewati",
                           Keterangan=f"Judul tidak dikenali (mungkin maksudnya: {matcher.suggest(judul_raw)})")
                rows.append(row)
                continue
            row["Judul Buku"] = judul
            row["Sumber Judul"] = "Alokasi" if sc >= 0.999 else f"Alokasi (dicocokkan, skor {sc})"
        else:
            judul, lv_used = picker.pick(row["Level"])
            row["Judul Buku"] = judul
            row["Sumber Judul"] = f"Acak ({lv_used})"

        if row["Status Nama"] == "Nama berbeda":
            row["Keterangan"] = "Nama di alokasi jauh berbeda; PDF memakai nama dari data murid"
        rows.append(row)

    return pd.DataFrame(rows)


def build_zip(plan: pd.DataFrame, questions_map: dict, tanggal_str: str, suffix: str = "",
              progress_cb=None, mode: str = "per_murid") -> bytes:
    """mode 'per_murid' : 1 file PDF per murid (masing-masing 1 halaman).
       mode 'gabung'    : 1 file PDF berisi semua murid (1 murid = 1 halaman)."""
    buf = io.BytesIO()
    todo = plan[plan["Status"] == "OK"]
    used_names = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if mode == "gabung":
            items = []
            for n, (_, r) in enumerate(todo.iterrows(), start=1):
                items.append(dict(judul=r["Judul Buku"], questions=questions_map[r["Judul Buku"]],
                                  nama=r["Nama (data murid)"], nis=r["NIS"], kelas=r["Kelas"],
                                  level=r["Level"], tanggal=tanggal_str, sekolah=r["Sekolah"]))
                if progress_cb:
                    progress_cb(n, len(todo))
            name = "Asesmen_Semua_Murid" + (f"_{_safe_filename(suffix)}" if suffix else "")
            zf.writestr(f"{name}.pdf", build_pdf_merged(items, title=name))
            todo = todo.iloc[0:0]  # lewati loop per murid
        for n, (_, r) in enumerate(todo.iterrows(), start=1):
            pdf = build_pdf(
                judul=r["Judul Buku"], questions=questions_map[r["Judul Buku"]],
                nama=r["Nama (data murid)"], nis=r["NIS"], kelas=r["Kelas"],
                level=r["Level"], tanggal=tanggal_str, sekolah=r["Sekolah"],
            )
            parts = [r["NIS"], _safe_filename(r["Nama (data murid)"])]
            if suffix:
                parts.append(_safe_filename(suffix))
            fname = "_".join(p for p in parts if p)
            base, k = fname, 2
            while fname in used_names:  # NIS sama dialokasikan >1 buku
                fname = f"{base}_{k}"
                k += 1
            used_names.add(fname)
            zf.writestr(f"{fname}.pdf", pdf)
            if progress_cb:
                progress_cb(n, len(todo))

        # Lembar kosong: 1 halaman per judul buku unik (Nama, Sekolah, NIS, Kelas, Level, Tanggal dikosongkan)
        ok_titles = list(dict.fromkeys(plan.loc[plan["Status"] == "OK", "Judul Buku"]))
        if ok_titles:
            blanks = [dict(judul=t, questions=questions_map[t]) for t in ok_titles]
            bname = "Lembar_Kosong" + (f"_{_safe_filename(suffix)}" if suffix else "")
            zf.writestr(f"{bname}.pdf", build_pdf_merged(blanks, title=bname))

        rep = io.BytesIO()
        plan.to_excel(rep, index=False, sheet_name="Laporan")
        zf.writestr("_laporan_generate.xlsx", rep.getvalue())
    return buf.getvalue()
