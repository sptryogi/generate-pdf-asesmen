"""Utilitas: baca data, normalisasi kolom, pencocokan nama & judul buku, pemilihan buku acak."""
import re
import random
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BANK_SOAL_PATH = DATA_DIR / "bank_soal.csv"
POOL_RANDOM_PATH = DATA_DIR / "pool_random.csv"
MURID_PATH = DATA_DIR / "murid.csv"

# Alias judul yang namanya berbeda jauh dengan bank soal
TITLE_ALIASES = {}  # contoh: {"nama lain": "Judul di bank soal"}

LEVELS = {"mahir": "Mahir", "madya": "Madya", "pemula": "Pemula"}

# Sinonim header kolom (sudah dinormalisasi: huruf kecil, tanpa spasi/tanda baca)
COLUMN_ALIASES = {
    "NIS": ["nis", "nomorinduksiswa", "noinduk", "nisn"],
    "Nama Murid": ["namamurid", "nama", "namasiswa", "namalengkap", "namapeserta"],
    "Kelas": ["kelas", "class", "rombel"],
    "Sekolah": ["sekolah", "namasekolah", "asalsekolah", "school"],
    "Level": ["level", "levelmurid", "levelsiswa", "levelbaca"],
    "Judul Buku": ["judulbuku", "judul", "buku", "judulbacaan"],
}


# ---------------------------------------------------------------- umum
def clean_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and pd.isna(v):
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def clean_nis(v) -> str:
    s = clean_text(v)
    if re.fullmatch(r"\d+\.0+", s):  # 3724.0 -> 3724
        s = s.split(".")[0]
    return s


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


