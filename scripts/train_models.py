import os
import re
import json
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.metrics import accuracy_score, classification_report

# Dynamic path resolution
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")
DATASET_PATH = os.path.join(MODELS_DIR, "dataset_chatbot_layanan_administrasi_akademik_500.csv")

# ==========================================
# 1. TEXT PREPROCESSING PIPELINE
# ==========================================

# Kamus normalisasi kata tidak baku
NORMALISASI = {
    "gk": "tidak",
    "ga": "tidak",
    "nggak": "tidak",
    "sy": "saya",
    "sya": "saya",
    "mhs": "mahasiswa",
    "adminn": "admin",
    "mksh": "terima kasih",
    "thx": "terima kasih"
}

def cleaning(text: str) -> str:
    """Membersihkan teks dari URL, Emoji, angka, dan karakter non-alfabet."""
    if not isinstance(text, str):
        return ""
    # Case folding
    text = text.lower()
    # Menghapus URL
    text = re.sub(r"http\S+|www\S+", "", text)
    # Menghapus emoji
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"
        "\U0001F300-\U0001F5FF"
        "\U0001F680-\U0001F6FF"
        "\U0001F700-\U0001F77F"
        "\U0001F780-\U0001F7FF"
        "\U0001F800-\U0001F8FF"
        "\U0001F900-\U0001F9FF"
        "\U0001FA00-\U0001FAFF"
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "]+",
        flags=re.UNICODE
    )
    text = emoji_pattern.sub(r"", text)
    # Menghapus angka dan karakter selain huruf
    text = re.sub(r"[^a-zA-Z\s]", "", text)
    # Menghapus spasi berlebih
    text = re.sub(r"\s+", " ", text)
    return text.strip()

def normalisasi_kata(text: str) -> str:
    """Mengganti kata-kata slang/singkatan menjadi kata baku."""
    kata = text.split()
    hasil = [NORMALISASI.get(k, k) for k in kata]
    return " ".join(hasil)

def preprocess_text(text: str) -> str:
    cleaned = cleaning(text)
    return normalisasi_kata(cleaned)

# ==========================================
# 2. TRAINING MODEL 1 (sapaan, pengajuan_surat, unknown)
# ==========================================
def train_model1(df: pd.DataFrame):
    print("\n--- Training Model 1 (Intent Pengguna) ---")
    intents1 = ["sapaan", "pengajuan_surat", "unknown"]
    df_sub = df[df["intent"].isin(intents1)].reset_index(drop=True)
    df_sub["processed_text"] = df_sub["text"].apply(preprocess_text)

    X = df_sub["processed_text"]
    y = df_sub["intent"]

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    vectorizer1 = CountVectorizer()
    X_train_vec = vectorizer1.fit_transform(X_train)
    X_test_vec = vectorizer1.transform(X_test)

    model1 = MultinomialNB()
    model1.fit(X_train_vec, y_train)

    y_pred = model1.predict(X_test_vec)
    acc = accuracy_score(y_test, y_pred)
    print(f"Model 1 Accuracy: {acc * 100:.2f}%")
    print(classification_report(y_test, y_pred))

    path_model = os.path.join(MODELS_DIR, "model_naive_bayes1_mengetahui_intent_pengguna.pkl")
    path_vec = os.path.join(MODELS_DIR, "count_vectorizer1_mengetahui_intent_pengguna.pkl")
    
    joblib.dump(model1, path_model)
    joblib.dump(vectorizer1, path_vec)
    print(f"Saved Model 1 -> {path_model}")
    print(f"Saved Vectorizer 1 -> {path_vec}")

# ==========================================
# 3. TRAINING MODEL 2 (konfirmasi, koreksi_data)
# ==========================================
def train_model2(df: pd.DataFrame):
    print("\n--- Training Model 2 (Validasi Data Diri) ---")
    intents2 = ["konfirmasi", "koreksi_data"]
    df_sub = df[df["intent"].isin(intents2)].reset_index(drop=True)
    df_sub["processed_text"] = df_sub["text"].apply(preprocess_text)

    X = df_sub["processed_text"]
    y = df_sub["intent"]

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    vectorizer2 = CountVectorizer()
    X_train_vec = vectorizer2.fit_transform(X_train)
    X_test_vec = vectorizer2.transform(X_test)

    model2 = MultinomialNB()
    model2.fit(X_train_vec, y_train)

    y_pred = model2.predict(X_test_vec)
    acc = accuracy_score(y_test, y_pred)
    print(f"Model 2 Accuracy: {acc * 100:.2f}%")
    print(classification_report(y_test, y_pred))

    path_model = os.path.join(MODELS_DIR, "model_naive_bayes2_validasi_data.pkl")
    path_vec = os.path.join(MODELS_DIR, "count_vectorizer2_validasi_data.pkl")

    joblib.dump(model2, path_model)
    joblib.dump(vectorizer2, path_vec)
    print(f"Saved Model 2 -> {path_model}")
    print(f"Saved Vectorizer 2 -> {path_vec}")

if __name__ == "__main__":
    if not os.path.exists(DATASET_PATH):
        print(f"Dataset file not found at: {DATASET_PATH}")
    else:
        print(f"Loading dataset from: {DATASET_PATH}")
        df = pd.read_csv(DATASET_PATH)
        train_model1(df)
        train_model2(df)
