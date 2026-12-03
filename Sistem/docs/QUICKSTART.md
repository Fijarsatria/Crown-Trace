# Mulai menggunakan CrownTrace

## Simulasi inspeksi

Di Windows, buka **Buka.cmd** dari folder utama, pilih **1. Inspeksi tajuk**, lalu klik **Lihat simulasi**. Simulasi memakai tajuk dan jaringan jalur sintetis. Rencana, status verifikasi, dan catatan dapat disimpan di komputer lokal.

Untuk menjalankan server dari PowerShell, mulai dari folder utama proyek.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r Sistem/requirements.txt
Set-Location Sistem
& ..\.venv\Scripts\python.exe -m crowntrace.server --port 8767 --open-browser --browser-page /rencana-inspeksi
```

Buka [halaman inspeksi](http://127.0.0.1:8767/rencana-inspeksi) jika browser belum terbuka. Biarkan terminal server berjalan.

## Survei GeoTIFF

1. Siapkan dua GeoTIFF yang georeferensinya terverifikasi. Pasang QGIS Desktop/GDAL dan siapkan [aset model](DATA_AND_MODELS.md).
2. Di inspeksi, pilih **Siapkan GeoTIFF**. Pasang profil CrownPrompt Fast untuk kedua tanggal.
3. Simpan hasil analisis, lalu pilih survei awal dan terbaru dari halaman inspeksi.
4. Atur waktu giliran, kecepatan berjalan, dan waktu inspeksi per pohon. Unggah jalur kebun jika tersedia.
5. Pilih **Susun rute**. Setelah kunjungan, simpan hasil dari tab **Verifikasi Lapangan**.

## Tes yang bisa dijalankan dengan source

Jalankan dari folder **Sistem** setelah memasang paket Python dan Node.js.

```powershell
& ..\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt
& ..\.venv\Scripts\python.exe -m pytest -q tests/test_field_plan.py
node tests/test_field_work_frontend.cjs
```

Tes model dan GeoTIFF lengkap memakai checkpoint, dataset, atau QGIS yang tersedia pada instalasi riset.
