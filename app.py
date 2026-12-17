import datetime as dt
import io
import zipfile

import pandas as pd
import streamlit as st

from core.generator import build_zip, plan_allocation
from core.pdf_builder import build_pdf, format_tanggal
from core.scan_sorter import build_school_zips, classify_pages, load_pages
from core.utils import (delete_murid, load_bank_soal, load_murid, load_pool_random,
                        prepare_murid, questions_by_title, read_excel_any, save_murid)

st.set_page_config(page_title="Generator Asesmen Membaca", page_icon="📄", layout="wide")


@st.cache_data
def get_bank():
    bank = load_bank_soal()
    return bank, questions_by_title(bank), load_pool_random()


def template_xlsx(columns, example):
    b = io.BytesIO()
    pd.DataFrame([example], columns=columns).to_excel(b, index=False)
    return b.getvalue()


bank, QMAP, POOL = get_bank()
TITLES = list(QMAP.keys())

st.title("📄 Generator PDF Asesmen Membaca")
st.caption(f"Bank soal: {len(TITLES)} judul buku × 10 pertanyaan · Pool buku acak: {len(POOL)} judul")

tab1, tab2, tab4, tab3 = st.tabs(["1️⃣ Data Murid", "2️⃣ Alokasi & Generate", "🗂️ Pilah Hasil Scan", "📚 Bank Soal"])

# ------------------------------------------------------------------ TAB 1
with tab1:
    murid = load_murid()
    if murid is not None:
        st.success(f"Data murid tersimpan: **{len(murid)} murid**")
        st.dataframe(murid, use_container_width=True, height=300)
        c1, c2 = st.columns([1, 4])
        if c1.button("🗑️ Hapus data murid", type="secondary"):
            delete_murid()
            st.rerun()
        c2.caption("Untuk mengganti data, cukup unggah file baru di bawah lalu simpan.")
    else:
        st.info("Belum ada data murid. Unggah file Excel terlebih dahulu.")

    st.subheader("Unggah / ganti data murid")
    st.download_button("⬇️ Template data murid", template_xlsx(
        ["NIS", "Nama Murid", "Kelas", "Level", "Sekolah"], ["3724", "Aleena Humaira Jaya", "5A", "Mahir", "SD Contoh 1"]),
        "template_data_murid.xlsx")
    f_murid = st.file_uploader("File Excel data murid (kolom wajib: NIS, Nama Murid, Level; Kelas & Sekolah opsional)",
                               type=["xlsx", "xls", "csv"], key="up_murid")
    if f_murid:
        try:
            df, msgs = prepare_murid(read_excel_any(f_murid))
            for m in msgs:
                (st.info if m.startswith("INFO") else st.warning)(m)
            st.write(f"Pratinjau: {len(df)} murid")
            st.dataframe(df.head(50), use_container_width=True)
            if st.button("💾 Simpan data murid" + (" (ganti data lama)" if murid is not None else ""),
                         type="primary"):
                save_murid(df)
                st.success("Data murid tersimpan.")
                st.rerun()
        except Exception as e:
            st.error(f"Gagal membaca file: {e}")

# ------------------------------------------------------------------ TAB 2
with tab2:
    murid = load_murid()
    if murid is None:
        st.warning("Simpan data murid dulu di tab **1️⃣ Data Murid**.")
    else:
        st.download_button("⬇️ Template alokasi", template_xlsx(
            ["NIS", "Nama Murid", "Kelas", "Level Murid", "Sekolah", "Judul Buku"],
            ["3724", "Aleena Humaira Jaya", "5A", "Mahir", "SD Contoh 1", "Samuel Morse"]), "template_alokasi.xlsx")
        f_alok = st.file_uploader(
            "File Excel alokasi (kolom: NIS, Nama Murid, Kelas, Level Murid, Sekolah, Judul Buku). "
            "Judul kosong → buku acak sesuai level.", type=["xlsx", "xls", "csv"], key="up_alok")

        c1, c2, c3 = st.columns(3)
        isi_tgl = c1.checkbox("Isi tanggal", value=True)
        tgl = c1.date_input("Tanggal", value=dt.date.today(), disabled=not isi_tgl, format="DD/MM/YYYY")
        suffix = c2.text_input("Akhiran nama file (opsional)", placeholder="mis. Minggu2")
        seed_txt = c3.text_input("Kode acak (opsional)", placeholder="kosongkan = acak tiap kali",
                                 help="Isi angka yang sama agar hasil buku acak bisa diulang persis.")
        seed = int(seed_txt) if seed_txt.strip().isdigit() else None

        if f_alok:
            try:
                alok = read_excel_any(f_alok)
                plan = plan_allocation(alok, murid, TITLES, POOL, seed=seed)
            except Exception as e:
                st.error(f"Gagal memproses alokasi: {e}")
                st.stop()

            ok = plan[plan["Status"] == "OK"]
            skip = plan[plan["Status"] != "OK"]
            acak = ok["Sumber Judul"].str.startswith("Acak")
            cek_nama = ok["Status Nama"].isin(["Perlu dicek", "Nama berbeda"])
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Siap dibuat", len(ok))
            m2.metric("Dapat buku acak", int(acak.sum()))
            m3.metric("Nama perlu dicek", int(cek_nama.sum()))
            m4.metric("Dilewati", len(skip))

            if len(skip):
                st.error("Baris berikut **tidak** dibuatkan PDF:")
                st.dataframe(skip[["Baris Excel", "NIS", "Nama (alokasi)", "Judul (alokasi)", "Keterangan"]],
                             use_container_width=True)
            if cek_nama.any():
                st.warning("Nama di alokasi cukup berbeda dari data murid (PDF tetap memakai nama dari data murid):")
                st.dataframe(ok.loc[cek_nama, ["NIS", "Nama (alokasi)", "Nama (data murid)", "Skor Nama"]],
                             use_container_width=True)

            with st.expander("Lihat seluruh rencana alokasi", expanded=False):
                st.dataframe(plan, use_container_width=True)

            if len(ok):
                tanggal_str = format_tanggal(tgl) if isi_tgl else ""
                with st.expander("👀 Pratinjau 1 PDF"):
                    r = ok.iloc[0]
                    st.download_button(
                        f"Unduh contoh: {r['Nama (data murid)']} – {r['Judul Buku']}",
                        build_pdf(r["Judul Buku"], QMAP[r["Judul Buku"]], r["Nama (data murid)"],
                                  r["NIS"], r["Kelas"], r["Level"], tanggal_str, sekolah=r["Sekolah"]),
                        "contoh_asesmen.pdf", mime="application/pdf")

                mode_label = st.radio(
                    "Isi ZIP",
                    ["Banyak file – 1 PDF per murid (1 halaman)",
                     "1 file PDF – semua murid digabung (1 murid = 1 halaman)"],
                    horizontal=True)
                mode = "gabung" if mode_label.startswith("1 file") else "per_murid"

                if st.button(f"🚀 Generate {len(ok)} asesmen (ZIP)", type="primary"):
                    bar = st.progress(0.0, text="Membuat PDF...")
                    data = build_zip(plan, QMAP, tanggal_str, suffix, mode=mode,
                                     progress_cb=lambda n, t: bar.progress(n / t, text=f"Membuat PDF {n}/{t}"))
                    bar.empty()
                    st.session_state["zip_data"] = data
                    st.session_state["zip_name"] = (
                        f"Asesmen_{suffix.strip() + '_' if suffix.strip() else ''}"
                        f"{dt.datetime.now():%Y%m%d_%H%M}.zip")
                if "zip_data" in st.session_state:
                    st.success("Selesai! ZIP berisi PDF asesmen + Lembar_Kosong.pdf "
                               f"({ok['Judul Buku'].nunique()} judul, 1 lembar per judul) + _laporan_generate.xlsx")
                    st.download_button("⬇️ Unduh ZIP", st.session_state["zip_data"],
                                       st.session_state["zip_name"], mime="application/zip", type="primary")

