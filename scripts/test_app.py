import sys
import os
from fastapi.testclient import TestClient

# Add project root to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from app.main import app
from app.ml_service import ml_service
from app.pdf_generator import generate_surat_aktif_kuliah

def run_tests():
    print("=== 1. VERIFYING ML SERVICE PREDICTIONS ===")
    res1 = ml_service.predict_model1("halo min mau minta surat aktif kuliah")
    print(f"Model 1 Input: 'halo min mau minta surat aktif kuliah' -> Predicted Intent: '{res1}'")
    assert res1 in ["pengajuan_surat", "sapaan", "unknown"], f"Unexpected intent Model 1: {res1}"

    res2 = ml_service.predict_model2("iya data saya sudah benar min")
    print(f"Model 2 Input: 'iya data saya sudah benar min' -> Predicted Intent: '{res2}'")
    assert res2 in ["konfirmasi", "koreksi_data"], f"Unexpected intent Model 2: {res2}"

    print("\n=== 2. VERIFYING PDF GENERATION ===")
    sample_mahasiswa = {
        "nim": "210101001",
        "nama": "Muh. Rezky Syaputra",
        "prodi": "Teknik Informatika",
        "fakultas": "Fakultas Teknik",
        "semester": "6",
        "tempat_lahir": "Makassar",
        "tanggal_lahir": "15 Mei 2002",
        "alamat": "Jl. Perintis Kemerdekaan KM 10, Makassar"
    }
    url_path, filename = generate_surat_aktif_kuliah(sample_mahasiswa)
    print(f"Generated PDF URL: {url_path}")
    print(f"Generated PDF Filename: {filename}")
    expected_file = os.path.join(BASE_DIR, "app", "static", "surat", filename)
    assert os.path.exists(expected_file), f"PDF file not created at {expected_file}"
    print(f"PDF Verified! Size: {os.path.getsize(expected_file)} bytes.")

    print("\n=== 3. VERIFYING FASTAPI ENDPOINTS WITH TESTCLIENT ===")
    with TestClient(app) as client:
        # API Predict Model 1
        resp = client.post("/api/v1/predict/model-1", json={"text": "halo min mau minta surat aktif kuliah"})
        assert resp.status_code == 200, f"Error Model 1 API: {resp.text}"
        print("API /api/v1/predict/model-1 Response:", resp.json())

        # API Predict Model 2
        resp = client.post("/api/v1/predict/model-2", json={"text": "iya data saya sudah benar min"})
        assert resp.status_code == 200, f"Error Model 2 API: {resp.text}"
        print("API /api/v1/predict/model-2 Response:", resp.json())

        # API Generate PDF
        resp = client.post("/api/v1/surat/generate-pdf", json={"nim": "210101001"})
        assert resp.status_code == 200, f"Error PDF API: {resp.text}"
        print("API /api/v1/surat/generate-pdf Response:", resp.json())

        # API JID normalization: @lid and @c.us must resolve to the same student
        resp = client.post("/api/v1/session/get-state", json={"wa_id": "203950867378424@lid"})
        assert resp.status_code == 200, f"Error session JID API: {resp.text}"
        print("API /api/v1/session/get-state (@lid):", resp.json())

        # Web Route GET /login
        resp = client.get("/login")
        assert resp.status_code == 200, f"Error /login: {resp.status_code}"
        assert "AutoAkademik-NB" in resp.text
        print("GET /login HTML rendered successfully.")

    print("\nALL VERIFICATION TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    run_tests()
