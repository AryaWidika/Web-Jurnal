# 📚 WebJurnal

**WebJurnal** merupakan aplikasi berbasis web yang dikembangkan menggunakan Python Flask untuk mendukung pengelolaan dan penelitian jurnal ilmiah. Aplikasi ini dirancang untuk membantu pengguna dalam mengakses informasi penelitian serta memanfaatkan fitur rekomendasi berdasarkan data yang tersedia.

## 🚀 Teknologi yang Digunakan

- **Python** – Bahasa pemrograman utama.
- **Flask** – Framework backend untuk pengembangan aplikasi web.
- **HTML5** – Struktur halaman website.
- **CSS3** – Pengaturan tampilan dan desain antarmuka.
- **JavaScript** – Mendukung interaktivitas halaman.
- **CSV** – Penyimpanan dan pengolahan data.
- **Google Maps API** – Integrasi informasi geospasial (jika dikonfigurasi).

## 📂 Struktur Project

```text
WebJurnal/
│
├── app.py
├── config.py
├── recommend.py
├── data.csv
│
├── static/
│   ├── css/
│   ├── js/
│   └── images/
│
├── templates/
│   └── *.html
│
├── tools/
│   └── *.py
│
├── instance/
├── .gitignore
├── requirements.txt
└── README.md
```

*Catatan: Struktur folder dapat disesuaikan dengan implementasi project.*

## ⚙️ Instalasi dan Menjalankan Project

### 1. Clone Repository

```bash
git clone https://github.com/USERNAME/WebJurnal.git
```

Ganti `USERNAME` dengan username GitHub pemilik repository.

### 2. Masuk ke Folder Project

```bash
cd WebJurnal
```

### 3. Buat Virtual Environment

```bash
python -m venv venv
```

### 4. Aktifkan Virtual Environment

Windows (Git Bash):

```bash
source venv/Scripts/activate
```

### 5. Instal Dependencies

```bash
pip install -r requirements.txt
```

### 6. Jalankan Aplikasi

```bash
python app.py
```

### 7. Buka Website

Akses aplikasi melalui browser:

```text
http://127.0.0.1:5000
```

## ✨ Fitur Aplikasi

- Pengembangan aplikasi web menggunakan Flask.
- Pengolahan data penelitian berbasis CSV.
- Sistem rekomendasi berdasarkan data yang tersedia.
- Integrasi informasi geospasial apabila dikonfigurasi.
- Antarmuka website berbasis HTML, CSS, dan JavaScript.

*Fitur dapat disesuaikan dengan implementasi aktual aplikasi.*

## 👨‍💻 Pengembang

**Muhammad Arya Widika**

- Program Studi: Informatika
- Universitas: Bina Sarana Informatika (UBSI)
- Project: WebJurnal

---

## 📄 Lisensi

Project ini dikembangkan untuk keperluan pembelajaran dan penelitian akademik.
