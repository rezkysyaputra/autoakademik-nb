-- AutoAkademik-NB Database Schema & Initial Data
CREATE DATABASE IF NOT EXISTS db_autoakademik_nb;
USE db_autoakademik_nb;

-- 1. Tabel Program Studi
CREATE TABLE IF NOT EXISTS program_studi (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nama_prodi VARCHAR(100) NOT NULL,
    fakultas VARCHAR(100) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 2. Tabel Users (Autentikasi)
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nim VARCHAR(20) UNIQUE NULL,
    username VARCHAR(50) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    role ENUM('admin', 'mahasiswa') DEFAULT 'mahasiswa',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3. Tabel Mahasiswa
CREATE TABLE IF NOT EXISTS mahasiswa (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nim VARCHAR(20) UNIQUE NOT NULL,
    nama VARCHAR(100) NOT NULL,
    tempat_lahir VARCHAR(50),
    tanggal_lahir DATE,
    program_studi_id INT,
    semester INT,
    alamat TEXT,
    email VARCHAR(100),
    no_hp VARCHAR(20) NOT NULL,
    status_mahasiswa BOOLEAN DEFAULT TRUE,
    wa_id VARCHAR(50) UNIQUE,
    FOREIGN KEY (program_studi_id) REFERENCES program_studi(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 4. Tabel Session Chat (State Management Bot)
CREATE TABLE IF NOT EXISTS session_chat (
    wa_id VARCHAR(50) PRIMARY KEY,
    state VARCHAR(50) DEFAULT 'Awal',
    field_update VARCHAR(100) NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 5. Tabel Permintaan Perbaikan Data
CREATE TABLE IF NOT EXISTS permintaan_perbaikan (
    id INT AUTO_INCREMENT PRIMARY KEY,
    wa_id VARCHAR(50) NOT NULL,
    pesan_perbaikan TEXT NOT NULL,
    status ENUM('pending', 'selesai') DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 5b. Log isi percakapan WhatsApp (panel chat admin)
CREATE TABLE IF NOT EXISTS pesan_chat (
    id INT AUTO_INCREMENT PRIMARY KEY,
    wa_id VARCHAR(50) NOT NULL,
    pengirim ENUM('mahasiswa', 'bot') NOT NULL,
    isi TEXT NOT NULL,
    tipe VARCHAR(20) DEFAULT 'teks',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_pesan_wa (wa_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 6. Tabel Master Template Surat Custom
CREATE TABLE IF NOT EXISTS surat_template (
    id INT AUTO_INCREMENT PRIMARY KEY,
    kode VARCHAR(50) NOT NULL UNIQUE,
    nama VARCHAR(150) NOT NULL,
    kategori VARCHAR(50),
    judul VARCHAR(200) NOT NULL,
    kop_baris JSON,
    format_nomor VARCHAR(150),
    tempat_surat VARCHAR(100),
    pembuka TEXT,
    isi_template TEXT,
    penutup TEXT,
    penandatangan_nama VARCHAR(150),
    penandatangan_nip VARCHAR(50),
    penandatangan_pangkat_gol VARCHAR(100),
    penandatangan_jabatan VARCHAR(150),
    penandatangan_atas_nama VARCHAR(100),
    tanda_tangan_path VARCHAR(255),
    penandatangan_list JSON,
    tabel_mahasiswa_field JSON,
    tampilkan_tabel_mahasiswa BOOLEAN DEFAULT TRUE,
    custom_fields JSON,
    aktif BOOLEAN NOT NULL DEFAULT TRUE,
    untuk_mahasiswa BOOLEAN DEFAULT FALSE,
    bisa_via_bot BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 7. Tabel Riwayat Penerbitan Surat Custom
CREATE TABLE IF NOT EXISTS surat_terbit (
    id INT AUTO_INCREMENT PRIMARY KEY,
    template_id INT,
    mahasiswa_id INT,
    template_kode VARCHAR(50) NOT NULL,
    judul VARCHAR(200) NOT NULL,
    nomor_surat VARCHAR(150) NOT NULL,
    data_json JSON,
    file_name VARCHAR(200) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    issued_by INT,
    status ENUM('issued', 'revoked') DEFAULT 'issued',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_surat_terbit_nomor (nomor_surat),
    FOREIGN KEY (template_id) REFERENCES surat_template(id) ON DELETE SET NULL,
    FOREIGN KEY (mahasiswa_id) REFERENCES mahasiswa(id) ON DELETE SET NULL,
    FOREIGN KEY (issued_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
-- Catatan: template bawaan BEBAS_AKADEMIK di-seed otomatis saat aplikasi startup.

-- SEED DATA
-- Insert Program Studi
INSERT INTO program_studi (id, nama_prodi, fakultas) VALUES
(1, 'Teknik Informatika', 'Fakultas Teknik'),
(2, 'Sistem Informasi', 'Fakultas Ilmu Komputer'),
(3, 'Teknik Elektro', 'Fakultas Teknik')
ON DUPLICATE KEY UPDATE nama_prodi=VALUES(nama_prodi);

-- Insert Initial Admin (Password: admin123 -> bcrypt hash)
INSERT INTO users (id, nim, username, password, role) VALUES
(1, NULL, 'admin', '$2b$12$EixZaYVK1fsbw1ZfbX3OXePaWxn96p36WQoeg6Lruj3vjPGga31lW', 'admin')
ON DUPLICATE KEY UPDATE username=VALUES(username);

-- Insert Initial Mahasiswa User (Password: mahasiswa123)
INSERT INTO users (id, nim, username, password, role) VALUES
(2, '210101001', '210101001', '$2b$12$4mU8dJfs7BGHnJsncWvPaeGqU5n3dCqS/K9N3/R8pP6W500Xg2Rxy', 'mahasiswa'),
(3, '210101002', '210101002', '$2b$12$4mU8dJfs7BGHnJsncWvPaeGqU5n3dCqS/K9N3/R8pP6W500Xg2Rxy', 'mahasiswa')
ON DUPLICATE KEY UPDATE username=VALUES(username);

-- Insert Initial Mahasiswa Data
INSERT INTO mahasiswa (id, nim, nama, tempat_lahir, tanggal_lahir, program_studi_id, semester, alamat, email, no_hp, status_mahasiswa, wa_id) VALUES
(1, '210101001', 'Muh. Rezky Syaputra', 'Makassar', '2002-05-15', 1, 6, 'Jl. Perintis Kemerdekaan KM 10, Makassar', 'rezky@student.ac.id', '6285177450629', 1, '6285177450629@c.us'),
(2, '210101002', 'Andi Ahmad Fadhil', 'Gowa', '2002-08-20', 2, 6, 'Jl. Sultan Hasanuddin No. 45, Gowa', 'ahmad@student.ac.id', '6289876543210', 1, '6289876543210@c.us')
ON DUPLICATE KEY UPDATE nama=VALUES(nama);

-- Insert Initial Session Chat
INSERT INTO session_chat (wa_id, state) VALUES
('6285177450629@c.us', 'Awal'),
('6289876543210@c.us', 'Awal')
ON DUPLICATE KEY UPDATE state=VALUES(state);