def standardize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Ganti nama kolom yang mirip ke nama baku (NIS, Nama Murid, Kelas, Level, Judul Buku)."""
    rename = {}
    used = set()
    for col in df.columns:
        n = _norm_header(col)
        for std, aliases in COLUMN_ALIASES.items():
            if std not in used and n in aliases:
                rename[col] = std
                used.add(std)
                break
    return df.rename(columns=rename)


def read_excel_any(file) -> pd.DataFrame:
    name = getattr(file, "name", str(file)).lower()
    if name.endswith(".csv"):
        df = pd.read_csv(file, dtype=str)
    else:
        df = pd.read_excel(file, dtype=str)
    df = df.dropna(how="all")
    return standardize_columns(df)


def normalize_level(v) -> str:
    s = clean_text(v).lower()
    for key, val in LEVELS.items():
        if key in s:
            return val
    return clean_text(v)


# ---------------------------------------------------------------- data tetap
def load_bank_soal() -> pd.DataFrame:
    return pd.read_csv(BANK_SOAL_PATH, dtype={"Judul Buku": str, "Pertanyaan": str})


def load_pool_random() -> pd.DataFrame:
    return pd.read_csv(POOL_RANDOM_PATH, dtype=str)


def questions_by_title(bank: pd.DataFrame) -> dict:
    out = {}
    for title, g in bank.groupby("Judul Buku", sort=False):
        g = g.sort_values("No. Soal")
        out[title] = list(zip(g["No. Soal"].astype(int), g["Pertanyaan"]))
    return out


# ---------------------------------------------------------------- data murid
def load_murid():
    if MURID_PATH.exists():
        df = pd.read_csv(MURID_PATH, dtype=str).fillna("")
        if "Sekolah" not in df.columns:  # data lama sebelum ada kolom Sekolah
            df["Sekolah"] = ""
        return df
    return None


def save_murid(df: pd.DataFrame):
    DATA_DIR.mkdir(exist_ok=True)
    df.to_csv(MURID_PATH, index=False, encoding="utf-8")


def delete_murid():
    if MURID_PATH.exists():
        MURID_PATH.unlink()


def prepare_murid(df: pd.DataFrame):
    """Validasi & rapikan data murid. Return (df_bersih, list_pesan)."""
    msgs = []
    missing = [c for c in ("NIS", "Nama Murid", "Level") if c not in df.columns]
    if missing:
        raise ValueError(f"Kolom wajib tidak ditemukan: {', '.join(missing)}")
    if "Kelas" not in df.columns:
        df["Kelas"] = ""
    if "Sekolah" not in df.columns:
        df["Sekolah"] = ""
    df = df[["NIS", "Nama Murid", "Kelas", "Level", "Sekolah"]].copy()
    df["NIS"] = df["NIS"].map(clean_nis)
    df["Nama Murid"] = df["Nama Murid"].map(clean_text)
    df["Kelas"] = df["Kelas"].map(clean_text)
    df["Level"] = df["Level"].map(normalize_level)
    df["Sekolah"] = df["Sekolah"].map(clean_text)
    kosong = df["NIS"] == ""
    if kosong.any():
        msgs.append(f"{int(kosong.sum())} baris tanpa NIS diabaikan.")
        df = df[~kosong]
    # NIS sama TAPI nama beda -> semua tetap dipakai. Hanya baris yang benar-benar kembar
    # (NIS sama + nama sama) yang dibuang.
    kunci = df["NIS"] + "|" + df["Nama Murid"].map(_norm_name)
    kembar = kunci.duplicated(keep="first")
    if kembar.any():
        msgs.append(f"{int(kembar.sum())} baris kembar (NIS dan nama sama) dibuang: "
                    + ", ".join(df.loc[kembar, "NIS"].unique()[:10]))
        df = df[~kembar]
    ganda = df[df["NIS"].duplicated(keep=False)]
    if len(ganda):
        msgs.append(f"INFO: {ganda['NIS'].nunique()} NIS dipakai lebih dari satu murid (nama berbeda), "
                    "semuanya tetap dipakai: " + ", ".join(ganda["NIS"].unique()[:10])
                    + ". Pastikan Nama Murid di file alokasi terisi agar tidak tertukar.")
    return df.reset_index(drop=True), msgs


def murid_index(murid: pd.DataFrame) -> dict:
    """NIS -> daftar baris murid (bisa lebih dari satu jika NIS dipakai bersama)."""
    idx = {}
    for _, r in murid.iterrows():
        idx.setdefault(r["NIS"], []).append(r)
    return idx


def pick_murid(cands: list, nama: str = "", sekolah: str = ""):
    """Pilih satu murid dari kandidat ber-NIS sama berdasarkan nama (dan sekolah bila ada).
    Return (row | None, alasan_gagal)."""
    if len(cands) == 1:
        return cands[0], ""
    if not clean_text(nama) and not clean_text(sekolah):
        return None, "NIS dipakai lebih dari satu murid; isi Nama Murid di alokasi untuk membedakan"
    scored = []
    for r in cands:
        sc = name_similarity(nama, r["Nama Murid"]) if clean_text(nama) else 0.0
        if clean_text(sekolah) and _norm_name(sekolah) == _norm_name(r.get("Sekolah", "")):
            sc += 0.3
        scored.append((sc, r))
    scored.sort(key=lambda x: -x[0])
    if scored[0][0] >= 0.55 and (scored[0][0] - scored[1][0] >= 0.1):
        return scored[0][1], ""
    return None, "NIS dipakai lebih dari satu murid dan nama tidak cukup jelas untuk membedakan"


# ---------------------------------------------------------------- pencocokan nama
def _norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", clean_text(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def _token_match(tok: str, ref_tokens: list) -> bool:
    for r in ref_tokens:
        if tok == r:
            return True
        if len(tok) == 1 and r.startswith(tok):  # singkatan / inisial
            return True
        if len(tok) >= 3 and SequenceMatcher(None, tok, r).ratio() >= 0.8:  # salah ketik
            return True
    return False


def name_similarity(name_alloc: str, name_ref: str) -> float:
    a, b = _norm_name(name_alloc), _norm_name(name_ref)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    ta, tb = a.split(), b.split()
    # Semua kata di nama alokasi ada di nama asli (nama hilang sebagian / disingkat / typo)
    cov_a = sum(_token_match(t, tb) for t in ta) / len(ta)
    cov_b = sum(_token_match(t, ta) for t in tb) / len(tb)
    token_score = max(cov_a, cov_b) * 0.95
    return round(max(ratio, token_score), 3)


def name_status(score: float) -> str:
    if score >= 0.999:
        return "Sama"
    if score >= 0.8:
        return "Cocok (mirip)"
    if score >= 0.55:
        return "Perlu dicek"
    return "Nama berbeda"


# ---------------------------------------------------------------- pencocokan judul
def _norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", clean_text(s)).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " dan ")
    s = re.sub(r"[^a-z0-9]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class TitleMatcher:
    def __init__(self, titles):
        self.titles = list(titles)
        self.norm = {_norm_title(t): t for t in self.titles}
        self.compact = {k.replace(" ", ""): v for k, v in self.norm.items()}

    def match(self, raw: str, threshold: float = 0.82):
        """Return (judul_baku | None, skor)."""
        n = _norm_title(raw)
        if not n:
            return None, 0.0
        if n in TITLE_ALIASES:
            return TITLE_ALIASES[n], 1.0
        if n in self.norm:
            return self.norm[n], 1.0
        c = n.replace(" ", "")
        if c in self.compact:
            return self.compact[c], 1.0
        # Judul di alokasi memuat judul bank soal (ada tambahan kata),
        # mis. "Sang Panglima Kaum Muslim Khalid bin Walid" -> "Khalid bin Walid"
        hit = self._match_by_words(n)
        if hit:
            return hit, 0.95
        best, best_score, second = None, 0.0, 0.0
        for key, title in self.norm.items():
            sc = SequenceMatcher(None, n, key).ratio()
            # judul yang satu berisi judul lain (mis. tambahan kata)
            if len(n) >= 5 and len(key) >= 5 and (n in key or key in n):
                sc = max(sc, 0.85 * min(len(n), len(key)) / max(len(n), len(key)) + 0.15)
            if sc > best_score:
                best, best_score, second = title, sc, best_score
            elif sc > second:
                second = sc
        if best_score >= threshold and best_score - second < 0.01:
            return None, round(best_score, 3)  # ambigu (mis. "Perang Dunia" tanpa angka 1/2)
        if best_score >= threshold:
            return best, round(best_score, 3)
        return None, round(best_score, 3)

    @staticmethod
    def _words_in(needle, hay) -> bool:
        """Semua kata `needle` ada di `hay` (urutan bebas, toleran salah ketik; angka harus sama)."""
        for w in needle:
            ok = False
            for h in hay:
                if w == h:
                    ok = True
                elif not (w.isdigit() or h.isdigit()) and len(w) >= 4 and \
                        SequenceMatcher(None, w, h).ratio() >= 0.8:
                    ok = True
                if ok:
                    break
            if not ok:
                return False
        return True

    def _match_by_words(self, n: str):
        words = n.split()
        # 1) judul bank soal terkandung di judul alokasi -> pilih judul terpanjang
        cands = [(len(k), t) for k, t in self.norm.items()
                 if len(k.replace(" ", "")) >= 5 and self._words_in(k.split(), words)]
        if cands:
            cands.sort(reverse=True)
            if len(cands) == 1 or cands[0][0] > cands[1][0]:
                return cands[0][1]
            return None  # ambigu
        # 2) judul alokasi lebih pendek (kata hilang), mis. "Hamka" -> "Kisah Hamka"; hanya jika unik
        if len(n.replace(" ", "")) >= 5:
            cands = [t for k, t in self.norm.items() if self._words_in(words, k.split())]
            if len(cands) == 1:
                return cands[0]
        return None

    def suggest(self, raw: str) -> str:
        n = _norm_title(raw)
        scored = sorted(self.norm.items(), key=lambda kv: -SequenceMatcher(None, n, kv[0]).ratio())
        return scored[0][1] if scored else ""


# ---------------------------------------------------------------- buku acak
class RandomPicker:
    """Memilih buku acak sesuai level; diputar merata agar tidak menumpuk di satu judul."""

    def __init__(self, pool: pd.DataFrame, seed=None):
        self.rng = random.Random(seed)
        self.by_level = {}
        for _, r in pool.iterrows():
            self.by_level.setdefault(normalize_level(r["Level Buku"]), []).append(r["Judul Buku"])
        self.all = pool["Judul Buku"].tolist()
        self.queues = {}

    def pick(self, level: str):
        lv = normalize_level(level)
        key = lv if lv in self.by_level else "__all__"
        source = self.by_level.get(lv, self.all)
        q = self.queues.get(key)
        if not q:
            q = source[:]
            self.rng.shuffle(q)
            self.queues[key] = q
        return q.pop(), (lv if key != "__all__" else "Semua level")
