<div align="center">

# CrownTrace

**Pemetaan perubahan tajuk sawit dan perencanaan inspeksi lapangan**

Bandingkan dua survei, tentukan tajuk yang perlu diperiksa, dan susun kunjungan sesuai waktu kerja petugas.

[Mulai](#mulai) · [Alur sistem](#alur-sistem) · [Benchmark](#benchmark) · [Protokol riset](Sistem/research/PROTOKOL_MULTITEMPORAL.md)

</div>

![Peta simulasi CrownTrace. Dalam giliran 13 menit, urutan berdasarkan prioritas per menit memilih 4 kunjungan dalam 11,18 menit. Urutan berdasarkan skor perubahan memilih 1 kunjungan dalam 12,33 menit.](Sistem/docs/media/inspeksi-demo.png)

Visual ini dibuat dari hasil **simulasi sintetis** bawaan. Jumlah temuan nyata per jam diukur setelah petugas memeriksa tajuk di kebun.

## Alur sistem

```mermaid
flowchart TD
    A["Survei awal"] --> C["Segmentasi dan cocokkan tajuk"]
    B["Survei terbaru"] --> C
    C --> D["Peta perubahan"]
    D --> E{"Peta jalur tersedia?"}
    E -->|Ya| F["Rute dalam batas waktu"]
    E -->|Belum| G["Prioritas per blok"]
    F --> H["Verifikasi petugas"]
    G --> H
    H --> I["Inventaris per pohon"]
```

- **Peta dan rute** menampilkan perubahan tajuk, cakupan bersama, serta urutan kunjungan dengan waktu kembali ke pos.
- **Inventaris tajuk** menampilkan prediksi tiap pohon dan status pemeriksaan. Petugas dapat menetapkan kunjungan wajib.
- **Verifikasi lapangan** menyimpan temuan dan durasi aktual. Log inspeksi memungkinkan perbandingan temuan terverifikasi per jam.

## Mulai

Di Windows, klik dua kali [Buka.cmd](Buka.cmd). CrownTrace langsung membuka **Inspeksi tajuk** di browser. Klik **Lihat simulasi** untuk mencoba, atau buka **Analisis citra** untuk mengolah survei.

<details>
<summary>Pasang dependensi jika baru mengunduh proyek</summary>

Jalankan perintah ini dari folder utama proyek.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r Sistem/requirements.txt
```

Setelah pemasangan, klik dua kali **Buka.cmd**.

</details>

Jika browser belum terbuka, buka [halaman Inspeksi Tajuk](http://127.0.0.1:8767/rencana-inspeksi). Log ada di `Sistem/analyses/crowntrace.log`.

Untuk data kebun, siapkan dua GeoTIFF dengan georeferensi yang sudah diperiksa. Pasang QGIS/GDAL dan checkpoint yang sesuai, lalu pilih **Siapkan GeoTIFF** di halaman inspeksi. Gunakan CrownPrompt Fast pada kedua tanggal. Setelah hasil analisis tersimpan, pilih kedua survei, atur waktu giliran, dan tambahkan peta jalur bila tersedia. [Sumber data dan checkpoint](Sistem/docs/DATA_AND_MODELS.md) · [Protokol inspeksi](Sistem/research/PROTOKOL_MULTITEMPORAL.md)

## Benchmark

**CrownPrompt Fast** dipilih untuk persiapan survei multitemporal berdasarkan AP75 validasi tertinggi dari lima konfigurasi. Tabel di bawah memakai 20 citra uji Trees v3 dengan 668 poligon.

| Profil | AP75 mask | mAP50–95 mask |
|---|---:|---:|
| **CrownPrompt Fast** | **13,02%** | **34,11%** |
| CrownTrace General Recall | 12,88% | 29,85% |

AP75 menguji kecocokan bentuk segmen dengan batas yang lebih ketat. Uji pencahayaan memakai salinan citra yang dicerahkan 12%. Validasi perubahan antar-penerbangan dan manfaat rute bagi petugas memerlukan survei independen. [Hasil lengkap dalam JSON](Hasil/Multitemporal/contour160_comparison.json)

## Struktur proyek

| Bagian | Isi |
|---|---|
| [Riset.ipynb](Riset.ipynb) | Notebook persiapan data, eksperimen, dan evaluasi |
| [Hasil](Hasil/) | Ringkasan penelitian dan hasil uji multitemporal |
| [Sistem](Sistem/) | Kode WebGIS, inferensi, dokumentasi, dan pengujian |

Riset oleh **Fijar Satria Pinandita Mangkauna**, Teknologi Informasi, Telkom University. GitHub memuat kode dan simulasi. Rujuk ketentuan masing-masing dataset untuk penggunaan data. Lisensi font tersedia bersama asetnya.