# ------------------------------------------------------------------ TAB 4 (pilah scan)
with tab4:
    murid = load_murid()
    if murid is None:
        st.warning("Simpan data murid dulu di tab **1️⃣ Data Murid** (kolom Sekolah harus terisi).")
    else:
        st.caption("Unggah hasil scan lembar asesmen (PDF banyak halaman, banyak PDF, atau gambar). "
                   "Aplikasi membaca NIS/nama yang tercetak di header, mencocokkannya dengan data murid, "
                   "lalu mengelompokkan per sekolah menjadi satu ZIP per sekolah.")
        sekolah_list = sorted({x or "Tanpa_Sekolah" for x in murid["Sekolah"]})
        pilih_sekolah = st.multiselect("Sekolah yang dipilah", sekolah_list, default=sekolah_list)
        scans = st.file_uploader("Hasil scan", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff"],
                                 accept_multiple_files=True, key="up_scan")
        if scans and st.button("🔍 Pilah hasil scan", type="primary"):
            try:
                pages = load_pages(scans)
                bar = st.progress(0.0, text="Membaca halaman...")
                res = classify_pages(pages, murid, TITLES, allowed_schools=set(pilih_sekolah),
                                     progress_cb=lambda n, t: bar.progress(n / t, text=f"Membaca halaman {n}/{t}"))
                bar.empty()
                zips, rep = build_school_zips(res)
                rb = io.BytesIO()
                rep.to_excel(rb, index=False)
                st.session_state["scan_out"] = (zips, rep, rb.getvalue())
            except Exception as e:
                st.error(f"Gagal memproses scan: {e}")
        if "scan_out" in st.session_state:
            zips, rep, rep_xlsx = st.session_state["scan_out"]
            ok = rep[rep["Status"] == "OK"]
            st.success(f"{len(ok)} dari {len(rep)} halaman berhasil dipilah ke {ok['Sekolah'].nunique()} sekolah.")
            for name, data in zips.items():
                n_files = len([x for x in zipfile.ZipFile(io.BytesIO(data)).namelist() if x.endswith(".pdf")])
                st.download_button(f"⬇️ {name} ({n_files} file)", data, name, mime="application/zip", key=f"dl_{name}")
            st.download_button("⬇️ Laporan pemilahan (xlsx)", rep_xlsx, "laporan_pemilahan_scan.xlsx")
            if (rep["Status"] != "OK").any():
                st.warning("Halaman ini tidak terpilah otomatis (ada di `Perlu_Dipilah_Manual.zip`):")
                st.dataframe(rep[rep["Status"] != "OK"], use_container_width=True)
            with st.expander("Lihat seluruh laporan"):
                st.dataframe(rep, use_container_width=True)

# ------------------------------------------------------------------ TAB 3
with tab3:
    q = st.text_input("Cari judul")
    titles = [t for t in TITLES if q.lower() in t.lower()] if q else TITLES
    pilih = st.selectbox("Judul buku", titles) if titles else None
    if pilih:
        st.table(pd.DataFrame(QMAP[pilih], columns=["No. Soal", "Pertanyaan"]).set_index("No. Soal"))
    with st.expander("Pool buku acak per level"):
        st.dataframe(POOL, use_container_width=True)
