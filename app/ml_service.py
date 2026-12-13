"""Service ML: preprocessing teks + 2-stage Naive Bayes (Pipeline).

Model 1 → intent utama (sapaan / pengajuan_surat / unknown).
Model 2 → validasi data (konfirmasi / koreksi_data / tidak_jelas).
"""

import os
import pickle
import re
import joblib


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")
DEFAULT_THRESHOLD = 0.60


def _load_pkl(path: str):
    """Muat file .pkl yang disimpan dengan pickle maupun joblib."""
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return joblib.load(path)


class KlasifikasiML:
    """Wrapper model Pipeline Naive Bayes: load model + kamus normalisasi."""

    def __init__(self):
        self.model1 = None
        self.model2 = None
        self.normalisasi: dict[str, str] = {}
        self._muat_model()

    def _muat_model(self):
        """Load Model 1, Model 2 (Pipeline), dan kamus normalisasi dari folder models/."""
        path_m1 = os.path.join(MODELS_DIR, "model1_intent_awal.pkl")
        path_m2 = os.path.join(MODELS_DIR, "model2_konfirmasi.pkl")
        path_kamus = os.path.join(MODELS_DIR, "kamus_normalisasi.pkl")

        try:
            if os.path.exists(path_kamus):
                self.normalisasi = _load_pkl(path_kamus)
                print(f"[ML] Kamus normalisasi loaded: {len(self.normalisasi)} entri")
            else:
                print("[ML Warning] kamus_normalisasi.pkl tidak ditemukan.")

            if os.path.exists(path_m1):
                self.model1 = _load_pkl(path_m1)
                print("[ML] Model 1 loaded: model1_intent_awal.pkl")
            else:
                print("[ML Warning] model1_intent_awal.pkl tidak ditemukan.")

            if os.path.exists(path_m2):
                self.model2 = _load_pkl(path_m2)
                print("[ML] Model 2 loaded: model2_konfirmasi.pkl")
            else:
                print("[ML Warning] model2_konfirmasi.pkl tidak ditemukan.")
        except Exception as e:
            print(f"[ML Error] Gagal load model: {e}")

    def pra_proses(self, teks: str) -> str:
        """Case folding, hapus URL/emoji/simbol, dan normalisasi slang via kamus."""
        if not isinstance(teks, str):
            return ""
        hasil = teks.lower()
        hasil = re.sub(r"(https?://\S+|www\.\S+)", " ", hasil)
        hasil = hasil.encode("ascii", errors="ignore").decode("ascii")
        hasil = re.sub(r"[^a-z0-9\s]", " ", hasil)
        hasil = re.sub(r"\s+", " ", hasil).strip()
        if not hasil:
            return ""
        return " ".join(self.normalisasi.get(k, k) for k in hasil.split())

    def _prediksi(self, pipeline, teks: str, fallback: str, threshold: float = DEFAULT_THRESHOLD) -> str:
        """Jalankan prediksi Pipeline dengan cek OOV (nnz == 0) dan confidence threshold."""
        if not pipeline:
            return fallback
        bersih = self.pra_proses(teks)
        if not bersih:
            return fallback

        vectorizer = pipeline.steps[0][1]
        if vectorizer.transform([bersih]).nnz == 0:
            return fallback

        probs = pipeline.predict_proba([bersih])[0]
        if float(probs.max()) < threshold:
            return fallback
        return str(pipeline.classes_[probs.argmax()])

    def prediksi_intent_utama(self, teks: str, threshold: float = DEFAULT_THRESHOLD) -> str:
        """Prediksi Model 1: 'sapaan' / 'pengajuan_surat' / 'unknown'."""
        if not self.model1:
            self._muat_model()
        return self._prediksi(self.model1, teks, fallback="unknown", threshold=threshold)

    def prediksi_validasi_data(self, teks: str, threshold: float = DEFAULT_THRESHOLD) -> str:
        """Prediksi Model 2: 'konfirmasi' / 'koreksi_data' / 'tidak_jelas'."""
        if not self.model2:
            self._muat_model()
        return self._prediksi(self.model2, teks, fallback="tidak_jelas", threshold=threshold)


# Singleton
ml_service = KlasifikasiML()
