"""Service ML untuk klasifikasi intent (2-stage Naive Bayes).

Tahap preprocessing:
1. Cleaning: lowercase, hapus URL/emoji/tanda baca/angka
2. Normalisasi: ganti slang Indonesia (gk, mhs, dll) → bentuk baku
3. Fallback: kalau teks jadi kosong setelah cleaning (mis. input "1" atau "2"),
   kembalikan teks asli lowercase agar model masih bisa proses.

Model:
- Model 1: klasifikasi intent utama (sapaan / pengajuan_surat / unknown)
- Model 2: klasifikasi validasi data (konfirmasi / koreksi_data)
"""

import os
import re
import joblib


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")

# Pemetaan slang → kata baku (dari notebook training)
NORMALISASI_SLANG = {
    "gk": "tidak", "ga": "tidak", "nggak": "tidak",
    "sy": "saya", "sya": "saya",
    "mhs": "mahasiswa",
    "adminn": "admin",
    "mksh": "terima kasih", "thx": "terima kasih",
}

# Pola emoji Unicode (rentang lengkap)
POLA_EMOJI = re.compile(
    "["
    "\U0001F600-\U0001F64F" "\U0001F300-\U0001F5FF" "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F" "\U0001F780-\U0001F7FF" "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF" "\U0001FA00-\U0001FAFF" "\U00002702-\U000027B0"
    "\U000024C2-\U0001F251"
    "]+", flags=re.UNICODE
)


def bersihkan_teks(teks: str) -> str:
    """Lowercase, hapus URL/emoji/tanda baca, normalisasi spasi."""
    if not isinstance(teks, str):
        return ""
    teks = teks.lower()
    teks = re.sub(r"http\S+|www\S+", "", teks)
    teks = POLA_EMOJI.sub("", teks)
    teks = re.sub(r"[^a-zA-Z\s]", "", teks)
    teks = re.sub(r"\s+", " ", teks)
    return teks.strip()


def normalisasi_teks(teks: str) -> str:
    """Ganti slang dengan kata baku (kata per kata)."""
    return " ".join(NORMALISASI_SLANG.get(k, k) for k in teks.split())


def pra_proses(teks: str) -> str:
    """Pipeline penuh: cleaning + normalisasi.
    Kalau hasilnya kosong (input cuma angka/simbol), pakai teks asli lowercase
    sebagai fallback agar model tidak terima string kosong."""
    hasil = normalisasi_teks(bersihkan_teks(teks))
    if hasil:
        return hasil
    return teks.strip().lower() if isinstance(teks, str) else ""


class KlasifikasiML:
    """Wrapper model Naive Bayes: load dari .pkl dan sediakan metode prediksi."""

    def __init__(self):
        self.model1 = None   # klasifikasi intent utama
        self.vec1 = None     # vectorizer Model 1
        self.model2 = None   # klasifikasi validasi data
        self.vec2 = None     # vectorizer Model 2
        self._muat_model()

    def _muat_model(self):
        """Load kedua model dari file .pkl. Toleran terhadap varian nama file."""
        kandidat_model1 = [
            "model_naive_bayes1_mengetahui_intent_pengguna.pkl",
            "model_naive_bayes1.pkl",
        ]
        kandidat_vec1 = [
            "count_vectorizer1_mengetahui_intent_pengguna.pkl",
            "count_vectorizer1.pkl",
        ]
        kandidat_model2 = [
            "model_naive_bayes2_validasi_data.pkl",
            "model_naive_bayes2.pkl",
        ]
        kandidat_vec2 = [
            "count_vectorizer2_validasi_data.pkl",
            "count_vectorizer2.pkl",
        ]

        path_m1 = next((os.path.join(MODELS_DIR, f) for f in kandidat_model1
                        if os.path.exists(os.path.join(MODELS_DIR, f))), None)
        path_v1 = next((os.path.join(MODELS_DIR, f) for f in kandidat_vec1
                        if os.path.exists(os.path.join(MODELS_DIR, f))), None)
        path_m2 = next((os.path.join(MODELS_DIR, f) for f in kandidat_model2
                        if os.path.exists(os.path.join(MODELS_DIR, f))), None)
        path_v2 = next((os.path.join(MODELS_DIR, f) for f in kandidat_vec2
                        if os.path.exists(os.path.join(MODELS_DIR, f))), None)

        try:
            if path_m1 and path_v1:
                self.model1 = joblib.load(path_m1)
                self.vec1 = joblib.load(path_v1)
                print(f"[ML] Model 1 loaded: {os.path.basename(path_m1)}")
            else:
                print("[ML Warning] File Model 1 tidak ditemukan.")

            if path_m2 and path_v2:
                self.model2 = joblib.load(path_m2)
                self.vec2 = joblib.load(path_v2)
                print(f"[ML] Model 2 loaded: {os.path.basename(path_m2)}")
            else:
                print("[ML Warning] File Model 2 tidak ditemukan.")
        except Exception as e:
            print(f"[ML Error] Gagal load model: {e}")

    def prediksi_intent_utama(self, teks: str) -> str:
        """Prediksi Model 1: 'sapaan' / 'pengajuan_surat' / 'unknown'."""
        if not self.model1 or not self.vec1:
            self._muat_model()
        if not self.model1 or not self.vec1:
            return "unknown"
        vektor = self.vec1.transform([pra_proses(teks)])
        return str(self.model1.predict(vektor)[0])

    def prediksi_validasi_data(self, teks: str) -> str:
        """Prediksi Model 2: 'konfirmasi' / 'koreksi_data'."""
        if not self.model2 or not self.vec2:
            self._muat_model()
        if not self.model2 or not self.vec2:
            return "unknown"
        vektor = self.vec2.transform([pra_proses(teks)])
        return str(self.model2.predict(vektor)[0])


# Singleton instance yang diimpor router
ml_service = KlasifikasiML()