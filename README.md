# Generator PDF Asesmen Membaca (Streamlit)

Aplikasi untuk membuat PDF asesmen membaca per murid secara massal (hasil ZIP).

## Alur
1. **Data Murid** – unggah Excel (kolom wajib `NIS`, `Nama Murid`, `Level`; `Kelas` dan `Sekolah` opsional). Data disimpan dan bisa dihapus/diganti.
2. **Alokasi & Generate** – unggah Excel alokasi (`NIS`, `Nama Murid`, `Kelas`, `Level Murid`, `Sekolah`, `Judul Buku`), lalu klik Generate → unduh ZIP.

## Aturan pencocokan
- **NIS**: harus sama persis dengan data murid. NIS yang tidak ditemukan dilewati (tercatat di laporan).
- **Nama Murid**: dicocokkan longgar (salah ketik, nama tengah/belakang hilang, disingkat). PDF selalu memakai nama dari **data murid**; nama yang jauh berbeda ditandai "Perlu dicek".
- **Kelas / Level / Sekolah**: diambil dari file alokasi; jika kosong diambil dari data murid.
- **Judul Buku**: dicocokkan ke bank soal (abaikan besar-kecil huruf, titik/tanda baca, `&`=`dan`, beda 1–2 huruf). Judul yang tidak dikenali dilewati dan diberi saran judul terdekat.
- **Judul kosong**: murid mendapat buku acak dari `data/pool_random.csv` sesuai level (Mahir/Madya/Pemula), dibagi merata.

Isi ZIP: `NIS_Nama[_akhiran].pdf` untuk tiap murid + `Lembar_Kosong.pdf` (1 lembar kosong per judul buku yang teralokasi) + `_laporan_generate.xlsx`.

## Pilah hasil scan per sekolah
Tab **Pilah Hasil Scan**: unggah scan lembar yang sudah dikerjakan (PDF banyak halaman/banyak PDF/gambar). Header lembar (NIS, Nama) tercetak otomatis dari data murid, jadi dibaca dengan OCR lalu dicocokkan ke data murid (NIS utama, nama sebagai cadangan). Hasilnya satu ZIP per sekolah, di dalamnya folder `Pemula/`, `Madya/`, `Mahir/` (sesuai Level murid di data murid) berisi `NIS_Nama_Judul.pdf`, plus `Perlu_Dipilah_Manual.zip` untuk halaman yang tidak terbaca dan laporan xlsx.
- Butuh Tesseract: di Streamlit Cloud otomatis lewat `packages.txt`; lokal install `tesseract-ocr`.
- Data murid harus berisi kolom **Sekolah**. Scan sebaiknya ≥150 dpi dan header tidak tertutup coretan.

## Data bawaan
- `data/bank_soal.csv` – 101 judul × 10 pertanyaan (kolom `Judul Buku`, `No. Soal`, `Pertanyaan`).
- `data/pool_random.csv` – daftar buku acak + level.

## Menjalankan lokal
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy ke Streamlit Community Cloud
1. Push folder ini ke repo GitHub.
2. Di share.streamlit.io → **New app** → pilih repo, branch, main file `app.py` → Deploy.

> Catatan: penyimpanan file di Streamlit Cloud bersifat sementara. Data murid (`data/murid.csv`) bisa hilang saat aplikasi restart/redeploy, jadi simpan salinan Excel data murid Anda.
